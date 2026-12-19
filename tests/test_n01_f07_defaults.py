"""F07: one-cell text CONST defaults from an ordered header."""
import unittest

from tools.n01.symbols import BUILTINS, PackageNames, Symbols, builtin_conflicts


class F07DefaultTests(unittest.TestCase):
    def headers(self, *sources):
        sym = Symbols(native=True, engine_ordered=True, macro_names=set(), builtins=BUILTINS)
        names = PackageNames()
        for source, text in enumerate(sources):
            raw = text.encode()
            builtin_conflicts(raw, names)
            sym.header(f'{source}.erh', raw, source=source, strict=True)
        sym.resolve_time_macros(names, set(), strict=True)
        return sym

    def test_single_cell_text_const_mixed_case(self):
        sym = self.headers('#DIMS CONST Greeting = "こんにちは"')
        for token in ('Greeting', 'greeting', 'GREETING'):
            with self.subTest(token=token):
                self.assertEqual(sym.text_constant(token), 'こんにちは')

    def test_empty_default_is_kept(self):
        sym = self.headers('#DIMS CONST Empty = ""')
        self.assertEqual(sym.text_constant('empty'), '')

    def test_private_shadow_hides_header_constant(self):
        sym = self.headers('#DIMS CONST Greeting = "hi"')
        sym.private.update(GREETING=1)
        self.assertIsNone(sym.text_constant('greeting'))

    def test_mutable_and_multi_cell_are_refused(self):
        sym = self.headers('#DIMS Greeting, 1', '#DIMS CONST Pair = "a", "b"',
                           '#DIMS Pair2, 2', '#DIM Count = 1')
        for token in ('Greeting', 'Pair', 'Pair2', 'Count'):
            with self.subTest(token=token):
                self.assertIsNone(sym.text_constant(token))

    def test_scope_gates(self):
        raw = '#DIMS CONST Greeting = "hi"'
        for native, ordered, known in ((True, False, True), (False, True, True), (True, True, False)):
            with self.subTest(native=native, ordered=ordered, known=known):
                sym = self.headers(raw)
                sym.native, sym.engine_ordered, sym.headers_known = native, ordered, known
                self.assertIsNone(sym.text_constant('greeting'))


if __name__ == '__main__':
    unittest.main()
