"""Wave-11 compiler checks for ordered two-parameter integer vector methods."""
import unittest

from tools.n01.compiler import (Op, Private, PrivateRef, Span, _integer_vector_body,
                                _integer_vector_method, lower)
from tools.n01.symbols import BUILTINS, Symbols
from tools.n01.terms import (Builtin, Counted, Expr, Parameter, RandomRange, Slot,
                             Store, Index)


def compile_unit(text: str, *, author=False, engine_ordered=True,
                 methods=('shuf',)):
    symbols = Symbols(native=True, macro_names=set(), builtins=BUILTINS,
                      compati_rand=False, system_no_target=False, methods=methods)
    symbols.headers_known = True
    symbols.engine_ordered = engine_ordered
    unit, = lower(text.encode('utf-8'), author=author, aliases={}, symbols=symbols)
    return unit


class Wave11CompilerTests(unittest.TestCase):
    def test_integer_vector_live_loop_and_live_axis_write(self):
        unit = compile_unit(
            '@SHUF(ARRAY, ARRAY_SIZE)\n'
            '#FUNCTION\n'
            '#DIM REF ARRAY\n'
            '#DIM ARRAY_SIZE\n'
            '#DIM ELE_SHAFFLE\n'
            'VARSET ARRAY, -1\n'
            'ARRAY:0 = 0\n'
            'FOR LOCAL:0, 1, ARRAY_SIZE\n'
            'ELE_SHAFFLE = RAND(0, LOCAL:0 + 1)\n'
            'ARRAY:(LOCAL:0) = ARRAY:ELE_SHAFFLE\n'
            'ARRAY:ELE_SHAFFLE = LOCAL:0\n'
            'NEXT\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertEqual(unit.params,
                         (Parameter(Slot('ARRAY', (0,)), None),
                          Parameter(Slot('ARRAY_SIZE', (0,)), 0)))
        self.assertEqual(unit.ops[-1].kind, 'return-method')
        self.assertEqual(unit.ops[-1].value, 0)
        fill = next(op for op in unit.ops if op.kind == 'fill')
        self.assertEqual(fill.value.bank, 'ARRAY')
        loop = next(op for op in unit.ops if op.kind == 'for')
        self.assertEqual(loop.value.counter, Slot('LOCAL', (0,)))
        self.assertEqual(loop.value.limit, Slot('ARRAY_SIZE', (0,)))
        stores = [op.value for op in unit.ops if op.kind == 'store']
        self.assertTrue(any(type(store.dest.indices[0]) is Index
                            for store in stores if store.dest.bank == 'ARRAY'))

    def test_integer_vector_range_sum_payload_and_escape_rejection(self):
        span = Span(1, 0, 0)
        params = (Parameter(Slot('HIT_LIST', (0,)), None),
                  Parameter(Slot('LIST_SIZE', (0,)), 0))
        private = (PrivateRef('HIT_LIST', False, span),
                   Private('LIST_SIZE', 1, False, span),
                   Private('CHK_ID', 1, False, span),
                   Private('HIT_RAND', 1, False, span))
        ops = [
            Op('store', Store(Slot('LOCAL', (0,)), Builtin('MAX', (
                Builtin('SUMARRAY', (Slot('HIT_LIST', (0,)), 0,
                                     Slot('LIST_SIZE', (0,)))), 1))), span),
            Op('store', Store(Slot('HIT_RAND', (0,)),
                              RandomRange(0, Slot('LOCAL', (0,)))), span),
            Op('for', Counted(Slot('CHK_ID', (0,)), 0,
                              Slot('LIST_SIZE', (0,)), 1), span),
            Op('if', Expr('<', (Slot('HIT_RAND', (0,)), Builtin('SUMARRAY', (
                Slot('HIT_LIST', (0,)), 0,
                Expr('+', (Slot('CHK_ID', (0,)), 1)))))), span),
            Op('return-method', Slot('CHK_ID', (0,)), span),
            Op('end', None, span),
            Op('next', None, span),
            Op('return-method', Expr('-', (1,)), span),
        ]
        self.assertTrue(_integer_vector_body(ops, params, private))
        self.assertFalse(_integer_vector_body([Op('call', None, span)], params, private))
        escaped = [
            Op('store', Store(Slot('EXTERNAL', (0,)), 1), span),
            Op('return-method', 0, span),
        ]
        self.assertFalse(_integer_vector_body(escaped, params, private))
        bad_sum = [
            Op('store', Store(Slot('LOCAL', (0,)), Builtin('SUMARRAY', (
                Slot('OTHER', (0,)), 0, 1))), span),
            Op('return-method', 0, span),
        ]
        self.assertFalse(_integer_vector_body(bad_sum, params, private))

    def test_integer_vector_signature_requires_order_and_static_locals(self):
        source = ('@SHUF(ARRAY, ARRAY_SIZE)\n#FUNCTION\n#DIM REF ARRAY\n'
                  '#DIM ARRAY_SIZE\nVARSET ARRAY, -1\n')
        unordered = compile_unit(source, engine_ordered=False)
        self.assertIn('ref-signature', {issue.code for issue in unordered.issues})
        dynamic = compile_unit(source.replace('#DIM ARRAY_SIZE\n',
                                              '#DIM ARRAY_SIZE\n#DIM DYNAMIC ELE\n'))
        const = compile_unit(source.replace('#DIM ARRAY_SIZE\n',
                                            '#DIM ARRAY_SIZE\n#DIM CONST ELE = 1\n'))
        # General ordered REF methods admit both locals, not the static vector specialization.
        for unit, is_dynamic, initial in ((dynamic, True, ()), (const, False, (1,))):
            with self.subTest(dynamic=is_dynamic):
                self.assertFalse(unit.issues, unit.issues)
                self.assertEqual(unit.params, (Parameter(Slot('ARRAY', (0,)), None),
                                               Parameter(Slot('ARRAY_SIZE', (0,)), 0)))
                local = unit.private[-1]
                self.assertEqual(local, Private('ELE', 1, is_dynamic, local.at, initial, not is_dynamic))
                self.assertFalse(_integer_vector_method(unit.params, unit.private, 'int'))
                fill, = [op.value for op in unit.ops if op.kind == 'fill']
                self.assertEqual((fill.bank, fill.value), ('ARRAY', Expr('-', (1,))))

    def test_integer_vector_live_read_loop_and_return(self):
        unit = compile_unit(
            '@HIT(HIT_LIST, LIST_SIZE)\n'
            '#FUNCTION\n'
            '#DIM REF HIT_LIST\n'
            '#DIM LIST_SIZE\n'
            '#DIM CHK_ID\n'
            '#DIM HIT_RAND\n'
            'HIT_RAND = RAND(0, LIST_SIZE)\n'
            'FOR CHK_ID, 0, LIST_SIZE\n'
            'SIF HIT_RAND < HIT_LIST:CHK_ID\n'
            'RETURNF CHK_ID\n'
            'NEXT\n'
            'RETURNF -1\n', methods=('hit',))
        self.assertFalse(unit.issues, unit.issues)
        kinds = [op.kind for op in unit.ops]
        self.assertEqual(kinds, ['store', 'for', 'if', 'return-method', 'end',
                                 'next', 'return-method'])

    def test_existing_single_ref_leaf_is_not_misclassified(self):
        unit = compile_unit(
            '@SHUF(VEC)\n#FUNCTION\n#DIM REF VEC\n'
            'SELECTCASE VEC\nCASE 1 TO 3\nRETURNF 5\n'
            'CASEELSE\nRETURNF 0\nENDSELECT\n')
        self.assertFalse(unit.issues, unit.issues)
        self.assertFalse(_integer_vector_method(unit.params, unit.private, unit.returns))


if __name__ == '__main__':
    unittest.main()
