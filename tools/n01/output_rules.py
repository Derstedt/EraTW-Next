"""Ordered native output: author spelling, canonical operation and argument layout."""

# Output with existing form/data encodings keeps those encodings. FORMS is
# lowered separately: the host must never parse code from an operand string.
OUTPUT = {
    'PRINTC': ('format-c', 'raw', '原文右栏'),
    'PRINTSINGLEFORM': ('single-format', 'form', '独行插值'),
    'PRINTSD': ('default-string', 'text', '原色字符串'),
    'PRINT_RECT': ('print-rect', 'integer', '显示矩形'),
    'PRINT_SPACE': ('print-space', 'integer', '显示间隔'),
    'BAR': ('print-bar', 'triple', '显示量条'),
    'TOOLTIP_SETDELAY': ('tooltip-delay', 'integer', '提示延迟'),
    'DEBUGCLEAR': ('debug-clear', 'void', '清空调试'),
    'CURRENTREDRAW': ('current-redraw', 'void', '读取重绘'),
    'CUSTOMDRAWLINE': ('literal-bar', 'raw', '原文分隔线'),
}
# Only a bound string method can supply a live second stage. This operation
# grants literal escapes and EOL handling, not expression or lookup rights.
VALUE_FORMAT = {'PRINTFORMS': ('method-display', '方法显示值')}
DISPLAY_OWNERS = frozenset({'ARG', 'MASTER'})
COLOR_QUERIES = frozenset({'GETBGCOLOR'})
SECOND_FORMAT = {'PRINTFORMS': 'format', 'PRINTSINGLEFORMS': 'single-format'}
OUTPUT_DRAFT = {kind: (layout, word) for kind, layout, word in OUTPUT.values() if kind != 'format-c'}
