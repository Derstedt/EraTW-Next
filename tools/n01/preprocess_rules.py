"""Closed native line productions. Only canonical operations reach the host."""
import re


EVENT_PREFIX = {'#PRI': ('event-priority', '优先事件'), '#LATER': ('event-later', '延后事件')}
DEBUG_ACTIONS = frozenset({'FORCEWAIT', 'DEBUGCLEAR', 'CALL'})
INDEXED_DISPLAY = ('indexed-display', '索引显示值')
# Full-width Japanese punctuation is data in a single identifier, not a
# separator or an invitation to invent a replacement function name.
QUOTED_HEAD = re.compile(r'『[^\W\d][\w、]*？』(?=[ \t]*(?:\(|,|$))')
JOIN_DECL = re.compile(r'(?ai:#DIMS?)[ \t]+(?:(?ai:CONST)[ \t]+)?[^\W\d]\w*(?:[ \t]*,[ \t]*\w+)?[ \t]*=')
JOIN_TEXT = re.compile(r"(?ai:CSTR):\w+:\w+[ \t]*'=")
JOIN_EXPRESSION = re.compile(r'(?ai:HTML_PRINT|RETURNF)[ \t]+')
JOIN_FORM_CALL = re.compile(r'(?ai:CALL)[ \t]+[^\W\d]\w*[ \t]*[(,][ \t]*@"')
