"""Bounded loopback-only HTTPS session and console fixture."""

import hmac
import re
import secrets
import socket
import sys
import threading
from email.message import Message
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer
from xml.etree import ElementTree as ET

from .inventory import Inventory, SYSTEM_ID, LPAR_ID, render
from .jobs import Jobs, JOB_BASE, parse_request, render_job

WEB = 'http://www.ibm.com/xmlns/systems/power/firmware/web/mc/2012_10/'
UOM = 'http://www.ibm.com/xmlns/systems/power/firmware/uom/mc/2012_10/'
ATOM = 'http://www.w3.org/2005/Atom'
MEDIA = 'application/vnd.ibm.powervm.web+xml'
UOM_MEDIA = 'application/vnd.ibm.powervm.uom+xml'
LOGON = '/rest/api/web/Logon'
CONSOLE = '/rest/api/uom/ManagementConsole'
CONSOLE_ID = '44444444-4444-4444-8444-444444444444'
MAX_BODY = 16384
MAX_SESSIONS = 128
REQUEST_SECONDS = 3
POWER = {f'/rest/api/uom/LogicalPartition/{LPAR_ID}/do/{operation}': operation
         for operation in ('PowerOn', 'PowerOff')}


def document(root):
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def console_feed():
    feed = ET.Element(f'{{{ATOM}}}feed')
    entry = ET.SubElement(feed, f'{{{ATOM}}}entry')
    ET.SubElement(entry, f'{{{ATOM}}}id').text = f'urn:uuid:{CONSOLE_ID}'
    ET.SubElement(entry, f'{{{ATOM}}}title').text = 'ManagementConsole'
    ET.SubElement(entry, f'{{{ATOM}}}link', rel='SELF', href=f'{CONSOLE}/{CONSOLE_ID}')
    content = ET.SubElement(entry, f'{{{ATOM}}}content', type='application/vnd.ibm.powervm.uom+xml')
    resource = ET.SubElement(content, f'{{{UOM}}}ManagementConsole')
    ET.SubElement(resource, f'{{{UOM}}}ManagementConsoleName').text = 'console-M1'
    version = ET.SubElement(resource, f'{{{UOM}}}VersionInfo')
    ET.SubElement(version, f'{{{UOM}}}Version').text = '10'
    ET.SubElement(version, f'{{{UOM}}}Release').text = '3'
    ET.SubElement(version, f'{{{UOM}}}ServicePack').text = '0'
    ET.SubElement(resource, f'{{{UOM}}}NetworkInterfaces')
    systems = ET.SubElement(resource, f'{{{UOM}}}ManagedSystems')
    ET.SubElement(systems, f'{{{UOM}}}link', rel='related',
                  href=f'/rest/api/uom/ManagedSystem/{SYSTEM_ID}')
    return document(feed)


def media_matches(value, expected, kind=None):
    message = Message()
    message['Content-Type'] = value
    return (message.get_content_type() == expected
            and (kind is None or message.get_param('type') == kind))


_HTTP_TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_HTTP_QUALITY = re.compile(r'(?:0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)')


def _accept_fields(value):
    ranges, fields = [], []
    start = 0
    quoted = escaped = False
    for index, character in enumerate(value):
        if escaped:
            escaped = False
        elif quoted and character == '\\':
            escaped = True
        elif character == '"':
            quoted = not quoted
        elif not quoted and character in ',;':
            fields.append(value[start:index].strip(' \t'))
            start = index + 1
            if character == ',':
                ranges.append(fields)
                fields = []
    if quoted or escaped:
        return []
    fields.append(value[start:].strip(' \t'))
    ranges.append(fields)
    return ranges


def _accept_parameter(field):
    name, separator, value = field.partition('=')
    name, value = name.strip(' \t').lower(), value.strip(' \t')
    if not separator or not _HTTP_TOKEN.fullmatch(name):
        return None
    if _HTTP_TOKEN.fullmatch(value):
        return name, value
    if len(value) < 2 or value[0] != '"' or value[-1] != '"':
        return None
    decoded = []
    index, end = 1, len(value) - 1
    while index < end:
        character = value[index]
        if character == '\\':
            index += 1
            if index >= end:
                return None
            character = value[index]
        elif character == '"':
            return None
        if character != '\t' and not (32 <= ord(character) <= 126 or 128 <= ord(character) <= 255):
            return None
        decoded.append(character)
        index += 1
    return name, ''.join(decoded)


def accepts(value, expected, kind=None):
    matches = []
    wildcard = expected.split('/', 1)[0] + '/*'
    available = {} if kind is None else {'type': kind}
    for fields in _accept_fields(value):
        if fields == ['']:
            continue
        major, separator, subtype = fields[0].lower().partition('/')
        if (not separator or not _HTTP_TOKEN.fullmatch(major)
                or not _HTTP_TOKEN.fullmatch(subtype) or (major == '*' and subtype != '*')):
            return False
        parameters = {}
        for field in fields[1:]:
            if not field:
                continue
            parameter = _accept_parameter(field)
            if parameter is None or parameter[0] in parameters:
                return False
            parameters[parameter[0]] = parameter[1]
        weight = parameters.pop('q', '1')
        if not _HTTP_QUALITY.fullmatch(weight):
            return False
        whole, _, fraction = weight.partition('.')
        quality = int(whole) * 1000 + int((fraction + '000')[:3])
        media = major + '/' + subtype
        if (media in (expected, wildcard, '*/*')
                and all(available.get(name) == item for name, item in parameters.items())):
            specificity = 2 if media == expected else int(media == wildcard)
            matches.append((specificity, len(parameters), quality))
    return max(matches, default=(0, 0, 0))[2] > 0


class Server(TCPServer):
    allow_reuse_address = False

    def __init__(self, address, context, credentials, scenario='success'):
        self.context = context
        self.credentials = credentials
        self.sessions = set()
        self.inventory = Inventory()
        self.jobs = Jobs(self.inventory, scenario=scenario)
        self.feed = console_feed()
        if ':' in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)

    def service_actions(self):
        self.jobs.advance()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(REQUEST_SECONDS)
        try:
            connection = self.context.wrap_socket(
                connection, server_side=True, do_handshake_on_connect=False)
        except BaseException:
            connection.close()
            raise
        return connection, address

    def process_request(self, request, address):
        def expire():
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # The completed request may have already closed its socket.
        timer = threading.Timer(REQUEST_SECONDS, expire)
        timer.daemon = True
        timer.start()
        try:
            super().process_request(request, address)
        finally:
            timer.cancel()

    def handle_error(self, request, client_address):
        print('request failed', file=sys.stderr, flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, *args):
        pass  # Base logs include untrusted request targets and headers.

    def send_error(self, code, message=None, explain=None):
        self.respond(code)

    def respond(self, code, body=None, media=MEDIA, missing_job=False):
        if body is None:
            media = f'{MEDIA}; type=HttpErrorResponse'
            root = ET.Element(f'{{{WEB}}}HttpErrorResponse')
            ET.SubElement(root, f'{{{WEB}}}HTTPStatus').text = str(code)
            ET.SubElement(root, f'{{{WEB}}}Message').text = (
                'No such Job' if missing_job else 'Request rejected')
            if missing_job:
                ET.SubElement(root, f'{{{WEB}}}ErrorCode').text = 'REST0005'
            body = document(root)
        self.send_response(code)
        self.send_header('Content-Type', media)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        self.end_headers()
        if getattr(self, 'command', '') != 'HEAD':
            self.wfile.write(body)
        method = getattr(self, 'command', '')
        method = method if method in ('GET', 'PUT', 'DELETE', 'POST', 'HEAD') else 'OTHER'
        route = {LOGON: 'logon', CONSOLE: 'console'}.get(
            getattr(self, 'path', ''), getattr(self, 'route_name', 'unknown'))
        self.close_connection = True
        try:
            print(f'{method} {route} {code}', file=sys.stderr, flush=True)
        except OSError:
            pass  # Diagnostics cannot undo a response already sent to the client.

    def __getattr__(self, name):
        if name.startswith('do_'):
            return self.dispatch
        raise AttributeError(name)

    def dispatch(self):
        try:
            self.route()
        except OSError:
            self.close_connection = True

    def route(self):
        logon = self.path == LOGON and self.command == 'PUT'
        tokens = self.headers.get_all('X-API-Session', [])
        if not logon and (len(tokens) != 1 or tokens[0] not in self.server.sessions):
            return self.respond(403)
        route = None
        operation = POWER.get(self.path)
        job_id = self.path.removeprefix(JOB_BASE) if self.path.startswith(JOB_BASE) else None
        if self.path not in (LOGON, CONSOLE):
            self.server.jobs.advance()
            route = self.server.inventory.routes.get(self.path)
            if route is None and operation is None and not (job_id and '/' not in job_id):
                code = 400 if self.path == '/rest/api/uom/ManagedSystem/quick/all' else 404
                return self.respond(code)
        if route:
            self.route_name = route[0]
        elif operation:
            self.route_name = 'power-on' if operation == 'PowerOn' else 'power-off'
        elif job_id:
            self.route_name = 'job'
        expected = ('PUT', 'DELETE') if self.path == LOGON else ('GET',)
        if operation:
            expected = ('PUT',)
        elif job_id:
            expected = ('GET', 'DELETE')
        if self.command not in expected:
            return self.respond(405)
        size = self.body_size(logon or operation is not None)
        if size is None:
            return
        media = UOM_MEDIA if self.path == CONSOLE else MEDIA
        kind = 'ManagementConsole' if self.path == CONSOLE else ('LogonResponse' if logon else None)
        if route:
            media = 'application/json' if route[3] in ('bulk', 'state') else UOM_MEDIA
            kind = None if media == 'application/json' else route[1]
        elif operation:
            media = 'application/atom+xml'
        elif job_id and self.command == 'DELETE':
            media = 'text/plain'
        accept = ','.join(self.headers.get_all('Accept', ['*/*']))
        if not accepts(accept, media, kind):
            return self.respond(406)
        if logon:
            if not media_matches(self.headers.get('Content-Type', ''), MEDIA, 'LogonRequest'):
                return self.respond(415)
            return self.logon(size)
        if operation:
            return self.power(operation, size)
        if job_id:
            return self.job(job_id, accept)
        if self.command == 'DELETE':
            self.server.sessions.remove(tokens[0])
            return self.respond(204, b'', 'text/plain')
        if route:
            content_type = media if kind is None else f'{media}; type={kind}'
            return self.respond(200, render(route), content_type)
        return self.respond(200, self.server.feed, f'{media}; type=ManagementConsole')

    def body_size(self, allowed):
        if self.headers.get('Transfer-Encoding') is not None:
            return self.respond(400)
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) > 1 or (lengths and not lengths[0].isascii()):
            return self.respond(400)
        text = lengths[0] if lengths else '0'
        if not text.isdecimal():
            return self.respond(400)
        text = text.lstrip('0') or '0'
        if len(text) > len(str(MAX_BODY)) or int(text) > MAX_BODY:
            return self.respond(413)
        size = int(text)
        if not allowed and size:
            return self.respond(400)
        return size

    def power(self, operation, size):
        if not media_matches(self.headers.get('Content-Type', ''), MEDIA, 'JobRequest'):
            return self.respond(415)
        body = self.rfile.read(size)
        try:
            if len(body) != size:
                raise ValueError('incomplete body')
            parse_request(body, operation)
        except ValueError:
            return self.respond(400)
        job = self.server.jobs.submit(operation)
        if job is None:
            return self.respond(409)
        return self.respond(200, render_job(job, submission=True), 'application/atom+xml')

    def job(self, job_id, accept):
        jobs = self.server.jobs.jobs
        job = jobs.get(job_id)
        if job is None:
            if any(job_id in (item.submission_uuid, item.read_uuid) for item in jobs.values()):
                return self.respond(406 if accepts(accept, MEDIA) and accept != '*/*' else 400)
            return self.respond(404, missing_job=True)
        if self.command == 'DELETE':
            code = self.server.jobs.delete(job_id)
            return self.respond(204, b'', 'text/plain') if code == 204 else self.respond(code)
        return self.respond(200, render_job(job), MEDIA)

    def logon(self, size):
        body = self.rfile.read(size)
        try:
            text = body.decode('utf-8')
            if len(body) != size or '<!' in text:
                raise ValueError
            root = ET.fromstring(text)
            if root.tag != f'{{{WEB}}}LogonRequest':
                raise ValueError
            for name in ('UserID', 'Password'):
                if len(list(root.iter(f'{{{WEB}}}{name}'))) != 1:
                    raise ValueError
            fields = {}
            for child in root:
                if child.tag == f'{{{WEB}}}Metadata':
                    continue
                if child.tag not in (f'{{{WEB}}}UserID', f'{{{WEB}}}Password'):
                    raise ValueError
                if len(child) or not child.text:
                    raise ValueError
                fields[child.tag] = child.text
            user, password = fields[f'{{{WEB}}}UserID'], fields[f'{{{WEB}}}Password']
        except (ValueError, KeyError, ET.ParseError):
            return self.respond(400)
        credentials = self.server.credentials
        valid_user = hmac.compare_digest(user.encode(), credentials['user'])
        valid_password = hmac.compare_digest(password.encode(), credentials['password'])
        if not (valid_user and valid_password):
            return self.respond(403)
        if len(self.server.sessions) >= MAX_SESSIONS:
            return self.respond(503)
        token = secrets.token_urlsafe(32)
        response = ET.Element(f'{{{WEB}}}LogonResponse')
        ET.SubElement(response, f'{{{WEB}}}X-API-Session').text = token
        self.respond(200, document(response), f'{MEDIA}; type=LogonResponse')
        self.server.sessions.add(token)
