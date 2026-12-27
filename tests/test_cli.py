"""Run the unmodified pinned consumer in a clean subprocess environment."""

import json
import os
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

from support import Fixture, running
from hmc_sim.inventory import LPAR_ID, SYSTEM_ID

PIN = '65db2d3f782fe48074b32210c5839ea3fee66981'


class CLITests(unittest.TestCase):
    def test_pinned_power_cycle(self):
        with running() as fixture, self.pinned_client(fixture) as (_, env, run):
            self.assertNotIn('HMC_AUTHORIZE_POWER_OPERATIONS', env)

            def parsed(result):
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout[result.stdout.index('{'):])

            def state_views(expected):
                state = run('lpars', 'state', LPAR_ID)
                self.assertEqual(state.returncode, 0, state.stderr)
                self.assertEqual(state.stdout.strip(), expected)
                shown = parsed(run('lpars', 'show', LPAR_ID, '--json'))
                self.assertEqual(shown['Resource']['PartitionState'], expected)
                self.assertEqual(shown['UUID'], LPAR_ID)
                for arguments in (('lpars', 'list', '--system', SYSTEM_ID, '--json'),
                                  ('lpars', 'list', '--json')):
                    listing = parsed(run(*arguments))
                    self.assertEqual(listing['unreadable_systems'], [])
                    self.assertEqual(len(listing['entries']), 1)
                    entry = listing['entries'][0]
                    self.assertEqual(entry['UUID'], LPAR_ID)
                    self.assertEqual(entry['Resource']['PartitionState'], expected)

            state_views('not activated')
            jobs = []
            for operation, state in (('power-on', 'running'), ('power-off', 'not activated')):
                before = len(fixture.log.read_text().splitlines())
                result = parsed(run('lpars', operation, LPAR_ID, '--wait', '--yes',
                                    '--interval', '1', '--timeout', '10'))
                job = result['job'] if operation == 'power-on' else result
                self.assertEqual(job['Resource']['Status'], 'COMPLETED_OK')
                parameters = {item['ParameterName']: item['ParameterValue']
                              for item in job['Resource']['Results']['JobParameter']}
                self.assertEqual(parameters['returnCode'], '0')
                self.assertTrue(parameters['result'])
                job_id = job['Resource']['JobID']
                self.assertNotEqual(job_id, job['UUID'])
                self.assertEqual(job['link'], '/rest/api/uom/jobs/' + job_id)
                jobs.append(job_id)
                trace = fixture.log.read_text().splitlines()[before:]
                route = 'power-on' if operation == 'power-on' else 'power-off'
                self.assertEqual(trace.count('PUT ' + route + ' 200'), 1)
                self.assertGreaterEqual(trace.count('GET job 200'), 1, 'wait must poll the job')
                self.assertEqual(trace[0], 'PUT logon 200')
                self.assertEqual(trace[-1], 'DELETE logon 204')
                if operation == 'power-on':
                    self.assertFalse(result['already_activated'])
                    self.assertEqual(trace[1], 'GET lpar-state 200')
                    self.assertEqual(trace[-2], 'GET lpar-state 200')
                state_views(state)
                before = len(fixture.log.read_text().splitlines())
                shown = parsed(run('jobs', 'show', job_id))
                self.assertTrue(shown['found'])
                self.assertEqual(shown['job_id'], job_id)
                self.assertEqual(shown['status'], 'COMPLETED_OK')
                self.assertEqual(shown['job']['UUID'], job['UUID'])
                self.assertEqual(fixture.log.read_text().splitlines()[before:],
                                 ['PUT logon 200', 'GET job 200', 'DELETE logon 204'])
                if operation == 'power-on':
                    before = len(fixture.log.read_text().splitlines())
                    repeated = parsed(run('lpars', 'power-on', LPAR_ID, '--wait', '--yes'))
                    self.assertTrue(repeated['already_activated'])
                    self.assertIsNone(repeated['job'])
                    self.assertEqual(fixture.log.read_text().splitlines()[before:],
                                     ['PUT logon 200', 'GET lpar-state 200', 'DELETE logon 204'])
            self.assertEqual(len(set(jobs)), 2)

    @contextmanager
    def pinned_client(self, fixture):
        try:
            consumer = Path(os.environ['HMC_SIM_CLIENT_REPO']).resolve(strict=True)
            python = Path(os.environ['HMC_SIM_CLIENT_PYTHON']).absolute()
        except (KeyError, OSError) as exc:
            message = 'set HMC_SIM_CLIENT_REPO and HMC_SIM_CLIENT_PYTHON for CLI proof'
            raise RuntimeError(message) from exc
        revision = subprocess.run(['git', '-C', str(consumer), 'rev-parse', f'{PIN}^{{commit}}'],
                                  check=True, capture_output=True, text=True, timeout=5)
        self.assertEqual(revision.stdout.strip(), PIN)
        with tempfile.TemporaryDirectory(prefix='hmc-sim-cli-') as directory:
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

            def run(*arguments):
                return subprocess.run([str(python), '-m', 'hmcpctl', *arguments], cwd=root,
                                      env=env, capture_output=True, text=True, timeout=15)

            yield root, env, run

    def test_pinned_console_twice_with_verified_tls_and_bad_logon(self):
        with running() as fixture, self.pinned_client(fixture) as (root, env, run):
            for _ in range(2):
                result = run('console', 'info', '--json')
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
            rejected = run('console', 'info', '--json')
            self.assertNotEqual(rejected.returncode, 0)
            self.assertTrue(fixture.log.read_text().endswith('PUT logon 403\n'))
            env['HMC_PASSWORD'] = fixture.credentials['password']
            untrusted = root / 'untrusted'
            untrusted.mkdir()
            other = Fixture(untrusted)
            env['HMC_CA_BUNDLE'] = str(other.cert)
            env['SSL_CERT_FILE'] = str(other.cert)
            trace = fixture.log.read_text()
            wrong_trust = run('console', 'info', '--json')
            self.assertNotEqual(wrong_trust.returncode, 0)
            self.assertTrue('certificate verify failed' in wrong_trust.stderr.lower(),
                            'wrong trust must fail at certificate verification')
            self.assertTrue(fixture.log.read_text() == trace, 'TLS refusal reached HTTP')
            for secret in (env['HMC_USER'], fixture.credentials['password'], 'wrong-password'):
                self.assertFalse(secret in fixture.log.read_text(), 'sensitive diagnostic detected')

    def test_pinned_inventory(self):
        with running() as fixture, self.pinned_client(fixture) as (_, _, run):
            result = run('systems', 'list', '--json')
            self.assertEqual(result.returncode, 0,
                             'pinned CLI systems list failed: ' + fixture.log.read_text())
            systems = json.loads(result.stdout)
            self.assertEqual(len(systems), 1)
            system = systems[0]
            self.assertEqual(system['ResourceType'], 'ManagedSystem')
            self.assertEqual(system['Resource']['SystemName'], 'sys-R1')
            self.assertEqual(system['Resource']['State'], 'operating')
            parent = '/rest/api/uom/ManagedSystem/' + system['UUID']
            self.assertEqual(fixture.log.read_text().splitlines(),
                             ['PUT logon 200', 'GET systems-bulk 200', 'GET system 200',
                              'DELETE logon 204'])
            result = run('console', 'info', '--json')
            self.assertEqual(result.returncode, 0)
            console = json.loads(result.stdout)
            self.assertEqual(console['Resource']['ManagedSystems']['link']['href'], parent)
            scoped = run('lpars', 'list', '--system', system['UUID'], '--json')
            self.assertEqual(scoped.returncode, 0)
            listing = json.loads(scoped.stdout)
            self.assertEqual(listing['unreadable_systems'], [])
            self.assertEqual(len(listing['entries']), 1)
            lpar = listing['entries'][0]
            self.assertEqual(lpar['ResourceType'], 'LogicalPartition')
            self.assertEqual(lpar['Resource']['AssociatedManagedSystem']['link']['href'], parent)
            before = len(fixture.log.read_text().splitlines())
            fleet = run('lpars', 'list', '--json')
            self.assertEqual(fleet.returncode, 0)
            self.assertNotIn('reading each managed system instead', fleet.stderr)
            self.assertEqual(fixture.log.read_text().splitlines()[before:],
                             ['PUT logon 200', 'GET systems-bulk 200', 'GET lpars-bulk 200',
                              'DELETE logon 204'])
            bulk = json.loads(fleet.stdout)
            self.assertEqual(bulk['unreadable_systems'], [])
            self.assertEqual(len(bulk['entries']), 1)
            item = bulk['entries'][0]
            self.assertEqual(item['UUID'], lpar['UUID'])
            self.assertEqual(item['ResourceType'], 'LogicalPartition')
            self.assertEqual(item['ManagedSystem'],
                             {'UUID': system['UUID'], 'SystemName': 'sys-R1'})
            self.assertEqual(item['Resource']['AssociatedManagedSystem'], parent)
            shown = run('lpars', 'show', lpar['UUID'], '--json')
            self.assertEqual(shown.returncode, 0)
            self.assertEqual(json.loads(shown.stdout), lpar)
            state = run('lpars', 'state', lpar['UUID'])
            self.assertEqual(state.returncode, 0)
            self.assertEqual(state.stdout.strip(), 'not activated')
            for key, value in (('PartitionName', 'lpar-L1'), ('PartitionID', '1'),
                               ('PartitionType', 'AIX/Linux'),
                               ('PartitionState', state.stdout.strip())):
                self.assertEqual(lpar['Resource'][key], value)
                self.assertEqual(str(item['Resource'][key]), value)
            result = run('vios', 'list', '--json')
            self.assertEqual(result.returncode, 0)
            vios = json.loads(result.stdout)
            self.assertEqual(vios['unreadable_systems'], [])
            self.assertEqual(len(vios['entries']), 1)
            entry = vios['entries'][0]
            self.assertEqual(entry['ResourceType'], 'VirtualIOServer')
            self.assertEqual(entry['ManagedSystem'], item['ManagedSystem'])
            self.assertEqual(entry['Resource']['AssociatedManagedSystem']['link']['href'], parent)
            for key, value in (('PartitionName', 'vios-V1'), ('PartitionID', '2'),
                               ('PartitionType', 'Virtual IO Server'),
                               ('PartitionState', 'running')):
                self.assertEqual(entry['Resource'][key], value)
            self.assertEqual(len({console['UUID'], system['UUID'], lpar['UUID'], entry['UUID']}), 4)
