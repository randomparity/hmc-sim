"""Power job outcomes with process-local monotonic deadlines."""

import time
from dataclasses import dataclass, field
from uuid import uuid4
from xml.etree import ElementTree as ET

WEB = 'http://www.ibm.com/xmlns/systems/power/firmware/web/mc/2012_10/'
ATOM = 'http://www.w3.org/2005/Atom'
MEDIA = 'application/vnd.ibm.powervm.web+xml'
JOB_BASE = '/rest/api/uom/jobs/'
RUNNING_AFTER = 0.2
COMPLETE_AFTER = 1.5
SCENARIOS = ('success', 'job-error', 'activation-error')
TERMINAL = ('COMPLETED_OK', 'COMPLETED_WITH_ERROR')
ERROR_DATA = 'Synthetic activation failure: partition entered error state'
DEFAULTS = {'PowerOn': {'force': 'false', 'novsi': 'true', 'bootmode': 'norm'},
            'PowerOff': {'immediate': 'false', 'restart': 'false', 'operation': 'shutdown'}}


def children(node):
    if (node.text or '').strip():
        raise ValueError('unexpected container text')
    metadata = False
    result = []
    for child in node:
        if (child.tail or '').strip():
            raise ValueError('unexpected trailing text')
        if child.tag == f'{{{WEB}}}Metadata':
            if (metadata or len(child) != 1 or (child.text or '').strip()
                    or child[0].tag != f'{{{WEB}}}Atom' or len(child[0])
                    or (child[0].text or '').strip() or (child[0].tail or '').strip()):
                raise ValueError('invalid metadata')
            metadata = True
        else:
            result.append(child)
    return result


def fields(node, required, optional=()):
    result = {}
    for child in children(node):
        if not child.tag.startswith(f'{{{WEB}}}'):
            raise ValueError('wrong field namespace')
        name = child.tag.removeprefix(f'{{{WEB}}}')
        if name not in (*required, *optional) or name in result:
            raise ValueError('unknown or duplicate field')
        result[name] = child
    if not set(required) <= result.keys():
        raise ValueError('missing field')
    return result


def text(node):
    if len(node):
        raise ValueError('nested scalar')
    return node.text or ''


def parse_request(body, operation):
    try:
        value = body.decode('utf-8')
        if '<!' in value:
            raise ValueError('markup declaration')
        root = ET.fromstring(value)
        if root.tag != f'{{{WEB}}}JobRequest' or root.get('schemaVersion') != 'V1_0':
            raise ValueError('invalid request root')
        request = fields(root, ('RequestedOperation', 'JobParameters'))
        requested = fields(request['RequestedOperation'], ('OperationName', 'GroupName'),
                           ('ProgressType',))
        if (text(requested['OperationName']) != operation
                or text(requested['GroupName']) != 'LogicalPartition'
                or ('ProgressType' in requested and text(requested['ProgressType']) != 'DISCRETE')):
            raise ValueError('operation mismatch')
        parameters = {}
        for item in children(request['JobParameters']):
            if item.tag != f'{{{WEB}}}JobParameter':
                raise ValueError('unknown parameter element')
            pair = fields(item, ('ParameterName', 'ParameterValue'))
            name, value = text(pair['ParameterName']), text(pair['ParameterValue'])
            if name in parameters:
                raise ValueError('duplicate parameter')
            parameters[name] = value
        if parameters != DEFAULTS[operation]:
            raise ValueError('unsupported parameters')
    except (UnicodeError, ET.ParseError, KeyError) as exc:
        raise ValueError('invalid job request') from exc


@dataclass
class Job:
    operation: str
    started: float
    id: str = field(default_factory=lambda: 'job-' + str(uuid4()))
    submission_uuid: str = field(default_factory=lambda: str(uuid4()))
    read_uuid: str = field(default_factory=lambda: str(uuid4()))
    status: str = 'NOT_STARTED'


class Jobs:
    def __init__(self, inventory, clock=time.monotonic, scenario='success'):
        self.inventory, self.clock = inventory, clock
        self.scenario = scenario
        self.jobs = {}

    def advance(self):
        now = self.clock()
        for job in self.jobs.values():
            if job.status in TERMINAL:
                continue
            elapsed = now - job.started
            if elapsed >= COMPLETE_AFTER:
                state = 'running' if job.operation == 'PowerOn' else 'not activated'
                failed = job.operation == 'PowerOn' and self.scenario != 'success'
                self.inventory.lpar['PartitionState'] = 'error' if failed else state
                job.status = ('COMPLETED_WITH_ERROR' if failed and self.scenario == 'job-error'
                              else 'COMPLETED_OK')
            elif elapsed >= RUNNING_AFTER:
                job.status = 'RUNNING'

    def submit(self, operation):
        if operation not in DEFAULTS:
            raise ValueError('unsupported operation')
        self.advance()
        if any(job.status not in TERMINAL for job in self.jobs.values()):
            return None
        job = Job(operation, self.clock())
        self.jobs[job.id] = job
        return job

    def delete(self, job_id):
        self.advance()
        job = self.jobs.get(job_id)
        if job is None:
            return 404
        if job.status not in TERMINAL:
            return 409
        del self.jobs[job_id]
        return 204


def render_job(job, submission=False):
    root = ET.Element(f'{{{ATOM}}}entry')
    identity = job.submission_uuid if submission else job.read_uuid
    ET.SubElement(root, f'{{{ATOM}}}id').text = 'urn:uuid:' + identity
    ET.SubElement(root, f'{{{ATOM}}}title').text = 'JobResponse'
    ET.SubElement(root, f'{{{ATOM}}}link', rel='SELF', href=JOB_BASE + job.id)
    content = ET.SubElement(root, f'{{{ATOM}}}content', type=MEDIA)
    resource = ET.SubElement(content, f'{{{WEB}}}JobResponse')
    ET.SubElement(resource, f'{{{WEB}}}JobID').text = job.id
    ET.SubElement(resource, f'{{{WEB}}}Status').text = job.status
    if job.status in TERMINAL:
        results = ET.SubElement(resource, f'{{{WEB}}}Results')
        diagnostic = (('ErrorData', ERROR_DATA) if job.status == 'COMPLETED_WITH_ERROR'
                      else ('result', job.operation + ' completed'))
        for name, value in (('returnCode', '0'), diagnostic):
            parameter = ET.SubElement(results, f'{{{WEB}}}JobParameter')
            ET.SubElement(parameter, f'{{{WEB}}}ParameterName').text = name
            ET.SubElement(parameter, f'{{{WEB}}}ParameterValue').text = value
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
