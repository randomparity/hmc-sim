"""One synthetic topology projected into the inventory wire representations."""

import json
from xml.etree import ElementTree as ET

ATOM = 'http://www.w3.org/2005/Atom'
UOM = 'http://www.ibm.com/xmlns/systems/power/firmware/uom/mc/2012_10/'
UOM_MEDIA = 'application/vnd.ibm.powervm.uom+xml'
SYSTEM_ID = '33333333-3333-4333-8333-333333333333'
LPAR_ID = '11111111-1111-4111-8111-111111111111'
VIOS_ID = '22222222-2222-4222-8222-222222222222'
BASE = '/rest/api/uom/'


def entry(kind, resource):
    root = ET.Element(f'{{{ATOM}}}entry')
    ET.SubElement(root, f'{{{ATOM}}}id').text = f'urn:uuid:{resource["UUID"]}'
    ET.SubElement(root, f'{{{ATOM}}}title').text = kind
    ET.SubElement(root, f'{{{ATOM}}}link', rel='SELF',
                  href=f'{BASE}{kind}/{resource["UUID"]}')
    content = ET.SubElement(root, f'{{{ATOM}}}content', type=UOM_MEDIA)
    value = ET.SubElement(content, f'{{{UOM}}}{kind}')
    for key, text in resource.items():
        if key == 'UUID':
            continue
        field = ET.SubElement(value, f'{{{UOM}}}{key}')
        if key == 'AssociatedManagedSystem':
            ET.SubElement(field, f'{{{UOM}}}link', rel='related', href=text)
        else:
            field.text = str(text)
    return root


def render(route):
    _, kind, value, shape = route
    if shape in ('bulk', 'state'):
        data = [value] if shape == 'bulk' else value['PartitionState']
        return json.dumps(data).encode('utf-8')
    root = entry(kind, value)
    if shape == 'feed':
        feed = ET.Element(f'{{{ATOM}}}feed')
        feed.append(root)
        root = feed
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


class Inventory:
    def __init__(self):
        self.system = {'UUID': SYSTEM_ID, 'SystemName': 'sys-R1',
                       'State': 'operating', 'StateDetail': 'Operating'}
        parent = f'{BASE}ManagedSystem/{self.system["UUID"]}'
        self.lpar = {'UUID': LPAR_ID, 'PartitionName': 'lpar-L1', 'PartitionID': 1,
                     'PartitionType': 'AIX/Linux', 'PartitionState': 'not activated',
                     'AssociatedManagedSystem': parent}
        self.vios = {'UUID': VIOS_ID, 'PartitionName': 'vios-V1', 'PartitionID': 2,
                     'PartitionType': 'Virtual IO Server', 'PartitionState': 'running',
                     'AssociatedManagedSystem': parent}
        system = f'{BASE}ManagedSystem/{SYSTEM_ID}'
        lpar = f'{BASE}LogicalPartition/{LPAR_ID}'
        self.routes = {
            f'{BASE}ManagedSystem/quick/All':
                ('systems-bulk', 'ManagedSystem', self.system, 'bulk'),
            system: ('system', 'ManagedSystem', self.system, 'entry'),
            f'{system}/LogicalPartition':
                ('lpars-scoped', 'LogicalPartition', self.lpar, 'feed'),
            f'{BASE}LogicalPartition/quick/All':
                ('lpars-bulk', 'LogicalPartition', self.lpar, 'bulk'),
            lpar: ('lpar', 'LogicalPartition', self.lpar, 'entry'),
            f'{system}/VirtualIOServer':
                ('vios-scoped', 'VirtualIOServer', self.vios, 'feed'),
            f'{lpar}/quick/PartitionState':
                ('lpar-state', 'LogicalPartition', self.lpar, 'state'),
        }
