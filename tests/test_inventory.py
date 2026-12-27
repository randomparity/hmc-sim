"""Coherent inventory projections through the authenticated HTTPS boundary."""

import json
import unittest
from xml.etree import ElementTree as ET

from support import running

BASE = '/rest/api/uom/'
NS = {'a': 'http://www.w3.org/2005/Atom',
      'u': 'http://www.ibm.com/xmlns/systems/power/firmware/uom/mc/2012_10/'}
SYSTEM = BASE + 'ManagedSystem/33333333-3333-4333-8333-333333333333'
LPAR = BASE + 'LogicalPartition/11111111-1111-4111-8111-111111111111'
VIOS_ID = '22222222-2222-4222-8222-222222222222'


class InventoryTests(unittest.TestCase):
    def read(self, fixture, path, token):
        status, headers, body = fixture.request('GET', path, token=token)
        self.assertEqual(status, 200)
        return headers, body

    def topology(self, fixture):
        token = fixture.token()
        headers, body = self.read(fixture, BASE + 'ManagedSystem/quick/All', token)
        self.assertEqual(headers['Content-Type'], 'application/json')
        systems = json.loads(body)
        self.assertEqual(len(systems), 1)
        system = systems[0]
        headers, body = self.read(fixture, BASE + 'LogicalPartition/quick/All', token)
        self.assertEqual(headers['Content-Type'], 'application/json')
        lpars = json.loads(body)
        self.assertEqual(len(lpars), 1)
        lpar = lpars[0]
        parent = BASE + 'ManagedSystem/' + system['UUID']
        self.assertEqual(lpar['AssociatedManagedSystem'], parent)
        _, body = self.read(fixture, BASE + 'ManagementConsole', token)
        console = ET.fromstring(body)
        console_id = console.findtext('a:entry/a:id', namespaces=NS).removeprefix('urn:uuid:')
        self.assertEqual(console.find('.//u:ManagedSystems/u:link', NS).attrib['href'], parent)
        self.assertEqual(system['SystemName'], 'sys-R1')
        self.assertEqual(system['State'], 'operating')
        self.assertTrue(system['StateDetail'])
        for path, kind, expected, feed in (
            (parent, 'ManagedSystem', system, False),
            (parent + '/LogicalPartition', 'LogicalPartition', lpar, True),
            (BASE + 'LogicalPartition/' + lpar['UUID'], 'LogicalPartition', lpar, False),
        ):
            headers, body = self.read(fixture, path, token)
            self.assertEqual(headers['Content-Type'],
                             'application/vnd.ibm.powervm.uom+xml; type=' + kind)
            root = ET.fromstring(body)
            self.assertEqual(root.tag, '{' + NS['a'] + '}' + ('feed' if feed else 'entry'))
            entries = root.findall('a:entry', NS) if feed else [root]
            self.assertEqual(len(entries), 1)
            item = entries[0]
            self.assertEqual(item.findtext('a:id', namespaces=NS), 'urn:uuid:' + expected['UUID'])
            self.assertEqual(item.find('a:link', NS).attrib['href'],
                             BASE + kind + '/' + expected['UUID'])
            resource = item.find('a:content/u:' + kind, NS)
            for key, value in expected.items():
                if key == 'UUID':
                    continue
                field = resource.find('u:' + key, NS)
                actual = (field.find('u:link', NS).attrib['href']
                          if key == 'AssociatedManagedSystem' else field.text)
                self.assertEqual(actual, str(value))
        headers, body = self.read(fixture, parent + '/VirtualIOServer', token)
        self.assertEqual(headers['Content-Type'],
                         'application/vnd.ibm.powervm.uom+xml; type=VirtualIOServer')
        vios_root = ET.fromstring(body)
        self.assertEqual(vios_root.tag, '{' + NS['a'] + '}feed')
        entries = vios_root.findall('a:entry', NS)
        self.assertEqual(len(entries), 1)
        atom_id = entries[0].findtext('a:id', namespaces=NS)
        self.assertEqual(atom_id, 'urn:uuid:' + VIOS_ID)
        vios_id = atom_id.removeprefix('urn:uuid:')
        self.assertEqual(len({console_id, system['UUID'], lpar['UUID'], vios_id}), 4)
        for key, value in (('PartitionName', 'vios-V1'), ('PartitionState', 'running'),
                           ('PartitionID', '2'), ('PartitionType', 'Virtual IO Server')):
            self.assertEqual(vios_root.findtext('.//u:' + key, namespaces=NS), value)
        self.assertEqual(vios_root.find('.//u:AssociatedManagedSystem/u:link', NS).attrib['href'],
                         parent)
        headers, body = self.read(fixture, BASE + 'LogicalPartition/' + lpar['UUID']
                                  + '/quick/PartitionState', token)
        self.assertEqual(headers['Content-Type'], 'application/json')
        self.assertEqual(body, b'"not activated"')
        self.assertEqual(json.loads(body), lpar['PartitionState'])
        self.assertEqual(lpar['PartitionName'], 'lpar-L1')
        self.assertEqual(lpar['PartitionID'], 1)
        self.assertEqual(lpar['PartitionType'], 'AIX/Linux')
        return system, lpar, vios_id

    def test_wire_coherence_and_controlled_fault(self):
        with running() as fixture:
            self.topology(fixture)
        from hmc_sim.inventory import Inventory, render
        inventory = Inventory()
        path = BASE + 'LogicalPartition/quick/All'
        correct = json.loads(render(inventory.routes[path]))[0]
        self.assertEqual(correct['AssociatedManagedSystem'],
                         BASE + 'ManagedSystem/' + inventory.system['UUID'])
        inventory.lpar['AssociatedManagedSystem'] = BASE + 'ManagedSystem/' + inventory.vios['UUID']
        wrong = json.loads(render(inventory.routes[path]))[0]
        with self.assertRaises(AssertionError):
            self.assertEqual(wrong['AssociatedManagedSystem'], correct['AssociatedManagedSystem'])
        inventory.lpar['AssociatedManagedSystem'] = correct['AssociatedManagedSystem']
        self.assertEqual(json.loads(render(inventory.routes[path]))[0], correct)

    def test_inventory_rejections(self):
        paths = (BASE + 'ManagedSystem/quick/All', SYSTEM, SYSTEM + '/LogicalPartition',
                 BASE + 'LogicalPartition/quick/All', LPAR, SYSTEM + '/VirtualIOServer',
                 LPAR + '/quick/PartitionState')
        with running() as fixture:
            token = fixture.token()
            for path in paths:
                self.assertEqual(fixture.request('GET', path)[0], 403)
                for method in ('POST', 'PUT', 'DELETE', 'HEAD', 'PATCH'):
                    self.assertEqual(fixture.request(method, path, token=token)[0], 405)
                self.assertEqual(fixture.request('GET', path, b'x', token=token)[0], 400)
                self.assertEqual(fixture.request('GET', path, token=token,
                                 headers={'Accept': 'text/plain'})[0], 406)
            for path in (BASE + 'ManagedSystem/99999999-9999-4999-8999-999999999999',
                         BASE + 'LogicalPartition/' + VIOS_ID,
                         BASE + 'ManagedSystem/11111111-1111-4111-8111-111111111111'
                         '/LogicalPartition',
                         BASE + 'LogicalPartition/quick/all'):
                self.assertEqual(fixture.request('GET', path, token=token)[0], 404)
            self.assertEqual(fixture.request('GET', BASE + 'ManagedSystem/quick/all',
                                            token=token)[0], 400)
            for path in (paths[0], paths[3], paths[6]):
                self.assertEqual(fixture.request('GET', path, token=token,
                                 headers={'Accept': 'application/vnd.ibm.powervm.uom+xml'})[0], 406)
            self.topology(fixture)

    def test_restart_seed(self):
        with running() as first:
            original = self.topology(first)
        with running() as second:
            self.assertEqual(self.topology(second), original)
