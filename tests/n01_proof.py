"""Independent checks for N01 synthetic declarations and registration order."""
import hashlib
import json
import re
from collections import Counter, defaultdict

BASE_FIELDS = {'name', 'kind', 'size', 'second', 'chara', 'save', 'source', 'line'}


STR_RX = '"(?:\\\\.|[^"\\\\])*"'


def require(v):
    if not v:
        raise ValueError('gate')


def encode(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def h(b):
    return hashlib.sha256(b).hexdigest()


def digest(obj):
    return h(encode(obj))


def row_semantics(d):
    require(type(d) is dict and BASE_FIELDS <= d.keys() <= BASE_FIELDS | {'global_save', 'initial', 'const_values', 'initial_strings', 'const_strings', 'third'})
    name = d['name']
    size = d['size']
    second = d['second']
    kind = d['kind']
    require(type(name) is str and 1 <= len(name) <= 512 and re.fullmatch('[^\\W\\d]\\w*', name))
    require(name.casefold() == name.lower() and name.upper() not in 'CONST REF OUT STATIC DYNAMIC GLOBAL SAVEDATA CHARADATA'.split())
    require(type(d['source']) is int and d['source'] >= 0 and (type(d['line']) is int) and (d['line'] > 0))
    require(kind in ('str', 'int') and type(d['save']) is bool and (type(d['chara']) is bool))
    require(type(size) is int and size > 0)
    if 'global_save' in d:
        require(d['global_save'] is True and (d['save'] or size == 1) and (not d['chara']) and (kind == 'int') and (second is None))
    if 'initial' in d:
        require(kind == 'int' and second is None and (not d['chara']) and ('global_save' not in d))
        if type(d['initial']) in (list, tuple):
            require(not d['save'] and 1 < size == len(d['initial']) <= 65536)
            require(all((type(v) is int and 0 <= v < 2 ** 63 for v in d['initial'])))
        else:
            require(size == 1 and type(d['initial']) is int and (0 <= d['initial'] < 2 ** 63))
    if second is not None:
        require(type(second) is int and 0 < second <= (1000000 if 'third' in d else 65536) and (size * second <= 8000000))
        require(not d['chara'] and (not d.keys() & {'initial', 'const_values', 'global_save'}))
    if 'third' in d:
        third = d['third']
        require(d.keys() == BASE_FIELDS | {'third'} and kind == 'int' and (not d['save']) and (not d['chara']))
        require(type(third) is int and 0 < third <= 1000000 and (second is not None) and (size * second * third <= 1000000))
        second = (second, third)
    values = None
    if 'const_values' in d:
        values = d['const_values']
        require(type(values) in (list, tuple) and len(values) == size <= 1000000)
        require(kind == 'int' and second is None and (not d['chara']) and (not d['save']))
        require('initial' not in d and 'global_save' not in d and (not name.startswith('_')))
        require(re.fullmatch('[A-Za-z0-9_\\u3040-\\u30ff\\u3400-\\u9fff]+', name))
        require(all((type(n) is int and abs(n) < 2 ** 63 for n in values)))
        values = tuple(values)
    else:
        require(size <= (1000000 if 'third' in d or (d['chara'] and kind == 'int') else 65536))
        require(all((ord(c) <= 65535 and (c.isalpha() or c.isdecimal() or c == '_') for c in name)))
    initial = d.get('initial')
    if type(initial) is list:
        initial = tuple(initial)
    if 'initial_strings' in d or 'const_strings' in d:
        require(kind == 'str' and second is None and (not d['save']) and (not d['chara']))
        require(len(d.keys() - BASE_FIELDS) == 1)
        field = 'const_strings' if 'const_strings' in d else 'initial_strings'
        items = d[field]
        require(type(items) in (list, tuple) and 1 <= len(items) <= size)
        require(field != 'const_strings' or len(items) == size)
        require(all((type(v) is str and '\x00' not in v and ('\r' not in v) for v in items)))
        initial = (field, tuple(items))
    return (name, kind, size, second, d['save'], d['chara'], d.get('global_save', False), initial, values)


def clean_line(l):
    return re.sub(STR_RX + '|;.*', lambda m: m[0] if m[0].startswith('"') else '', l).strip()


def scalar_expr(text, constants):
    tokens = re.findall('\\w+|\\+\\+|--|[^ \\t]', text)
    require(0 < len(tokens) <= 128)
    pos = 0

    def bounded(x):
        require(type(x) is int and abs(x) < 2 ** 63)
        return x

    def take():
        nonlocal pos
        require(pos < len(tokens))
        pos += 1
        return tokens[pos - 1]

    def expr(level):
        token = take()
        if token == '(':
            left = expr(0)
            require(take() == ')')
        elif token in ('+', '-'):
            left = bounded((1 if token == '+' else -1) * expr(3))
        elif re.fullmatch('0|[1-9][0-9]{0,18}', token):
            left = bounded(int(token))
        elif re.fullmatch('1[pP](?:0|[1-9][0-9]?)', token):
            exponent = int(token[2:])
            require(exponent <= 62)
            left = bounded(2 ** exponent)
        else:
            require(re.fullmatch('[^\\W\\d]\\w*', token) and token in constants)
            left = bounded(constants[token].number)
        while pos < len(tokens):
            rank = {'+': 1, '-': 1, '*': 2}.get(tokens[pos], -1)
            if rank < level:
                break
            op = take()
            right = expr(rank + 1)
            left = bounded(left + right if op == '+' else left - right if op == '-' else left * right)
        return left
    result = expr(0)
    require(pos == len(tokens))
    return result


def text_extent(key, constants, shared):
    require(isinstance(key, str) and key.isidentifier() and (shared is not None))
    from tools.n01.symbols import canonical_key
    folded = canonical_key(key)
    matches = [(table, k) for table in (constants, shared) for k in table if canonical_key(k) == folded]
    require(len(matches) == 1)
    key = matches[0][1]
    if matches[0][0] is constants:
        value = constants[key].number
    else:
        row = row_semantics(shared[key].wire())
        require(row[0] == key and row[1] == 'int' and row[-1])
        value = row[-1][0]
    require(type(value) is int and 1 <= value <= 65536)
    return value


def brace_const(lines, start):

    def code(line):
        require(not any((k in line for k in (';!;', ';#;', '\x00'))))
        return line.partition(';')[0].strip(' \t\u3000\r')
    require(code(lines[start]) == '{')
    parts = []
    for n in range(start + 1, len(lines)):
        part = code(lines[n])
        if part == '}':
            require(parts and re.match('#DIM[ \\t]+CONST[ \\t]+', parts[0]))
            return (' '.join(parts), n - start + 1)
        if not part:
            continue
        require('{' not in part and '}' not in part and (not parts or not part.startswith(('#', '@'))))
        parts.append(part)
    raise ValueError('incomplete block')


def source_declaration(lines, d, constants, shared=None):
    i = d['line'] - 1
    require(0 <= i < len(lines))
    code = lines[i]
    if clean_line(code) == '{':
        if 'initial_strings' in d or 'const_strings' in d:
            require(code.strip(' \t\r') == '{')
            end = next((j for j in range(i + 1, len(lines)) if lines[j].strip(' \t\r') == '}'), None)
            require(end is not None)
            code = ' '.join((part.removesuffix('\r') for part in lines[i + 1:end]))
            require(';' not in re.sub(STR_RX, '', code))
        else:
            require('const_values' in d)
            code, _ = brace_const(lines, i)
    declared_line(code, d, constants, shared)


def declared_line(line, d, constants, shared=None):
    expected_row = row_semantics(d)
    require(';!;' not in line and ';#;' not in line and ('\x00' not in line))
    code = re.sub(STR_RX + '|;.*', lambda m: '' if m[0].startswith(';') else m[0], line).strip(' \t\u3000\r')
    head = re.match('(?ai:#DIMS?\\b(?:[ \\t\\u3000]+(?:SAVEDATA|CHARADATA|GLOBAL|CONST)\\b)*)[ \\t\\u3000]+', code)
    require(head)
    code = ' '.join(head[0].upper().split()) + ' ' + code[head.end():]
    name = re.escape(d['name'])
    if 'third' in d:
        m = re.fullmatch('#DIM[ \\t]+' + name + 3 * '[ \\t]*,[ \\t]*([1-9][0-9]{0,6})', code)
        require(m and tuple(map(int, m.groups())) == (d['size'], d['second'], d['third']))
        return
    if 'initial_strings' in d or 'const_strings' in d:
        literal = ('@?' if 'const_strings' in d else '') + STR_RX
        m = re.fullmatch('#DIMS[ \\t]+(?:(CONST)[ \\t]+)?' + name + '(?:[ \\t]*,[ \\t]*([1-9][0-9]{0,6}))?[ \\t]*=[ \\t]*(' + literal + '(?:[ \\t]*[,+][ \\t]*' + literal + ')*)', code)
        require(m and bool(m[1]) == ('const_strings' in d))
        escapes = {'s': ' ', 'S': '\u3000', 't': '\t', 'n': '\n', 'e': '\\e'}
        items = ['']
        for token in re.findall(literal + '|[,+]', m[3]):
            if token.startswith('@'):
                field = re.fullmatch('@"%[ \\t]*(?ai:UNICODE)[ \\t]*\\([ \\t]*(0[xX][0-9a-fA-F]{1,4})[ \\t]*\\)[ \\t]*%"', token)
                require(field and chr(int(field[1], 16)).isprintable())
                items[-1] += chr(int(field[1], 16))
                continue
            if token == ',':
                items.append('')
            elif token != '+':
                items[-1] += re.sub('\\\\(.)', lambda k: escapes.get(k[1], k[1]), token[1:-1])
        require((int(m[2]) if m[2] else len(items)) == d['size'] and tuple(items) == expected_row[7][1])
        return
    if 'const_values' in d:
        m = re.fullmatch('#DIM[ \\t]+CONST[ \\t]+' + name + '[ \\t]*(?:,[ \\t]*([\\w()+* \\t-]+))?=[ \\t]*([\\w(),+* \\t-]+)', code)
        require(m and (',' in m[2] or (m[1] and re.fullmatch('-?[0-9]{1,19}', m[2]))))
        count = m[2].count(',') + 1
        require(count == d['size'])
        if m[1] is not None:
            require(scalar_expr(m[1], constants) == count)
        require(tuple((scalar_expr(v, constants) for v in m[2].split(','))) == expected_row[-1])
        return
    if type(d.get('initial')) in (tuple, list):
        match = re.fullmatch('#DIM[ \\t]+' + name + '[ \\t]*=[ \\t]*(.+)', code)
        require(match)
        cells = [v.strip(' \t') for v in match[1].split(',')]
        require(all((re.fullmatch('0[xX][0-9a-fA-F]{1,16}|0|[1-9][0-9]{0,18}', v) for v in cells)))
        require(tuple((int(v, 16 if v.lower().startswith('0x') else 10) for v in cells)) == expected_row[7])
        return
    symbolic = re.fullmatch('#DIMS[ \\t]+(?:CHARADATA[ \\t]+SAVEDATA|SAVEDATA[ \\t]+CHARADATA)[ \\t]+' + name + '[ \\t]*,[ \\t]*([^\\W\\d]\\w*)', code)
    if symbolic:
        require(expected_row == (d['name'], 'str', text_extent(symbolic[1], constants, shared), None, True, True, False, None, None))
        return
    pat = '#(DIMS?)[ \\t]+(?:(CHARADATA(?:[ \\t]+SAVEDATA)?|SAVEDATA(?:[ \\t]+(?:CHARADATA|GLOBAL))?|GLOBAL(?:[ \\t]+SAVEDATA)?)[ \\t]+)?' + name
    axis = '[ \\t]*,[ \\t]*([1-9][0-9]{0,6}|[^\\W\\d]\\w*)'
    m = re.fullmatch(pat + '(?:' + axis + '(?:' + axis + ')?)?(?:[ \\t]*=[ \\t]*(0|[1-9][0-9]{0,18}))?', code)
    require(m is not None and (not (m[3] and m[5])))
    mods = (m[2] or '').split()

    def extent(word):
        return int(word) if word.isdecimal() else text_extent(word, constants, shared)
    actual = (d['name'], 'str' if m[1] == 'DIMS' else 'int', extent(m[3]) if m[3] else 1, extent(m[4]) if m[4] else None, 'SAVEDATA' in mods, 'CHARADATA' in mods, 'GLOBAL' in mods, int(m[5]) if m[5] else None, None)
    require(actual == expected_row)


def readback(scope, decl):
    row = row_semantics(decl.wire())
    values = decl.const_values
    require(values is None or type(values) is tuple)
    require(scope.readonly_integer(decl.name) is (values is not None or decl.const_strings is not None))
    return row


def require_draft_protocol(resolve):
    from inspect import signature, Parameter
    sig = signature(resolve)
    flag = sig.parameters.get('draft_header')
    require(flag is not None and flag.kind in (Parameter.KEYWORD_ONLY, Parameter.POSITIONAL_OR_KEYWORD) and (flag.default is False))
    sig.bind(None, strict=True, draft_header=True)


def header_fault(pending, expected_rows, actual):
    fields = ('identity', 'kind', 'size', 'second', 'save', 'chara', 'global-save', 'initial', 'vector')

    def shape(row):
        return 'const-vector' if row[-1] is not None else 'character-text' if row[1] == 'str' and row[5] else row[1]
    left = {r[0]: r for r in expected_rows}
    right = {r[0]: r for r in actual}
    unique = len(left) == len(expected_rows) and len(right) == len(actual)
    counts = Counter()
    first = None
    for index, (a, b) in enumerate(zip(expected_rows, actual), 1):
        if a != b:
            if first is None:
                first = dict(ordinal=index, expected=shape(a), actual=shape(b), fields=[k for k, x, y in zip(fields, a, b) if x != y])
            counts['differentPositions'] += 1
    if len(expected_rows) != len(actual) and first is None:
        first = dict(ordinal=min(len(actual), len(expected_rows)) + 1, fields=['missing-row' if len(actual) < len(expected_rows) else 'extra-row'])
    if unique:
        for key, a in left.items():
            if key not in right:
                continue
            b = right[key]
            if a != b:
                counts['changedByName'] += 1
                counts.update((k for k, x, y in zip(fields, a, b) if x != y))
    sameKeys = left.keys() == right.keys()
    sameContent = left == right if unique else None
    return dict(complete=False, release=False, remainingVectors=len(pending), expectedCount=len(expected_rows), actualCount=len(actual), exactOrdered=actual == expected_rows, firstDifference=first, unique=unique, missing=len(left.keys() - right.keys()), added=len(right.keys() - left.keys()), sameContentByName=sameContent, nameOrderSame=[x[0] for x in expected_rows] == [x[0] for x in actual], reorderOnly=bool(not pending and unique and sameKeys and sameContent and (actual != expected_rows)), differences=counts)


def draft_header_diagnostic(header_blob, expected_rows):
    try:
        from tools.n01.symbols import Symbols
        from tools.n01.batch import _resolve_const_vectors
        require_draft_protocol(_resolve_const_vectors)
        parsed = Symbols(native=True, macro_names=set())
        parsed.header('shared.erh', header_blob, strict=True)
        require(parsed.headers_known and parsed.macro_names == set() and (not parsed.constants))
        _resolve_const_vectors(parsed, strict=True, draft_header=True)
        actual = [readback(parsed, v) for v in parsed.shared.values()]
    except Exception as exc:
        return dict(status='error', error=type(exc).__name__)
    if parsed.const_vectors or actual != expected_rows:
        return dict(status='different', **header_fault(parsed.const_vectors, expected_rows, actual))
    return dict(status='exact', actualCount=len(actual))


def header_proof(declared, materials, names, header_blob, scope):
    cache = {}
    expected_rows = []
    seen = set()
    for item in declared:
        row = row_semantics(item)
        i = item['source']
        key = (i, item['line'])
        require(key not in seen and i < len(names) and names[i].lower().endswith('.erh'))
        seen.add(key)
        if i not in cache:
            cache[i] = materials[names[i]].decode('utf-8-sig').split('\n')
        source_declaration(cache[i], item, scope.constants, scope.shared)
        require(type(item.get('const_values')) in (tuple, type(None)))
        expected_rows.append(row)
    require([v.wire() for v in scope.shared.values()] == declared)
    require([readback(scope, v) for v in scope.shared.values()] == expected_rows)
    return dict(confirmed=len(expected_rows), digest=h(header_blob), declarations=digest(declared), draftHeader=draft_header_diagnostic(header_blob, expected_rows))


def verify_header_proof(proof, declared, header_blob):
    require(type(proof['confirmed']) is int and proof['confirmed'] == len(declared))
    require(proof['digest'] == h(header_blob) and proof['declarations'] == digest(declared))
    if 'draftHeader' in proof:
        require(type(proof['draftHeader']) is dict and proof.keys() == {'confirmed', 'digest', 'declarations', 'draftHeader'})
    else:
        require(proof.keys() == {'confirmed', 'digest', 'declarations', 'roundtrip'} and type(proof['roundtrip']) is int)


def check_engine_order(files, scripts):
    require(type(files) is list and all((type(i) is int for i in files)))
    require(len(files) == len(scripts) and set(files) == set(scripts))


def registration_proof(result, names, directory):
    ids = {name: i for i, name in enumerate(names) if name.lower().endswith('.erb')}

    def visit(folder):
        children = list(folder.iterdir())
        for child in children:
            if child.is_dir():
                yield from visit(child)
        for child in children:
            if child.suffix.lower() == '.erb' and child.is_file():
                yield ids[child.relative_to(directory).as_posix()]
    order = [ids[path] for path in result.engine_order]
    check_engine_order(order, ids.values())
    require(order == list(visit(directory)))
    groups = defaultdict(list)
    for i in order:
        for j, unit in enumerate(result.files[names[i]]):
            if unit.name in result.ordered_labels:
                require(unit.source_name and unit.source_name.casefold() == unit.name and (unit.source_name.upper() == unit.name.upper()))
                group = groups[unit.name]
                if unit.method:
                    require(unit.returns == 'str' and all((p.default is not None for p in unit.params)))
                if group:
                    src, slot, _ = group[0]
                    first = result.files[names[src]][slot]
                    require(bool(first.method) == bool(unit.method))
                    if unit.method:
                        require(first.source_name == unit.source_name)
                group.append([i, j, unit.header.line])
    require(set(groups) == result.ordered_labels and all((len(v) > 1 for v in groups.values())))
    return dict(files=order, groups=sorted(groups.values()))
