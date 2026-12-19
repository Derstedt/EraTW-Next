import json
import unittest

from tests.n01_proof import encode, header_proof, verify_header_proof
from tools.n01.symbols import Symbols


class HeaderDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.raw = b'#DIM FirstValue,2\n#DIMS SecondValue,3\n'
        self.scope = Symbols(native=True, macro_names=set())
        self.scope.header('vars.erh', self.raw, strict=True)
        self.rows = [v.wire() for v in self.scope.shared.values()]
        self.assertEqual(len(self.rows), 2)

    def receipt(self, blob):
        proof = header_proof(self.rows, {'vars.erh': self.raw}, ['vars.erh'], blob, self.scope)
        restored = json.loads(encode(proof))
        verify_header_proof(restored, self.rows, blob)
        return restored

    def test_order_only_is_anonymous_diagnostic(self):
        diagnostic = self.receipt(b'#DIMS SecondValue,3\n#DIM FirstValue,2\n')['draftHeader']
        self.assertEqual(diagnostic['status'], 'different')
        self.assertTrue(diagnostic['reorderOnly'])
        self.assertNotIn('FirstValue', json.dumps(diagnostic))

    def test_bad_companion_still_allows_receipt_but_not_tampering(self):
        proof = self.receipt(b'\xff')
        self.assertEqual(proof['draftHeader']['status'], 'error')
        with self.assertRaises(ValueError):
            verify_header_proof(proof, self.rows, self.raw)
        with self.assertRaises(ValueError):
            verify_header_proof(proof, list(reversed(self.rows)), b'\xff')

    def test_source_mismatch_still_fails_before_legacy_reader(self):
        self.assertEqual(self.receipt(self.raw)['draftHeader']['status'], 'exact')
        self.raw = self.raw.replace(b'FirstValue,2', b'FirstValue,4')
        with self.assertRaises(ValueError):
            self.receipt(b'\xff')
