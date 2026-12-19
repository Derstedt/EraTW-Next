"""Ordered Emuera dollar labels. IF and SELECT arms own no live counter.

Only the current function participates in dollar lookup. Leaving a loop is
legal; direct DO entry is safe because its header installs no counter. A
handler and its success arm are different regions even in the same TRYC.
"""
import re

from .symbols import canonical_key


LOCAL_KINDS = {'local-label': 'local-point', 'local-point': 'local-point',
               'local-goto': 'local-edge', 'local-edge': 'local-edge'}
LOOP_PAIRS = {'next': 'for', 'rend': 'repeat', 'wend': 'while', 'loop': 'do'}
CATCH_STARTS = frozenset({'try-catch-form', 'try-catch-form-args',
                          'try-catch-jump-form', 'try-catch-jump-form-args'})
RESTART_SCOPES = frozenset({'if', 'select', *LOOP_PAIRS.values()})
LOCAL_NAME = re.compile(r'(?:[^\W\d]|＿)[\w＿]*|「[\w＿]+」[\w＿]*')


def local_key(name, symbols):
    if (not isinstance(name, str) or len(name) > 512 or not LOCAL_NAME.fullmatch(name)
            or any(ord(c) > 0xffff or not (c.isalpha() or c.isdecimal() or c in '_＿「」') for c in name)):
        return None
    key = canonical_key(name)
    # The lexer expands macros before ParseLabelLine. Variables, on the other
    # hand, do not occupy the per-parent dictionary of dollar labels.
    if symbols.macro_names is None or key in symbols.macro_names or key in symbols.macros:
        return None
    return key


YIELDS = frozenset({'input-int', 'input-text', 'timed-input', 'timed-int', 'timed-text', 'timed-one-text',
                    'wait', 'timed-wait', 'wait-any-key', 'force-wait', 'default-pause-line'})


def bind_local(ops, symbols, *, numbered, writer):
    points, edges, loops, catches = {}, {}, [], []
    debug = 0
    yielded = False
    condition = 0
    links = {}
    for pc, op in enumerate(ops):
        k = op.kind
        if k in YIELDS and not debug:
            yielded = True
        elif k in ('if', 'if-flag'):
            condition += 1
        elif k == 'end':
            condition -= 1
        elif k in LOOP_PAIRS.values():
            loops.append((k, pc))
        elif k in LOOP_PAIRS:
            if not loops or loops.pop()[0] != LOOP_PAIRS[k]:
                return None
        elif k in CATCH_STARTS:
            catches.append((pc, False))
        elif k == 'catch':
            if not catches or catches[-1][1]:
                return None
            catches[-1] = (pc, True)
        elif k == 'end-catch':
            if not catches or not catches.pop()[1]:
                return None
        elif k == 'debug-if':
            debug += 1
        elif k == 'debug-end':
            debug -= 1
        elif k.startswith('restart-'):
            # Newly admitted loop exits, numbered root retries and borrowed
            # frames require an input/wait site before the retry instruction.
            if catches or debug or (loops or writer or numbered and not condition) and not yielded:
                return None
            links[pc] = 0
        elif k in LOCAL_KINDS:
            key = local_key(op.value, symbols)
            if key is None:
                return None
            if LOCAL_KINDS[k] == 'local-point':
                if debug or key in points:
                    return None
                points[key] = pc, tuple(loops), tuple(catches)
                links[pc] = pc + 1
            else:
                edges[pc] = key, tuple(loops), tuple(catches)
    if loops or catches or debug or condition or len(points) > 100000 or len(edges) > 100000:
        return None
    bound = list(ops)
    for pc, (key, source, region) in edges.items():
        if key not in points:
            return None
        dest, path, handler = points[key]
        # DO is a no-op. Only descend from a strict ancestor; never
        # cross a sibling loop or skip a counted/conditional header.
        descend = (len(path) > len(source) and path[:len(source)] == source
                   and all(kind == 'do' for kind, _ in path[len(source):]))
        if region != handler or (path != source[:len(path)] and not descend):
            return None
        bound[pc] = ops[pc]._replace(value=ops[dest].value)
        links[pc] = dest
    # Reject closed chains of only labels, GOTO and RESTART. Conditions,
    # waits and stateful instructions stay in place and are never simulated.
    done = set()
    for pc in links:
        path = set()
        while pc in links and pc not in done:
            if pc in path:
                return None
            path.add(pc)
            pc = links[pc]
        done.update(path)
    return bound
