"""Wave-6 single read-only integer REF leaf binding and draft evidence tests."""
from collections import Counter
from dataclasses import replace
import unittest

from tools.n01.batch import _draft_operand, bind
from tools.n01.compiler import Op, Private, PrivateRef, Span, Unit, lower
from tools.n01.symbols import BUILTINS, PackageNames, Symbols
from tools.n01.terms import BareFirst, BorrowedIntVector, Method, Parameter, Slot


SPAN = Span(1, 0, 1)


def native(methods):
    return Symbols(native=True, builtins=BUILTINS, headers_known=True,
                   macro_names=set(), methods=set(methods), system_no_target=False)


def package_for(name='zzfoo', count=1):
    return PackageNames(labels=Counter({name: count, 'caller': 1}),
                        integer={name, 'caller'})


def ref_leaf():
    param = Parameter(Slot('参照', (0,)), None)
    decl = PrivateRef('参照', False, SPAN)
    ops = (
        Op('select', Slot('参照', (0,)), SPAN),
        Op('case', (0,), SPAN),
        Op('return-method', 1, SPAN),
        Op('default', None, SPAN),
        Op('return-method', 0, SPAN),
        Op('end-select', None, SPAN),
    )
    return Unit(name='zzfoo', header=SPAN, ops=ops, issues=(), params=(param,),
                private=(decl,), method=SPAN, source_name='ZZFOO', returns='int',
                local_size=0, locals_size=0)


def caller_raw(body):
    return ('@CALLER()\n#FUNCTION\n#DIM 配列, 3\n' + body).encode('utf-8')


def caller_unit(body):
    raw = caller_raw(body)
    unit, = lower(raw, author=False, aliases={}, symbols=native({'caller', 'zzfoo'}))
    assert not unit.issues, unit.issues
    return unit


class Wave6BindingTests(unittest.TestCase):
    def test_single_ref_leaf_binding(self):
        caller = caller_unit('RETURNF ZZFOO(配列)\n')
        self.assertIs(type(caller.ops[0].value.args), BareFirst)
        linked = bind({'a.erb': (caller, ref_leaf())}, package=package_for())['a.erb']
        self.assertEqual(linked[0].issues, ())
        value = linked[0].ops[0].value
        self.assertIs(type(value), Method)
        self.assertEqual(value.args, (BorrowedIntVector('配列'),))

        import json
        import tempfile
        from pathlib import Path
        from tools.n01.batch import Profile, Session
        from tools.n01.pack import _pack
        with tempfile.TemporaryDirectory() as root:
            entry = Path(root) / 'leaf.erb'
            entry.write_bytes(caller_raw('RETURNF ZZFOO(配列)\n') +
                              b'@ZZFOO(VEC)\n#FUNCTION\n#DIM REF VEC\nSELECTCASE VEC\n'
                              b'CASE 1 TO 3\nRETURNF 7\nCASEELSE\nRETURNF 0\nENDSELECT\n'
                              b'@SYSTEM_TITLE\nRETURN 0\n')
            build = Session().build(entry.parent, Profile.native_rules(), native=True)
            first = json.loads(_pack(build))['units'][0]['ops'][0]['value']
            self.assertEqual(first['args'], [{'type': 'BorrowedIntVector', 'bank': '配列'}])
            self.assertIn('zzfoo(配列)', build.draft(entry.name))

    def test_explicit_cell_zero_rejected(self):
        caller = caller_unit('RETURNF ZZFOO(配列:0)\n')
        self.assertIs(type(caller.ops[0].value.args), tuple)
        linked = bind({'a.erb': (caller, ref_leaf())}, package=package_for())['a.erb']
        self.assertEqual(linked[0].issues[0].code, 'ref-argument')
        self.assertFalse(linked[0].ops)

    def test_nested_or_non_return_rejected(self):
        caller = caller_unit('#DIM 保存\n保存 = ZZFOO(配列)\nRETURNF 保存\n')
        linked = bind({'a.erb': (caller, ref_leaf())}, package=package_for())['a.erb']
        self.assertEqual(linked[0].issues[0].code, 'ref-argument')
        self.assertFalse(linked[0].ops)

    def test_caller_owner_must_be_writable_static(self):
        for decl in (Private('配列', 3, False, SPAN, const=True),
                     Private('配列', 3, True, SPAN)):
            caller = caller_unit('RETURNF ZZFOO(配列)\n')
            bad = replace(caller, private=(decl,))
            linked = bind({'a.erb': (bad, ref_leaf())}, package=package_for())['a.erb']
            self.assertEqual(linked[0].issues[0].code, 'ref-argument')
            self.assertFalse(linked[0].ops)

    def test_draft_operand_distinguishes_bare_and_cell_zero(self):
        bare = caller_unit('RETURNF ZZFOO(配列)\n').ops[0].value
        explicit = caller_unit('RETURNF ZZFOO(配列:0)\n').ops[0].value
        self.assertEqual(_draft_operand(bare), Method('zzfoo', (BorrowedIntVector('配列'),)))
        self.assertEqual(_draft_operand(explicit), explicit)
        self.assertNotEqual(_draft_operand(bare), _draft_operand(explicit))

    def test_existing_by_value_method_unaffected(self):
        param = Parameter(Slot('参照', (0,)), 0)
        decl = Private('参照', 1, False, SPAN)
        target = Unit(name='zzfoo', header=SPAN, ops=(Op('return-method', Slot('参照', (0,)), SPAN),),
                      issues=(), params=(param,), private=(decl,), method=SPAN,
                      source_name='ZZFOO', returns='int', local_size=0, locals_size=0)
        caller = caller_unit('RETURNF ZZFOO(配列)\n')
        linked = bind({'a.erb': (caller, target)}, package=package_for())['a.erb']
        self.assertEqual(linked[0].issues, ())
        args = linked[0].ops[0].value.args
        self.assertEqual(args, (Slot('配列', (0,)),))
        self.assertIsNot(type(args[0]), BorrowedIntVector)


if __name__ == '__main__':
    unittest.main()
