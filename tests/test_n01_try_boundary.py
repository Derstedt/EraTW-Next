import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.n01.batch import Profile, Session
from tools.n01.pack import _pack


class TryBoundaryTests(unittest.TestCase):
    def build(self, body, *, ordered=True):
        profile = Profile.native_rules()
        if ordered:
            profile = replace(profile, load_order='emuera-enumerated-v1')
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'a.erb').write_bytes(b'@SYSTEM_TITLE\n' + body)
            return Session().build(root, profile, native=True)

    def test_static_spelling_and_ordered_winner(self):
        build = self.build(b'TRYCALLFORM TaSk_1\nTRYCALLFORM Task_{LOCAL}\nRETURN\n'
                           b'@TASK_1\nRETURN 1\n@task_1(ARG)\nRETURN 2\n')
        direct, dynamic, _ = json.loads(_pack(build))['units'][0]['ops']
        self.assertEqual(build.files['a.erb'][0].ops[0].exact_target, 'TASK_1')
        self.assertEqual((direct['kind'], direct['exact_target'], direct['value']['target']),
                         ('trycall', 'TASK_1', 1))
        self.assertEqual(dynamic['value']['routes'], [{'target': 1, 'steps': []}])

    def test_legacy_draft_only(self):
        build = self.build(b'TRYCALLFORM Task_9\nRETURN\n@TASK_9\nRETURN\n', ordered=False)
        self.assertIn('原名尝试调用 Task_9()', build.draft('a.erb'))
        op = json.loads(_pack(build))['units'][0]['ops'][0]
        self.assertEqual((op['kind'], op['exact_target'], op['value']['target']), ('trycall', 'TASK_9', 1))

    def test_effects_stay_in_order_inside_selected_route(self):
        build = self.build(b'TRYCCALLFORM Probe{LOCAL}(ARGS, BeatTick(4), BeatTick(5))\nCATCH\nENDCATCH\nRETURN\n'
                           b'@Probe1(ARGS,ARGS:1)\nRETURN\n@Probe2(ARG)\nRETURN\n'
                           b'@Probe3()\n#FUNCTION\nRETURNF 0\n'
                           b'@BeatTick(ARG)\n#FUNCTION\nFLAG:3 += 1\nRETURNF ARG\n')
        units = json.loads(_pack(build))['units']
        self.assertEqual([o['kind'] for o in units[0]['ops']],
                         ['try-catch-form-args', 'catch', 'end-catch', 'return'])
        value = units[0]['ops'][0]['value']
        self.assertEqual([(a['target'], a['args']) for a in value['args'][1:]], [(4, [4]), (4, [5])])
        self.assertEqual(units[4]['ops'][0]['value']['dest']['bank'], 'FLAG')
        self.assertEqual(value['routes'], [{'target': 1, 'steps': ['pass', 'text', 'drop']},
                                            {'target': 2, 'steps': None}])

    def test_zero_width_hit_and_closed_miss_keep_effect_lazy(self):
        build = self.build(b'TRYCALLFORM Hit{LOCAL}(BeatTick())\nTRYCALLFORM Lost{LOCAL}(BeatTick())\nRETURN\n'
                           b'@Hit1\nRETURN\n@BeatTick()\n#FUNCTION\nFLAG:3 += 1\nRETURNF 4\n')
        hit, miss, _ = json.loads(_pack(build))['units'][0]['ops']
        for op, routes in [(hit, [{'target': 1, 'steps': ['drop']}]), (miss, [])]:
            with self.subTest(routes=routes):
                self.assertEqual(op['value']['routes'], routes)
                self.assertEqual(op['value']['args'], [{'type': 'Method', 'name': 'beattick', 'target': 2, 'args': []}])

    def test_route_type_table(self):
        cases = [(b'ARG', b'ARG', ['pass']), (b'ARGS', b'ARGS', ['pass']),
                 (b'ARG', b'ARGS', ['text']), (b'ARGS', b'ARG', None),
                 (b'ARGS', b'', ['drop']), (b'ARG', b'ARG,ARGS:1="x"', ['pass', 'default'])]
        for actual, formal, expected in cases:
            with self.subTest(actual=actual, formal=formal):
                body = b'TRYCALLFORM Probe{LOCAL}(' + actual + b')\nRETURN\n@Probe1(' + formal + b')\nRETURN\n'
                packet = json.loads(_pack(self.build(body)))
                op = packet['units'][0]['ops'][0]
                self.assertEqual(op['value']['routes'], [{'target': 1, 'steps': expected}])
                self.assertNotIn('try-original-name', json.dumps(packet))

    def test_no_arguments_uses_declared_default(self):
        build = self.build(b'TRYCALLFORM Probe{LOCAL}\nRETURN\n@Probe1(ARG=7)\nRETURN\n')
        units = json.loads(_pack(build))['units']
        op = units[0]['ops'][0]
        self.assertEqual((op['kind'], op['value']['type'], op['value']['args']), ('try-form', 'FormCall', []))
        self.assertEqual(op['value']['routes'], [{'target': 1, 'steps': ['default']}])
        self.assertEqual(units[1]['params'][0]['default'], 7)

    def test_inconsistent_width_and_oversized_jump_rejected_at_binding(self):
        for body in (b'TRYCALLFORM Probe{LOCAL}\nRETURN\n@Probe1\nRETURN\n@Probe2(ARG)\nRETURN\n',
                     b'TRYCJUMPFORM Flower%ARGS%{ARG}(1)\nCATCH\nENDCATCH\nRETURN\n@FlowerA1(ARG,ARG:1)\nRETURN\n'):
            issue = self.build(body).files['a.erb'][0].issues[0]
            self.assertEqual(issue.code, 'arity')
            self.assertIsNotNone(issue.via)
