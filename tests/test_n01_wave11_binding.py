"""Wave-11 two-parameter integer REF binding and SUMARRAY contract tests."""
from collections import Counter
from dataclasses import replace
import unittest

from tools.n01.batch import _draft_operand, bind
from tools.n01.compiler import Op, Private, PrivateMatrix, PrivateRef, Span, Unit, lower
from tools.n01.symbols import BUILTINS, PackageNames, Shared, Symbols
from tools.n01.terms import (BareFirst, BorrowedIntVector, Invalid, Method, Parameter, Slot,
                             expression, render)


SPAN = Span(1, 0, 1)


def native(methods=()):
    return Symbols(native=True, builtins=BUILTINS, headers_known=True,
                   macro_names=set(), methods=set(methods), system_no_target=False)


def package_for(name='zzfoo', count=1):
    return PackageNames(labels=Counter({name: count, 'caller': 1}),
                        integer={name, 'caller'})


def ref_vector_method():
    params = (Parameter(Slot('HIT_LIST', (0,)), None),
              Parameter(Slot('LIST_SIZE', (0,)), 0))
    private = (PrivateRef('HIT_LIST', False, SPAN),
               Private('LIST_SIZE', 1, False, SPAN))
    return Unit(name='zzfoo', header=SPAN, ops=(Op('return-method', 0, SPAN),),
                issues=(), params=params, private=private, method=SPAN,
                source_name='ZZFOO', returns='int', local_size=0, locals_size=0)


def caller_raw(body):
    return ('@CALLER()\n#FUNCTION\n#DIM 配列, 3\n' + body).encode('utf-8')


def caller_unit(body):
    raw = caller_raw(body)
    unit, = lower(raw, author=False, aliases={}, symbols=native({'caller', 'zzfoo'}))
    assert not unit.issues, unit.issues
    return unit


class Wave11BindingTests(unittest.TestCase):
    def test_sumarray_ref_shape_and_rejections(self):
        sym = Symbols(native=True, builtins=BUILTINS, headers_known=True,
                      macro_names=set(), methods=set(),
                      private={'HIT_LIST': None, 'LIST_SIZE': 1},
                      private_parameters=('HIT_LIST', 'LIST_SIZE'))
        value = expression('SUMARRAY(HIT_LIST, 0, LIST_SIZE)', sym,
                           actual=True, percent_field=True)
        self.assertEqual(expression(render(value), sym, actual=True, percent_field=True), value)
        with self.assertRaises(Invalid):
            expression('SUMARRAY(HIT_LIST, 1, LIST_SIZE)', sym,
                       actual=True, percent_field=True)

    def test_integer_vector_call_binds_and_roundtrips(self):
        caller = caller_unit('RETURNF ZZFOO(配列, 2)\n')
        self.assertIs(type(caller.ops[0].value.args), BareFirst)
        linked = bind({'a.erb': (caller, ref_vector_method())},
                      package=package_for())['a.erb']
        self.assertEqual(linked[0].issues, ())
        value = linked[0].ops[0].value
        self.assertEqual(value.args, (BorrowedIntVector('配列'), 2))
        self.assertEqual(render(value), 'zzfoo(配列, 2)')
        self.assertEqual(_draft_operand(caller.ops[0].value, {'zzfoo'}),
                         Method('zzfoo', (BorrowedIntVector('配列'), 2)))

    def test_explicit_zero_and_bad_actuals_rejected(self):
        cases = [
            caller_unit('RETURNF ZZFOO(配列:0, 2)\n'),
        ]
        base = caller_unit('RETURNF ZZFOO(配列, 2)\n')
        for decl in (Private('配列', 3, False, SPAN, const=True),
                     Private('配列', 3, True, SPAN)):
            cases.append(replace(base, private=(decl,)))
        cases.append(replace(base, private=(PrivateMatrix('配列', 3, False, SPAN, 2),)))
        cases.append(replace(base, private=(PrivateRef('配列', False, SPAN),)))
        for caller in cases:
            linked = bind({'a.erb': (caller, ref_vector_method())},
                          package=package_for())['a.erb']
            self.assertEqual(linked[0].issues[0].code, 'ref-argument')
            self.assertFalse(linked[0].ops)

    def test_second_callback_rejected(self):
        caller = caller_unit('RETURNF ZZFOO(配列, 2)\n')
        nested = Method('zzfoo', BareFirst((Slot('配列', (0,)), 1)))
        bad = replace(caller, ops=(Op('return-method', Method(
            'zzfoo', BareFirst((Slot('配列', (0,)), nested))), SPAN),))
        linked = bind({'a.erb': (bad, ref_vector_method())},
                      package=package_for())['a.erb']
        self.assertEqual(linked[0].issues[0].code, 'ref-argument')
        self.assertFalse(linked[0].ops)

    def test_shared_actual_and_const_shared_rejection(self):
        from tools.n01.batch import _integer_vector_actual
        caller = caller_unit('RETURNF ZZFOO(配列, 2)\n')
        okay = Symbols(native=True, builtins=BUILTINS, headers_known=True,
                       macro_names=set(), methods=set(), shared={
                           'SHAREDVEC': Shared('SHAREDVEC', 'int', 8, True, 'a.erb', 1)})
        self.assertEqual(_integer_vector_actual(caller, Slot('SHAREDVEC', (0,)), okay),
                         'SHAREDVEC')
        const = Symbols(native=True, builtins=BUILTINS, headers_known=True,
                        macro_names=set(), methods=set(), shared={
                            'SHAREDVEC': Shared('SHAREDVEC', 'int', 8, True, 'a.erb', 1,
                                                const_values=(1,))})
        self.assertIsNone(_integer_vector_actual(caller, Slot('SHAREDVEC', (0,)), const))

    def test_borrowed_sum_pack_and_draft(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tools.n01.batch import Session, Profile
        from tools.n01.pack import _pack
        with TemporaryDirectory() as root:
            path = Path(root) / 'weights.erb'
            path.write_bytes(b'@SYSTEM_TITLE\n#DIM WEIGHTS,4\nLOCAL = PickWeight(WEIGHTS,4) + 1\nRETURN\n'
                             b'@PickWeight(HIT_LIST, LIST_SIZE)\n#FUNCTION\n#DIM REF HIT_LIST\n#DIM LIST_SIZE\n'
                             b'#DIM CHK_ID\n#DIM HIT_RAND\nLOCAL = MAX(SUMARRAY(HIT_LIST, 0, LIST_SIZE),1)\n'
                             b'HIT_RAND = RAND(0, LOCAL)\nFOR CHK_ID, 0, LIST_SIZE\n'
                             b'SIF HIT_RAND < SUMARRAY(HIT_LIST, 0, CHK_ID + 1)\nRETURNF CHK_ID\nNEXT\nRETURNF -1\n')
            build = Session().build(path.parent, replace(Profile.native_rules(), load_order='emuera-enumerated-v1'), native=True)
            self.assertFalse([i for u in build.files[path.name] for i in u.issues])
            self.assertIn('pickweight(WEIGHTS, 4)', build.draft(path.name))
            expr = json.loads(_pack(build))['units'][0]['ops'][0]['value']['value']
            self.assertEqual(expr['args'][0]['args'][0], {'type': 'BorrowedIntVector', 'bank': 'WEIGHTS'})

    def test_draft_distinguishes_bare_and_explicit(self):
        bare = caller_unit('RETURNF ZZFOO(配列, 2)\n').ops[0].value
        explicit = caller_unit('RETURNF ZZFOO(配列:0, 2)\n').ops[0].value
        self.assertEqual(_draft_operand(bare, {'zzfoo'}),
                         Method('zzfoo', (BorrowedIntVector('配列'), 2)))
        self.assertEqual(_draft_operand(explicit, {'zzfoo'}), explicit)
        self.assertNotEqual(_draft_operand(bare, {'zzfoo'}),
                            _draft_operand(explicit, {'zzfoo'}))


if __name__ == '__main__':
    unittest.main()
