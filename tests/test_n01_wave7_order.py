"""Native load-order contract across the archive, author and wire boundaries."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.n01_proof import check_engine_order, registration_proof
from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack
from tools.n01.terms import Slot


class NativeOrderTests(unittest.TestCase):
    def build(self, entry, peer):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / 'z').mkdir()
        (root / 'a.erb').write_bytes(entry)
        (root / 'z/b.erb').write_bytes(peer)
        profile = replace(Profile.native_rules(), load_order='emuera-enumerated-v1')
        return root, Session().build(root, profile, native=True)

    def test_order_and_casefolded_targets(self):
        root, build = self.build(
            b'@SYSTEM_TITLE\nCALL Route\nJUMP Route\n@Route\nRETURN 1\n',
            b'@rOuTe\nRETURN 2\n@ROUTE\nRETURN 3\n')
        packet = json.loads(_pack(build))
        self.assertEqual(packet['engineOrder']['files'], [1, 0])
        self.assertEqual([op['value']['target'] for op in packet['units'][0]['ops'] if op['kind'] in ('call', 'jump')], [2, 2])
        self.assertEqual(len(packet['units']), 4)
        proof = registration_proof(build, [s.path for s in build.manifest], root)
        self.assertEqual(proof['groups'], [[[1, 0, 1], [1, 1, 3], [0, 1, 4]]])
        for wrong in ([1, 1], [0], [0, 2], [True, 0]):
            with self.assertRaises(ValueError):
                check_engine_order(wrong, {0, 1})

    def test_events_propagate_all(self):
        source = b'@SYSTEM_TITLE\nBEGIN FIRST\n@EVENTFIRST\nCALL Missing\n'
        peer = b'@EVENTFIRST\nWAIT\n'
        _, build = self.build(source, peer)
        entry, event, other = json.loads(_pack(build))['units']
        begin = entry['ops'][0]
        self.assertEqual((begin['kind'], begin['value']), ('begin', 'FIRST'))
        self.assertEqual((event['name'], other['name']), ('EVENTFIRST', 'EVENTFIRST'))
        self.assertEqual(other['ops'][0]['kind'], 'wait')
        call = event['ops'][0]
        self.assertEqual((call['kind'], call['at'][0]), ('call', 4))
        self.assertEqual(call['value'], {'type': 'Call', 'name': 'missing', 'target': None, 'args': []})

        _, build = self.build(source.replace(b'CALL Missing', b'CALL Missing(1)'), peer)
        self.assertFalse(build.files['z/b.erb'][0].issues)
        self.assertEqual(build.files['a.erb'][1].issues[0].code, 'unresolved-call')
        issue = build.files['a.erb'][0].issues[0]
        self.assertEqual((issue.code, issue.via), ('callee', ('a.erb', 1)))

    def test_native_actions_and_live_suffix(self):
        _, build = self.build(b'@SYSTEM_TITLE\n#DIM ACTIONS, 3\n#DIM PICKS, 3\n'
                              b'ARRAYSHIFT TARGET, 1, LOCAL:1\nITEM:RESULT --\n'
                              b'TWAIT 55 + (COUNT == 4) * 100, 0\n'
                              b'CALLFORM COM_ABLE{ACTIONS:(PICKS:COUNT)}\nDELCHARA ARG\nRETURN\n',
                              b'@COM_ABLE1\nRETURN 0\n')
        self.assertFalse(build.files['a.erb'][0].issues)
        self.assertIn('移位数组 TARGET:0, 1, LOCAL:1', build.draft('a.erb'))
        self.assertEqual(json.loads(_pack(build))['units'][0]['ops'][3]['kind'], 'call-form')
