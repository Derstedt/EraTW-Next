"""Ordered timed input: time, default, optional display and timeout message."""
from .terms import Invalid, Unsupported, arguments, expression, is_text, render


# Only the waiting forms. Mouse and CanSkip are not part of this protocol.
_SIGNATURES = {
    'TINPUT': ('timed-int', '限时输入整数', 'iiis'),
    'TINPUTS': ('timed-text', '限时输入文本', 'isis'),
    'TONEINPUTS': ('timed-one-text', '限时单次输入文本', 'isis'),
}
TIMED_INPUTS = {key: (kind, word) for key, (kind, word, _) in _SIGNATURES.items()}
_WORDS = dict(TIMED_INPUTS.values())


def parse_timed_input(key, arg, symbols):
    if not (symbols.native and symbols.engine_ordered and key in _SIGNATURES):
        raise Unsupported('timed-input')
    signature = _SIGNATURES[key][2]
    fields = arguments(',' + arg)
    if not 2 <= len(fields) <= len(signature):
        raise Invalid('timed-input')
    values = []
    for field, expected in zip(fields, signature):
        text = expected == 's'
        value = expression(field, symbols, actual=text)
        if is_text(value) != text:
            raise Invalid('timed-input')
        values.append(value)
    return tuple(values)


def render_timed_input(kind, value):
    return _WORDS[kind] + ' ' + ', '.join(map(render, value))
