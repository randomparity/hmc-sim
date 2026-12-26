"""Run the unmodified pinned consumer in a clean subprocess environment."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import Fixture, running

PIN = '65db2d3f782fe48074b32210c5839ea3fee66981'


class CLITests(unittest.TestCase):
    def test_pinned_console_twice_with_verified_tls_and_bad_logon(self):
        try:
            consumer = Path(os.environ['HMC_SIM_CLIENT_REPO']).resolve(strict=True)
            python = Path(os.environ['HMC_SIM_CLIENT_PYTHON']).absolute()
        except (KeyError, OSError) as exc:
            message = 'set HMC_SIM_CLIENT_REPO and HMC_SIM_CLIENT_PYTHON for CLI proof'
            raise RuntimeError(message) from exc
        revision = subprocess.run(['git', '-C', str(consumer), 'rev-parse', f'{PIN}^{{commit}}'],
                                  check=True, capture_output=True, text=True, timeout=5)
        self.assertEqual(revision.stdout.strip(), PIN)
        with tempfile.TemporaryDirectory(prefix='hmc-sim-cli-') as directory, running() as fixture:
            root = Path(directory)
            archive = root / 'consumer.zip'
            subprocess.run(['git', '-C', str(consumer), 'archive', '--format=zip',
                            '-o', str(archive), f'{PIN}:src', 'hmcpctl'],
                           check=True, capture_output=True, timeout=10)
            env = {'PATH': os.defpath, 'HOME': str(root), 'XDG_CONFIG_HOME': str(root / 'config'),
                   'XDG_DATA_HOME': str(root / 'data'), 'XDG_STATE_HOME': str(root / 'state'),
                   'XDG_CACHE_HOME': str(root / 'cache'), 'PYTHONPATH': str(archive),
                   'HMC_HOST': '127.0.0.1', 'HMC_PORT': str(fixture.port),
                   'HMC_USER': fixture.credentials['user'],
                   'HMC_PASSWORD': fixture.credentials['password'],
                   'HMC_VERIFY_SSL': 'true', 'HMC_CA_BUNDLE': str(fixture.cert),
                   'SSL_CERT_FILE': str(fixture.cert), 'NO_COLOR': '1'}
            probe = subprocess.run([str(python), '-c', 'import hmcpctl; print(hmcpctl.__file__)'],
                                   cwd=root, env=env, check=True, capture_output=True,
                                   text=True, timeout=10)
            self.assertEqual(probe.stdout.strip(), f'{archive}/hmcpctl/__init__.py')
            command = [str(python), '-m', 'hmcpctl', 'console', 'info', '--json']
            for _ in range(2):
                result = subprocess.run(command, cwd=root, env=env, capture_output=True,
                                        text=True, timeout=15)
                self.assertEqual(result.returncode, 0, 'pinned CLI console command failed')
                info = json.loads(result.stdout)
                self.assertEqual(info['ResourceType'], 'ManagementConsole')
                self.assertEqual(info['Resource']['ManagementConsoleName'], 'console-M1')
                self.assertEqual(info['Resource']['VersionInfo']['Version'], '10')
                self.assertEqual(info['Resource']['VersionInfo']['Release'], '3')
            self.assertTrue(fixture.log.read_text().splitlines() ==
                            ['PUT logon 200', 'GET console 200', 'DELETE logon 204'] * 2,
                            'unexpected CLI protocol trace')
            env['HMC_PASSWORD'] = 'wrong-password'
            rejected = subprocess.run(command, cwd=root, env=env, capture_output=True,
                                      text=True, timeout=15)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertTrue(fixture.log.read_text().endswith('PUT logon 403\n'))
            env['HMC_PASSWORD'] = fixture.credentials['password']
            untrusted = root / 'untrusted'
            untrusted.mkdir()
            other = Fixture(untrusted)
            env['HMC_CA_BUNDLE'] = str(other.cert)
            env['SSL_CERT_FILE'] = str(other.cert)
            trace = fixture.log.read_text()
            wrong_trust = subprocess.run(command, cwd=root, env=env, capture_output=True,
                                         text=True, timeout=15)
            self.assertNotEqual(wrong_trust.returncode, 0)
            self.assertTrue('certificate verify failed' in wrong_trust.stderr.lower(),
                            'wrong trust must fail at certificate verification')
            self.assertTrue(fixture.log.read_text() == trace, 'TLS refusal reached HTTP')
            for secret in (env['HMC_USER'], fixture.credentials['password'], 'wrong-password'):
                self.assertFalse(secret in fixture.log.read_text(), 'sensitive diagnostic detected')
