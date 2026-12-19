"""Local-only dependency table: unambiguous constants, never general macro evaluation."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
import re
import unicodedata
from typing import NamedTuple

from .builtin_rules import LIVE_BUILTINS, ORDERED_BUILTINS
from .symbol_rules import (CHARACTER_ALIASES, CONST_QUOTE_PAIRS, FIRST_INDEX_TABLES,
                           FULLWIDTH_WORD_CLASSES, GLOBAL_FLAGS, MODIFIER_ORDER, NAMED_EXTENTS, VECTOR_LITERAL)


def canonical_key(name: str) -> str:
    """Compare identifier tokens only. Never expand one source character into several."""
    folded = name.casefold().upper()
    if len(folded) == len(name):
        return folded
    return ''.join(key if len(key := char.casefold().upper()) == 1 else char for char in name)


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


# LexicalAnalyzer.ReadSingleIdentifier (ff3ce7e): punctuation outside the
# delimiter set belongs to the whole token, even for rejected declarations.
_IDENTIFIER = re.compile(r'''[^ \t\u3000+*/%=!<>|&^~?#)\}\],:({\[$\\'"@.;-]+''')


# UserDefinedVariableData.Create: one literal initializer, no explicit size,
# implies a one-element immutable integer array. Never evaluate ERH expressions.
_CONSTANT = re.compile(r'#DIM[ \t]+CONST[ \t]+([^\W\d]\w*)[ \t]*=[ \t]*'
                       r'(0|-?[1-9][0-9]{0,18}|0[xX][0-9a-fA-F]{1,16}|1[pP](?:[0-9]|[1-5][0-9]|6[0-2]))')
# Keep ASCII constants in a separate namespace from the pinned instruction
# surface (BuiltInFunctionCode, ff3ce7e). No dependency on a host checkout.
_COMMAND_PREFIXES = frozenset('BITMAP CLEARIMAGELAYER DT FORCE HTML PRINT QUIT RESET SET STRICT TEXT TOOLTIP'.split())


def _header_code(line: str) -> str:
    # LexicalAnalyzer continues past ;!; and, in debug mode, ;#;. Keep these
    # tails visible so neither literal recognizer can match just the prefix.
    if ';' in line and '"' in line and re.match(r'#DIMS[ \t\u3000]', line.lstrip(), re.I | re.ASCII):
        # A semicolon inside a literal is data, not an end-of-declaration.
        from .terms import _STRING
        for match in re.finditer(_STRING.pattern + r'|[";]', line):
            if match[0] == '"':
                return line
            if match[0] == ';':
                return line if line.startswith((';!;', ';#;'), match.start()) else line[:match.start()]
        return line
    code, _, tail = line.partition(';')
    return line if tail.startswith(('!;', '#;')) else code


_ALIAS = re.compile(r'#DIM[ \t]+CONST[ \t]+([^\W\d]\w*)[ \t]*=[ \t]*([^\W\d]\w*)')


# Only native decimal literals may extend the normal spelling with the
# approved symbol classes below. No normalization, aliases or expressions.
_SYMBOL_DECIMAL = re.compile(r'#DIM[ \t]+CONST[ \t]+(' + _IDENTIFIER.pattern + r')[ \t]*=[ \t]*(0|[1-9][0-9]{0,18})')


def _symbol_name(name: str, *, ordered: bool = False) -> bool:
    if len(name) > 512 or name[0].isdigit():
        return False
    # Full-width colon is not an axis separator. Keep both words exact,
    # including BMP letters/digits outside the original CJK ranges.
    if name.count('：') == 1:
        words = name.split('：')
        if all(w and all(ord(c) <= 0xffff and (c.isalpha() or c.isdecimal() or c == '_')
                         for c in w) for w in words) and name.lower() == name.casefold():
            return True
    if name.startswith('_'):
        return False
    if '（' in name or '）' in name:
        if name.count('（') != 1 or name.count('）') != 1:
            return False
        where = name.index('（')
        if where == 0 or not name.endswith('）'):
            return False
        head, inside = name[:where], name[where + 1:-1]
        if not inside:
            return False
        allowed = r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]'
        def word_ok(part: str) -> bool:
            return bool(part) and all(re.fullmatch(allowed, ch) and (ch.isalnum() or ch == '_')
                                      for ch in part)
        head_words = head.split('：')
        if not 1 <= len(head_words) <= 2 or any(not word_ok(part) for part in head_words):
            return False
        return word_ok(inside)
    symbol = False
    quote_end = -1
    for i, ch in enumerate(name):
        # ff3ce7e ReadSingleIdentifier: U+200B is part of the exact token, not
        # whitespace. Accept it only inside a word; never strip it or allow all Cf.
        if ch == '\u200b':
            if not (0 < i < len(name) - 1 and name[i-1].isalnum() and name[i+1].isalnum()):
                return False
            symbol = True
        elif ordered and ch in CONST_QUOTE_PAIRS:
            if i <= quote_end:
                return False
            quote_end = name.find(CONST_QUOTE_PAIRS[ch], i + 1)
            if quote_end <= i + 1:
                return False
            symbol = True
        elif i == quote_end:
            continue
        elif (ordered and not ch.isascii() and (bounds := FULLWIDTH_WORD_CLASSES.get(unicodedata.category(ch)))
              and bounds[0] <= ch <= bounds[1]):
            symbol = True
        elif not ch.isascii() and unicodedata.category(ch) in ('Po', 'Sm'):
            symbol = True
        elif not re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]', ch) or not ch.isalnum() and ch != '_':
            return False
    return symbol


def _header_tokens(code: str) -> str:
    """Normalize grammar tokens, never the declared spelling or quoted payload."""
    head = _DECL_HEAD.match(code)
    if not head:
        return code
    kind = canonical_key(head[1])
    rest = code[head.end():]
    flags = []
    if kind in ('#DIM', '#DIMS'):
        while (word := _IDENTIFIER.match(rest)) and canonical_key(word[0]) in _MODIFIERS:
            flags.append(canonical_key(word[0]))
            rest = rest[word.end():].lstrip(' \t\u3000')
    flags = MODIFIER_ORDER.get(tuple(flags), tuple(flags))
    if kind == '#DIM' and flags == ('CONST',):
        # A single trailing separator terminates a literal initializer. Never
        # erase interior holes, an actual expression or a second separator.
        scalar = re.fullmatch(r'([^\W\d]\w{0,511})[ \t]*=[ \t]*(-?[0-9]{1,19})[ \t]*,?', rest)
        if scalar:
            rest = f'{scalar[1]} = {int(scalar[2], 10)}'
    return ' '.join((kind, *flags, rest))


_UNICODE_DEFAULT = re.compile(r'@"%[ \t]*(?ai:UNICODE)[ \t]*\([ \t]*0[xX]([0-9A-Fa-f]{1,4})[ \t]*\)[ \t]*%"')


def _text_defaults(values: str, *, unicode_literal=False) -> tuple[str, ...]:
    # Only complete literals; a constant UNICODE field requires package authorization.
    from .terms import _STRING, _unquote
    items = []
    gap = re.compile(r'[ \t]*([,+])[ \t]*')
    pos = 0
    append = False
    while True:
        token = _STRING.match(values, pos)
        if token:
            text = _unquote(token[0])
        elif unicode_literal and (token := _UNICODE_DEFAULT.match(values, pos)):
            text = chr(int(token[1], 16))
            if not text.isprintable():
                return ()
        else:
            return ()
        if append:
            items[-1] += text
        else:
            items.append(text)
        if token.end() == len(values):
            return tuple(items)
        separator = gap.match(values, token.end())
        if not separator:
            return ()
        append = separator[1] == '+'
        pos = separator.end()


def _constant_rows(lines: list[str], *, native: bool = False,
                   ordered: bool = False) -> dict[int, tuple[str, int | str]]:
    rows = {}
    joined = False
    for row, line in enumerate(lines, 1):
        text = line.strip(' \t\r')
        if ('[[' in text or '\x00' in line or '\r' in line.removesuffix('\r')
                or text.startswith(('[', ';!;', ';#;'))):
            return {}
        if native and not joined and text.startswith('#'):
            text = _header_tokens(_header_code(text).rstrip(' \t'))
        if text.startswith(('{', '}')):
            if text != ('}' if joined else '{'):
                return {}
            joined = not joined
        elif not joined and native and (alias := _ALIAS.fullmatch(_header_code(text).rstrip(' \t'))):
            if all(len(word) <= 512 and not word.startswith('_') and
                   re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+', word) for word in alias.groups()):
                rows[row] = (alias[1], alias[2])
        elif not joined and (m := _CONSTANT.fullmatch(_header_code(text).rstrip(' \t'))):
            name = m[1]
            power = m[2][1:2] in ('p', 'P')
            if (power or m[2].startswith('-')) and not native:
                continue
            if not native and name.isascii() and ('_' not in name or name.upper().partition('_')[0] in _COMMAND_PREFIXES):
                continue
            if not native and name.startswith('_'):
                continue
            if not re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+', name) and not (
                    native and ordered and m[2].isdecimal() and _symbol_name(name, ordered=True)):
                continue
            # ff3ce7e uses binary floating-point exponentiation. Powers of
            # two through 2**62 are exact; do not generalize this to arbitrary p.
            value = 1 << int(m[2][2:]) if power else int(m[2], 0)
            # The host reads the magnitude before applying a unary sign.
            if abs(value) < 2**63:
                rows[row] = (name, value)
        elif not joined and native and (m := _SYMBOL_DECIMAL.fullmatch(_header_code(text).rstrip(' \t'))):
            if _symbol_name(m[1], ordered=ordered) and int(m[2]) < 2**63:
                rows[row] = (m[1], int(m[2]))
    return {} if joined else rows


# ff3ce7e: union of Creator.cs methodList keys and BuiltInFunctionCode.cs enum.
# Do not infer availability from a selected legacy dialect or a local checkout.
HOST_FUNCTIONS = frozenset('''
ABS ACOS ADDCHARA ADDCOPYCHARA ADDDEFCHARA ADDSPCHARA ADDVOIDCHARA ALIGNMENT ALLSAMES ARGLEN ARRAYCOPY
ARRAYMSORT ARRAYMSORTEX ARRAYREMOVE ARRAYSHIFT ARRAYSORT ASIN ASSERT ATAN AWAIT BAR BARL BARSTR BEGIN
BGMCONTROL BINPUT BINPUTS BITGET BITINDEXOFFIRST BITMAP_CACHE_ENABLE BITSET BITTOGGLE BREAK BREAKBUTTON
CALL CALLEVENT CALLF CALLFORM CALLFORMF CALLSHARP CALLSTR CALLTRAIN CASE CASEELSE CATCH CBGCLEAR
CBGCLEARBUTTON CBGREMOVEBMAP CBGREMOVERANGE CBGSETBMAPG CBGSETBUTTONSPRITE CBGSETCIMG CBGSETG
CBGSETSPRITE CBRT CEIL CHARATU CHKCHARADATA CHKDATA CHKFONT CLEARBGIMAGE CLEARBIT CLEARIMAGELAYER
CLEARIMAGELAYER_ALL CLEARLINE CLEARMEMORY CLEARTEXTBOX CLIENTHEIGHT CLIENTWIDTH CMATCH COLOR_FROMNAME
COLOR_FROMRGB CONTINUE CONVERT COPYCHARA COS CSVABL CSVBASE CSVCALLNAME CSVCFLAG CSVCSTR CSVEQUIP CSVEXP
CSVJUEL CSVMARK CSVMASTERNAME CSVNAME CSVNICKNAME CSVRELATION CSVTALENT CUPCHECK CURRENTALIGN
CURRENTREDRAW CUSTOMDRAWLINE CVARSET DATA DATAFORM DATALIST DEBUGCLEAR DEBUGPRINT DEBUGPRINTFORM
DEBUGPRINTFORML DEBUGPRINTL DELALLCHARA DELCHARA DELDATA DISABLE_INPUT_MACRO DO DOTRAIN DRAWLINE
DRAWLINEFORM DT_CELL_GET DT_CELL_GETF DT_CELL_GETS DT_CELL_ISNULL DT_CELL_SET DT_CELL_SETF DT_CLEAR
DT_COLUMN_ADD DT_COLUMN_EXIST DT_COLUMN_LENGTH DT_COLUMN_NAMES DT_COLUMN_OPTIONS DT_COLUMN_REMOVE
DT_CREATE DT_EXIST DT_FROMXML DT_NOCASE DT_RELEASE DT_ROW_ADD DT_ROW_LENGTH DT_ROW_REMOVE DT_ROW_SET
DT_SELECT DT_TOXML DUMPRAND ELSE ELSEIF ENABLE_INPUT_MACRO ENCODETOUNI ENDCATCH ENDDATA ENDFUNC ENDIF
ENDLIST ENDNOSKIP ENDSELECT ENUMFILES ENUMFUNCBEGINSWITH ENUMFUNCENDSWITH ENUMFUNCWITH
ENUMMACROBEGINSWITH ENUMMACROENDSWITH ENUMMACROWITH ENUMVARBEGINSWITH ENUMVARENDSWITH ENUMVARWITH ERDNAME
ESCAPE EVAL EVALF EVALS EXISTCSV EXISTFILE EXISTFUNCTION EXISTMETH EXISTSIMAGELAYER EXISTSOUND EXISTVAR
EXPONENT FINDCHARA FINDELEMENT FINDLASTCHARA FINDLASTELEMENT FIND_CHARADATA FLOOR FLOWINPUT FLOWINPUTS
FONTBOLD FONTITALIC FONTREGULAR FONTSTYLE FOR FORCEKANA FORCEWAIT FORCE_BEGIN FORCE_QUIT
FORCE_QUIT_AND_RESTART FUNC GCLEAR GCLEARLOWALPHA GCREATE GCREATED GCREATEFROMFILE GDASHSTYLE GDISPOSE
GDRAWG GDRAWGWITHMASK GDRAWGWITHROTATE GDRAWLINE GDRAWPOLYGON GDRAWPOLYGONADDPOINT GDRAWPOLYGONCLEARPOINT
GDRAWSPRITE GDRAWSTRING GDRAWTEXT GETANIMETIMER GETARGCOUNT GETBGCOLOR GETBIT GETCHARA GETCOLOR GETCONFIG
GETCONFIGS GETCSVNOBYCALLNAME GETCSVNOBYMASTERNAME GETCSVNOBYNAME GETCSVNOBYNICKNAME GETDEFBGCOLOR
GETDEFCOLOR GETDISPLAYLINE GETDOINGFUNCTION GETEXPLV GETFOCUSCOLOR GETFONT GETKEY GETKEYTRIGGERED
GETLINESTR GETLINEY GETMEMORYUSAGE GETMETH GETMETHF GETMETHS GETMILLISECOND GETNUM GETNUMB GETPALAMLV
GETPLATFORM GETSECOND GETSOUNDORBGMINFO GETSPCHARA GETSTYLE GETTEXTBOX GETTIME GETTIMES GETVAR GETVARF
GETVARS GET_SKIA_QUALITY GET_TEXT_DRAWING_MODE GFILLPOLYGON GFILLRECTANGLE GGETBRUSH GGETCOLOR GGETFONT
GGETFONTSIZE GGETFONTSTYLE GGETPEN GGETPENWIDTH GGETTEXTSIZE GHEIGHT GLOAD GOTO GOTOFORM GROTATE
GROUPMATCH GSAVE GSETBRUSH GSETCOLOR GSETFONT GSETPEN GWIDTH G_POLYGON_DRAW G_POLYGON_FILL
G_POLYGON_POINT_ADD G_POLYGON_POINT_CLEAR HOTKEY_STATE HOTKEY_STATE_INIT HTML_ESCAPE HTML_GETPRINTEDSTR
HTML_POPPRINTINGSTR HTML_PRINT HTML_PRINTC HTML_PRINTLC HTML_PRINT_ISLAND HTML_PRINT_ISLAND_CLEAR
HTML_STRINGLEN HTML_STRINGLINES HTML_SUBSTRING HTML_TAGSPLIT HTML_TOPLAINTEXT IF INITRAND INPUT INPUTANY
INPUTMOUSEKEY INPUTS INRANGE INRANGEARRAY INRANGECARRAY INVERTBIT ISACTIVE ISDEFINED ISNUMERIC
ISPLAYINGBGM ISPLAYINGSOUND ISSKIP JUMP JUMPFORM JUMPSTR LIMIT LINEISEMPTY LOADCHARA LOADDATA LOADGAME
LOADGLOBAL LOADTEXT LOADVAR LOG LOG10 LOOP MAP_CLEAR MAP_CREATE MAP_EXIST MAP_FINDKEY MAP_FROMSTRING
MAP_FROMXML MAP_GET MAP_GETKEYS MAP_HAS MAP_MERGE MAP_RELEASE MAP_REMOVE MAP_REMOVEIF MAP_SET MAP_SIZE
MAP_TOSTRING MAP_TOXML MAP_VALUES MATCH MATCHALL MATCHALLEX MAX MAXARRAY MAXCARRAY MESSKIP MIN MINARRAY
MINCARRAY MONEYSTR MOUSEB MOUSEBUTTON MOUSESKIP MOUSEX MOUSEY MOVETEXTBOX NEXT NOSAMES NOSKIP ONEBINPUT
ONEBINPUTS ONEINPUT ONEINPUTS OUTPUTLOG PICKUPCHARA PLAYBGM PLAYSOUND POWER PRINT PRINTBUTTON
PRINTBUTTONC PRINTBUTTONLC PRINTC PRINTCD PRINTCK PRINTCLENGTH PRINTCPERLINE PRINTD PRINTDATA PRINTDATAD
PRINTDATADL PRINTDATADW PRINTDATAK PRINTDATAKL PRINTDATAKW PRINTDATAL PRINTDATAW PRINTDL PRINTDW
PRINTFORM PRINTFORMC PRINTFORMCD PRINTFORMCK PRINTFORMD PRINTFORMDL PRINTFORMDW PRINTFORMK PRINTFORMKL
PRINTFORMKW PRINTFORML PRINTFORMLC PRINTFORMLCD PRINTFORMLCK PRINTFORMN PRINTFORMS PRINTFORMSD
PRINTFORMSDL PRINTFORMSDW PRINTFORMSK PRINTFORMSKL PRINTFORMSKW PRINTFORMSL PRINTFORMSN PRINTFORMSW
PRINTFORMW PRINTK PRINTKL PRINTKW PRINTL PRINTLC PRINTLCD PRINTLCK PRINTN PRINTPLAIN PRINTPLAINFORM
PRINTS PRINTSD PRINTSDL PRINTSDW PRINTSINGLE PRINTSINGLED PRINTSINGLEFORM PRINTSINGLEFORMD
PRINTSINGLEFORMK PRINTSINGLEFORMS PRINTSINGLEFORMSD PRINTSINGLEFORMSK PRINTSINGLEK PRINTSINGLES
PRINTSINGLESD PRINTSINGLESK PRINTSINGLEV PRINTSINGLEVD PRINTSINGLEVK PRINTSK PRINTSKL PRINTSKW PRINTSL
PRINTSN PRINTSW PRINTV PRINTVD PRINTVDL PRINTVDW PRINTVK PRINTVKL PRINTVKW PRINTVL PRINTVN PRINTVW PRINTW
PRINT_ABL PRINT_EXP PRINT_IMG PRINT_ITEM PRINT_MARK PRINT_PALAM PRINT_RECT PRINT_SHOPITEM PRINT_SPACE
PRINT_TALENT PUTFORM QUIT QUIT_AND_RESTART RAND RANDOMIZE REDRAW REF REFBYNAME REGEXPMATCH REMOVEBGIMAGE
REND REPEAT REPLACE RESETBGCOLOR RESETCOLOR RESETDATA RESETGLOBAL RESET_STAIN RESTART RESUMETEXTBOX
RETURN RETURNF RETURNFORM REUSELASTLINE ROUND SAVECHARA SAVEDATA SAVEGAME SAVEGLOBAL SAVENOS SAVETEXT
SAVEVAR SELECTCASE SEQUENCEINPUT SET SETANIMETIMER SETBGCOLOR SETBGCOLORBYNAME SETBGIMAGE SETBGMVOLUME
SETBIT SETCOLOR SETCOLORBYNAME SETFONT SETIMAGELAYER SETIMAGELAYERL SETSOUNDVOLUME SETTEXTBOX SETVAR
SET_SKIA_QUALITY SET_TEXT_DRAWING_MODE SIF SIGN SIN SKIPDISP SKIPLOG SORTCHARA SOUNDCONTROL SPLIT
SPRITEANIMEADDFRAME SPRITEANIMECREATE SPRITECREATE SPRITECREATED SPRITECREATEFROMFILE SPRITEDISPOSE
SPRITEDISPOSEALL SPRITEGETCOLOR SPRITEHEIGHT SPRITEMOVE SPRITEPOSX SPRITEPOSY SPRITESETPOS SPRITEWIDTH
SQL_CONNECT SQL_CONNECTION_OPEN SQL_DISCONNECT SQL_ESCAPE SQL_EXECUTE_NONQUERY SQL_EXECUTE_READER
SQL_EXECUTE_SCALAR_FLOAT SQL_EXECUTE_SCALAR_LONG SQL_EXECUTE_SCALAR_STRING SQL_EXPORT_DT_XML
SQL_EXPORT_MAP_XML SQL_IMPORT_DT_XML SQL_IMPORT_MAP_XML SQL_IMPORT_XML_CUSTOM SQL_P_EXECUTE_NONQUERY
SQL_P_EXECUTE_READER SQL_P_EXECUTE_SCALAR_FLOAT SQL_P_EXECUTE_SCALAR_LONG SQL_P_EXECUTE_SCALAR_STRING
SQL_READER_CLOSE SQL_READER_GET_FLOAT SQL_READER_GET_LONG SQL_READER_GET_STRING SQL_READER_ISNULL
SQL_READER_READ SQRT STOPBGM STOPCALLTRAIN STOPSOUND STRCOUNT STRDATA STRFIND STRFINDU STRFORM
STRFORMCHECK STRICT_FONT_FALLBACK STRJOIN STRLEN STRLENFORM STRLENFORMU STRLENS STRLENSU STRLENU
SUBSTRING SUBSTRINGU SUMARRAY SUMCARRAY SWAP SWAPCHARA TAN TEXT_BGC_OFF TEXT_BGC_ON THROW TIMES TINPUT
TINPUTNF TINPUTS TINPUTSNF TOFLOAT TOFULL TOHALF TOINT TOLOWER TONEINPUT TONEINPUTNF TONEINPUTS
TONEINPUTSNF TOOLTIP_CUSTOM TOOLTIP_FORMAT TOOLTIP_IMG TOOLTIP_SETCOLOR TOOLTIP_SETDELAY
TOOLTIP_SETDURATION TOOLTIP_SETFONT TOOLTIP_SETFONTSIZE TOSTR TOSTRF TOUPPER TRYCALL TRYCALLF TRYCALLFORM
TRYCALLFORMF TRYCALLLIST TRYCALLSTR TRYCCALL TRYCCALLFORM TRYCCALLSTR TRYCGOTO TRYCGOTOFORM TRYCJUMP
TRYCJUMPFORM TRYCJUMPSTR TRYGOTO TRYGOTOFORM TRYGOTOLIST TRYJUMP TRYJUMPFORM TRYJUMPLIST TRYJUMPSTR TWAIT
UNCHECKED_ADD UNCHECKED_MUL UNCHECKED_NEG UNCHECKED_SUB UNICODE UNICODEBYTE UPCHECK UPDATECHECK VARI VARS
VARSET VARSETEX VARSIZE WAIT WAITANYKEY WEND WHILE XML_ADDATTRIBUTE XML_ADDATTRIBUTE_BYNAME XML_ADDNODE
XML_ADDNODE_BYNAME XML_DOCUMENT XML_EXIST XML_GET XML_GET_BYNAME XML_RELEASE XML_REMOVEATTRIBUTE
XML_REMOVEATTRIBUTE_BYNAME XML_REMOVENODE XML_REMOVENODE_BYNAME XML_REPLACE XML_REPLACE_BYNAME XML_SET
XML_SET_BYNAME XML_TOSTR __NULL__ 陥落状態 陷落状态
'''.split())


# ff3ce7e: explicitly registered FunctionCode entries minus every Creator.cs
# method, system name and compiler reservation. Never infer this from a dialect.
# Only canonical, unique integer labels can share these instruction spellings.
INSTRUCTION_METHODS = frozenset('''
ADDCHARA ADDCOPYCHARA ADDDEFCHARA ADDSPCHARA ADDVOIDCHARA ALIGNMENT ARRAYSHIFT ARRAYSORT ASSERT AWAIT
BAR BARL BEGIN BINPUT BINPUTS BREAKBUTTON CALLEVENT CALLSHARP CALLSTR CALLTRAIN CLEARBGIMAGE
CLEARIMAGELAYER CLEARIMAGELAYER_ALL CLEARTEXTBOX COPYCHARA CUPCHECK CUSTOMDRAWLINE CVARSET DEBUGCLEAR
DEBUGPRINT DEBUGPRINTL DELALLCHARA DELCHARA DELDATA DOTRAIN DT_COLUMN_OPTIONS DUMPRAND ENDFUNC ENDNOSKIP
FORCEKANA FORCEWAIT FORCE_BEGIN FORCE_QUIT FORCE_QUIT_AND_RESTART FUNC GOTO GOTOFORM HTML_PRINT
HTML_PRINTC HTML_PRINTLC HTML_PRINT_ISLAND HTML_PRINT_ISLAND_CLEAR HTML_TAGSPLIT INITRAND INPUTANY
INPUTMOUSEKEY JUMPSTR LOADCHARA LOADGAME LOADGLOBAL LOADVAR NOSKIP ONEBINPUT ONEBINPUTS ONEINPUT
ONEINPUTS PICKUPCHARA PLAYBGM PLAYSOUND PRINT_ABL PRINT_EXP PRINT_IMG PRINT_ITEM PRINT_MARK PRINT_PALAM
PRINT_RECT PRINT_SHOPITEM PRINT_SPACE PRINT_TALENT PUTFORM QUIT_AND_RESTART RANDOMIZE REFBYNAME
REMOVEBGIMAGE RESETDATA RESETGLOBAL RESET_STAIN RETURNFORM SAVECHARA SAVEGAME SAVEGLOBAL SAVEVAR
SETBGCOLORBYNAME SETBGIMAGE SETBGMVOLUME SETCOLORBYNAME SETIMAGELAYER SETIMAGELAYERL SETSOUNDVOLUME
SET_SKIA_QUALITY SET_TEXT_DRAWING_MODE SKIPLOG SORTCHARA STOPBGM STOPCALLTRAIN STOPSOUND STRDATA
STRICT_FONT_FALLBACK STRLEN STRLENFORM STRLENFORMU STRLENU SWAPCHARA TEXT_BGC_OFF TEXT_BGC_ON TINPUT
TINPUTNF TINPUTS TINPUTSNF TONEINPUT TONEINPUTNF TONEINPUTS TONEINPUTSNF TOOLTIP_CUSTOM TOOLTIP_FORMAT
TOOLTIP_IMG TOOLTIP_SETCOLOR TOOLTIP_SETDELAY TOOLTIP_SETDURATION TOOLTIP_SETFONT TOOLTIP_SETFONTSIZE
TRYCALLF TRYCALLFORMF TRYCALLLIST TRYCALLSTR TRYCCALL TRYCCALLSTR TRYCGOTO TRYCGOTOFORM TRYCJUMP
TRYCJUMPSTR TRYGOTO TRYGOTOFORM TRYGOTOLIST TRYJUMPLIST TRYJUMPSTR UPCHECK UPDATECHECK VARI VARS
WAITANYKEY
'''.split())


# ff3ce7e SnakeFallenStateMethod is a compatibility default, not an alias.
# The exact same spelling must have its own user-defined integer method.
FALLEN_DEFAULTS = frozenset(('陥落状態', '陷落状态'))


# Only Session may grant these names, after inspecting *all* frozen inputs.
PURE_BUILTINS = frozenset('VARSIZE SUMARRAY STRLENS STRFIND STRFINDU SUBSTRING SUBSTRINGU REPLACE TOSTR TOINT ISNUMERIC '
                          'MAX MIN LIMIT ABS INRANGE GETBIT FINDELEMENT GROUPMATCH STRCOUNT '
                          'GETDEFCOLOR GETFONT TOUPPER CHARATU STRLENSU GETPALAMLV CHKFONT CSVEXP '
                          'FINDCHARA CMATCH SUMCARRAY MAXCARRAY NOSAMES ALLSAMES LINEISEMPTY CURRENTREDRAW POWER SQRT SIGN MATCH '
                          'UNICODE SPRITEHEIGHT SPRITEWIDTH MESSKIP GETCONFIG GETCONFIGS '
                          'CSVNAME CSVNICKNAME CSVMASTERNAME CSVMARK CSVRELATION CSVEQUIP CSVJUEL '
                          'TOLOWER TOHALF GETEXPLV GETBGCOLOR GETDEFBGCOLOR GETFOCUSCOLOR ISSKIP '
                          'CSVABL CSVBASE CSVCFLAG CSVTALENT CSVCALLNAME EXISTCSV SPRITECREATED ESCAPE MONEYSTR TOFULL '
                          'GETMILLISECOND GCREATED'.split())
# Native expression builtins whose host handlers keep one evaluation each.
EXPRESSION_BUILTINS = frozenset('GETTIME GETKEY ENCODETOUNI MAXARRAY'.split()) | ORDERED_BUILTINS
# Host CanRestructure=false: never fold, hoist or admit as a stable index.
NON_RESTRUCTURABLE_BUILTINS = frozenset('GETTIME GETKEY MAXARRAY'.split()) | LIVE_BUILTINS
BUILTINS = PURE_BUILTINS | {'GETNUM', 'GETCOLOR', 'GETSTYLE', 'CSVCSTR'} | EXPRESSION_BUILTINS
_DECLARATION = re.compile(r'(?:[@#]|(?:字符串)?方法$|场景[ \t]|私有(?:字符串)?[ \t]|;[!#];)')
_LABEL = re.compile(r'(?:@|场景[ \t])[ \t]*([\w？]+)[ \t]*(?=[(,]|$)')
_PACKAGE_HEAD = re.compile(r'(?:@|场景[ \t])[ \t]*(' + _IDENTIFIER.pattern + ')')
_DECL_HEAD = re.compile(r'(#(?:DIMS?F?|DEFINE|FUNCTION[SF]?(?:_REF)?)|私有(?:字符串)?)[ \t\u3000]+', re.I)
_MODIFIERS = frozenset('CONST REF OUT STATIC DYNAMIC GLOBAL SAVEDATA CHARADATA'.split())


def _declared(code: str) -> str | None:
    """Only the LHS declares a name. Dimensions and initializers are reads."""
    head = _DECL_HEAD.match(code)
    if not head:
        return None
    pos = head.end()
    variable = head[1].upper().startswith(('#DIM', '私有'))
    while word := _IDENTIFIER.match(code, pos):
        if not variable or word[0].upper() not in _MODIFIERS:
            return word[0]
        pos = word.end()
        while pos < len(code) and code[pos] in ' \t\u3000':
            pos += 1
    return None


@dataclass(frozen=True, slots=True)
class Shared:
    name: str
    kind: str
    size: int
    save: bool
    source: int
    line: int
    second: int | None = None
    chara: bool = False
    global_save: bool = False
    initial: int | tuple[int, ...] | None = None
    const_values: tuple[int, ...] | None = None
    initial_strings: tuple[str, ...] | None = None
    const_strings: tuple[str, ...] | None = None
    third: int | None = None

    def wire(self) -> dict:
        # Preserve the shape of existing declarations, including source coordinates.
        row = asdict(self)
        if not self.global_save:
            del row['global_save']
        if self.initial is None:
            del row['initial']
        if self.const_values is None:
            del row['const_values']
        for key in ('initial_strings', 'const_strings', 'third'):
            if row[key] is None:
                del row[key]
        return row

    @property
    def cells(self) -> int:
        return self.size * (self.second or 1) * (self.third or 1)


class ConstVector(NamedTuple):
    name: str
    extent: str | None
    values: str
    path: str
    source: int
    line: int


# Separate from scalar literal/alias folding. Never accept executable syntax.
_CONST_VECTOR = re.compile(
    r'#DIM[ \t]+CONST[ \t]+([^\W\d]\w{0,511})[ \t]*(?:,[ \t]*([\w()+* \t-]+))?'
    r'=[ \t]*([\w(),+* \t-]+)')


# HeaderFileLoader retries unresolved DIM lines. Keep the identifier until
# all headers have been read; never install a placeholder extent.
_SAVED_TEXT = re.compile(
    r'#(DIMS?)[ \t]+(?:CHARADATA[ \t]+SAVEDATA|SAVEDATA[ \t]+CHARADATA)[ \t]+'
    r'([^\W\d]\w{0,511})[ \t]*,[ \t]*([^\W\d]\w{0,511})')

# A character owner is a runtime axis, not a second declared dimension.
# Scalar defaults stay distinct from ordered mutable list declarations.
_SHARED = re.compile(r'#(DIMS?)[ \t]+(?:(CHARADATA(?:[ \t]+SAVEDATA)?|SAVEDATA(?:[ \t]+CHARADATA)?|GLOBAL(?:[ \t]+SAVEDATA)?)[ \t]+)?'
                     r'([^\W\d]\w*)'
                     r'(?:[ \t]*,[ \t]*([1-9][0-9]{0,6}))?(?:[ \t]*,[ \t]*([1-9][0-9]{0,4}))?'
                     r'(?:[ \t]*=[ \t]*(0|[1-9][0-9]{0,18}))?')
_NAMED_EXTENT = re.compile(
    r'#(DIMS?) (SAVEDATA )?([^\W\d]\w{0,511})[ \t]*,[ \t]*'
    r'([^\W\d]\w{0,511}|[1-9][0-9]{0,5})(?:[ \t]*,[ \t]*([^\W\d]\w{0,511}|[1-9][0-9]{0,5}))?')
_SHARED3 = re.compile(
    r'#DIM[ \t]+([^\W\d]\w{0,511})'
    r'[ \t]*,[ \t]*([1-9][0-9]{0,6})[ \t]*,[ \t]*([1-9][0-9]{0,6})[ \t]*,[ \t]*([1-9][0-9]{0,6})')
_INITIAL_VECTOR = re.compile(
    r'#DIM[ \t]+([^\W\d]\w{0,511})[ \t]*=[ \t]*'
    rf'({VECTOR_LITERAL}(?:[ \t]*,[ \t]*{VECTOR_LITERAL})+)')
_SHARED_TEXT = re.compile(
    r'#DIMS[ \t]+(?:(CONST)[ \t]+)?([^\W\d]\w{0,511})'
    r'(?:[ \t]*,[ \t]*([1-9][0-9]{0,6}))?[ \t]*=[ \t]*(.+)')


@dataclass
class PackageNames:
    # Include possible declarations in rejected and conditional units. A name
    # not represented in the linked table is not equivalent to a missing name.
    labels: Counter[str] = field(default_factory=Counter)
    integer: set[str] = field(default_factory=set)
    strings: set[str] = field(default_factory=set)
    declarations: Counter[str] = field(default_factory=Counter)
    instruction_labels: set[str] = field(default_factory=set)
    opaque: bool = False
    builtins: frozenset[str] = frozenset()  # granted only after the complete manifest scan

    def methods(self, reserved: set[str], *, macro_names: set[str] | None = None) -> frozenset[str]:
        if self.opaque:
            return frozenset()
        # GetFunctionMethod never consults the instruction dictionary. A method
        # sharing an instruction name still needs a complete, conflict-free scan.
        grants = set()
        candidates = self.instruction_labels | (FALLEN_DEFAULTS & self.integer)
        if macro_names is not None and candidates:
            counts = Counter(key.upper() for key in self.labels)
            grants = {k for k in candidates & self.integer
                      if counts[k.upper()] == 1 and not self.declarations[k.upper()]
                      and k.upper() not in macro_names and k.upper() not in BUILTINS}
        return frozenset(k for k in self.integer ^ self.strings if self.labels[k] == 1
                         and (k.upper() not in HOST_FUNCTIONS or k in grants) and k.upper() not in reserved)


def _without_disabled(lines: list[str], numeric_renames: dict[str, str] | None = None) -> list[str]:
    """Only erase balanced, unconditional ERB skip blocks from the declaration scan."""
    active = []
    skip = joined = False
    conditional = 0
    for raw in lines:
        line = raw.strip(' \t')
        if line.startswith('[['):
            # Rename precedes joining. A proven nonempty decimal prefix cannot
            # open a directive, a label or a brace-only line. This is a scan
            # view only: preserve the original bytes and lower() diagnostics.
            if not numeric_renames or skip or conditional or ';!;' in line or ';#;' in line:
                return lines
            line = re.sub(r'\[\[([^\[\]]+)\]\]', lambda m: numeric_renames.get(m[1], m[0]), line)
            if '[[' in line or ']]' in line or not re.match(r'[0-9]', line):
                return lines
            # A continuation stays inside its current join, even for a bare key.
            raw = line
        if line.startswith((';!;', ';#;')) or (line != line.lstrip() and line.lstrip().startswith(('[', '{', '}'))):
            return lines
        if line.startswith('['):
            marker = _header_code(line).rstrip(' \t')
            if joined:
                return lines
            if skip:
                if marker != '[SKIPEND]':
                    return lines  # nested or conditional directive inside a disabled block
                skip = False
                continue
            if not conditional and marker == '[SKIPSTART]':
                skip = True
                continue
            # Never infer which arm is active. Only a closed, unrelated
            # conditional allows a later top-level SKIP to be considered.
            if marker in ('[IF_DEBUG]', '[IF_NDEBUG]') or re.fullmatch(r'\[IF[ \t]+\w+\]', marker):
                conditional += 1
            elif conditional and marker == '[ENDIF]':
                conditional -= 1
            elif not conditional or marker != '[ELSE]':
                return lines
        if not skip:
            if line in ('{', '}'):
                if line != ('}' if joined else '{'):
                    return lines
                joined = not joined
            active.append(raw)
    return lines if skip or joined or conditional else active


_ARG_DEFAULT_KEY = re.compile(
    r'([,(][ \t]*ARG(?::[0-9]+)?[ \t]*=[ \t]*)\[\[([\w\u200b]+)\]\](?=[ \t]*(?:[,)]|$))')


# Derived aliases apply only to the CFLAG character axis, never to trailing text.
_TCVAR_ALIAS_STORE = re.compile(
    r'[ \t]*(?ai:TCVAR):\w+[ \t]*=[ \t]*(?ai:CFLAG):\[\[([^\[\]]+)\]\]:\w+[ \t]*(?:;.*)?')


class _OrderedRenames(dict[str, str]):
    # Only explicit CSV entries participate in normal whole-line replacement.
    # Derived names must not leak into strings, declarations or ordinary text.
    def __init__(self, explicit, conditional):
        super().__init__(explicit)
        self.conditional = conditional


def ordered_renames(line: str, values: dict[str, str]) -> str:
    """EraStreamReader applies the verified decimal table before any lexing."""
    if '[[' not in line or ']]' not in line:
        return line
    for name, value in values.items():
        line = line.replace('[[' + name + ']]', value)
    if isinstance(values, _OrderedRenames):
        store = _TCVAR_ALIAS_STORE.fullmatch(line)
        if store is not None and store[1] in values.conditional:
            start, end = store.span(1)
            line = line[:start - 2] + values.conditional[store[1]] + line[end + 2:]
    if isinstance(values, _OrderedRenames) and re.match(r'^[ \t]*(?:SIF|IF|ELSEIF)[ \t]', line, re.I | re.ASCII):
        from .terms import _STRING
        # A malformed or formatted string is not evidence of a numeric operand.
        if '@"' in line or '\\@' in line:
            return line
        pieces = []
        start = 0
        for token in re.finditer(_STRING.pattern + r'|[";]|\[\[([^\[\]]+)\]\]', line):
            if token[0] == '"':
                return line
            if token[0] == ';':
                break
            if (token[1] in values.conditional and token.start() > 0
                    and line[token.start() - 1] in ' \t:(,=<>!&|'
                    and (token.end() == len(line) or line[token.end()] in ' \t:),=<>!&|;')):
                pieces.extend((line[start:token.start()], values.conditional[token[1]]))
                start = token.end()
        return ''.join((*pieces, line[start:]))
    return line


def rename_arg_defaults(line: str, values: dict[str, str]) -> str:
    # The declaration scan and lowering must see the very same fixed label.
    # No substitution in its name, a destination, a string or a joined header.
    if (not line.startswith('@') or not _LABEL.match(line) or any(c in line for c in '";\\{}')):
        return line
    code = _ARG_DEFAULT_KEY.sub(lambda m: m[1] + values[m[2]] if m[2] in values else m[0], line)
    return line if '[' in code or ']' in code else code


def builtin_conflicts(raw: bytes, package: PackageNames | None = None, *, erb: bool = False,
                      numeric_renames: dict[str, str] | None = None) -> set[str] | frozenset[str]:
    """Detect shadows before lowering, including declarations in rejected units."""
    def unknown():
        if package is not None:
            package.opaque = True
        return BUILTINS

    current = None
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        return unknown()
    if '\x00' in text:
        return unknown()
    conflicts = set()
    joined: list[str] | None = None
    # EraStreamReader.ReadEnabledLine: ReadLine handles CR, LF and CRLF. A
    # brace-only block joins physical lines with spaces, not identifier splices.
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    if package is not None and erb and '[SKIPSTART]' in text:
        lines = _without_disabled(lines, numeric_renames)
    for physical in lines:
        line = physical.strip()
        if not line:
            continue
        if line == '{':
            if joined is not None:
                return unknown()
            joined = []
            continue
        if joined is not None:
            if line != '}':
                # Rename precedes joining. A standalone replacement could close
                # the block, but a fixed nonempty suffix precludes a lone '}'.
                if line.startswith('[['):
                    if not joined or ']]' not in line or line.endswith(']]'):
                        return unknown()
                elif line.startswith('['):
                    # A disabled region reads directives without joining lines.
                    # Never hide a potentially active declaration across its end.
                    return unknown()
                joined.append(line)
                continue
            line = ' '.join(joined)
            joined = None
        if line.startswith(('[[', '}')):
            return unknown()
        if not _DECLARATION.match(line) or line.startswith('@"'):
            continue
        code = _header_code(line).strip()
        if '[[' in code:
            if erb and numeric_renames and physical.strip(' \t') == line and line == code:
                code = rename_arg_defaults(code, numeric_renames)
            if '[[' in code:
                return unknown()
        # The label defines only its name. Parameter destinations are existing
        # variables and defaults may reference a builtin without shadowing it.
        label = _LABEL.match(code)
        if package is not None:
            if code.startswith(('@', '场景 ', '场景\t')):
                head = _PACKAGE_HEAD.match(code)
                if not head:
                    return unknown()
                current = head[1].casefold()
                package.labels[current] += 1
                if (not label or label[1] != head[1] or head[1].lower() != current
                        or len(current) != len(head[1]) or len(current) > 512):
                    current = None  # not an admissible method declaration
                elif canonical_key(head[1]) in INSTRUCTION_METHODS:
                    package.instruction_labels.add(current)
            elif current and code.upper() in ('#FUNCTION', '方法'):
                package.integer.add(current)
            elif current and code.upper() in ('#FUNCTIONS', '字符串方法'):
                package.strings.add(current)
            elif code.startswith((';!;', ';#;')) and '@' in code:
                package.opaque = True
        if package is not None:
            declaration = _declared(code)
            if declaration:
                package.declarations[canonical_key(declaration)] += 1
                tokens = (declaration,)
            elif head := _PACKAGE_HEAD.match(code):
                tokens = (head[1],)
            elif (erb and physical.strip(' \t') == line and '@' not in code
                  and re.match(r'(?:#LOCALS?SIZE|;[!#];[ \t]*(?:S?IF|PRINTFORM[LW]?|DEBUGPRINTFORML?))[ \t]+', code)):
                # ParseSharpLine reads a size expression. SkipWhiteSpace exposes
                # an instruction or a comment, never a declaration for these heads.
                # Keep joins, renames and possible label lines conservative.
                continue
            else:
                tokens = _IDENTIFIER.findall(code)
        else:
            if re.match(r'#DIMS?[ \t]', code, re.ASCII | re.I):
                code = code.partition('=')[0]
            tokens = (label[1],) if label else re.findall(r'\w+', code)
        for token in tokens:
            key = canonical_key(token)
            if key in BUILTINS:
                conflicts.add(key)
    return unknown() if joined is not None else conflicts


# ff3ce7e ConstantData: non-character integer vectors start at 1000 except FLAG.
# ITEMNAME changes ITEMPRICE, not ITEM. Character columns start at 100 unless overridden.
# Frozen lengths only; neither ITEMPRICE nor the price index letters grant SUMARRAY.
LETTER_BANKS = tuple('ABCDEFGHIJKLMNOPQRSTUVWXYZ')
_SUM_DEFAULTS = dict(FLAG=10000, TFLAG=1000, GLOBAL=1000, ITEM=1000, RESULT=1000, LOCAL=1000, ARG=1000,
                     ITEMPRICE=1000, COUNT=1000, **dict.fromkeys(LETTER_BANKS, 1000))
_SUM_DEFAULTS.update(dict.fromkeys(('BASE MAXBASE ABL EXP MARK PALAM TCVAR RELATION EQUIP TEQUIP '
                                    'SOURCE EX STAIN NOWEX DOWNBASE CUP CDOWN').split(), 100),
                     CFLAG=1000, TALENT=1000, GOTJUEL=200, JUEL=200)
_SUM_PAIRS = {k + 'NAME': k for k in ('FLAG TFLAG GLOBAL ABL TALENT EXP MARK BASE SOURCE EX EQUIP TEQUIP '
                                      'CFLAG TCVAR STAIN').split()}


def _sum_sizes(lines: list[str] | None) -> dict[str, int]:
    if lines is None:
        return {}
    changed = {}
    unknown = set()
    for line in lines:
        line = line.removesuffix('\r').lstrip(' \t')
        if line.startswith((';!;', ';#;', '{', '}')) or '\r' in line or '\x00' in line:
            return {}  # Cannot witness the enabled rows.
        if not line or line.startswith(';'):
            continue
        fields = line.split(',', 2)
        key = fields[0].strip()
        # ConstantData handles ITEMNAME and ITEMPRICE in the same switch arm:
        # the last row wins, unlike the max used by synchronized pairs.
        bank = 'ITEMPRICE' if key.upper() == 'ITEMNAME' else _SUM_PAIRS.get(key.upper(), key.upper())
        # PALAMNAME can selectively resize PALAM or JUEL. Do not infer either
        # length in that case from the ordinary symmetric name pairs.
        if bank == 'PALAMNAME':
            unknown.update(('PALAM', 'JUEL'))
        if bank not in _SUM_DEFAULTS:
            continue
        # Unknown spelling, disabled bank or unverified field: no grant for that bank.
        if (key != key.upper() or len(fields) < 2
                or not re.fullmatch(r'[ \t]*[+]?[0-9]{1,10}[ \t]*', fields[1])
                or not (1 if bank in ('ARG', 'LOCAL') else 100) <= int(fields[1]) <= 1_000_000):
            unknown.add(bank)
            continue
        changed[bank if bank == 'ITEMPRICE' else key] = int(fields[1])
    for name, bank in _SUM_PAIRS.items():
        if name in changed:
            changed[bank] = max(changed.get(bank, 0), changed[name])
    return {bank: changed.get(bank, size) for bank, size in _SUM_DEFAULTS.items() if bank not in unknown}


@dataclass
class Symbols:
    # Set only by a caller with an explicit profile. The CLI never reads game configuration.
    system_no_target: bool | None = None
    compati_rand: bool | None = None
    methods: tuple[str, ...] | frozenset[str] = ()
    text_methods: frozenset[str] = frozenset()
    native: bool = False
    shared: dict[str, Shared] = field(default_factory=dict)  # keyed by declaration spelling
    const_vectors: list[ConstVector] = field(default_factory=list)
    _unicode_headers: list[Shared] = field(default_factory=list)
    saved_text_rows: list[tuple[str, str, str, int, int, str]] = field(default_factory=list)
    # None denotes a required one-dimensional REF, sized by its caller.
    private: dict[str, int | tuple[int, int] | None] = field(default_factory=dict)
    private_text: dict[str, str] = field(default_factory=dict)  # uppercase -> exact spelling
    const_text: set[str] = field(default_factory=set)
    const_int: set[str] = field(default_factory=set)
    private_parameters: tuple[str, ...] = ()  # Exact spellings, scoped to one Unit.
    builtins: frozenset[str] = frozenset()  # Empty without whole-manifest evidence.
    names: dict[tuple[str, str], Definition] = field(default_factory=dict)
    macros: dict[str, Definition] = field(default_factory=dict)
    # The number here is a TIME subscript, never the value of the clock.
    time_rows: list[tuple[str, Definition]] = field(default_factory=list)
    time_macros: dict[str, Definition] = field(default_factory=dict)
    constants: dict[str, Definition] = field(default_factory=dict)  # exact spelling
    constant_keys: dict[str, str] = field(default_factory=dict)
    alias_rows: list[tuple[str, str, str, int]] = field(default_factory=list)
    powers: set[str] = field(default_factory=set)
    reserved: set[str] = field(default_factory=set)
    seen_tables: set[str] = field(default_factory=set)
    numeric_renames: dict[str, str] = field(default_factory=dict)
    # A real header reserves its own spelling. A pre-existing reservation
    # without this declaration is not permission to bind VARSIZE.
    shared_text_headers: set[str] = field(default_factory=set)
    headers_known: bool = True
    # Only a complete manifest scan can prove a macro absent. None is unknown.
    macro_names: set[str] | None = None
    # Separate from names: never grant these keys to general expressions or forms.
    digit_columns: dict[tuple[str, str], Definition] = field(default_factory=dict)
    local_sizes: dict[str, int] = field(default_factory=dict)  # Unit-scoped explicit #LOCAL(S)SIZE only.
    sum_sizes: dict[str, int] = field(default_factory=_SUM_DEFAULTS.copy)
    engine_ordered: bool = False
    absent_display: frozenset[str] = frozenset()
    int_vector_bank: str | None = None  # Active borrow, cleared at each unit boundary.
    _named_extents: list[tuple[str, str, bool, tuple[str, ...], str, int, int]] = field(default_factory=list, repr=False)
    _characters: list[tuple[str | None, ...]] = field(default_factory=list, repr=False)
    _rename_names: set[str] = field(default_factory=set, repr=False)
    _shared_folded: dict[str, Shared | None] | None = field(default=None, repr=False, init=False)

    def shared_decl(self, name: str) -> Shared | None:
        if not self.native or not self.shared:
            return self.shared.get(name)
        key = canonical_key(name)
        if key in self.private or key in self.private_text:
            return None
        # Callers may append shared declarations between lookups.
        if self._shared_folded is None or (key not in self._shared_folded and name in self.shared):
            self._shared_folded = {}
            for spelling, decl in self.shared.items():
                folded = canonical_key(spelling)
                self._shared_folded[folded] = None if folded in self._shared_folded else decl
        return self._shared_folded.get(key)

    def has_shared(self, name: str) -> bool:
        return self.shared_decl(name) is not None

    def readonly_integer(self, name: str) -> bool:
        return (canonical_key(name) in self.const_int
                or (decl := self.shared_decl(name)) is not None
                and (decl.const_values is not None or decl.const_strings is not None))

    def constant(self, token: str) -> int | None:
        key = canonical_key(token)
        if not self.headers_known or key in self.private or key in self.private_text:
            return None
        spelling = self.constant_keys.get(key, token) if self.native else token
        definition = self.constants.get(spelling)
        return definition.number if definition else None

    def text_constant(self, token: str) -> str | None:
        """A one-cell text CONST from an ordered header, or None."""
        if not (self.native and self.engine_ordered and self.headers_known):
            return None
        decl = self.shared_decl(token)
        if (decl is None or decl.kind != 'str' or decl.chara or decl.size != 1
                or decl.second is not None or decl.third is not None
                or decl.const_strings is None or len(decl.const_strings) != 1):
            return None
        return decl.const_strings[0]

    def macro(self, name: str, *, clock: bool = False) -> Definition | None:
        """A clock definition is a live TIME subscript, never a folded value."""
        key = canonical_key(name)
        if not self.headers_known or key in self.private or key in self.private_text:
            return None
        if clock:
            return self.time_macros.get(key if self.engine_ordered else name)
        return self.macros.get(key)

    def _resolve_header_rows(self, package: PackageNames, forbidden, strict: bool) -> None:
        # Session calls this after whole-manifest conflict filtering and aliases.
        for spelling in self.constants:
            self.constant_keys[canonical_key(spelling)] = spelling
        for name, kind, save, axes, path, source, row in self._named_extents:
            lengths = tuple(int(t) if t.isdecimal() else self.constant(t) for t in axes)
            names = (name, *(axis for axis in axes if not axis.isdecimal()))
            if (package.opaque or not self.headers_known or self.macro_names is None
                    or any(canonical_key(n) in forbidden or canonical_key(n) in self.macro_names
                           or package.declarations[canonical_key(n)] != 1 or n.casefold() in package.labels
                           or n in self.numeric_renames for n in names)
                    or any(v is None or not 1 <= v <= 65536 for v in lengths)
                    or len(lengths) == 2 and lengths[0] * lengths[1] > 8_000_000):
                if strict:
                    raise ValueError(f'{path}:{row}: unresolved or conflicting shared extent')
                continue
            self.shared[name] = Shared(name, kind, lengths[0], save, source, row,
                                       lengths[1] if len(lengths) == 2 else None)
            if kind == 'str':
                self.shared_text_headers.add(name)
        if not package.opaque and self.headers_known and 'UNICODE' in self.builtins:
            for declaration in self._unicode_headers:
                self.shared[declaration.name] = declaration
                self.shared_text_headers.add(declaration.name)
        self._unicode_headers.clear()
        self._named_extents.clear()
        self._shared_folded = None

    def _resolve_character_aliases(self) -> None:
        conditional = {}
        if isinstance(self.numeric_renames, _OrderedRenames):
            self.numeric_renames = dict(self.numeric_renames)
        for alias, number, name, call in CHARACTER_ALIASES:
            if alias in self._rename_names or self.numeric_renames.get(call) != number:
                continue
            matches = [row for row in self._characters if row[0] == alias or row[1] == number
                       or row[2] in (name, alias) or row[3] in (alias, call)]
            if matches == [(alias, number, name, call)]:
                conditional[alias] = number
        if conditional:
            self.numeric_renames = _OrderedRenames(self.numeric_renames, conditional)

    def resolve_time_macros(self, package: PackageNames, forbidden: set[str] | frozenset[str],
                            *, strict: bool) -> None:
        """Finalize deferred header bindings at the post-alias package boundary."""
        if self.native:
            self._resolve_header_rows(package, forbidden, strict)
            if self.engine_ordered and not package.opaque and self.headers_known:
                self._resolve_character_aliases()
        self.time_macros.clear()
        if not self.native or not self.time_rows:
            return
        labels = {k.upper() for k in package.labels}
        for name, definition in self.time_rows:
            key = canonical_key(name)
            if (not self.headers_known or package.opaque or key in forbidden
                    or key in labels or package.declarations[key] != 1 or 'TIME' in self.reserved
                    or 'TIME' in labels or package.declarations['TIME'] or name in self.numeric_renames):
                if strict:
                    raise ValueError(f'{definition.path}:{definition.line}: conflicting TIME macro')
                continue
            self.time_macros[name] = definition
            if self.engine_ordered:
                self.time_macros[key] = definition

    def header(self, path: str, raw: bytes, *, strict: bool = False, source: int = 0) -> None:
        self._shared_folded = None
        lines = _dependency_lines(path, raw, strict)
        if lines is None:
            self.headers_known = False
            return
        if self.macro_names is not None:
            pending: list[str] | None = None
            for raw_line in lines:
                line = raw_line.removesuffix('\r')
                # A lone CR can introduce a second declaration, even after a comment.
                if '\x00' in line or '\r' in line:
                    self.macro_names = None
                    break
                line = line.strip(' \t\u3000')
                if pending is not None:
                    if line == '}':
                        line = ' '.join(pending).strip(' \t\u3000')
                        pending = None
                    elif line.lstrip().startswith(('{', '}')) or '[[' in line:
                        self.macro_names = None
                        break
                    else:
                        pending.append(line)
                        continue
                elif line == '{':
                    pending = []
                    continue
                if not line or line.startswith(';') and not line.startswith((';!;', ';#;', ';[[', ';![[', ';#[[')):
                    continue
                # HeaderFileLoader registers even empty and parameterized macros.
                # Never use the numeric substitution table as the macro inventory.
                line = _header_code(line)
                if not line.startswith('#') or '[[' in line or ';#;' in line or ';!;' in line:
                    self.macro_names = None
                    break
                if line[:7].upper() == '#DEFINE':
                    key = _declared(line)
                    if not key:
                        self.macro_names = None
                        break
                    self.macro_names.add(canonical_key(key))
            if pending is not None:
                self.macro_names = None
        literals = _constant_rows(lines, native=self.native, ordered=self.engine_ordered)
        # Do not guess conditional visibility, overrides, parameter macros or mutable variables.
        simple = not any(line.lstrip().startswith(('[', '{', ';!;', ';#;')) for line in lines)
        shared_ok = self.native and not any(
            '[[' in line or '\x00' in line or '\r' in line.removesuffix('\r')
            or line.lstrip().startswith(('[', ';!;', ';#;')) for line in lines)
        joined: list[str] | None = None
        for row, line in enumerate(lines, 1):
            # EraStreamReader.ReadEnabledLine appends a space after each raw
            # line and reports the opening brace as the logical line number.
            # Only complete constant vectors or literal text lists may supply storage here.
            if self.native and joined is None and line.strip() == '{':
                joined = []
                continue
            merged = joined is not None
            plain = False
            if joined is not None:
                if line.strip() != '}':
                    joined.append(line.removesuffix('\r'))
                    continue
                row -= len(joined) + 1
                plain = (lines[row - 1].strip(' \t\r') == '{' and line.strip(' \t\r') == '}')
                line = ' '.join(joined).strip(' \t')
                joined = None
            code = _header_code(line).strip()
            if self.native and code.startswith('#'):
                code = _header_tokens(code)
            if strict and (';!;' in line or ';#;' in line or (code and not code.startswith('#'))):
                raise ValueError(f'{path}:{row}: unsupported header')
            if not merged and shared_ok and (clock := re.fullmatch(
                    r'#DEFINE[ \t]+([^\W\d]\w{0,511})[ \t]+(?ai:TIME):(0|[1-9][0-9]{0,4})', code)):
                # Unconditional single-line declarations only, no token splicing,
                # arguments, arithmetic, chains or configuration-dependent comments.
                name = clock[1]
                key = canonical_key(name)
                if int(clock[2]) <= 65535 and name.casefold() == name.lower():
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate TIME macro')
                    self.time_rows.append((name, Definition(path, row, int(clock[2]))))
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    self.reserved.add(key)
                    continue
                if strict:
                    raise ValueError(f'{path}:{row}: unsupported TIME macro')
            # A semicolon applies to the whole logical line. Do not fold a
            # prefix, skip a continuation or admit nested/annotated braces.
            elif (shared_ok and (not merged or plain and line == code)
                  and (vector := _CONST_VECTOR.fullmatch(code))
                  and (',' in vector[3] or vector[2] and re.fullmatch(r'-?[0-9]{1,19}', vector[3]))
                  and all(item.strip() for item in vector[3].split(','))):
                name, extent, values = vector.groups()
                key = canonical_key(name)
                if (key not in _MODIFIERS and not name.startswith('_') and name.casefold() == name.lower()
                        and re.fullmatch(r'[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+', name)
                        and _declared(code) == name):
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate shared declaration')
                    # Reserve now, evaluate after package-wide scalar/alias conflict filtering.
                    self.reserved.add(key)
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    self.const_vectors.append(ConstVector(name, extent, values, path, source, row))
                    continue
            elif (shared_ok and (not merged or plain and _header_code(line) == line)
                  and (text_vector := _SHARED_TEXT.fullmatch(code))):
                const = bool(text_vector[1])
                name = text_vector[2]
                values = text_vector[4]
                items = _text_defaults(values)
                deferred = not items and const and self.engine_ordered
                if deferred:
                    items = _text_defaults(values, unicode_literal=True)
                size = int(text_vector[3]) if text_vector[3] else len(items)
                if (items and canonical_key(name) not in _MODIFIERS
                        and name.casefold() == name.lower() and len(name) <= 512
                        and all(ord(c) <= 0xffff and (c.isalpha() or c.isdecimal() or c == '_')
                                for c in name)
                        and len(items) <= size <= 65536 and (not const or len(items) == size)):
                    key = canonical_key(name)
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate shared declaration')
                    declaration = Shared(name, 'str', size, False, source, row,
                                         initial_strings=None if const else items,
                                         const_strings=items if const else None)
                    if deferred:
                        self._unicode_headers.append(declaration)
                    else:
                        self.shared[name] = declaration
                        if key not in self.reserved:
                            self.shared_text_headers.add(name)
                        else:
                            self.shared_text_headers.discard(name)
                    self.reserved.add(key)
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    continue
            elif (not merged and shared_ok and (third_dim := _SHARED3.fullmatch(code))):
                name = third_dim[1]
                size, second, third = map(int, third_dim.groups()[1:])
                total = size * second * third
                if (canonical_key(name) not in _MODIFIERS and name.casefold() == name.lower()
                        and len(name) <= 512
                        and all(ord(c) <= 0xffff and (c.isalpha() or c.isdecimal() or c == '_')
                                for c in name)
                        and size <= 1_000_000 and second <= 1_000_000 and third <= 1_000_000
                        and total <= 1_000_000):
                    key = canonical_key(name)
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate shared declaration')
                    self.shared[name] = Shared(name, 'int', size, False, source, row,
                                               second, third=third)
                    if key not in self.reserved:
                        self.shared_text_headers.discard(name)
                    self.reserved.add(key)
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    continue
            elif not merged and shared_ok and (saved := _SAVED_TEXT.fullmatch(code)):
                kind, name, extent = saved.groups()
                if (_declared(code) == name and canonical_key(name) not in _MODIFIERS
                        and name.casefold() == name.lower()
                        and all(ord(c) <= 0xffff and (c.isalpha() or c.isdecimal() or c == '_') for c in name)):
                    key = canonical_key(name)
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate shared declaration')
                    self.reserved.add(key)
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    self.saved_text_rows.append((name, extent, path, source, row, 'str' if kind == 'DIMS' else 'int'))
                    continue
            elif (not merged and shared_ok and (named := _NAMED_EXTENT.fullmatch(code))
                  and any(t and not t.isdecimal() for t in named.groups()[3:])):
                name = named[3]
                axes = tuple(t for t in named.groups()[3:] if t)
                rule = NAMED_EXTENTS.get((named[1], (named[2] or '').strip(), len(axes)))
                key = canonical_key(name)
                if (rule and key not in _MODIFIERS and name.casefold() == name.lower()
                        and all(ord(c) <= 0xffff and (c.isalpha() or c.isdecimal() or c == '_') for c in name)):
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate shared declaration')
                    self._named_extents.append((name, *rule, axes, path, source, row))
                    self.reserved.add(key)
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    continue
            elif (self.engine_ordered and not merged and shared_ok
                  and (vector := _INITIAL_VECTOR.fullmatch(code))):
                name = vector[1]
                key = canonical_key(name)
                values = tuple(int(v.strip(), 0) for v in vector[2].split(','))
                if (key not in _MODIFIERS and _declared(code) == name and name.casefold() == name.lower()
                        and len(values) <= 65536 and max(values) < 2**63
                        and all(ord(c) <= 0xffff and (c.isalpha() or c.isdecimal() or c == '_') for c in name)):
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate shared declaration')
                    self.shared[name] = Shared(name, 'int', len(values), False, source, row, initial=values)
                    self.shared_text_headers.discard(name)
                    self.reserved.add(key)
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    continue
            elif not merged and shared_ok and (decl := _SHARED.fullmatch(code)):
                modifiers = (decl[2] or '').split()
                name = decl[3]
                size = int(decl[4] or '1')
                second = int(decl[5]) if decl[5] else None
                initial = int(decl[6]) if decl[6] else None
                key = canonical_key(name)
                global_save = tuple(modifiers) in GLOBAL_FLAGS
                # ff3ce7e UserDefinedVariable: the size limit counts declared cells,
                # not owners. Only native one-axis character integers use this limit.
                chara_int = decl[1] == 'DIM' and 'CHARADATA' in modifiers and second is None
                limit = 1_000_000 if chara_int else 65536
                if (key not in _MODIFIERS
                        and (initial is None or (decl[1] == 'DIM' and modifiers in ([], ['SAVEDATA'])
                                                 and not decl[4] and initial < 2**63))
                        and (not global_save or (decl[1] == 'DIM' and second is None
                             and (GLOBAL_FLAGS[tuple(modifiers)] or self.engine_ordered and size == 1)))
                        and (second is None or (decl[1] in ('DIM', 'DIMS') and 'CHARADATA' not in modifiers
                                                and second <= 65536 and size * second <= 8_000_000))
                        and size <= limit and len(name) <= 512 and name.casefold() == name.lower()
                        and all(ord(ch) <= 0xffff and (ch.isalpha() or ch.isdecimal() or ch == '_') for ch in name)):
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate shared declaration')
                    # Binary save support is a native-loader requirement when this flag is set.
                    self.shared[name] = Shared(name, 'str' if decl[1] == 'DIMS' else 'int',
                                               size, 'SAVEDATA' in modifiers, source, row, second,
                                               chara='CHARADATA' in modifiers, global_save=global_save, initial=initial)
                    if decl[1] == 'DIMS' and key not in self.reserved:
                        self.shared_text_headers.add(name)
                    else:
                        self.shared_text_headers.discard(name)
                    self.reserved.add(key)
                    self.macros.pop(key, None)
                    self.constants.pop(self.constant_keys.pop(key, ''), None)
                    continue
            if strict and merged:
                raise ValueError(f'{path}:{row}: unsupported header')
            # A native reference, including a bare alias RHS, is not a second
            # declaration. Retain conservative legacy scanning.
            if self.native:
                name = _declared(code)
                tokens = (name,) if name else _IDENTIFIER.findall(code)
            else:
                tokens = re.findall(r'\w+', code)
            literal = literals.get(row)
            for token in tokens:
                key = canonical_key(token)
                previous = self.constant_keys.pop(key, None)
                if previous is not None:
                    del self.constants[previous]
                if not literal or token != literal[0]:
                    continue
                value = literal[1]
                if isinstance(value, str):
                    if strict and key in self.reserved:
                        raise ValueError(f'{path}:{row}: duplicate constant alias')
                    self.alias_rows.append((token, value, path, row))
                elif key not in self.reserved and token.casefold() not in self.methods:
                    self.constants[token] = Definition(path, row, value)
                    self.constant_keys[key] = token
                    if re.fullmatch(r'1[pP][0-9]+', code.partition('=')[2].strip()):
                        self.powers.add(token)
            if not code.startswith('#'):
                continue
            match = re.fullmatch(r'#DEFINE[ \t]+([^\W\d]\w*)[ \t]+(0|[1-9][0-9]{0,17})', code, re.I)
            if strict and literal and (literal[0] in self.constants or isinstance(literal[1], str)):
                self.reserved.add(canonical_key(literal[0]))
                continue
            if strict and (not match or canonical_key(match[1]) in self.reserved):
                raise ValueError(f'{path}:{row}: unsupported or duplicate definition')
            if simple and match:
                key = canonical_key(match[1])
                if key not in self.reserved:
                    self.macros[key] = Definition(path, row, int(match[2]))
                else:
                    self.macros.pop(key, None)
                self.reserved.add(key)
            else:
                for token in tokens if self.native else re.findall(r'\w+', code.upper()):
                    key = canonical_key(token)
                    self.reserved.add(key)
                    self.macros.pop(key, None)
        if strict and joined is not None:
            raise ValueError(f'{path}:{len(lines) - len(joined)}: unsupported header')

    def _rename_table(self, lines: list[str] | None) -> None:
        # ParserMediator.LoadEraExRenameFile: left is the replacement, right
        # the exact name. Never depend on replacement order or a last writer.
        self.numeric_renames = {}
        if '_RENAME' in self.seen_tables:
            return
        self.seen_tables.add('_RENAME')
        if lines is None:
            return
        seen = set()
        values = {}
        for line in lines:
            line = line.removesuffix('\r')
            if not line or line.startswith(';'):
                continue
            if (line.count(',') != 1 or any(x in line for x in ('\\', '[', ']', '\x00', '\r'))):
                return
            value, name = (s.strip() for s in line.split(','))
            if name in seen or not name:
                return
            seen.add(name)
            if re.fullmatch(r'0|[1-9][0-9]{0,9}', value) and int(value) <= 2147483647:
                values[name] = value
        self._rename_names = seen
        self.numeric_renames.update(values)

    def table(self, path: str, raw: bytes, *, strict: bool = False) -> None:
        folder, _, filename = path.upper().rpartition('/')
        bank = filename.removesuffix('.CSV')
        if self.native and self.engine_ordered and folder in ('CSV', 'CSV/CHARA') and filename.startswith('CHARA'):
            lines = _dependency_lines(path, raw, strict) or ()
            fields = {}
            for line in lines:
                cells = line.partition(';')[0].split(',')
                key = cells[0].strip()
                if key in ('番号', '名前', '呼び名') and len(cells) >= 2:
                    fields[key] = cells[1].strip() if key not in fields else None
            identity = re.fullmatch(r'Chara([0-9]+) (.+)\.csv', path.rpartition('/')[2], re.I | re.ASCII)
            number = fields.get('番号')
            if number and number.isdecimal():
                number = number.lstrip('0') or '0'
            alias = identity[2] if identity else None
            if identity and identity[1] != number:
                fields['名前'] = None
            self._characters.append((alias, number, fields.get('名前'), fields.get('呼び名')))
            return
        if self.native and folder == 'CSV' and filename == 'VARIABLESIZE.CSV':
            lines = _dependency_lines(path, raw, strict)
            self.sum_sizes = {} if bank in self.seen_tables else _sum_sizes(lines)
            self.seen_tables.add(bank)
            return
        if self.native and folder == 'CSV' and filename == '_RENAME.CSV':
            self._rename_table(_dependency_lines(path, raw, strict))
            return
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
            self.digit_columns = {k: v for k, v in self.digit_columns.items() if k[0] != bank}
            return
        self.seen_tables.add(bank)
        if lines is None:
            return
        rows = []
        numbers = Counter()
        labels = Counter()
        first_index = self.native and self.engine_ordered and bank in FIRST_INDEX_TABLES
        lowest = {}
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
            if strict and (numbers[number] or (label and labels[label] and not first_index)):
                raise ValueError(f'{path}:{row}: ambiguous table entry')
            numbers[number] += 1
            labels[label] += 1
            if first_index:
                lowest[label] = min(number, lowest.get(label, number))
            rows.append((label, Definition(path, row, number)))
        for label, definition in rows:
            # Choose before filtering ambiguous numbers: never fall back to a
            # higher column if the lowest one has conflicting definitions.
            if numbers[definition.number] != 1 or labels[label] != 1 and lowest.get(label) != definition.number:
                continue
            if self.native and re.fullmatch(r'[０-９]\w+', label) and not label.isdecimal():
                self.digit_columns[bank, label] = definition
            elif re.fullmatch(r'[^\W\d]\w*', label) or (
                    self.native and label and label.isprintable() and not label[0].isdigit()
                    and _IDENTIFIER.fullmatch(label)):
                self.names[bank, label] = definition
