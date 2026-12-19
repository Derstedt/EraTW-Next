"""Ordered native actions. No path, expression or command text crosses the wire."""
import re

from .symbols import canonical_key
from .terms import (Builtin, Invalid, Literal, Slot, Store, Unsupported, _builtin,
                    _index_shadowed, arguments, direct_int_cell, expression, is_text, render)


# i: integer, s: text, p: restricted character-file stem. These are the
# observed single-character operations, not the host's variadic extensions.
_SIGNATURES = {
    'GCLEAR': ('graphics-clear', '清填图像', 'ii'),
    'SPRITEANIMECREATE': ('sprite-anime-create', '创建动画精灵', 'sii'),
    'SPRITEANIMEADDFRAME': ('sprite-anime-add-frame', '追加精灵帧', 'siiiiiiii'),
    'HTML_TAGSPLIT': ('html-tag-split', '拆分网页标签', 'ss'),
    'SWAPCHARA': ('swap-characters', '交换角色', 'ii'),
    'SAVETEXT': ('save-text-index', '按编号保存文本', 'si'),
    'CHKCHARADATA': ('check-character', '检查角色存档', 's'),
    'CHKDATA': ('check-save', '检查存档状态', 'i'),
    'DELDATA': ('delete-save', '删除编号存档', 'i'),
    'RESETDATA': ('reset-data', '重置游戏数据', ''),
    'SETCOLORBYNAME': ('foreground', '命名字色', 'color'),
    'ADDCOPYCHARA': ('add-copy-character', '添加角色副本', 'i'),
    'PICKUPCHARA': ('pick-up-character', '保留角色', 'i'),
    'INITRAND': ('init-rand', '恢复随机状态', ''),
    'DOTRAIN': ('do-train', '执行训练', 'i'),
    'SAVEGAME': ('save-scene', '打开存档画面', ''),
    'LOADGAME': ('load-scene', '打开读档画面', ''),
    'SAVEGLOBAL': ('save-global', '保存全局数据', ''),
    'LOADGLOBAL': ('load-global', '读取全局数据', ''),
    'SAVENOS': ('save-count', '读取存档数量', 'i'),
    'LOADDATA': ('load-live', '按编号读档', 'i'),
    'SAVEDATA': ('save-live', '写入存档', 'is'),
    'SAVECHARA': ('save-character', '保存角色', 'psi'),
    'LOADCHARA': ('load-character', '载入角色', 'p'),
    'LOADTEXT': ('load-text-index', '按编号读取文本', 'i'),
    'FINDCHARA': ('store', '查找角色', 'ss'),
    'STRFIND': ('store', '查找文本', 'ss'),
    'CHKFONT': ('store', '检查字体', 's'),
}
CORE_ACTIONS = {key: (kind, word) for key, (kind, word, _) in _SIGNATURES.items()}
_WORDS = {kind: word for kind, word in CORE_ACTIONS.values() if kind not in ('store', 'foreground')}
_NAMED_RGB = {'YELLOW': 0xFFFF00, 'RED': 0xFF0000, 'PINK': 0xFFC0CB, 'GOLD': 0xFFD700}
CORE_KINDS = frozenset(_WORDS)
FORM_COMMANDS = {'PUTFORM': ('save-description', '追加存档说明'),
                 'STRLENFORMU': ('unicode-form-length', '插值字符数')}
FORM_WORDS = dict(FORM_COMMANDS.values())


def _character_stem(value):
    return (isinstance(value, Literal) and re.fullmatch(r'[A-Za-z0-9_-]+', value.text)
            or isinstance(value, Builtin) and value.name == 'TOSTR' and len(value.args) == 1)


def parse_core_action(key, arg, symbols):
    key = canonical_key(key)
    if not (symbols.native and symbols.engine_ordered and key in _SIGNATURES):
        raise Unsupported('core-action')
    kind, _, signature = _SIGNATURES[key]
    if _index_shadowed(key, symbols):
        raise Unsupported('builtin-shadow')
    if signature == 'color':
        rgb = _NAMED_RGB.get(canonical_key(arg.strip(' \t')))
        if rgb is None:
            raise Unsupported('color-name')
        return kind, rgb
    fields = arguments(',' + arg) if arg.strip(' \t') else ()
    if key == 'HTML_TAGSPLIT':
        # The host writes the array itself, not a string expression or computed index.
        if len(fields) == 1:
            fields += ('RESULTS',)
        if len(fields) == 2:
            bank = canonical_key(fields[1])
            if bank not in ('LOCALS', 'RESULTS') or _index_shadowed(bank, symbols):
                raise Invalid('html-split-destination')
    if key == 'SAVENOS' and not fields:
        # SP_GETINT defaults to the system RESULT cell, not a new variable.
        if _index_shadowed('RESULT', symbols):
            raise Unsupported('builtin-shadow')
        return kind, (Slot('RESULT', (0,)),)
    if len(fields) != len(signature):
        raise Invalid('arity')
    if not fields:
        return kind, None
    if key == 'LOADDATA' and re.fullmatch('[0-9]', fields[0]):
        return 'load', int(fields[0])  # Keep the original single-digit packet.
    if key == 'SAVEDATA' and re.fullmatch('0[0-9]', fields[0]):
        fields = (fields[0][1:], fields[1])
    values = tuple(expression(field, symbols, actual=t != 'i') for field, t in zip(fields, signature))
    for value, t in zip(values, signature):
        if is_text(value) != (t != 'i'):
            raise Invalid('core-action-type')
        if t == 'p' and not _character_stem(value):
            raise Unsupported('character-file-name')
    if key == 'DELDATA':
        cell, = values
        if not (direct_int_cell(cell, symbols) and cell.indices == (0,)
                and type(symbols.private.get(canonical_key(cell.bank))) is int
                and not symbols.readonly_integer(cell.bank)):
            raise Invalid('delete-slot')
    if key in ('SAVENOS', 'LOADDATA'):
        cell, = values
        if not direct_int_cell(cell, symbols):
            raise Invalid('load-slot' if key == 'LOADDATA' else 'destination')
        if key == 'SAVENOS' and symbols.readonly_integer(cell.bank):
            raise Invalid('const-write')
    if kind == 'store':
        if key not in symbols.builtins or _index_shadowed('RESULT', symbols):
            raise Unsupported('builtin-shadow')
        if key == 'FINDCHARA' and not (isinstance(values[0], Slot) and values[0].bank == 'CALLNAME'):
            raise Unsupported('character-search')
        return kind, Store(Slot('RESULT', (0,)), _builtin(key, values, symbols))
    if key == 'CHKCHARADATA' and not (isinstance(values[0], Slot) and values[0].bank == 'RESULTS'):
        raise Unsupported('character-file-name')
    if key == 'SAVEDATA':
        slot, note = values
        if isinstance(note, Literal):
            if '\n' in note.text or '\r' in note.text:
                raise Invalid('save-operands')
            if type(slot) is int and 0 <= slot <= 9:
                return 'save', (slot, note.text)
    if key == 'SAVECHARA':
        actor = values[2]
        if not (isinstance(actor, Slot) or type(actor) is int and 0 <= actor <= 2147483647):
            raise Unsupported('character-save-index')
    return kind, values


def render_core_action(kind, value):
    if kind == 'html-tag-split':
        source, dest = value
        return _WORDS[kind] + ' ' + render(source) + (', LOCALS' if dest.bank == 'LOCALS' else '')
    return _WORDS[kind] + (' ' + ', '.join(map(render, value)) if value is not None else '')
