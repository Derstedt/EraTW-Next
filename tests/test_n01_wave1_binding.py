"""Wave-1 binding/expression contract tests for the shared N01 core."""
import unittest

from dataclasses import replace
from tools.n01.batch import _const_integer, _format_method, _resolve_const_vectors, bind
from tools.n01.compiler import lower
from tools.n01.symbols import BUILTINS, Definition, PackageNames, Shared, Symbols, builtin_conflicts
from tools.n01.terms import (Builtin, Format, Index, Invalid, Method, PaddedText, RandomRange,
                             SharedTextSlot, Slot, Unsupported, expression, formatted,
                             render, resolve_conditional_renames, slot, stable_index)


def native(**kwargs):
    kwargs.setdefault('builtins', BUILTINS)
    kwargs.setdefault('headers_known', True)
    kwargs.setdefault('macro_names', set())
    return Symbols(native=True, **kwargs)


class Wave1BindingTests(unittest.TestCase):
    def test_native_expression_builtin_contract(self):
        symbols = native()
        self.assertEqual(expression('GETTIME()', symbols), Builtin('GETTIME', ()))
        self.assertEqual(expression('GETKEY(ARG:0)', symbols),
                         Builtin('GETKEY', (Slot('ARG', (0,)),)))
        self.assertEqual(expression('ENCODETOUNI(ARGS:0)', symbols),
                         Builtin('ENCODETOUNI', (Slot('ARGS', (0,)),)))
        head = Builtin('MAXARRAY', (Slot('TCVAR', (30, 0)), 385, 388))
        self.assertEqual(expression('MAXARRAY(TCVAR:30:0, 385, 388)', symbols), head)
        for bad in ('GETTIME(1)', 'GETKEY()', 'GETKEY(ARGS:0)', 'ENCODETOUNI(1)',
                    'MAXARRAY()', 'MAXARRAY(TCVAR:30:0, 385)',
                    'MAXARRAY(TCVAR:30:0, 385, ARGS:0)', 'MAXARRAY(385, 385, 388)'):
            with self.assertRaises(Invalid, msg=bad):
                expression(bad, symbols)
        shadow = native(reserved={'TCVAR'})
        with self.assertRaises(Invalid):
            expression('MAXARRAY(TCVAR:30:0, 385, 388)', shadow)
        self.assertFalse(stable_index(Builtin('GETTIME', ())))
        self.assertFalse(stable_index(Builtin('GETKEY', (1,))))
        self.assertFalse(stable_index(head))
        self.assertTrue(stable_index(Builtin('ENCODETOUNI', (Slot('ARGS', (0,)),))))

    def test_random_range_literal_low_bound(self):
        symbols = native(compati_rand=False)
        self.assertEqual(expression('RAND(5, 9)', symbols), RandomRange(5, 9))
        self.assertEqual(expression('RAND(1, 9)', symbols), RandomRange(1, 9))
        self.assertEqual(expression('RAND(0, 9)', symbols), RandomRange(0, 9))
        for bad in ('RAND(9, 9)', 'RAND(5, 2147483648)', 'RAND(-1, 5)',
                    'RAND(2147483647, 2147483648)', 'RAND(5, ARG:0)'):
            with self.assertRaises(Invalid, msg=bad):
                expression(bad, symbols)
        unknown_macros = Symbols(native=True, builtins=BUILTINS, compati_rand=False)
        with self.assertRaises(Invalid):
            expression('RAND(2, 7)', unknown_macros)
        with self.assertRaises(Invalid):
            expression('RAND(2, 7)', native(compati_rand=False, macro_names={'RAND'}))

    def test_const_vector_power_and_findelement_defaults(self):
        symbols = native()
        self.assertEqual(_const_integer('1p0', symbols), 1)
        self.assertEqual(_const_integer('1p3 + 1', symbols), 9)
        symbols.header('const.erh', b'#DIM CONST BITS = 0, 1p0, 1p1\n', strict=True)
        _resolve_const_vectors(symbols, strict=True)
        self.assertEqual(symbols.shared['BITS'].const_values, (0, 1, 2))
        expected = Builtin('FINDELEMENT', (Slot('BITS', (0,)), Slot('ARG', (0,))))
        self.assertEqual(expression('FINDELEMENT(BITS, ARG:0)', symbols), expected)
        with self.assertRaises(Invalid):
            expression('FINDELEMENT(BITS, ARG:0, 1)', symbols)

    def test_rename_store_destination_key(self):
        symbols = native()
        symbols.shared['DIARY'] = Shared('DIARY', 'int', 101, True, 0, 1, chara=True)
        symbols.numeric_renames['Hero'] = '70'
        self.assertEqual(resolve_conditional_renames('DIARY:[[Hero]]:ARG = 3', symbols),
                         'DIARY:70:ARG = 3')
        self.assertEqual(resolve_conditional_renames('DIARY:[[Missing]]:ARG = 3', symbols),
                         'DIARY:[[Missing]]:ARG = 3')

    def test_semantic_equivalent_private_duplicates(self):
        body = (b'@Unit1(PRIV_CELL)\n#DIM PRIV_CELL\n#DIM DYNAMIC SCRATCH\n'
                b'SCRATCH = ARG\nPRIV_CELL = ARG\nRETURN PRIV_CELL + SCRATCH\n')
        raw_a = b'@Route\nTRYCCALLFORM Unit{ARG}(ARG)\nCATCH\nENDCATCH\n' + body
        raw_b = b'\n\n' + body

        def link(second):
            package = PackageNames()
            builtin_conflicts(raw_a, package, erb=True)
            builtin_conflicts(second, package, erb=True)
            first_units = lower(raw_a, author=False, aliases={}, symbols=native())
            second_units = lower(second, author=False, aliases={}, symbols=native())
            return bind({'a.erb': first_units, 'b.erb': second_units}, package=package)['a.erb']

        linked = link(raw_b)
        self.assertFalse(linked[0].issues)
        refused = link(raw_b.replace(b'PRIV_CELL = ARG', b'PRIV_CELL = ARG + 1'))
        self.assertEqual(refused[0].issues[0].code, 'dynamic-coverage')
        self.assertFalse(refused[0].ops)
        # Identical non-parameter static cells are not safe to coalesce.
        from tools.n01.batch import same_body
        stateful = body.replace(b'Unit1(PRIV_CELL)', b'Unit1(ARG)')
        unit, = lower(stateful, author=False, aliases={}, symbols=native())
        self.assertFalse(unit.issues)
        self.assertFalse(same_body(unit, unit))
        extra_static = body.replace(b'#DIM DYNAMIC SCRATCH', b'#DIM SCRATCH')
        unit, = lower(extra_static, author=False, aliases={}, symbols=native())
        self.assertFalse(unit.issues)
        self.assertFalse(same_body(unit, unit))

    def test_fullwidth_paren_constant_identifier(self):
        symbols = native()
        symbols.header('c.erh', '#DIM CONST 设定上限（默认值） = 50\n'.encode(), strict=True)
        self.assertEqual(expression('设定上限（默认值）', symbols), 50)

    def test_shared_padding_and_unicode_repeat(self):
        symbols = native()
        symbols.shared['LABEL_TEXT'] = Shared('LABEL_TEXT', 'str', 8, False, 0, 1)
        padded = formatted('%LABEL_TEXT:3, 30, LEFT%', symbols)
        self.assertEqual(padded, Format((PaddedText(SharedTextSlot('LABEL_TEXT', (3,)), 30, 'LEFT'),)))
        mask = formatted('%"*" * (STRLENS(LABEL_TEXT:3) / 2), 30, LEFT%', symbols)
        self.assertEqual(mask.fragments[0].value.op, '*')
        bad = native()
        bad.shared['BAD_TEXT'] = Shared('BAD_TEXT', 'str', 8, False, 0, 1, chara=True)
        with self.assertRaises((Invalid, Unsupported)):
            formatted('%BAD_TEXT:3, 30, LEFT%', bad)
        symbols.shared['SCORE'] = Shared('SCORE', 'int', 1, False, 0, 1)
        repeat = expression('UNICODE(0x2764) * MAX((SCORE / 10000 - 1), 0)', symbols,
                            actual=True, percent_field=True)
        self.assertEqual(repeat.op, '*')
        self.assertEqual(repeat.args[1].name, 'MAX')
        for body in ('UNICODE(0x2764) * (9999)', 'UNICODE(0x2764) * (SCORE % 10000)'):
            self.assertEqual(expression(body, symbols, actual=True, percent_field=True).op, '*')
        for body in ('UNICODE(0x2764) * 1000', 'UNICODE(0x2764) * (0)',
                     'UNICODE(0x2764) * (10000)'):
            with self.assertRaises((Invalid, Unsupported)):
                expression(body, symbols, actual=True, percent_field=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('UNICODE(0x2764) * MAX((SCORE / 0 - 1), 0)', symbols,
                       actual=True, percent_field=True)

    def test_static_procedure_duplicate_shape(self):
        from tools.n01.batch import same_body
        body = ('@SAMPLE(BASE_A, STEP_B = 100, ARGS)\n#DIM BASE_A\n#DIM TMP\n#DIM STEP_B\n'
                'IF ARGS == ""\n\tPRINTFORM x%CALLNAME:MASTER%y\nELSE\n\tPRINTFORM %ARGS%\nENDIF\n'
                'TMP = MAX(BASE_A / STEP_B, 0)\nLOCAL = GETCOLOR()\n'
                'PRINTFORM %UNICODE(0x2764) * MAX((TMP / 10000 - 1), 0)%\n'
                'RESETCOLOR\nSETCOLOR 1, 51, 153\n'
                'SIF TMP >= 10000\n\tPRINTFORM %UNICODE(0x2764) * (9999)%%UNICODE(0x2764)%\n'
                'PRINTFORM %UNICODE(0x2764) * (TMP % 10000)%\n'
                'SETCOLOR LOCAL\nSIF BASE_A % STEP_B > (STEP_B / 2)\n\tPRINTFORML %UNICODE(0x2764)%\n'
                'SETFONT LOCALS:1\nPRINTW\n')
        def one(text):
            units = lower(text.encode(), author=False, aliases={}, symbols=native())
            self.assertFalse([u.issues for u in units if u.issues])
            return units[0]
        unit = one(body)
        self.assertTrue(same_body(unit, unit))
        conditional = one(body.replace('TMP = MAX(BASE_A / STEP_B, 0)',
                                       'IF BASE_A\nTMP = MAX(BASE_A / STEP_B, 0)\nENDIF'))
        self.assertFalse(same_body(conditional, conditional))
        self.assertFalse(same_body(one(body.replace('TMP = MAX(BASE_A / STEP_B, 0)', 'TMP = TMP + 1')), unit))
        self.assertFalse(same_body(one(body.replace('TMP = MAX(BASE_A / STEP_B, 0)', 'TMP = MAX(LOCAL, 0)')), unit))
        self.assertFalse(same_body(one(body.replace('LOCAL = GETCOLOR()\n', '')), unit))

    def test_restricted_integer_method_and_callname_index(self):
        from tools.n01.equivalence import _eligible, method_candidates
        raw = ('@SAMPLE()\n#FUNCTION\n#DIM TABLE_A,3 = 5, 6, 7\n#DIM COUNT_A\n#DIM PICK\n'
               '#LOCALSIZE 200\nVARSET LOCAL\nPICK = 0\nCOUNT_A = GET_TARGETNUM()\n'
               'SIF COUNT_A == 1\n\tRETURNF 0\nSIF CLOSER() == 2\n\tRETURNF 1\n'
               'FOR COUNT, 0, 3\n\tIF TABLE_A:COUNT == 0\n\t\tRETURNF TABLE_A:COUNT\n'
               '\tENDIF\nNEXT\nFOR COUNT, 1, COUNT_A + 1\n'
               '\tIF TARGET:COUNT == TARGET:0\n\t\tCONTINUE\n\tENDIF\n'
               '\tLOCAL:PICK = TARGET:COUNT\n\tPICK += 1\nNEXT\n'
               'RETURNF LOCAL:(RAND(PICK))\n')
        symbols = native(methods={'sample', 'closer', 'get_targetnum'}, compati_rand=False)
        units = lower(raw.encode(), author=False, aliases={}, symbols=symbols)
        self.assertFalse([u.issues for u in units if u.issues])
        unit = units[0]
        self.assertTrue(_eligible(unit))
        for bad in (raw.replace('PICK = 0', 'PICK = COUNT_A + 1'),
                    raw.replace('#LOCALSIZE 200', '#LOCALSIZE 300'),
                    raw.replace('#LOCALSIZE 200\n', ''),
                    raw.replace('LOCAL:PICK = TARGET:COUNT', 'LOCAL:0 = TARGET:COUNT')):
            bad_units = lower(bad.encode(), author=False, aliases={}, symbols=symbols)
            self.assertFalse(_eligible(bad_units[0]))
        package = PackageNames()
        for _ in range(2):
            builtin_conflicts(raw.encode(), package, erb=True)
        grants = method_candidates(package, native(), {'a.erb': raw.encode(), 'b.erb': raw.encode()})
        self.assertIn('sample', grants)

        call_sym = native(methods={'k30_find_around'})
        expected = Slot('CALLNAME', (Index(Method('k30_find_around', ())),))
        value = expression('CALLNAME:K30_FIND_AROUND()', call_sym, actual=True, percent_field=True)
        self.assertEqual(value, expected)
        self.assertEqual(expression(render(value), call_sym, actual=True, percent_field=True), expected)
        with self.assertRaises((Invalid, Unsupported)):
            expression('CALLNAME:K30_FIND_AROUND(1)', call_sym, actual=True, percent_field=True)
        with self.assertRaises((Invalid, Unsupported)):
            expression('CALLNAME:K30_FIND_AROUND()', native(), actual=True, percent_field=True)

    def test_format_graph_public_store_allowance(self):
        template = ('@FMT(ARG, CHARA)\n#FUNCTIONS\n#DIM CHARA\n'
                    'CALLF 检查(CHARA)\nRETURNF "x"\n'
                    '@检查(C_ID)\n#FUNCTION\n#DIM C_ID\n'
                    'IF !CFLAG:C_ID:睡眠\n\tCFLAG:C_ID:确认 = {value}\n'
                    'ELSE\n\tCFLAG:C_ID:睡衣确认 = {value}\nENDIF\nRETURNF 0\n')
        def check(body):
            raw = body.encode()
            package = PackageNames(); builtin_conflicts(raw, package, erb=True)
            symbols = native(methods={'fmt', '检查'}, text_methods={'fmt'})
            for i, name in enumerate(('睡眠', '确认', '睡衣确认')):
                symbols.names[('CFLAG', name)] = Definition('t', i + 1, 10 + i)
            units = lower(raw, author=False, aliases={}, symbols=symbols)
            self.assertFalse([u.issues for u in units if u.issues])
            names = {}
            for i, unit in enumerate(units):
                if unit.name:
                    names.setdefault(unit.name, []).append(('a.erb', i))
            return _format_method(units[0], {'a.erb': units}, names, package)
        self.assertTrue(check(template.format(value='1')))
        self.assertFalse(check(template.format(value='2')))
        self.assertFalse(check(template.replace('CFLAG:C_ID:确认', 'CFLAG:0:确认').format(value='1')))

    def test_trycallform_spelling_rejection_and_arity(self):
        def link(raw):
            package = PackageNames()
            builtin_conflicts(raw, package, erb=True)
            units = lower(raw, author=False, aliases={}, symbols=native())
            return bind({'a.erb': units}, package=package)['a.erb']

        mismatch = link(b'@Entry\nTRYCALLFORM Target_9\nRETURN 0\n'
                        b'@target_9\nRETURN 1\n')
        self.assertEqual(mismatch[0].issues[0].code, 'target-spelling')
        self.assertFalse(mismatch[0].ops)
        arity = link(b'@Entry\nTRYCALLFORM Target_9(1, 2)\nRETURN 0\n'
                     b'@Target_9(ARG)\nRETURN 1\n')
        self.assertEqual(arity[0].issues[0].code, 'arity')
        self.assertFalse(arity[0].ops)
        raw_case = (b'@Entry\nTRYCALLFORM Target_9\nRETURN 0\n'
                    b'@TARGET_9\nRETURN 1\n')
        package = PackageNames()
        builtin_conflicts(raw_case, package, erb=True)
        units = lower(raw_case, author=False, aliases={}, symbols=native())
        converted = bind({'a.erb': units}, package=package,
                         sources={'a.erb': raw_case}, writer_symbols=native())['a.erb']
        self.assertFalse(converted[0].issues)
        self.assertEqual(converted[0].ops[0].kind, 'try-original-name')
        self.assertEqual(converted[0].ops[0].exact_target, 'Target_9')
        manual_unit = replace(units[0], ops=(units[0].ops[0]._replace(kind='try-original-name'),
                                             *units[0].ops[1:]))
        manual = bind({'a.erb': (manual_unit, units[1])}, package=package,
                      sources={'a.erb': raw_case}, writer_symbols=native())['a.erb']
        self.assertFalse(manual[0].issues)
        self.assertEqual(manual[0].ops[0].kind, 'try-original-name')
        rejected = bind({'a.erb': (manual_unit, units[1])}, package=package)['a.erb']
        self.assertEqual(rejected[0].issues[0].code, 'target-spelling')
        same_raw = (b'@Entry\nTRYCALLFORM TARGET_9\nRETURN 0\n'
                    b'@TARGET_9\nRETURN 1\n')
        same_pkg = PackageNames(); builtin_conflicts(same_raw, same_pkg, erb=True)
        same_units = lower(same_raw, author=False, aliases={}, symbols=native())
        bad_manual = replace(same_units[0], ops=(same_units[0].ops[0]._replace(kind='try-original-name'),
                                                  *same_units[0].ops[1:]))
        bad = bind({'a.erb': (bad_manual, same_units[1])}, package=same_pkg,
                   sources={'a.erb': same_raw}, writer_symbols=native())['a.erb']
        self.assertEqual(bad[0].issues[0].code, 'target-spelling')

    def test_ablup_bind(self):
        from tools.n01.batch import Build, Profile

        def units_of(raw):
            return lower(raw, author=False, aliases={}, symbols=native())

        def bind_begin(raw, value='ABLUP'):
            group = units_of(raw.replace(b'@EVENTEND\nWAIT', b'@EVENTEND\nBEGIN ' + value.encode()))
            linked = bind({'a.erb': group})['a.erb']
            return next(u for u in linked if u.source_name == 'EVENTEND')

        complete = (b'@SHOW_JUEL\nRETURN 0\n@SHOW_ABLUP_SELECT\nRETURN 0\n'
                    b'@USERABLUP\nRETURN 0\n@ABLUP0\nRETURN 0\n@ABLUP99\nRETURN 0\n'
                    b'@EVENTEND\nWAIT\n')
        self.assertFalse(bind_begin(complete).issues)
        missing = complete.replace(b'@USERABLUP\nRETURN 0\n', b'')
        self.assertEqual(bind_begin(missing).issues[0].code, 'begin-entry')
        complete = complete.replace(b'@EVENTEND\nWAIT', b'@EVENTEND\nBEGIN ABLUP')
        method_group = list(units_of(complete))
        mi = next(i for i, u in enumerate(method_group) if u.source_name == 'SHOW_JUEL')
        method_group[mi] = replace(method_group[mi], method=method_group[mi].header)
        method_linked = bind({'a.erb': tuple(method_group)})['a.erb']
        method_event = next(u for u in method_linked if u.source_name == 'EVENTEND')
        self.assertEqual(method_event.issues[0].code, 'begin-entry')
        param_fixture = units_of(b'@P(P_ID = 0)\n#DIM P_ID\nRETURN 0\n')[0]
        param_group = list(units_of(complete))
        pi = next(i for i, u in enumerate(param_group) if u.source_name == 'SHOW_JUEL')
        param_group[pi] = replace(param_group[pi], params=param_fixture.params,
                                  private=param_fixture.private)
        param_linked = bind({'a.erb': tuple(param_group)})['a.erb']
        param_event = next(u for u in param_linked if u.source_name == 'EVENTEND')
        self.assertEqual(param_event.issues[0].code, 'begin-entry')
        wrong_case = complete.replace(b'@SHOW_JUEL\nRETURN 0\n', b'@Show_Juel\nRETURN 0\n')
        self.assertEqual(bind_begin(wrong_case).issues[0].code, 'begin-entry')
        numeric_group = list(units_of(complete))
        ni = next(i for i, u in enumerate(numeric_group) if u.source_name == 'ABLUP99')
        numeric_group[ni] = replace(numeric_group[ni], params=param_fixture.params,
                                    private=param_fixture.private)
        numeric_linked = bind({'a.erb': tuple(numeric_group)})['a.erb']
        numeric_event = next(u for u in numeric_linked if u.source_name == 'EVENTEND')
        self.assertEqual(numeric_event.issues[0].code, 'begin-entry')
        # Declared numeric entry failure propagates to the begin unit.
        broken = complete.replace(b'@ABLUP99\nRETURN 0\n', b'@ABLUP99\nCALL Missing\nRETURN 0\n')
        self.assertEqual(bind_begin(broken).issues[0].code, 'callee')
        # Duplicate required or numeric declarations never pick by path.
        for extra in (b'@SHOW_JUEL\nRETURN 0\n', b'@ABLUP0\nRETURN 0\n'):
            group = list(units_of(complete))
            linked = bind({'a.erb': tuple(group), 'b.erb': units_of(extra)})
            event = next(u for u in linked['a.erb'] if u.source_name == 'EVENTEND')
            self.assertEqual(event.issues[0].code, 'begin-entry')
        # Existing BEGIN rules stay intact.
        title = b'@SYSTEM_TITLE\nRETURN 0\n@EVENTEND\nWAIT\n'
        self.assertFalse(bind_begin(title, value='TITLE').issues)
        no_title = title.replace(b'@SYSTEM_TITLE\nRETURN 0\n', b'')
        self.assertEqual(bind_begin(no_title, value='TITLE').issues[0].code, 'begin-entry')

        event, = units_of(b'@EVENTEND\n#LATER\n#DIM PVAL\nBEGIN ABLUP\n')
        self.assertFalse(event.issues)
        build = Build((), Profile.native_rules(), {'a.erb': (event,)}, 0, native())
        draft = build.draft('a.erb')
        lines = draft.splitlines()
        self.assertEqual(lines[:2], ['场景 EVENTEND', '延后事件'])
        self.assertEqual(sum(line == '延后事件' for line in lines), 1)
        self.assertLess(1, next(i for i, line in enumerate(lines) if line.startswith('私有 ')))

if __name__ == '__main__':
    unittest.main()
