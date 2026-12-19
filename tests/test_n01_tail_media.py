"""Ordered media packets only. No graphics context, external files or host execution."""
import json
import unittest

from tests.test_n01_f09_arrays import build, unit
from tools.n01.pack import _pack
from tools.n01.terms import Slot


class TailMedia(unittest.TestCase):
    def test_graphics_and_html_methods(self):
        built = build({
            'a.erh': '#DIM Cube, 3, 5, 5\n',
            'a.erb': '''@SYSTEM_TITLE
#DIM G_ID
#DIM CursorPos
#DIMS LayerNames, 4
#DIMS Caption
gclear G_ID, 0x00000000
GDRAWSPRITE G_ID, Caption, 0, 0, SPRITEWIDTH(Caption), SPRITEHEIGHT(Caption), Cube:CursorPos:0:0
GDRAWSPRITE G_ID, Caption
SPRITEANIMECREATE @"%LayerNames:CursorPos%_loop", 270, 270
SPRITEANIMEADDFRAME @"%LayerNames:CursorPos%_loop", G_ID, 0, 0, 270, 270, 0, 0, 4000
SPRITECREATE @"%LayerNames:CursorPos%_%TOSTR(CursorPos)%", G_ID
SPRITEANIMEADDFRAME @"%LayerNames:CursorPos%_loop", G_ID, 0, 0, 270, 270, 0, 0, 70
RETURN
@TrimTags, ARGS
#FUNCTIONS
HTML_TAGSPLIT ARGS, LOCALS
LOCAL:2 = RESULT
LOCALS += LOCALS:(LOCAL:1)
RETURNF LOCALS
@MeasureTags, ARGS
#FUNCTION
SWAP LOCAL:1, RESULT
HTML_TAGSPLIT ARGS
FOR LOCAL, 0, RESULT
SPLIT RESULTS:LOCAL, "/", LOCALS
NEXT
SWAP LOCAL:1, RESULT
RETURNF LOCAL:1
''',
        })
        for name in ('SYSTEM_TITLE', 'TrimTags', 'MeasureTags'):
            with self.subTest(label=name):
                self.assertFalse(unit(built, name).issues, unit(built, name).issues)
        draft = built.draft('a.erb')
        ops = json.loads(_pack(built))['units'][0]['ops']
        self.assertEqual([o['kind'] for o in ops[:7]], [
            'graphics-clear', 'gdraw-sprite', 'gdraw-sprite', 'sprite-anime-create',
            'sprite-anime-add-frame', 'sprite-create', 'sprite-anime-add-frame'])
        gid = {'type': 'Slot', 'bank': 'G_ID', 'indices': [0]}
        self.assertEqual(ops[0]['value'], [gid, 0])
        sprite, width, height = ops[3]['value']
        self.assertEqual((sprite['type'], width, height), ('Expr', 270, 270))
        for index, delay in [(4, 4000), (6, 70)]:
            with self.subTest(delay=delay):
                self.assertEqual(ops[index]['value'], [sprite, gid, 0, 0, 270, 270, 0, 0, delay])
        for name, index, bank in [('TrimTags', 0, 'LOCALS'), ('MeasureTags', 1, 'RESULTS')]:
            with self.subTest(destination=bank):
                op = unit(built, name).ops[index]
                self.assertEqual((op.kind, op.value), ('html-tag-split', (Slot('ARGS', (0,)), Slot(bank, (0,)))))
        self.assertIn('拆分网页标签 ARGS:0, LOCALS', draft)
        self.assertIn('拆分网页标签 ARGS:0\n', draft)

    def test_reject_wrong_types_and_destinations(self):
        for line in ['GCLEAR LOCAL, "argb"', 'SPRITEANIMECREATE 1, 1, 1',
                     'SPRITEANIMEADDFRAME "frame", 1, 0, 0, 2, 2, 0, 0',
                     'HTML_TAGSPLIT LOCAL', 'HTML_TAGSPLIT ARGS, LOCALS:1']:
            with self.subTest(line=line):
                target = unit(build({'a.erb': '@SYSTEM_TITLE\n' + line + '\nRETURN\n'}))
                self.assertTrue(target.issues)
