"""Local-only dependency table: unambiguous constants, never general macro evaluation."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import re
from typing import NamedTuple


class Definition(NamedTuple):
    path: str
    line: int
    number: int


# ConstantData.loadNameCsvsInParallel / GetKeywordDictionary. Only these tables
# have a verified name-column and slot correspondence for this subset.
TABLES = frozenset('ABL EXP TALENT PALAM MARK BASE EQUIP TEQUIP FLAG TFLAG CFLAG TCVAR '
                   'SOURCE EX STAIN CSTR ITEM TRAIN'.split())


def _dependency_lines(path: str, raw: bytes, strict: bool) -> list[str] | None:
    try:
        lines = raw.decode('utf-8-sig').split('\n')
    except UnicodeDecodeError as exc:
        if strict:
            row = raw.count(b'\n', 0, exc.start) + 1
            raise ValueError(f'{path}:{row}: invalid dependency encoding') from None
        return None
    if strict:
        for row, line in enumerate(lines, 1):
            if '\x00' in line or '\r' in line.removesuffix('\r'):
                raise ValueError(f'{path}:{row}: invalid dependency control')
    return lines


# UserDefinedVariableData.Create: one literal initializer, no explicit size,
# implies a one-element immutable integer array. Never evaluate ERH expressions.
_CONSTANT = re.compile(r'#DIM[ \t]+CONST[ \t]+([^\W\d]\w*)[ \t]*=[ \t]*'
                       r'(0|[1-9][0-9]{0,18}|0[xX][0-9a-fA-F]{1,16})')
# Keep ASCII constants in a separate namespace from the pinned instruction
# surface (BuiltInFunctionCode, ff3ce7e). No dependency on a host checkout.
_COMMAND_PREFIXES = frozenset('BITMAP CLEARIMAGELAYER DT FORCE HTML PRINT QUIT RESET SET STRICT TEXT TOOLTIP'.split())


def _header_code(line: str) -> str:
    # LexicalAnalyzer continues past ;!; and, in debug mode, ;#;. Keep these
    # tails visible so neither literal recognizer can match just the prefix.
    code, _, tail = line.partition(';')
    return line if tail.startswith(('!;', '#;')) else code


def _constant_rows(lines: list[str]) -> dict[int, tuple[str, int]]:
    rows = {}
    joined = False
    for row, line in enumerate(lines, 1):
        text = line.strip(' \t\r')
        if ('[[' in text or '\x00' in line or '\r' in line.removesuffix('\r')
                or text.startswith(('[', ';!;', ';#;'))):
            return {}
        if text.startswith(('{', '}')):
            if text != ('}' if joined else '{'):
                return {}
            joined = not joined
        elif not joined and (m := _CONSTANT.fullmatch(_header_code(text).rstrip(' \t'))):
            name = m[1]
            if name.isascii() and ('_' not in name or name.upper().partition('_')[0] in _COMMAND_PREFIXES):
                continue
            if name.startswith('_') or not re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+', name):
                continue
            value = int(m[2], 0)
            if value < 2**63:
                rows[row] = (name, value)
    return {} if joined else rows


# Only Session may grant these names, after inspecting *all* frozen inputs.
BUILTINS = frozenset({'UNICODE', 'GETCOLOR', 'GETSTYLE'})
_DECLARATION = re.compile(r'(?:[@#]|场景[ \t]|私有[ \t]|;[!#];)')
_LABEL = re.compile(r'(?:@|场景[ \t])[ \t]*(\w+)[ \t]*(?=[(,]|$)')


def builtin_conflicts(raw: bytes) -> set[str] | frozenset[str]:
    """Detect shadows before lowering, including declarations in rejected units."""
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return BUILTINS
    if '\x00' in text:
        return BUILTINS
    conflicts = set()
    joined: list[str] | None = None
    # EraStreamReader.ReadEnabledLine: ReadLine handles CR, LF and CRLF. A
    # brace-only block joins physical lines with spaces, not identifier splices.
    for physical in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = physical.strip()
        if not line:
            continue
        if line == '{':
            if joined is not None:
                return BUILTINS
            joined = []
            continue
        if joined is not None:
            if line != '}':
                # Rename precedes joining. A standalone replacement could close
                # the block, but a fixed nonempty suffix precludes a lone '}'.
                if line.startswith('[['):
                    if not joined or ']]' not in line or line.endswith(']]'):
                        return BUILTINS
                elif line.startswith('['):
                    # A disabled region reads directives without joining lines.
                    # Never hide a potentially active declaration across its end.
                    return BUILTINS
                joined.append(line)
                continue
            line = ' '.join(joined)
            joined = None
        if line.startswith(('[[', '}')):
            return BUILTINS
        if not _DECLARATION.match(line) or line.startswith('@"'):
            continue
        code = _header_code(line).strip()
        if '[[' in code:
            return BUILTINS
        # The label defines only its name. Parameter destinations are existing
        # variables and defaults may reference a builtin without shadowing it.
        label = _LABEL.match(code)
        if re.match(r'#DIMS?[ \t]', code, re.ASCII | re.I):
            # One declaration; any joined initializer is a value, not a name.
            code = code.partition('=')[0]
        tokens = (label[1],) if label else re.findall(r'\w+', code)
        for token in tokens:
            conflicts.update(BUILTINS.intersection((token.upper(), token.casefold().upper())))
    return BUILTINS if joined is not None else conflicts


@dataclass
class Symbols:
    # Set only by a caller with an explicit profile. The CLI never reads game configuration.
    system_no_target: bool | None = None
    compati_rand: bool | None = None
    methods: tuple[str, ...] = ()
    private: dict[str, int] = field(default_factory=dict)
    private_parameters: tuple[str, ...] = ()  # Exact spellings, scoped to one Unit.
    builtins: frozenset[str] = frozenset()  # Empty without whole-manifest evidence.
    names: dict[tuple[str, str], Definition] = field(default_factory=dict)
    macros: dict[str, Definition] = field(default_factory=dict)
    constants: dict[str, Definition] = field(default_factory=dict)  # exact spelling
    constant_keys: dict[str, str] = field(default_factory=dict)
    reserved: set[str] = field(default_factory=set)
    seen_tables: set[str] = field(default_factory=set)
    headers_known: bool = True

    def constant(self, token: str) -> int | None:
        if self.headers_known and token in self.constants and token.upper() not in self.private:
            return self.constants[token].number
        return None

    def header(self, path: str, raw: bytes, *, strict: bool = False) -> None:
        lines = _dependency_lines(path, raw, strict)
        if lines is None:
            self.headers_known = False
            return
        literals = _constant_rows(lines)
        # Do not guess conditional visibility, overrides, parameter macros or mutable variables.
        simple = not any(line.lstrip().startswith(('[', '{', ';!;', ';#;')) for line in lines)
        for row, line in enumerate(lines, 1):
            code = _header_code(line).strip()
            if strict and (';!;' in line or ';#;' in line or (code and not code.startswith('#'))):
                raise ValueError(f'{path}:{row}: unsupported header')
            # Any other header use of the same key defeats the single-definition
            # proof, even inside a continuation or an unsupported declaration.
            for token in re.findall(r'\w+', code):
                key = token.casefold().upper()
                previous = self.constant_keys.pop(key, None)
                if previous is not None:
                    del self.constants[previous]
                if row in literals and literals[row][0] == token and key not in self.reserved:
                    if token.casefold() not in self.methods:
                        self.constants[token] = Definition(path, row, literals[row][1])
                        self.constant_keys[key] = token
            if not code.startswith('#'):
                continue
            match = re.fullmatch(r'#DEFINE[ \t]+([^\W\d]\w*)[ \t]+(0|[1-9][0-9]{0,17})', code, re.I)
            if strict and row in literals and literals[row][0] in self.constants:
                self.reserved.add(literals[row][0].upper())
                continue
            if strict and (not match or match[1].upper() in self.reserved):
                raise ValueError(f'{path}:{row}: unsupported or duplicate definition')
            if simple and match:
                key = match[1].upper()
                if key not in self.reserved:
                    self.macros[key] = Definition(path, row, int(match[2]))
                else:
                    self.macros.pop(key, None)
                self.reserved.add(key)
            else:
                for token in re.findall(r'\w+', code.upper()):
                    self.reserved.add(token)
                    self.macros.pop(token, None)

    def table(self, path: str, raw: bytes, *, strict: bool = False) -> None:
        folder, _, filename = path.upper().rpartition('/')
        bank = filename.removesuffix('.CSV')
        known = folder == 'CSV' and bank in TABLES
        if not known and not strict:
            return
        lines = _dependency_lines(path, raw, strict)
        if not known:
            return
        if bank in self.seen_tables:
            if strict:
                raise ValueError(f'{path}:1: ambiguous table')
            self.names = {k: v for k, v in self.names.items() if k[0] != bank}
            return
        self.seen_tables.add(bank)
        if lines is None:
            return
        rows = []
        numbers = Counter()
        labels = Counter()
        for row, line in enumerate(lines, 1):
            line = line.removesuffix('\r').lstrip(' \t')
            if not line or line.startswith(';'):
                if line.startswith((';!;', ';#;')):
                    if strict:
                        raise ValueError(f'{path}:{row}: conditional table')
                    return
                continue
            fields = line.split(',', 2)
            if len(fields) < 2 or not re.fullmatch(r'[0-9]{1,9}', fields[0].strip()):
                if strict:
                    raise ValueError(f'{path}:{row}: malformed table')
                return
            number, label = int(fields[0]), fields[1]
            if strict and (numbers[number] or (label and labels[label])):
                raise ValueError(f'{path}:{row}: ambiguous table entry')
            numbers[number] += 1
            labels[label] += 1
            rows.append((label, Definition(path, row, number)))
        for label, definition in rows:
            if numbers[definition.number] == labels[label] == 1 and re.fullmatch(r'[^\W\d]\w*', label):
                self.names[bank, label] = definition
