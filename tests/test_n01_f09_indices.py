"""Ordered F09: real operand parsing and source-neutral relocation, no host launch."""
import unittest

from tools.n01.compiler import PrivateMatrix, PrivateRef, Span, _bare_ordered_actual, _write_slot, call_value
from tools.n01.pack import _encode
from tools.n01.symbols import BUILTINS, Shared, Symbols
from tools.n01.terms import (Builtin, Expr, GetNum, Index, Invalid, KeywordIndex, Literal, RandomIndex,
                             SharedTextSlot, Slot, Unsupported, calls, expression, formatted, stable_index)


class OrderedIndices(unittest.TestCase):
    def scope(self, **extra):
        return Symbols(native=True, engine_ordered=True, system_no_target=False, compati_rand=False,
                       builtins=BUILTINS, macro_names=set(), **extra)

    def test_one_primary_preserves_order_and_precedence(self):
        sym = self.scope(private={'NUM': 1, 'CHOOSE': 1, 'RATES': 4}, shared={
            'Kinds': Shared('Kinds', 'int', 3, False, 1, 2, const_values=(0, 7, 9)),
            'Labels': Shared('Labels', 'str', 3, False, 1, 3, const_strings=('a', 'b', 'c'))})
        sym.table('CSV/Item.csv', '903,床,4'.encode())
        for text, bank, primary in [
                ('item:getnum(item, LoCaLs)', 'ITEM', GetNum('ITEM', Slot('LOCALS', (0,)))),
                ('itemprice:(getnum(item,"FiSh"))', 'ITEMPRICE', GetNum('ITEM', Literal('FiSh'))),
                ('LOCAL:rAnd(nUm)', 'LOCAL', RandomIndex(Slot('NUM', (0,)))),
                ('rates:min(item:床,3)', 'RATES', Builtin('MIN', (Slot('ITEM', (903,)), 3))),
                ('PALAMLV:MIN(1+CFLAG:NUM:1001,6)', 'PALAMLV', Builtin('MIN',
                    (Expr('+', (1, Slot('CFLAG', (Index(Slot('NUM', (0,))), 1001)))), 6))),
                ('target:FindElement(target,tflag:2,1)', 'TARGET', Builtin('FINDELEMENT',
                    (Slot('TARGET', (0,)), Slot('TFLAG', (2,)), 1))),
                ('labels:FINDELEMENT(kinds,Choose)', 'Labels', Builtin('FINDELEMENT',
                    (Slot('Kinds', (0,)), Slot('CHOOSE', (0,))))),
                ('callname:toint(args)', 'CALLNAME', Builtin('TOINT', (Slot('ARGS', (0,)),)))]:
            with self.subTest(text=text):
                cell = expression(text, sym, actual=True)
                self.assertEqual(cell, Slot(bank, (Index(primary),)))
                self.assertEqual(_encode(cell, {}, 'axis')['indices'][0]['type'], 'Index')
        self.assertEqual(expression('local:min(2,3) + 7', sym),
                         Expr('+', (Slot('LOCAL', (Index(Builtin('MIN', (2, 3))),)), 7)))
        self.assertEqual(formatted('%CALLNAME:TOINT(ARGS)%', sym).fragments[0],
                         Slot('CALLNAME', (Index(Builtin('TOINT', (Slot('ARGS', (0,)),))),)))

    def test_owner_and_exact_columns(self):
        sym = self.scope()
        for table, rows in [('Talent', '8,思慕\n185,炮友\n3,恋慕'), ('Exp', '57,経験'),
                            ('Ex', '2,Ａ絶頂'), ('CSTR', '45,初吻喪失履歴'), ('Base', '3,Milk')]:
            sym.table('CSV/' + table + '.csv', rows.encode())
        for text, owner, column in [('talent:TALENT:思慕', 'TALENT', 8), ('TALENT:talent:炮友', 'TALENT', 185),
                                    ('TALENT:TALENT:恋慕', 'TALENT', 3), ('ABL:TALENT:42', 'TALENT', 42),
                                    ('EXP:TALENT:経験', 'TALENT', 57), ('NOWEX:nowex:Ａ絶頂', 'NOWEX', 2)]:
            with self.subTest(text=text):
                self.assertEqual(expression(text, sym).indices, (Index(Slot(owner, ('TARGET', 0))), column))
        self.assertEqual(_write_slot('CSTR:70:ファーストキス喪失履歴', sym, string=True), Slot('CSTR', (70, 45)))
        self.assertEqual(expression('MAXBASE:ARG:Milk', sym), Slot('MAXBASE', ('ARG', 3)))
        sym.header('flags.erh', '#DIM CONST Label・Count = 1002'.encode())
        self.assertEqual(expression('cflag:label・count', sym), Slot('CFLAG', ('TARGET', 1002)))
        sym.system_no_target = True
        with self.assertRaises(Invalid):
            expression('ABL:TALENT:42', sym)

    def test_live_keyword_and_private_reference_arithmetic(self):
        sym = self.scope(private={'KEY': 1, 'ACTOR': 1, 'HISTORY': None, 'LAYERS': None, 'CEX': 5},
                         private_text={'KEY': 'Key', 'LAYERS': 'Layers', 'CEX': 'cEx'},
                         private_parameters=('Layers', 'History'))
        actor = Slot('ACTOR', (0,))
        for name, row in [('ABL', 'actor'), ('TCVAR', 'Actor'), ('TCVAR', 'ARG')]:
            with self.subTest(name=name, row=row):
                cell = expression(f'{name}:{row}:kEy', sym)
                self.assertEqual(cell.indices, ('ARG' if row == 'ARG' else Index(actor),
                                                KeywordIndex(SharedTextSlot('Key', (0,)))))
        for text in ('history:(LOCAL-2)', 'History:(LOCAL:0-1)', 'HISTORY:(max(Actor-1,1))'):
            with self.subTest(text=text):
                cell = expression(text, sym)
                self.assertEqual(cell.bank, 'History')
                self.assertIsInstance(cell.indices[0].value, (Expr, Builtin))
                self.assertTrue(stable_index(cell))
        dest = _write_slot('LAYERS:(Actor + LOCAL)', sym, string=True, update='=')
        self.assertEqual(dest, SharedTextSlot('Layers', (Index(Expr('+', (actor, Slot('LOCAL', (0,))))),)))
        self.assertEqual(_write_slot('cEX:4', sym, string=True), SharedTextSlot('cEx', (4,)))

    def test_matrix_identity_and_effects_never_duplicated(self):
        sym = self.scope(private={'GRID': (5, 5)}, methods={'step'})
        at = Span(1, 0, 4)
        for declaration in (PrivateMatrix('GRID', 5, False, at, 5), PrivateRef('GRID', False, at, 2)):
            with self.subTest(declaration=declaration):
                self.assertEqual(_bare_ordered_actual('Grid', sym, [declaration], call_value),
                                 (Slot('GRID', (0, 0)), True))
                self.assertEqual(_bare_ordered_actual('Grid:0:0', sym, [declaration], call_value),
                                 (Slot('GRID', (0, 0)), False))
        target = _write_slot('EXP:ARG:(MIN(Step(7),Step(5)))', sym, update='+=')
        self.assertEqual([m.args for m in calls(target)], [(7,), (5,)])
        wire = _encode(target, {'step': (4, 'Step')}, 'dest')
        self.assertEqual(wire['indices'][0], 'ARG')
        self.assertEqual(wire['indices'][1], {'type': 'Index', 'value': {'type': 'Builtin', 'name': 'MIN',
            'args': [{'type': 'Method', 'name': 'step', 'args': [v], 'target': 4} for v in (7, 5)]}})
        self.assertFalse(stable_index(expression('LOCAL:RAND(4)', sym)))

    def test_no_guessing(self):
        sym = self.scope(private={'HISTORY': None, 'GRID': (5, 5), 'NAMEKEY': 1},
                         private_text={'NAMEKEY': 'NameKey'}, methods={'step'})
        sym.table('CSV/CSTR.csv', '46,初吻喪失履歴'.encode())
        sym.table('CSV/Base.csv', '3,Milk'.encode())
        for text in ['CSTR:70:ファーストキス喪失履歴', 'BASE:ARG:milk', 'ABL:NAMEKEY:1', 'GRID', 'GRID:1',
                     'GRID:0:5', 'HISTORY:(Step())', 'HISTORY:(LOCAL++)', 'LOCAL:MIN(ARGS,2)',
                     'ITEMPRICE:(GETNUM(FLAG,"a"))', 'LOCAL:RAND(0)', 'LOCAL:MIN(1,2):0']:
            with self.subTest(text=text), self.assertRaises((Unsupported, Invalid)):
                expression(text, sym, actual=True)
        for scope, text in [('MIN', 'LOCAL:MIN(1,2)'), ('RAND', 'LOCAL:RAND(4)'),
                            ('GETNUM', 'ITEM:GETNUM(ITEM,ARGS)'), ('TALENT', 'ABL:TALENT:3')]:
            with self.subTest(shadow=scope), self.assertRaises((Unsupported, Invalid)):
                expression(text, self.scope(reserved={scope}))


class F09ColumnRegistrationTests(unittest.TestCase):
    def test_ordered_decimal_identifiers_keep_width_and_lower_to_numbers(self):
        from tools.n01.symbols import PackageNames, builtin_conflicts, canonical_key

        columns = [('K42C_ＫＩＥ～教育に「花果子念報」を', 1402), ('K42C_極と通販', 1403),
                   ('K42C_極と通販之２', 1404), ('K42C_極と通販その３', 1405),
                   ('K42C_極と通販その４', 1406), ('K42C_極と通販その５', 1407),
                   ('K42C_極と通販その６', 1408), ('K42C_極と通販その７', 1409),
                   ('K42C_極と通販之2', 22)]
        raw = '\n'.join(f'#dIm CoNsT {key} = {number}' for key, number in columns).encode()
        sym = Symbols(native=True, engine_ordered=True, macro_names=set(), system_no_target=False)
        names = PackageNames()
        builtin_conflicts(raw, names)
        sym.header('flags.erh', raw, strict=True)
        sym.resolve_time_macros(names, set(), strict=True)
        for key, number in columns:
            with self.subTest(key=key):
                self.assertEqual(names.declarations[canonical_key(key)], 1)
                self.assertEqual(sym.constant_keys[canonical_key(key.lower())], key)
                cell = expression('cflag:' + key.lower(), sym)
                self.assertEqual(_encode(cell, {}, 'axis'),
                                 {'type': 'Slot', 'bank': 'CFLAG', 'indices': ['TARGET', number]})
        self.assertIsNone(sym.constant('K42C_KIE～教育に「花果子念報」を'))
        sym.private[canonical_key(columns[2][0])] = 1
        self.assertIsNone(sym.constant(columns[2][0].lower()))
        self.assertEqual(expression('CFLAG:K42C_極と通販之２', sym).indices,
                         ('TARGET', Index(Slot('K42C_極と通販之２', (0,)))))

    def test_first_column_not_first_line(self):
        for rows, line in [('3,母乳\n80,母乳', 1), ('80,母乳\n3,母乳', 2)]:
            with self.subTest(line=line):
                sym = Symbols(native=True, engine_ordered=True, macro_names=set(), private={'CHARA': 1})
                sym.table('CSV/Base.csv', rows.encode(), strict=True)
                self.assertEqual(sym.names['BASE', '母乳'], ('CSV/Base.csv', line, 3))
                for bank, owner, axis in [('BASE', 'ARG', 'ARG'), ('MAXBASE', 'ARG', 'ARG'),
                                          ('MAXBASE', 'chara', Index(Slot('CHARA', (0,))))]:
                    cell = expression(f'{bank}:{owner}:母乳', sym)
                    self.assertEqual(cell, Slot(bank, (axis, 3)))
                    self.assertEqual(_encode(cell, {}, 'axis')['indices'][1], 3)
                sym.private['母乳'] = 1
                self.assertEqual(expression('BASE:ARG:母乳', sym).indices, ('ARG', Index(Slot('母乳', (0,)))))

    def test_conflicts_do_not_grant_a_column(self):
        for ordered, declaration in [(False, 'Key２ = 2'), (True, 'Key「Ａ = 2'), (True, 'KeyＡ」 = 2'),
                                     (True, 'Key２ = 9\n#DIM CONST key２ = 8')]:
            with self.subTest(declaration=declaration), self.assertRaises(ValueError):
                Symbols(native=True, engine_ordered=ordered).header(
                    'columns.erh', ('#DIM CONST ' + declaration).encode(), strict=True)
        for ordered, table, rows in [(False, 'Base', b'80,Fog\n3,Fog'), (True, 'Flag', b'80,Fog\n3,Fog'),
                                     (True, 'Base', b'80,Fog\n3,Fog\n3,Rain')]:
            with self.subTest(table=table, ordered=ordered):
                sym = Symbols(native=True, engine_ordered=ordered)
                with self.assertRaises(ValueError):
                    sym.table('CSV/' + table + '.csv', rows, strict=True)
                sym = Symbols(native=True, engine_ordered=ordered)
                sym.table('CSV/' + table + '.csv', rows)
                self.assertNotIn((table.upper(), 'Fog'), sym.names)
