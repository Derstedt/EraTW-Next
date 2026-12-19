"""Synthetic H07 collisions only. No VM or public sidecar conformance claim."""
from copy import deepcopy
from dataclasses import replace
import unittest

import test_ai_execution as fixture
from tools.authoring.document import AuthoringError
from tools.authoring.fragment_anchor import inspect_fragments


class FragmentTests(unittest.TestCase):
    def setUp(self):
        self.case = fixture.ExecutedContextTests()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        native = self.case.native
        rows = native.records
        native.frame['ContentEpoch'] = rows[-1]['State']['ContentEpoch'] = 2
        rows[2]['Kojo']['ReturnValue'] = 1
        display = rows[4]
        display['Kojo']['Disposition'] = 'original'
        voice = display['KojoSpans'][0]['Context']
        voice.update(Disposition='original', Voice=dict(Kind='character', CharacterNumber=1,
                                                        Evidence='reviewed-exact-source-statement'))
        control = deepcopy(rows[3])
        control['Kojo'].update(Phase='control', Instruction='IF', Selected=voice['Source'],
                               Boundary='observed-control-destination')
        second = deepcopy(display)
        second['KojoSpans'][0]['Context']['FragmentId'] = 2
        rows[4:5] = [control, display, second]
        for seq, row in enumerate(rows, 1):
            row['Sequence'] = seq
        self.second = second['KojoSpans'][0]['Context']

    def index(self):
        case = self.case
        return inspect_fragments(case.native, case.catalog, case.native.frame, case.slot,
                                 case.selection, namespace='synthetic')

    def test_equal_text_different_voices_and_ambiguous_reentry(self):
        self.second['Voice']['CharacterNumber'] = 2  # Same source, same words, same TARGET.
        index = self.index()
        a, b = index.fragments
        self.assertEqual(a.anchor.literal_sha256, b.anchor.literal_sha256)
        self.assertEqual([a.anchor.character, b.anchor.character], [1, 2])
        self.assertEqual(index.locate(b.anchor, self.case.catalog, self.case.native.frame), b)
        self.second['Voice']['CharacterNumber'] = 1
        repeated = self.index()
        with self.assertRaises(AuthoringError) as error:
            repeated.locate(repeated.fragments[0].anchor, self.case.catalog, self.case.native.frame)
        self.assertEqual(error.exception.code, 'ambiguous')

    def test_unknown_voice_drift_and_moved_source(self):
        self.second['Voice'] = dict(Kind='unknown', CharacterNumber=None, Evidence='unknown')
        index = self.index()
        item, = index.fragments
        self.assertEqual(index.skipped, 1)
        catalog, frame = self.case.catalog, self.case.native.frame
        for change in (dict(variant='_B'), dict(occurrence=1), dict(branch='other')):
            with self.assertRaises(AuthoringError):
                index.locate(replace(item.anchor, **change), catalog, frame)
        with self.assertRaises(AuthoringError):
            index.locate(item.anchor, catalog, {**frame, 'ContentEpoch': 3})
        with self.assertRaises(AuthoringError):
            index.locate(item.anchor, catalog, {**frame, 'Revision': 9001})
        self.case.source.write_bytes(b'; moved\n' + self.case.source.read_bytes())
        with self.assertRaises(AuthoringError):
            index.locate(item.anchor, catalog, frame)
        self.case.source.rename(self.case.source.with_suffix('.moved'))
        with self.assertRaises(AuthoringError):
            index.locate(item.anchor, catalog, frame)
