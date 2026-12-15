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


@dataclass
class Symbols:
    # Set only by a caller with an explicit profile. The CLI never reads game configuration.
    system_no_target: bool | None = None
    compati_rand: bool | None = None
    methods: tuple[str, ...] = ()
    private: dict[str, int] = field(default_factory=dict)
    private_parameter: str | None = None  # Exact spelling, scoped to one Unit.
    names: dict[tuple[str, str], Definition] = field(default_factory=dict)
    macros: dict[str, Definition] = field(default_factory=dict)
    reserved: set[str] = field(default_factory=set)
    seen_tables: set[str] = field(default_factory=set)
    headers_known: bool = True

    def header(self, path: str, raw: bytes, *, strict: bool = False) -> None:
        lines = _dependency_lines(path, raw, strict)
        if lines is None:
            self.headers_known = False
            return
        # Do not guess conditional visibility, overrides, parameter macros or user variables.
        simple = not any(line.lstrip().startswith(('[', '{', ';!;', ';#;')) for line in lines)
        for row, line in enumerate(lines, 1):
            code = line.partition(';')[0].strip()
            if strict and (';!;' in line or ';#;' in line or (code and not code.startswith('#'))):
                raise ValueError(f'{path}:{row}: unsupported header')
            if not code.startswith('#'):
                continue
            match = re.fullmatch(r'#DEFINE[ \t]+([^\W\d]\w*)[ \t]+(0|[1-9][0-9]{0,17})', code, re.I)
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
