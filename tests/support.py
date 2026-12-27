"""Disposable process fixture; no external consumer is imported by the simulator."""

import contextlib
import http.client
import json
import os
import secrets
import select
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
WEB = 'http://www.ibm.com/xmlns/systems/power/firmware/web/mc/2012_10/'
LOGON = '/rest/api/web/Logon'
CONSOLE = '/rest/api/uom/ManagementConsole'
MEDIA = 'application/vnd.ibm.powervm.web+xml'


def readiness(stream, seconds=5):
    deadline, data = time.monotonic() + seconds, b''
    while b'\n' not in data:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([stream], [], [], remaining)[0]:
            raise AssertionError('simulator readiness deadline exceeded')
        chunk = os.read(stream.fileno(), 4096)
        if not chunk or len(data) + len(chunk) > 4096:
            raise AssertionError('simulator readiness record missing or oversized')
        data += chunk
    return json.loads(data)


class Fixture:
    def __init__(self, directory):
        self.root = Path(directory)
        self.credentials = {'user': 'fixture-user', 'password': secrets.token_hex(16)}
        self.credentials_path = self.root / 'credentials.json'
        self.credentials_path.write_text(json.dumps(self.credentials))
        self.credentials_path.chmod(0o600)
        self.cert, self.key = self.root / 'cert.pem', self.root / 'key.pem'
        command = ['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                   '-keyout', str(self.key), '-out', str(self.cert), '-days', '1',
                   '-subj', '/CN=fixture.invalid', '-addext',
                   'subjectAltName=IP:127.0.0.1,IP:::1']
        subprocess.run(command, check=True, capture_output=True, timeout=15,
                       env={'PATH': os.defpath})
        self.context = ssl.create_default_context(cafile=str(self.cert))
        self.port = None

    def command(self, *extra):
        return [sys.executable, '-m', 'hmc_sim', '--port', '0', '--cert', str(self.cert),
                '--key', str(self.key), '--credentials', str(self.credentials_path), *extra]

    def environment(self):
        return {'PATH': os.defpath, 'PYTHONPATH': str(ROOT)}

    def request(self, method, path, body=None, token=None, headers=None, context=None):
        fields = dict(headers or {})
        if token is not None:
            fields['X-API-Session'] = token
        connection = http.client.HTTPSConnection('127.0.0.1', self.port,
                                                context=context or self.context, timeout=5)
        try:
            connection.request(method, path, body=body, headers=fields)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def body(self, **overrides):
        root = ET.Element(f'{{{WEB}}}LogonRequest')
        values = self.credentials | overrides
        ET.SubElement(root, f'{{{WEB}}}Metadata')
        ET.SubElement(root, f'{{{WEB}}}UserID').text = values['user']
        ET.SubElement(root, f'{{{WEB}}}Password').text = values['password']
        return ET.tostring(root, encoding='utf-8')

    def logon(self, **overrides):
        return self.request('PUT', LOGON, self.body(**overrides), headers={
            'Content-Type': f'{MEDIA}; type=LogonRequest',
            'Accept': f'{MEDIA}; type=LogonResponse'})

    def token(self):
        status, headers, body = self.logon()
        assert status == 200 and headers['Content-Type'] == f'{MEDIA}; type=LogonResponse'
        return ET.fromstring(body).findtext(f'{{{WEB}}}X-API-Session')


@contextlib.contextmanager
def running(*extra):
    with tempfile.TemporaryDirectory(prefix='hmc-sim-test-') as directory:
        fixture = Fixture(directory)
        with (fixture.root / 'server.log').open('w+') as log:
            process = subprocess.Popen(fixture.command(*extra), cwd=fixture.root,
                                       env=fixture.environment(), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=log)
            try:
                event = readiness(process.stdout)
                assert event['event'] == 'ready' and 0 < event['port'] < 65536
                fixture.port = event['port']
                fixture.log = fixture.root / 'server.log'
                yield fixture
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                process.stdout.close()
