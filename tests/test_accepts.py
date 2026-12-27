"""Explicit Accept ranges for the existing simulator response media."""

import unittest
from hmc_sim.server import MEDIA, accepts


class AcceptTests(unittest.TestCase):
    def test_range_table(self):
        cases = [
            ('text/plain', 'text/plain', None, True),
            ('TEXT/PLAIN', 'text/plain', None, True),
            ('text/*', 'text/plain', None, True),
            ('*/*', 'text/plain', None, True),
            ('application/*', 'text/plain', None, False),
            ('application/json', 'text/plain', None, False),
            ('application/json,', 'text/plain', None, False),
            (',', 'text/plain', None, False),
            ('', 'text/plain', None, False),
            ('garbage', 'text/plain', None, False),
            (', text/plain, ,', 'text/plain', None, True),
            ('text/plain;', 'text/plain', None, True),
            ('text/plain;q=0, */*;q=1', 'text/plain', None, False),
            ('text/*;q=0, */*;q=1', 'text/plain', None, False),
            ('text/plain;q=0.1, text/*;q=0', 'text/plain', None, True),
            ('text/plain;q=0, text/plain;q=1', 'text/plain', None, True),
            ('text/plain;;q=0, */*;q=1', 'text/plain', None, False),
            ('text/plain;q=0,application/json;profile="a,b"', 'text/plain', None, False),
            ('text/plain;q=0,application/json;profile="a;b,c"', 'text/plain', None, False),
            ('application/json;profile="a,b";q=1, text/plain', 'text/plain', None, True),
            (r'application/json;profile="a\",b";q=0,text/plain', 'text/plain', None, True),
            (r'application/json;profile="a\\";q=0,text/plain', 'text/plain', None, True),
            ('text/plain;profile="a,b";q=0', 'text/plain', None, False),
            ('text/plain;q="0"', 'text/plain', None, False),
            ('text/plain;q=0.001', 'text/plain', None, True),
            ('text/plain;q=1.000', 'text/plain', None, True),
            ('text/plain;type=x', 'text/plain', None, False),
            ('text/plain;profile=x', 'text/plain', None, False),
            ('text/plain;broken', 'text/plain', None, False),
            ('text/plain;profile="unfinished', 'text/plain', None, False),
            ('text/plain;profile="embedded"quote"', 'text/plain', None, False),
            ('text /plain', 'text/plain', None, False),
            ('*/plain', 'text/plain', None, False),
            ('text/plain/extra', 'text/plain', None, False),
            ('text/plain;q*=utf-8\'\'0', 'text/plain', None, False),
            (MEDIA + ';type=ManagementConsole', MEDIA, 'ManagementConsole', True),
            (MEDIA + ';TYPE="ManagementConsole"', MEDIA, 'ManagementConsole', True),
            (MEDIA + ';type=Wrong', MEDIA, 'ManagementConsole', False),
            (MEDIA + ';type=managementconsole', MEDIA, 'ManagementConsole', False),
            (MEDIA + ';type=ManagementConsole;q=0,' + MEDIA + ';q=1',
             MEDIA, 'ManagementConsole', False),
            (MEDIA + ';type=Wrong;q=0,' + MEDIA + ';q=1', MEDIA, 'ManagementConsole', True),
            (MEDIA + ';type=ManagementConsole', MEDIA, None, False),
            (MEDIA + r';type="Management\Console"', MEDIA, 'ManagementConsole', True),
            (MEDIA + ';q=0;type="ManagementConsole", */*;q=1', MEDIA, 'ManagementConsole', False),
            (MEDIA + ';type=ManagementConsole;type=Wrong', MEDIA, 'ManagementConsole', False),
        ]
        for invalid in ('nan', '-1', '1.1', '1e0', '0.0001', '', '0;q=1'):
            cases.append(('text/plain;q=' + invalid, 'text/plain', None, False))
            cases.append(('text/plain;q=' + invalid + ',*/*', 'text/plain', None, False))
        for character in ('\r', '\n', '\x00', '\x7f'):
            cases.append(('text/plain;profile="a' + character + 'b"', 'text/plain', None, False))
        for header, expected, kind, accepted in cases:
            with self.subTest(header=header, expected=expected, kind=kind):
                self.assertEqual(accepts(header, expected, kind), accepted)
