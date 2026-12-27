"""Successful power jobs: controlled time and authenticated HTTPS behavior."""

import json
import time
import unittest
from xml.etree import ElementTree as ET

from support import LOGON, MEDIA, WEB, running
from hmc_sim.inventory import Inventory, LPAR_ID, SYSTEM_ID, render

BASE = '/rest/api/uom/'
LPAR = BASE + 'LogicalPartition/' + LPAR_ID
SYSTEM = BASE + 'ManagedSystem/' + SYSTEM_ID
NS = {'a': 'http://www.w3.org/2005/Atom', 'w': WEB,
      'u': 'http://www.ibm.com/xmlns/systems/power/firmware/uom/mc/2012_10/'}
DEFAULTS = {'PowerOn': {'force': 'false', 'novsi': 'true', 'bootmode': 'norm'},
            'PowerOff': {'immediate': 'false', 'restart': 'false', 'operation': 'shutdown'}}
HEADERS = {'Content-Type': MEDIA + '; type=JobRequest', 'Accept': 'application/atom+xml'}


def request_body(operation='PowerOn'):
    root = ET.Element(f'{{{WEB}}}JobRequest', schemaVersion='V1_0')
    ET.SubElement(ET.SubElement(root, f'{{{WEB}}}Metadata'), f'{{{WEB}}}Atom')
    requested = ET.SubElement(root, f'{{{WEB}}}RequestedOperation', schemaVersion='V1_0')
    for key, value in (('OperationName', operation), ('GroupName', 'LogicalPartition'),
                       ('ProgressType', 'DISCRETE')):
        ET.SubElement(requested, f'{{{WEB}}}{key}', kb='ROR', kxe='false').text = value
    parameters = ET.SubElement(root, f'{{{WEB}}}JobParameters', schemaVersion='V1_0')
    for name, value in DEFAULTS[operation].items():
        item = ET.SubElement(parameters, f'{{{WEB}}}JobParameter', schemaVersion='V1_0')
        ET.SubElement(item, f'{{{WEB}}}ParameterName').text = name
        ET.SubElement(item, f'{{{WEB}}}ParameterValue').text = value
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def job_fields(body):
    root = ET.fromstring(body)
    return {'id': root.findtext('a:content/w:JobResponse/w:JobID', namespaces=NS),
            'status': root.findtext('a:content/w:JobResponse/w:Status', namespaces=NS),
            'uuid': root.findtext('a:id', namespaces=NS).removeprefix('urn:uuid:'),
            'href': root.find('a:link', NS).attrib['href']}


class JobClockTests(unittest.TestCase):
    def setup_jobs(self):
        from hmc_sim.jobs import Jobs
        self.now = 100.0
        self.inventory = Inventory()
        return Jobs(self.inventory, clock=lambda: self.now)

    def assert_state(self, expected):
        for path in (LPAR, LPAR + '/quick/PartitionState', SYSTEM + '/LogicalPartition',
                     BASE + 'LogicalPartition/quick/All'):
            body = render(self.inventory.routes[path])
            if path.endswith('PartitionState'):
                state = json.loads(body)
            elif path.endswith('All'):
                state = json.loads(body)[0]['PartitionState']
            else:
                state = ET.fromstring(body).findtext('.//u:PartitionState', namespaces=NS)
            self.assertEqual(state, expected, path)

    def test_clock_progress_and_atomic_terminal_publication(self):
        from hmc_sim.jobs import render_job
        jobs = self.setup_jobs()
        on = jobs.submit('PowerOn')
        self.assertEqual(on.status, 'NOT_STARTED')
        self.assertEqual(len({on.id, on.submission_uuid, on.read_uuid}), 3)
        for _ in range(100):
            jobs.advance()
        self.assertEqual(on.status, 'NOT_STARTED', 'reads must not drive time')
        self.now = 100.199
        jobs.advance()
        self.assertEqual(on.status, 'NOT_STARTED')
        self.now = 100.2
        jobs.advance()
        self.assertEqual(on.status, 'RUNNING')
        self.assert_state('not activated')
        self.now = 101.5
        jobs.advance()
        self.assertEqual(on.status, 'COMPLETED_OK')
        self.assert_state('running')
        self.assertEqual(job_fields(render_job(on))['id'], on.id)
        self.assertEqual(job_fields(render_job(on, submission=True))['uuid'], on.submission_uuid)
        self.assertEqual(job_fields(render_job(on))['uuid'], on.read_uuid)
        terminal = ET.fromstring(render_job(on))
        parameters = {item.findtext('w:ParameterName', namespaces=NS):
                      item.findtext('w:ParameterValue', namespaces=NS)
                      for item in terminal.findall('.//w:Results/w:JobParameter', NS)}
        self.assertEqual(parameters['returnCode'], '0')
        self.assertTrue(parameters['result'])
        off = jobs.submit('PowerOff')
        self.assertNotEqual(off.id, on.id)
        self.now = 103.0
        jobs.advance()
        self.assertEqual(off.status, 'COMPLETED_OK')
        self.assert_state('not activated')

    def test_overlap_delete_and_idle_service_without_polling(self):
        from hmc_sim.server import Server
        jobs = self.setup_jobs()
        on = jobs.submit('PowerOn')
        for operation in DEFAULTS:
            self.assertIsNone(jobs.submit(operation))
        self.assertEqual(len(jobs.jobs), 1)
        self.assertEqual(jobs.delete(on.id), 409)
        self.now = 100.5
        jobs.advance()
        self.assertIsNone(jobs.submit('PowerOff'))
        self.assertEqual(jobs.delete(on.id), 409)
        self.now = 120
        server = Server.__new__(Server)
        server.jobs = jobs
        server.service_actions()
        self.assertEqual(on.status, 'COMPLETED_OK')
        self.assert_state('running')
        self.assertEqual(jobs.delete(on.id), 204)
        self.assertEqual(jobs.delete(on.id), 404)
        self.assert_state('running')
        self.assertIsNotNone(jobs.submit('PowerOff'))

    def test_http_conflict_and_terminal_delete_negotiation(self):
        from contextlib import redirect_stderr
        from email.message import Message
        from io import BytesIO, StringIO
        from types import SimpleNamespace
        from hmc_sim.server import Handler

        jobs = self.setup_jobs()
        server = SimpleNamespace(jobs=jobs, inventory=self.inventory,
                                 sessions={'session-A', 'session-B'})

        def exchange(method, path, body=b'', accept='*/*', token='session-A'):
            handler = Handler.__new__(Handler)
            handler.server, handler.headers = server, Message()
            handler.headers['X-API-Session'] = token
            handler.headers['Content-Length'] = str(len(body))
            handler.headers['Content-Type'] = HEADERS['Content-Type']
            values = (accept,) if isinstance(accept, str) else accept
            for value in values:
                handler.headers['Accept'] = value
            handler.rfile, handler.wfile = BytesIO(body), BytesIO()
            handler.request_version, handler.command = 'HTTP/1.1', method
            handler.requestline, handler.path = method + ' fixture', path
            with redirect_stderr(StringIO()):
                handler.route()
            response = handler.wfile.getvalue()
            headers, _, payload = response.partition(b'\r\n\r\n')
            return int(headers.split(b'\r\n', 1)[0].split()[1]), payload

        for operation, expected, cleanup in (('PowerOn', 'running', ('application/json', 'text/*')),
                                             ('PowerOff', 'not activated', '*/*')):
            status, body = exchange('PUT', LPAR + '/do/' + operation, request_body(operation))
            self.assertEqual(status, 200)
            submitted = job_fields(body)
            self.assertEqual(submitted['status'], 'NOT_STARTED')
            path = BASE + 'jobs/' + submitted['id']
            for elapsed in (0.0, 0.5):
                self.now += elapsed
                for conflicting in DEFAULTS:
                    status, _ = exchange('PUT', LPAR + '/do/' + conflicting,
                                         request_body(conflicting), token='session-B')
                    self.assertEqual(status, 409)
                self.assertEqual(exchange('DELETE', path, token='session-B')[0], 409)
            self.now += 1.0
            status, body = exchange('GET', path, accept=MEDIA, token='session-B')
            self.assertEqual(status, 200)
            self.assertEqual(job_fields(body)['status'], 'COMPLETED_OK')
            self.assertEqual(job_fields(body)['id'], submitted['id'])
            self.assert_state(expected)
            for accept in ('application/*', 'text/plain;q=0, text/*;q=0.8',
                           'text/*;q=0, */*;q=0.8',
                           'text/plain;q=0,application/json;profile="a,b"',
                           'application/json,',
                           r'text/plain;profile="a\",b";q=0',
                           r'text/plain;q=0,application/json;profile="a\\"',
                           'text/plain;q=nan,*/*;q=1',
                           ('text/plain;q=0', 'application/json;profile="a,b"')):
                self.assertEqual(exchange('DELETE', path, accept=accept)[0], 406)
                status, body = exchange('GET', path, accept=MEDIA, token='session-B')
                self.assertEqual(status, 200)
                self.assertEqual(job_fields(body)['status'], 'COMPLETED_OK')
            self.assertEqual(exchange('DELETE', path, accept=cleanup), (204, b''))
            self.assertEqual(exchange('GET', path, accept=MEDIA)[0], 404)
            self.assert_state(expected)

    def test_failure_outcomes_publish_once_and_allow_cleanup(self):
        from hmc_sim.jobs import ERROR_DATA, Jobs, render_job
        for scenario, status in (('job-error', 'COMPLETED_WITH_ERROR'),
                                 ('activation-error', 'COMPLETED_OK')):
            with self.subTest(scenario=scenario):
                self.now = 100.0
                self.inventory = Inventory()
                jobs = Jobs(self.inventory, clock=lambda: self.now, scenario=scenario)
                on = jobs.submit('PowerOn')
                self.assertEqual(on.status, 'NOT_STARTED')
                self.now = 100.2
                jobs.advance()
                self.assertEqual(on.status, 'RUNNING')
                self.assert_state('not activated')
                self.assertIsNone(jobs.submit('PowerOff'))
                self.assertEqual(jobs.delete(on.id), 409)
                self.now = 101.5
                jobs.advance()
                self.assertEqual(on.status, status)
                self.assert_state('error')
                root = ET.fromstring(render_job(on))
                values = {p.findtext('w:ParameterName', namespaces=NS):
                          p.findtext('w:ParameterValue', namespaces=NS)
                          for p in root.findall('.//w:Results/w:JobParameter', NS)}
                self.assertEqual(values['returnCode'], '0')
                if scenario == 'job-error':
                    self.assertEqual(values['ErrorData'], ERROR_DATA)
                else:
                    self.assertNotIn('ErrorData', values)
                off = jobs.submit('PowerOff')
                self.assertIsNotNone(off)
                self.now = 103.0
                jobs.advance()
                self.assertEqual(off.status, 'COMPLETED_OK')
                self.assert_state('not activated')
                self.now = 110.0
                jobs.advance()
                self.assert_state('not activated')
                self.assertEqual(on.status, status)
                self.assertEqual(jobs.delete(on.id), 204)
                self.assertEqual(jobs.delete(on.id), 404)


class JobProtocolTests(unittest.TestCase):
    def submit(self, fixture, token, operation='PowerOn', body=None, headers=None, path=None):
        return fixture.request('PUT', path or LPAR + '/do/' + operation,
                               request_body(operation) if body is None else body,
                               token=token, headers=HEADERS if headers is None else headers)

    def assert_state(self, fixture, token, expected):
        for path in (LPAR + '/quick/PartitionState', LPAR, SYSTEM + '/LogicalPartition',
                     BASE + 'LogicalPartition/quick/All'):
            status, _, body = fixture.request('GET', path, token=token)
            self.assertEqual(status, 200)
            if path.endswith('PartitionState'):
                state = json.loads(body)
            elif path.endswith('All'):
                state = json.loads(body)[0]['PartitionState']
            else:
                state = ET.fromstring(body).findtext('.//u:PartitionState', namespaces=NS)
            self.assertEqual(state, expected, path)

    def test_rejected_bodies_create_no_job_and_preserve_seed(self):
        with running() as fixture:
            token = fixture.token()
            for operation in DEFAULTS:
                valid = request_body(operation)
                bodies = [b'', b'<broken', valid.replace(b'JobRequest', b'WrongRoot'),
                          valid.replace(b'V1_0', b'V1_2_0'),
                          valid.replace(b'LogicalPartition', b'ManagedSystem'),
                          valid.replace(operation.encode(), b'OtherOperation'),
                          b'<!DOCTYPE x [<!ENTITY e "x">]>' + valid,
                          valid.decode().encode('utf-16')]
                for name in DEFAULTS[operation]:
                    root = ET.fromstring(valid)
                    item = next(item for item in root.findall('.//w:JobParameter', NS)
                                if item.findtext('w:ParameterName', namespaces=NS) == name)
                    item.find('w:ParameterValue', NS).text = 'wrong'
                    bodies.append(ET.tostring(root))
                for name in ('RequestedOperation', 'JobParameters', 'OperationName',
                             'GroupName', 'ProgressType', 'ParameterName', 'ParameterValue'):
                    root = ET.fromstring(valid)
                    root.find('.//w:' + name, NS).tag = name
                    bodies.append(ET.tostring(root))
                for kind in ('RequestedOperation', 'JobParameters', 'OperationName',
                             'GroupName', 'JobParameter', 'ParameterName', 'ParameterValue'):
                    for mutation in ('duplicate', 'missing', 'nested'):
                        root = ET.fromstring(valid)
                        element = root.find('.//w:' + kind, NS)
                        parent = next(item for item in root.iter() if element in list(item))
                        if mutation == 'duplicate':
                            parent.append(ET.fromstring(ET.tostring(element)))
                        elif mutation == 'missing':
                            parent.remove(element)
                        else:
                            ET.SubElement(element, f'{{{WEB}}}Unexpected')
                        bodies.append(ET.tostring(root, encoding='utf-8'))
                root = ET.fromstring(valid)
                metadata = root.find('w:Metadata', NS)
                ET.SubElement(metadata, f'{{{WEB}}}OperationName').text = operation
                bodies.append(ET.tostring(root))
                bodies.append(valid.replace(b'force</', b'unsupported</') if operation == 'PowerOn'
                              else valid.replace(b'immediate</', b'unsupported</'))
                for index, body in enumerate(bodies):
                    with self.subTest(operation=operation, case=index):
                        self.assertEqual(self.submit(fixture, token, operation, body)[0], 400)
                self.assert_state(fixture, token, 'not activated')
            accepted = self.submit(fixture, token)
            self.assertEqual(accepted[0], 200, 'rejected requests must not leave a conflicting job')
            self.assertEqual(job_fields(accepted[2])['status'], 'NOT_STARTED')

    def test_admission_target_media_methods_and_auth(self):
        with running() as fixture:
            token = fixture.token()
            for operation in DEFAULTS:
                path = LPAR + '/do/' + operation
                self.assertEqual(self.submit(fixture, None, operation)[0], 403)
                self.assertEqual(self.submit(fixture, 'invalid-token', operation)[0], 403)
                for method in ('GET', 'POST', 'DELETE', 'HEAD'):
                    self.assertEqual(fixture.request(method, path, token=token)[0], 405)
                for headers, code in ((HEADERS | {'Content-Type': MEDIA}, 415),
                                      (HEADERS | {'Accept': MEDIA}, 406),
                                      (HEADERS | {'Content-Type': 'text/xml'}, 415),
                                      (HEADERS | {'Transfer-Encoding': 'chunked'}, 400)):
                    response = self.submit(fixture, token, operation, headers=headers)
                    self.assertEqual(response[0], code)
                oversized = HEADERS | {'Content-Length': '16385'}
                self.assertEqual(self.submit(fixture, token, operation, body=b'',
                                              headers=oversized)[0], 413)
                for wrong in (path.replace(LPAR_ID, 'missing'), path.replace('do/', 'do/Other'),
                              path.replace('LogicalPartition', 'VirtualIOServer')):
                    self.assertEqual(self.submit(fixture, token, operation, path=wrong)[0], 404)
            self.assert_state(fixture, token, 'not activated')
            status, headers, body = self.submit(fixture, token, 'PowerOff')
            self.assertEqual(status, 200)
            self.assertEqual(headers['Content-Type'], 'application/atom+xml')
            self.assertEqual(job_fields(body)['status'], 'NOT_STARTED')

    def test_completion_without_poll_cross_session_identity_delete_and_restart(self):
        with running() as fixture:
            token = fixture.token()
            status, _, body = self.submit(fixture, token)
            self.assertEqual(status, 200)
            submitted = job_fields(body)
            self.assertEqual(submitted['status'], 'NOT_STARTED')
            path = BASE + 'jobs/' + submitted['id']
            self.assertEqual(submitted['href'], path)
            self.assertEqual(fixture.request('DELETE', LOGON, token=token)[0], 204)
            time.sleep(1.8)
            fresh = fixture.token()
            self.assert_state(fixture, fresh, 'running')
            self.assertNotIn('GET job ', fixture.log.read_text())
            status, headers, body = fixture.request('GET', path, token=fresh,
                                                   headers={'Accept': MEDIA})
            self.assertEqual(status, 200)
            self.assertEqual(headers['Content-Type'], MEDIA)
            completed = job_fields(body)
            self.assertEqual(completed['status'], 'COMPLETED_OK')
            self.assertEqual(completed['id'], submitted['id'])
            self.assertEqual(completed['href'], path)
            self.assertEqual(len({submitted['id'], submitted['uuid'], completed['uuid']}), 3)
            self.assertEqual(job_fields(fixture.request('GET', path, token=fresh)[2]), completed)
            for entry_id in (submitted['uuid'], completed['uuid']):
                wrong = BASE + 'jobs/' + entry_id
                for accept, code in ((MEDIA, 406), ('*/*', 400)):
                    self.assertEqual(fixture.request('GET', wrong, token=fresh,
                                                     headers={'Accept': accept})[0], code)
            self.assertEqual(fixture.request('GET', path)[0], 403)
            self.assertEqual(fixture.request('POST', path, token=fresh)[0], 405)
            self.assertEqual(fixture.request('GET', path, b'x', token=fresh)[0], 400)
            self.assertEqual(fixture.request('DELETE', path, token=fresh)[::2], (204, b''))
            for method in ('GET', 'DELETE'):
                status, _, body = fixture.request(method, path, token=fresh)
                self.assertEqual(status, 404)
                self.assertEqual(ET.fromstring(body).findtext('w:ErrorCode', namespaces=NS),
                                 'REST0005')
                self.assertEqual(ET.fromstring(body).findtext('w:Message', namespaces=NS),
                                 'No such Job')
            self.assert_state(fixture, fresh, 'running')
            status, _, body = self.submit(fixture, fresh, 'PowerOff')
            self.assertEqual(status, 200)
            retained = BASE + 'jobs/' + job_fields(body)['id']
            self.assertNotEqual(retained, path)
        with running() as restarted:
            self.assertEqual(restarted.request('GET', retained, token=fresh)[0], 403)
            token = restarted.token()
            self.assertEqual(restarted.request('GET', retained, token=token)[0], 404)
            self.assert_state(restarted, token, 'not activated')
