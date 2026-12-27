"""Protocol proofs use real TLS sockets and the standalone process."""

import json
import os
import socket
import ssl
import subprocess
import tempfile
import unittest
from xml.etree import ElementTree as ET

from support import CONSOLE, LOGON, MEDIA, WEB, Fixture, readiness, running


class ProtocolTests(unittest.TestCase):
    def test_console_and_independent_session_lifetimes(self):
        with running() as fixture:
            first, second = fixture.token(), fixture.token()
            self.assertTrue(first and second and first != second)
            status, headers, body = fixture.request('GET', CONSOLE, token=first, headers={
                'Accept': 'application/vnd.ibm.powervm.uom+xml; type=ManagementConsole'})
            self.assertEqual(status, 200)
            self.assertEqual(headers['Content-Type'],
                             'application/vnd.ibm.powervm.uom+xml; type=ManagementConsole')
            root = ET.fromstring(body)
            ns = {'a': 'http://www.w3.org/2005/Atom',
                  'u': 'http://www.ibm.com/xmlns/systems/power/firmware/uom/mc/2012_10/'}
            self.assertEqual(len(root.findall('a:entry', ns)), 1)
            name = root.findtext('.//u:ManagementConsoleName', namespaces=ns)
            self.assertEqual(name, 'console-M1')
            self.assertEqual(root.findtext('.//u:VersionInfo/u:Version', namespaces=ns), '10')
            self.assertEqual(root.findtext('.//u:VersionInfo/u:Release', namespaces=ns), '3')
            link = root.find('.//u:ManagedSystems/u:link', ns)
            self.assertTrue(link.attrib['href'].endswith('33333333-3333-4333-8333-333333333333'))
            self.assertEqual(fixture.request('DELETE', LOGON, token=first)[::2], (204, b''))
            for token in (None, 'invalid-token', first):
                for method, path in [('GET', CONSOLE), ('DELETE', LOGON), ('PUT', '/unknown')]:
                    self.assertEqual(fixture.request(method, path, token=token)[0], 403)
            self.assertEqual(fixture.request('GET', CONSOLE, token=second)[0], 200)
            self.assertEqual(fixture.logon(password='wrong-password')[0], 403)
            self.assertEqual(fixture.logon(user='wrong-user')[0], 403)
            log = fixture.log.read_text()
            secrets = (first, second, fixture.credentials['password'], 'wrong-password', '<Logon')
            for secret in secrets:
                self.assertFalse(secret in log, 'sensitive value appeared in server diagnostics')

    def test_xml_framing_negotiation_and_routing_rejections(self):
        with running() as fixture:
            token = fixture.token()
            valid = fixture.body()
            headers = {'Content-Type': f'{MEDIA}; type=LogonRequest'}
            bad = [b'<broken', valid.replace(b'LogonRequest', b'WrongRoot'),
                   valid.replace(b'UserID', b'Unknown'),
                   valid.replace(b'</ns0:LogonRequest>',
                                 b'<ns0:UserID>x</ns0:UserID></ns0:LogonRequest>'),
                   valid.replace(b'<ns0:Password>', b'<ns0:Password><ns0:x/>'),
                   b'<!DOCTYPE x [<!ENTITY e "secret">]>' + valid,
                   valid.decode().encode('utf-16'), b'']
            for body in bad:
                with self.subTest(case=bad.index(body)):
                    self.assertEqual(fixture.request('PUT', LOGON, body, headers=headers)[0], 400)
            oversized = headers | {'Content-Length': '16385'}
            self.assertEqual(fixture.request('PUT', LOGON, b'', headers=oversized)[0], 413)
            for extra in ({'Content-Length': '-1'}, {'Content-Length': 'bad'},
                          {'Transfer-Encoding': 'chunked'}):
                status = fixture.request('PUT', LOGON, b'', headers=headers | extra)[0]
                self.assertEqual(status, 400)
            wrong_media = fixture.request('PUT', LOGON, valid,
                                          headers={'Content-Type': 'text/xml'})
            self.assertEqual(wrong_media[0], 415)
            wrong_accept = fixture.request('PUT', LOGON, valid,
                                           headers=headers | {'Accept': 'text/plain'})
            self.assertEqual(wrong_accept[0], 406)
            for accept in ('text/plain', 'application/vnd.ibm.powervm.uom+xml;q=0',
                           'application/vnd.ibm.powervm.uom+xml;q=0, */*;q=0.8'):
                rejected = fixture.request('GET', CONSOLE, token=token,
                                           headers={'Accept': accept})
                self.assertEqual(rejected[0], 406)
            self.assertEqual(fixture.request('POST', CONSOLE, token=token)[0], 405)
            self.assertEqual(fixture.request('PATCH', LOGON, token=token)[0], 405)
            self.assertEqual(fixture.request('GET', '/unknown?secret=hidden', token=token)[0], 404)
            self.assertEqual(fixture.request('GET', CONSOLE, b'x', token=token)[0], 400)
            self.assertEqual(fixture.request('GET', CONSOLE, token=token)[0], 200)
            rejected = fixture.request('GET', CONSOLE)
            self.assertEqual(rejected[1]['Content-Type'], f'{MEDIA}; type=HttpErrorResponse')
            error = ET.fromstring(rejected[2])
            self.assertEqual(error.tag, f'{{{WEB}}}HttpErrorResponse')
            self.assertEqual(error.findtext(f'{{{WEB}}}HTTPStatus'), '403')
            self.assertTrue(error.findtext(f'{{{WEB}}}Message'))
            self.assertEqual(fixture.logon()[0], 200)
            self.assertFalse('hidden' in fixture.log.read_text(), 'request target leaked')

    def test_padded_decimal_content_length(self):
        with running() as fixture:
            headers = {'Content-Type': f'{MEDIA}; type=LogonRequest'}
            for length in ('0000016385', '9' * 5000, '0' * 5000 + '16385'):
                with self.subTest(kind='oversized', digits=len(length)):
                    response = fixture.request('PUT', LOGON, headers=headers | {
                        'Content-Length': length})
                    self.assertEqual(response[0], 413)
            body = fixture.body()
            response = fixture.request('PUT', LOGON, body, headers=headers | {
                'Content-Length': '0' * 5000 + str(len(body))})
            self.assertEqual(response[0], 200)
            for length in ('0' * 5000 + 'x', '+16385'):
                self.assertEqual(fixture.request('PUT', LOGON, headers=headers | {
                    'Content-Length': length})[0], 400)

    def test_wrong_trust_and_stalled_handshake_are_bounded(self):
        with running() as fixture:
            with self.assertRaises(ssl.SSLCertVerificationError):
                fixture.request('GET', CONSOLE, context=ssl.create_default_context())
            with socket.create_connection(('127.0.0.1', fixture.port), timeout=5) as raw:
                self.assertEqual(raw.recv(1), b'')
            self.assertEqual(fixture.request('GET', CONSOLE, token=fixture.token())[0], 200)

    def test_sessions_are_bounded_and_restart_discards_tokens(self):
        with running() as fixture:
            tokens = [fixture.token() for _ in range(128)]
            self.assertEqual(len(set(tokens)), 128)
            self.assertEqual(fixture.logon()[0], 503)
            self.assertEqual(fixture.request('DELETE', LOGON, token=tokens[0])[0], 204)
            self.assertEqual(fixture.logon()[0], 200)
        with running() as restarted:
            self.assertEqual(restarted.request('GET', CONSOLE, token=tokens[-1])[0], 403)
            self.assertEqual(restarted.request('GET', CONSOLE, token=restarted.token())[0], 200)

    def test_metadata_cannot_hide_duplicate_credentials(self):
        with running() as fixture:
            token = fixture.token()
            for name in ('UserID', 'Password'):
                root = ET.fromstring(fixture.body())
                metadata = root.find(f'{{{WEB}}}Metadata')
                ET.SubElement(metadata, f'{{{WEB}}}{name}').text = 'hidden-value'
                body = ET.tostring(root, encoding='utf-8')
                response = fixture.request('PUT', LOGON, body, headers={
                    'Content-Type': f'{MEDIA}; type=LogonRequest'})
                self.assertEqual(response[0], 400)
            for _ in range(127):
                self.assertTrue(fixture.token())
            self.assertEqual(fixture.logon()[0], 503)
            self.assertEqual(fixture.request('GET', CONSOLE, token=token)[0], 200)

    def test_repeated_accept_fields_do_not_invalidate_session(self):
        with running() as fixture:
            token = fixture.token()
            response = fixture.request('DELETE', LOGON, token=token, headers={
                'Accept': '*/*', 'accept': f'{MEDIA};q=0'})
            self.assertEqual(response[0], 406)
            self.assertEqual(fixture.request('GET', CONSOLE, token=token)[0], 200)
            self.assertEqual(fixture.request('DELETE', LOGON, token=token)[0], 204)

    def test_failed_logon_write_does_not_consume_capacity(self):
        from io import BytesIO
        from types import SimpleNamespace
        from hmc_sim.server import Handler

        class BrokenWriter:
            def write(self, data):
                raise BrokenPipeError('controlled response write failure')

        body = (f'<LogonRequest xmlns="{WEB}"><UserID>fixture-user</UserID>'
                '<Password>fixture-password</Password></LogonRequest>').encode()
        handler = Handler.__new__(Handler)
        handler.server = SimpleNamespace(sessions=set(), credentials={
            'user': b'fixture-user', 'password': b'fixture-password'})
        handler.rfile, handler.wfile = BytesIO(body), BrokenWriter()
        handler.request_version, handler.command = 'HTTP/1.1', 'PUT'
        handler.requestline, handler.path = 'PUT logon', LOGON
        with self.assertRaises(BrokenPipeError):
            handler.logon(len(body))
        self.assertFalse(bool(handler.server.sessions), 'failed response allocated a token')

    def test_failed_diagnostic_write_keeps_returned_session(self):
        from contextlib import redirect_stderr
        from email.message import Message
        from io import BytesIO
        from types import SimpleNamespace
        from hmc_sim.server import Handler, console_feed

        class BrokenDiagnostics:
            def write(self, data):
                raise BrokenPipeError('controlled disconnected diagnostic stream')

        body = (f'<LogonRequest xmlns="{WEB}"><UserID>fixture-user</UserID>'
                '<Password>fixture-password</Password></LogonRequest>').encode()
        handler = Handler.__new__(Handler)
        handler.server = SimpleNamespace(sessions=set(), credentials={
            'user': b'fixture-user', 'password': b'fixture-password'}, feed=console_feed())
        handler.rfile, handler.wfile = BytesIO(body), BytesIO()
        handler.request_version, handler.command = 'HTTP/1.1', 'PUT'
        handler.requestline, handler.path = 'PUT logon', LOGON
        with redirect_stderr(BrokenDiagnostics()):
            handler.logon(len(body))
            response = handler.wfile.getvalue()
            self.assertTrue(response.startswith(b'HTTP/1.0 200'))
            token = ET.fromstring(response.split(b'\r\n\r\n', 1)[1]).findtext(
                f'{{{WEB}}}X-API-Session')
            self.assertTrue(token in handler.server.sessions, 'returned session was lost')
            handler.wfile = BytesIO()
            handler.command, handler.path = 'GET', CONSOLE
            handler.headers = Message()
            handler.headers['X-API-Session'] = token
            handler.route()
            self.assertTrue(handler.wfile.getvalue().startswith(b'HTTP/1.0 200'))
        self.assertTrue(handler.close_connection)

    def test_partial_readiness_is_bounded(self):
        read_fd, write_fd = os.pipe()
        try:
            os.write(write_fd, b'{')
            with os.fdopen(read_fd, 'rb') as stream:
                with self.assertRaisesRegex(AssertionError, 'deadline'):
                    readiness(stream, seconds=0.05)
        finally:
            os.close(write_fd)

    def test_nested_credentials_fail_cleanly(self):
        with tempfile.TemporaryDirectory(prefix='hmc-sim-nested-') as directory:
            fixture = Fixture(directory)
            fixture.credentials_path.write_text('[' * 1500 + '0' + ']' * 1500)
            result = subprocess.run(fixture.command(), cwd=fixture.root,
                                    env=fixture.environment(), capture_output=True,
                                    text=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, '')
            self.assertEqual(result.stderr, 'startup: check readable certificate/key, '
                             'credentials JSON and free port\n')

    def test_startup_rejects_bad_configuration_and_bind_failure(self):
        with tempfile.TemporaryDirectory(prefix='hmc-sim-startup-') as directory:
            fixture = Fixture(directory)
            with socket.socket() as occupied:
                occupied.bind(('127.0.0.1', 0))
                cases = [('--host', '0.0.0.0'), ('--host', 'fixture.invalid'),
                         ('--port', '-1'), ('--cert', str(fixture.root / 'missing')),
                         ('--port', str(occupied.getsockname()[1]))]
                for extra in cases:
                    result = subprocess.run(fixture.command(*extra), cwd=fixture.root,
                                            env=fixture.environment(), capture_output=True,
                                            text=True, timeout=5)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, '')
                    self.assertIn('startup:', result.stderr)
                    self.assertNotIn(directory, result.stderr)
            fixture.credentials_path.write_text(json.dumps({'user': '\ud800', 'password': 'x'}))
            result = subprocess.run(fixture.command(), cwd=fixture.root,
                                    env=fixture.environment(), capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)
