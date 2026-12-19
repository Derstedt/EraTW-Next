import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack


class NativeTryTests(unittest.TestCase):
    def build(self, raw):
        with TemporaryDirectory() as root:
            path = Path(root) / 'a.erb'
            path.write_bytes(raw)
            return Session().build(path.parent, replace(Profile.native_rules(), load_order='emuera-enumerated-v1'), native=True)

    def test_heterogeneous_targets_keep_original_arguments(self):
        build = self.build(b'@SYSTEM_TITLE\nTRYCALLFORM Probe{LOCAL}(ARGS:2, ARG:3, ARG:4)\nRETURN\n'
                           b'@Probe1(ARG,ARG:1)\nRETURN 1\n@Probe2(ARGS,ARG)\nRETURN 2\n')
        packet = json.loads(_pack(build))
        call = packet['units'][0]['ops'][0]
        self.assertEqual(call['kind'], 'try-form-args')
        self.assertEqual([a['bank'] for a in call['value']['args']], ['ARGS','ARG','ARG'])
        self.assertIn('ARGS:2', build.draft('a.erb'))

    def test_compatible_target_failure_is_not_a_miss(self):
        source = (b'@SYSTEM_TITLE\nTRYCALLFORM Probe{LOCAL}(ARGS:2,ARG:3,ARG:4)\nRETURN\n'
                  b'@Probe1(ARGS,ARG)\nCALL Absent\n')
        entry, probe = json.loads(_pack(self.build(source)))['units']
        site = entry['ops'][0]
        self.assertEqual((site['kind'], probe['name']), ('try-form-args', 'Probe1'))
        self.assertEqual(site['value']['routes'], [{'target': 1, 'steps': ['pass', 'pass', 'drop']}])
        call = probe['ops'][0]
        self.assertEqual((call['kind'], call['at'][0]), ('call', 5))
        self.assertEqual(call['value'], {'type': 'Call', 'name': 'absent', 'target': None, 'args': []})

        # Only an argument-free missing CALL can defer its error to execution.
        build = self.build(source.replace(b'CALL Absent', b'CALL Absent(1)'))
        self.assertEqual(build.files['a.erb'][1].issues[0].code, 'unresolved-call')
        issue = build.files['a.erb'][0].issues[0]
        self.assertEqual((issue.code, issue.via), ('callee', ('a.erb', 1)))

    def test_live_axis_case_and_add_character_roundtrip(self):
        build = self.build(b'@SYSTEM_TITLE\n#DIM SLOTS,3\nLOCAL = SLOTS:GetPos()\n'
                           b'SELECTCASE ARG\nCASE SELECTCOM\nADDCHARA LOCAL\nCASE -3 || -5\nWAIT\nENDSELECT\n'
                           b'@GetPos()\n#FUNCTION\nRETURNF 1\n')
        self.assertIn('添加角色 LOCAL:0', build.draft('a.erb'))
        cell = json.loads(_pack(build))['units'][0]['ops'][0]['value']['value']
        self.assertEqual(cell['indices'][0]['value']['target'], 1)
