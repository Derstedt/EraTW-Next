using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using MinorShift.Emuera.GameData;
using MinorShift.Emuera.GameData.Expression;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.GameData.Function;
using MinorShift.Emuera.Sub;
using J = System.Text.Json.JsonElement;

namespace MinorShift.Emuera.GameData
{
    internal sealed partial class StrForm
    {
        internal static IOperandTerm NativePart(IOperandTerm value, IOperandTerm width = null, SingleTerm left = null) =>
            new FunctionMethodTerm(value.IsInteger ? formatCurlyBrace : formatPercent,
                new IOperandTerm[] { value, width, left });

        internal static IOperandTerm NativeConditional(IOperandTerm test, IOperandTerm yes, IOperandTerm no) =>
            new FunctionMethodTerm(formatYenAt, new[] { test, yes, no });

        internal static StrFormTerm NativeFormat(string[] literals, IOperandTerm[] parts) =>
            new StrFormTerm(new StrForm { strs = literals, terms = parts });
    }
}

namespace MinorShift.Emuera.GameProc
{
    internal sealed partial class ErbLoader
    {
        private static readonly HashSet<string> Banks = new((
            "LOCAL ARG RESULT FLAG TFLAG TARGET MASTER ASSI PLAYER COUNT DAY TIME MONEY SELECTCOM PREVCOM " +
            "NEXTCOM ASSIPLAY ITEM GLOBAL UP DOWN PALAMLV EXPLV EJAC NOITEM LOSEBASE ITEMSALES PBAND BOUGHT " +
            "BASE MAXBASE ABL TALENT EXP MARK PALAM CFLAG TCVAR RELATION EQUIP TEQUIP SOURCE EX JUEL STAIN " +
            "GOTJUEL NOWEX DOWNBASE CUP CDOWN NAME CALLNAME NICKNAME MASTERNAME CSTR NO LOCALS ARGS RESULTS " +
            "STR SAVESTR TSTR GLOBALS ABLNAME TALENTNAME TRAINNAME ITEMNAME FLAGNAME TFLAGNAME CFLAGNAME EQUIPNAME BASENAME " +
            "CHARANUM LINECOUNT ISTIMEOUT LASTLOAD_NO A B C D E F G H I J K L M N O P Q R S T U V W X Y Z").Split(' '));

        private static SingleTerm Literal(J x)
        {
            Typed(x, "Literal", "text");
            return new SingleTerm(Text(x.GetProperty("text")));
        }

        // Also visit calls inside indexed slots, formats and short-circuited operands.
        // Without a worklist (transporting a by-value argument), reject any callback.
        private void CheckReferenceCalls(J term, Stack<int> pending = null)
        {
            if (term.ValueKind == JsonValueKind.Array)
                foreach (J part in term.EnumerateArray()) CheckReferenceCalls(part, pending);
            else if (term.ValueKind == JsonValueKind.Object)
            {
                if (Text(term.GetProperty("type")) is "Method" or "TextMethod" or "Call")
                {
                    Require(pending != null, "reference callback");
                    pending.Push(Number(term.GetProperty("target"), nativeLabels.Length - 1));
                }
                foreach (var field in term.EnumerateObject()) CheckReferenceCalls(field.Value, pending);
            }
        }

        private VariableTerm ReferenceActual(J raw, FunctionLabelLine target, int position)
        {
            // ConvertArg needs the actual token. SetTransporter takes GetArray() from both
            // owned and forwarded vectors; no array element is read at binding time.
            var head = Slot(raw);
            var token = head.Identifier;
            Require(token is UserDefinedVariableToken { IsPrivate: true, IsArray1D: true, IsCharacterData: false, IsConst: false }
                    && raw.GetProperty("indices")[0] is { ValueKind: JsonValueKind.Number } first && first.GetInt32() == 0,
                    "reference actual");
            if (target.MethodType == EraType.String)
                Require(!token.IsReference, "debug reference actual");
            else if (target.Arg.Length == 2)
                Require(!token.IsReference && token.IsString && token.GetLength() >= referenceExtents[target], "reference vector");
            else
            {
                // The reader forwards the very same vector and lends its own by-value scalar.
                var owner = parentProcess.scaningLine as FunctionLabelLine;
                Require(owner != null && owner.MethodType == EraType.Integer && owner.Arg.Length == 2 && ReferenceMethod(owner)
                        && token == owner.Arg[position == 0 ? 0 : 1].Identifier, "reference forwarding");
            }
            return head;
        }

        private VariableTerm Variable(string bank, IOperandTerm[] indices, bool write, bool parameter = false, bool shared = false)
        {
            var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, !shared);
            if (shared) Require(token is UserDefinedVariableToken { IsStatic: true, IsPrivate: false, IsCharacterData: false }
                                or UserDefinedCharaVariableToken { IsCharacterData: true, IsArray1D: true }, "shared bank");
            Require(token != null && (shared || Banks.Contains(bank) || token.IsPrivate) && !token.IsFloat
                    && (!write || (token.IsInteger && bank is not ("CHARANUM" or "LINECOUNT" or "ISTIMEOUT" or "LASTLOAD_NO") && !token.IsConst && !token.IsCalc)), "slot capability");
            if (token.IsPrivate) Require(privateNames.Contains(bank), "private spelling");
            if (token.IsReference)
            {
                // The caller's length is unavailable until IntoFunction installs the array.
                Require(!write && !parameter && token is ReferenceToken { IsPrivate: true, IsOut: false, Dimension: 1 }
                        && indices.Length == 1, "reference read");
                Require(indices[0] is VariableTerm { IsInteger: true } || (indices[0] is SingleTerm literal
                        && literal.Int >= 0 && literal.Int < (token.IsString ? 65536 : 1_000_000)), "reference index");
                return new VariableTerm(token, indices);
            }
            if (token.IsArray2D)
            {
                Require((shared || token is UserDefinedVariableToken { IsPrivate: true, IsStatic: true })
                        && !parameter && !token.IsCharacterData && token.IsInteger && !token.IsSavedata
                        && indices.Length == 2, "matrix dimension");
                for (int i = 0; i < 2; i++)
                    if (indices[i] is SingleTerm cell) Require(cell.Int >= 0 && cell.Int < token.GetLength(i), "matrix range");
            }
            else
            {
                int dimensions = (token.IsArray1D ? 1 : 0) + (token.IsCharacterData ? 1 : 0);
                Require(!token.IsArray3D && dimensions == indices.Length, "slot dimension");
                if (token.IsArray1D && !parameter && indices[^1] is SingleTerm index)
                    Require(index.Int >= 0 && index.Int < token.GetLength(), "slot range");
            }
            return new VariableTerm(token, indices);
        }

        // Ordinary updates may read an index twice. Only fixed EXP updates admit methods
        // here; IndexedStore binds its single-use axis separately, never via Slot(write: true).
        private static bool AllowedIndex(J x, bool expAxis = false)
        {
            if (x.ValueKind is JsonValueKind.Number or JsonValueKind.String) return true;
            if (Nil(x)) return expAxis; // Builtin validates the only legal omission.
            bool Child(J part) => AllowedIndex(part, expAxis);
            return Text(x.GetProperty("type")) switch {
                // Only the outer EXP axes have per-invocation storage. A nested
                // variable read must not re-enter while its indices are evaluated.
                "Slot" => x.GetProperty("indices").EnumerateArray().All(i => AllowedIndex(i)),
                "Index" or "KeywordIndex" => Child(x.GetProperty("value")),
                "Literal" or "CsvText" or "StyleRead" => true,
                "Method" when expAxis => x.GetProperty("args").EnumerateArray().All(Child),
                "Expr" or "Builtin" => x.GetProperty("args").EnumerateArray().All(Child),
                "Choice" => Child(x.GetProperty("test")) && Child(x.GetProperty("yes")) && Child(x.GetProperty("no")),
                _ => false
            };
        }

        private VariableTerm Slot(J value, bool write = false, bool parameter = false, bool textDestination = false,
                                  bool expUpdate = false, bool priceField = false, bool tcvarSet = false)
        {
            Typed(value, "Slot", "bank", "indices");
            string bank = Id(value.GetProperty("bank"));
            var indices = Items(value.GetProperty("indices"), 2);
            bool shared = sharedNames.TryGetValue(bank, out var spelling);
            if (shared) Require(!parameter && spelling == bank, "shared slot");
            var args = indices.Select<J, IOperandTerm>((i, position) =>
            {
                if (i.ValueKind == JsonValueKind.Number) return new SingleTerm(Number(i, int.MaxValue));
                if (i.ValueKind == JsonValueKind.String)
                {
                    var index = Variable(Id(i), new IOperandTerm[] { new SingleTerm(0) }, false);
                    Require(index.IsInteger && !index.Identifier.IsPrivate && !index.Identifier.IsCharacterData, "index bank");
                    return index;
                }
                J expr = i.GetProperty("value");
                if (write || textDestination)
                    Require(AllowedIndex(expr, expUpdate && bank == "EXP"), "effectful destination index");
                if (i.GetProperty("type").ValueEquals("KeywordIndex"))
                {
                    Typed(i, "KeywordIndex", "value");
                    if (bank == "TCVAR")
                    {
                        Require(tcvarSet && write && !shared && position == 1 && !privateNames.Contains(bank), "TCVAR destination");
                        // The actor is ARG:0 or an exact private integer cell. Never
                        // evaluate either axis here, even to validate a column name.
                        J actor = indices[0];
                        if (actor.ValueKind == JsonValueKind.String)
                            Require(actor.ValueEquals("ARG") && !privateNames.Contains("ARG") && !sharedNames.Contains("ARG"),
                                    "TCVAR ARG");
                        else
                        {
                            Typed(actor, "Index", "value");
                            J row = actor.GetProperty("value");
                            Typed(row, "Slot", "bank", "indices");
                            Require(privateNames.Contains(Id(row.GetProperty("bank"))), "TCVAR private actor");
                            Number(Items(row.GetProperty("indices"), 1, 1)[0], 0);
                        }
                        Typed(expr, "Slot", "bank", "indices");
                        Number(Items(expr.GetProperty("indices"), 1, 1)[0], 0);
                        var column = Slot(expr);
                        Require(column.IsString && column.Identifier is UserDefinedVariableToken {
                            IsPrivate: true, IsArray1D: true, IsReference: false, IsCharacterData: false,
                            IsConst: false, IsForbid: false }, "TCVAR private key");
                        return new VariableStrArgTerm(VariableCode.TCVAR, column, position, bank);
                    }
                    var code = (bank, position) switch {
                        ("FLAG", 0) => VariableCode.FLAG,
                        ("EQUIP", 1) => VariableCode.EQUIP,
                        ("TALENT", 1) => VariableCode.TALENT,
                        ("CFLAG", 1) => VariableCode.CFLAG,
                        ("BASE", 1) => VariableCode.BASE,
                        ("MAXBASE", 1) => VariableCode.MAXBASE,
                        _ => throw Reject("keyword dimension")
                    };
                    var key = Slot(expr);
                    Require(key.IsString, "keyword type");
                    // Preserve the host's runtime lookup and errors for empty or unknown names.
                    return new VariableStrArgTerm(code, key, position, bank);
                }
                Typed(i, "Index", "value");
                if (!write && !shared && bank == "TALENT" && position == 1 && expr.ValueKind == JsonValueKind.Object
                    && expr.GetProperty("type").ValueEquals("GetNum") && expr.GetProperty("bank").ValueEquals("TALENT"))
                    return GetNum(expr, talentColumn: true);
                return Integer(expr);
            }).ToArray();
            if (DirectNameTable(bank))
            {
                Require(!write && !parameter && !textDestination && !priceField && !shared && args.Length == 1,
                        "name table cell");
                if (indices[0].ValueKind == JsonValueKind.Object)
                {
                    // Integer() has bound the nested slot. Check its shape without reading it.
                    J sourceCell = indices[0].GetProperty("value");
                    Require(sourceCell.GetProperty("type").ValueEquals("Slot") && args[0] is VariableTerm {
                        IsInteger: true, Identifier: UserDefinedVariableToken { IsArray1D: true,
                            IsConst: false, IsCharacterData: false, IsReference: false, IsForbid: false }
                    }, "name table axis");
                    Number(Items(sourceCell.GetProperty("indices"), 1, 1)[0], 0);
                }
                var table = NameTable(bank);
                if (args[0] is SingleTerm column)
                    Require(column.Int < 1_000_000 && column.Int < table.GetLength(), "name table index");
                return new VariableTerm(table, args);
            }
            if (priceField)
            {
                Require(bank == "ITEMPRICE" && !write && !parameter && !textDestination && !shared
                        && !privateNames.Contains(bank) && args.Length == 1, "price field");
                var price = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, false);
                Require(price is { Code: VariableCode.ITEMPRICE, IsInteger: true, IsArray1D: true, IsConst: true,
                    IsForbid: false, IsCharacterData: false, IsReference: false }, "price table");
                if (args[0] is SingleTerm fixedIndex)
                    Require(fixedIndex.Int >= 0 && fixedIndex.Int < price.GetLength(), "price index");
                else Require(PriceCell(args[0]), "price axis");
                return new VariableTerm(price, args);
            }
            var term = Variable(bank, args, write, parameter, shared);
            if (bank == "TCVAR" && args.Length == 2 && args[1] is VariableStrArgTerm)
            {
                Require(term.Identifier is { Code: VariableCode.TCVAR, IsCharacterData: true, IsArray1D: true,
                            IsReference: false, IsForbid: false } && term.Identifier.GetLength() > 0, "TCVAR table");
                Require(args[0] is VariableTerm { IsInteger: true, Identifier: { IsArray1D: true, IsCharacterData: false,
                            IsReference: false, IsForbid: false, IsConst: false } } owner
                        && (indices[0].ValueKind == JsonValueKind.String ? owner.Identifier.Code == VariableCode.ARG
                            : owner.Identifier is UserDefinedVariableToken { IsPrivate: true }), "TCVAR actor");
            }
            if (shared && term.Identifier.IsConst && indices.Length == 1 && indices[0].ValueKind == JsonValueKind.Object)
            {
                // Validate only the wire bound. Integer already bound RAND as a live VariableTerm.
                var axisValue = indices[0].GetProperty("value");
                if (axisValue.ValueKind == JsonValueKind.Object && axisValue.GetProperty("type").ValueEquals("RandomIndex"))
                {
                    Require(!write && !textDestination && term.Identifier is { IsArray1D: true, IsInteger: true,
                            IsCharacterData: false, IsReference: false, IsForbid: false }, "const random index");
                    Number(axisValue.GetProperty("bound"), term.Identifier.GetLength(), 1);
                }
            }
            if (!write && term.Identifier is { IsPrivate: true, IsArray2D: true })
                Require(AllowedIndex(value), "effectful private matrix index");
            if (textDestination)
            {
                Require(shared || term.Identifier.IsPrivate || bank is "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR" or "GLOBALS" or "CSTR",
                        "string destination");
                Require(term.Identifier is { IsString: true, IsArray1D: true, IsConst: false, IsCalc: false, IsReference: false }
                        && term.Identifier.IsCharacterData == (bank == "CSTR" || term.Identifier is UserDefinedCharaVariableToken),
                        "string capability");
            }
            return term;
        }

        private VariableTerm DirectIntCell(J value)
        {
            Number(Items(value.GetProperty("indices"), 1, 1)[0], int.MaxValue);
            var cell = Slot(value);
            Require(cell.IsInteger && !cell.Identifier.IsReference, "direct integer cell");
            return cell;
        }

        private IOperandTerm ColorValue(J value, bool foreground = false)
        {
            if (value.ValueKind == JsonValueKind.Number)
            {
                // Packed operand, never a single component. Leave RGB extraction to the host.
                long packed = value.GetInt64();
                Require(packed != long.MinValue, "color decimal magnitude");
                return new SingleTerm(packed);
            }
            if (foreground && value.GetProperty("type").ValueEquals("Choice"))
            {
                Typed(value, "Choice", "test", "yes", "no");
                Require(PricePair(value.GetProperty("test"), "==", out var pair), "color equality");
                IOperandTerm Arm(J arm) => arm.ValueKind == JsonValueKind.Number
                    ? new SingleTerm(Number(arm, 0xffffff)) : DirectIntCell(arm);
                IOperandTerm right = pair[1].ValueKind == JsonValueKind.Number
                    ? new SingleTerm(pair[1].GetInt64()) : DirectIntCell(pair[1]);
                Require(right is not SingleTerm literal || literal.Int >= 0, "color test");
                var test = OperatorMethodManager.ReduceBinaryTerm(Binary("=="), DirectIntCell(pair[0]), right);
                return OperatorMethodManager.ReduceTernaryTerm(test, Arm(value.GetProperty("yes")), Arm(value.GetProperty("no")));
            }
            Require(Text(value.GetProperty("type")) is "Builtin" or "StyleRead" or "Method" or "Slot", "color operand");
            return Integer(value);
        }

        private IOperandTerm StyleValue(J value, int max)
        {
            if (value.ValueKind == JsonValueKind.Number) return new SingleTerm(Number(value, max));
            // A literal zero index only, never a computed expression that happens to reduce to zero.
            Number(Items(value.GetProperty("indices"), 1, 1)[0], 0);
            var term = Slot(value);
            Require(term.IsInteger && term.Identifier is UserDefinedVariableToken { IsPrivate: true, IsStatic: true }
                    && term.Identifier.GetLength() == 1, "style slot");
            return term;
        }

        private static OperatorCode Binary(string op) => op switch {
            "+" => OperatorCode.Plus, "-" => OperatorCode.Minus, "*" => OperatorCode.Mult,
            "/" => OperatorCode.Div, "%" => OperatorCode.Mod, "==" => OperatorCode.Equal,
            "!=" => OperatorCode.NotEqual, "<" => OperatorCode.Less, ">" => OperatorCode.Greater,
            "<=" => OperatorCode.LessEqual, ">=" => OperatorCode.GreaterEqual, "&&" => OperatorCode.And,
            "||" => OperatorCode.Or, "&" => OperatorCode.BitAnd, "|" => OperatorCode.BitOr,
            "^^" => OperatorCode.Xor, "!&" => OperatorCode.Nand, "!|" => OperatorCode.Nor,
            "^" => OperatorCode.BitXor, ">>" => OperatorCode.RightShift, "<<" => OperatorCode.LeftShift,
            _ => throw Reject("operator")
        };

        private static readonly string[] PureBuiltins = {
            "VARSIZE", "SUMARRAY",
            "STRLENS", "STRFIND", "STRFINDU", "UNICODE", "SUBSTRING", "SUBSTRINGU", "REPLACE", "TOSTR", "TOINT", "ISNUMERIC",
            "SPRITEHEIGHT", "SPRITEWIDTH", "MESSKIP", "GETCONFIG", "GETCONFIGS",
            "MAX", "MIN", "LIMIT", "ABS", "INRANGE", "GETBIT", "FINDELEMENT", "GROUPMATCH", "STRCOUNT",
            "CSVNAME", "CSVNICKNAME", "CSVMASTERNAME", "CSVMARK", "CSVRELATION", "CSVEQUIP", "CSVJUEL",
            "TOLOWER", "TOHALF", "GETEXPLV", "GETBGCOLOR", "GETDEFBGCOLOR", "GETFOCUSCOLOR", "ISSKIP",
            "GETDEFCOLOR", "GETFONT", "CURRENTREDRAW", "TOUPPER", "CHARATU", "STRLENSU",
            "GETPALAMLV", "CHKFONT", "SPRITECREATED", "CSVEXP", "CSVABL", "CSVBASE", "CSVCFLAG", "CSVTALENT", "CSVCALLNAME", "POWER", "SQRT", "MATCH",
            "FINDCHARA", "CMATCH", "SUMCARRAY", "EXISTCSV", "NOSAMES", "ALLSAMES", "LINEISEMPTY", "GETNUM", "ESCAPE", "TOFULL", "MONEYSTR"
        };

        // Native Restructure checks a foldable GETNUM column via CheckElement. Bound IR
        // keeps the lookup live; do the same check on that single result, not on
        // dynamic keys (which go through the host's SparseArray indexer).
        private sealed class TalentColumn(IOperandTerm lookup, VariableToken table) : IOperandTerm(EraType.Integer)
        {
            public override long GetIntValue(ExpressionMediator exm)
            {
                long column = lookup.GetIntValue(exm);
                if (column < 0 || column >= table.GetLength())
                    table.CheckElement(new long[] { 0, column }, new[] { false, true });
                return column;
            }
        }

        private IOperandTerm GetNum(J x, bool talentColumn = false, bool csvTalent = false)
        {
            Typed(x, "GetNum", "bank", "key");
            string bank = Id(x.GetProperty("bank"));
            Require(nativeBuiltins.Contains("GETNUM") && bank is "TALENT" or "ABL" or "EXP" or "PALAM" or "MARK"
                    or "BASE" or "EQUIP" or "TEQUIP" or "FLAG" or "TFLAG" or "CFLAG" or "TCVAR" or "SOURCE"
                    or "EX" or "STAIN" or "CSTR" or "ITEM", "getnum table");
            // GETNUM inspects only the table identity. No character or array element is read.
            var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, false);
            var key = Operand(x.GetProperty("key"));
            Require(token is { IsArray1D: true, IsPrivate: false } && token.Code.ToString() == bank && key.IsString, "getnum arguments");
            if (csvTalent)
                Require(bank == "TALENT" && key is SingleTerm or VariableTerm { isAllConst: true, Identifier.IsReference: false },
                        "csv talent key");
            var table = new VariableTerm(token, Array.Empty<IOperandTerm>());
            var result = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, "GETNUM", new IOperandTerm[] { table, key }, false);
            Require(result is FunctionMethodTerm && result.IsInteger, "getnum builtin");
            bool fixedKey = key is SingleTerm or VariableTerm { isAllConst: true, Identifier.CanRestructure: true };
            return talentColumn && fixedKey ? new TalentColumn(result, token) : result;
        }

        // Inspect only signed integer literals. A live endpoint (or omitted end) stays on the native call.
        private static void CheckBuiltinBound(J raw, long maximum)
        {
            bool negative = false;
            while (raw.ValueKind == JsonValueKind.Object && raw.GetProperty("type").ValueEquals("Expr")
                    && raw.GetProperty("args").GetArrayLength() == 1)
            {
                string op = Text(raw.GetProperty("op"));
                if (op is not ("+" or "-")) return;
                negative ^= op == "-";
                raw = raw.GetProperty("args")[0];
            }
            if (raw.ValueKind == JsonValueKind.Number)
            {
                long n = raw.GetInt64();
                Require(negative ? n <= 0 && n >= -maximum : n >= 0 && n <= maximum, "builtin bound");
            }
        }

        private static readonly HashSet<string> SearchNames = new HashSet<string>((
            "TALENTNAME EXPNAME MARKNAME PALAMNAME ITEMNAME TRAINNAME SOURCENAME EXNAME EQUIPNAME " +
            "TEQUIPNAME FLAGNAME TFLAGNAME CFLAGNAME TCVARNAME CSTRNAME STAINNAME CDFLAGNAME1 " +
            "CDFLAGNAME2 STRNAME TSTRNAME SAVESTRNAME GLOBALNAME GLOBALSNAME DAYNAME TIMENAME " +
            "MONEYNAME"
        ).Split(' '));

        private IOperandTerm SearchHead(J x)
        {
            if (x.ValueKind != JsonValueKind.Object || !x.GetProperty("type").ValueEquals("Slot")) return Operand(x);
            string bank = Id(x.GetProperty("bank"));
            if (!SearchNames.Contains(bank)) return Operand(x);
            Typed(x, "Slot", "bank", "indices");
            Number(Items(x.GetProperty("indices"), 1, 1)[0], 0);
            return new VariableTerm(NameTable(bank), new IOperandTerm[] { new SingleTerm(0) });
        }

        private static bool DirectNameTable(string bank) =>
            bank != null && SearchNames.Contains(bank) && !Banks.Contains(bank);

        private VariableToken NameTable(string bank)
        {
            var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, false);
            Require(!sharedNames.Contains(bank) && !privateNames.Contains(bank) && token is {
                IsConst: true, IsString: true, IsArray1D: true, IsForbid: false, IsCharacterData: false,
                IsReference: false, IsPrivate: false
            }, "search name table");
            return token;
        }

        private IOperandTerm Builtin(J x)
        {
            Typed(x, "Builtin", "name", "args");
            string name = Text(x.GetProperty("name"));
            Require(name is not ("GETNUM" or "RAND") && nativeBuiltins.Contains(name), "unsupported or shadowed builtin");
            bool noArgs = name is "GETDEFCOLOR" or "GETFONT" or "CURRENTREDRAW" or "LINEISEMPTY" or "MESSKIP"
                or "GETBGCOLOR" or "GETDEFBGCOLOR" or "GETFOCUSCOLOR" or "ISSKIP";
            var raw = Items(x.GetProperty("args"), noArgs ? 0 : 256, noArgs ? 0 : 1);
            if (name == "VARSIZE")
            {
                Require(raw.Length is 1 or 2, "varsize arity");
                if (raw.Length == 2) Number(raw[1], 0);
                Typed(raw[0], "Literal", "text");
                string bank = Text(raw[0].GetProperty("text"));
                Require(bank is "TALENT" or "ABL" or "EXP" or "PALAM" or "MARK" or "BASE" or "EQUIP" or "TEQUIP"
                    or "FLAG" or "TFLAG" or "CFLAG" or "TCVAR" or "SOURCE" or "EX" or "STAIN" or "CSTR" or "ITEM"
                    or "ABLNAME" or "BASENAME" or "GLOBAL" or "GLOBALS" or "SAVESTR" or "TSTR" or "STR" or "RESULT"
                    || SearchNames.Contains(bank), "varsize bank");
                var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true);
                Require(token is { IsArray1D: true, IsForbid: false, IsPrivate: false, IsReference: false }
                        && token.Code.ToString() == bank && !sharedNames.Contains(bank), "varsize identity");
            }
            if (name is "GETCONFIG" or "GETCONFIGS")
            {
                Require(raw.Length == 1, "layout arguments");
                Typed(raw[0], "Literal", "text");
                string key = Text(raw[0].GetProperty("text"));
                Require(name == "GETCONFIG"
                    ? key is "ウィンドウ幅" or "フォントサイズ" or "一行の高さ" or "PRINTCを並べる数" or "PRINTCの文字数"
                        or "WINDOW WIDTH" or "FONT SIZE" or "LINE HEIGHT" or "ITEMS PER LINE FOR PRINTC"
                        or "NUMBER OF ITEM CHARACTERS FOR PRINTC"
                    : key is "フォント名" or "描画インターフェース" or "FONT NAME" or "DRAWING INTERFACE", "layout key");
            }
            // Only FINDELEMENT(array, match, start, , exact) may omit an operand. The
            // native method reads the current array length for the null end at execution.
            var args = raw.Select((arg, i) => name == "FINDELEMENT" && raw.Length == 5 && i == 3 && Nil(arg)
                ? null : name == "FINDELEMENT" && i == 0 ? SearchHead(arg)
                : name == "CSVTALENT" && i == 1 ? GetNum(arg, csvTalent: true) : Operand(arg)).ToArray();
            // Some dialect projections check only arity or also advertise non-scalar overloads.
            Require(name switch {
                "ABS" or "LIMIT" => args.All(a => a.IsInteger),
                "GETPALAMLV" or "GETEXPLV" or "POWER" or "GETBIT" => args.Length == 2 && args.All(a => a.IsInteger),
                "CHKFONT" or "SPRITECREATED" or "SPRITEHEIGHT" or "SPRITEWIDTH" or "ESCAPE" or "TOFULL" or "STRLENS"
                    or "TOLOWER" or "TOHALF"
                    => args.Length == 1 && args[0].IsString,
                "STRFINDU" => args.Length is 2 or 3 && args[0].IsString && args[1].IsString
                           && (args.Length == 2 || args[2].IsInteger),
                "MONEYSTR" => args[0].IsInteger && (args.Length == 1 || args.Length == 2 && args[1].IsString),
                "EXISTCSV" or "SQRT" or "UNICODE" => args.Length == 1 && args[0].IsInteger,
                "CSVEXP" or "CSVABL" or "CSVBASE" or "CSVCFLAG" or "CSVMARK" or "CSVRELATION" or "CSVEQUIP" or "CSVJUEL"
                    => args.Length is 2 or 3 && args.All(a => a.IsInteger),
                "CSVTALENT" => args.Length == 2 && args.All(a => a.IsInteger)
                    && args[0] is SingleTerm or VariableTerm { isAllConst: true, Identifier.IsReference: false },
                "CSVCALLNAME" or "CSVNAME" or "CSVNICKNAME" or "CSVMASTERNAME"
                    => args.Length is 1 or 2 && args.All(a => a.IsInteger),
                "NOSAMES" or "ALLSAMES" => args.Length >= 2 && args.All(a => a.GetEraType() == args[0].GetEraType()),
                // Pass the live head, not its first value. Only FINDELEMENT admits named system banks.
                "MATCH" or "FINDELEMENT" => args.Length >= 2 && args.Length <= (name == "MATCH" ? 4 : 5)
                    && args[0] is VariableTerm { Identifier: { IsArray1D: true, IsCharacterData: false, IsReference: false },
                        isAllConst: true } array
                    && (array.Identifier.IsPrivate || name == "FINDELEMENT" && (
                        array.IsInteger && array.Identifier is UserDefinedVariableToken { IsStatic: true }
                            && sharedNames.Contains(Id(raw[0].GetProperty("bank")))
                        || SearchNames.Contains(Id(raw[0].GetProperty("bank")))
                        || Id(raw[0].GetProperty("bank")) is
                        ("ABLNAME" or "BASENAME" or "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR"
                        or "GLOBALS" or "FLAG" or "TFLAG" or "LOCAL" or "ARG" or "RESULT" or "TARGET")))
                    && (array.IsInteger || array.IsString) && array.GetEraType() == args[1].GetEraType()
                    && args.Skip(2).All(a => a == null || a.IsInteger),
                // Slot already checks the fixed column against the live table length.
                // Keep the VariableTerm intact for the host's character-range checks.
                "SUMCARRAY" => args.Length == 1 && args[0] is VariableTerm { IsInteger: true,
                    Identifier: { IsCharacterData: true, IsArray1D: true, IsReference: false, IsForbid: false } } sum
                    && sum.Identifier is not UserDefinedCharaVariableToken && raw[0].GetProperty("type").ValueEquals("Slot")
                    && raw[0].GetProperty("indices")[1].ValueKind == JsonValueKind.Number
                    && (raw[0].GetProperty("indices")[0].ValueKind == JsonValueKind.Number
                        || raw[0].GetProperty("indices")[0].ValueKind == JsonValueKind.String
                           && raw[0].GetProperty("indices")[0].GetString() is "TARGET" or "MASTER"),
                "FINDCHARA" or "CMATCH" => args.Length is >= 2 and <= 4 && args[0] is VariableTerm { Identifier.IsCharacterData: true } field
                               && field.Identifier is not UserDefinedCharaVariableToken
                               && args[0].GetEraType() == args[1].GetEraType() && args.Skip(2).All(a => a.IsInteger),
                "TOINT" => args.Length == 1 && args[0].GetEraType() == EraType.String,
                "REPLACE" => args.Length == 3 && args.All(a => a.GetEraType() == EraType.String),
                _ => true
            }, "builtin arguments");
            if (name == "UNICODE") CheckBuiltinBound(raw[0], 0xffff);
            if (name == "SUMARRAY")
            {
                Require(args.Length is >= 1 and <= 3 && args.All(a => a.IsInteger)
                        && raw[0].GetProperty("type").ValueEquals("Slot") && args[0] is VariableTerm, "sumarray arguments");
                var token = ((VariableTerm)args[0]).Identifier;
                string bank = Id(raw[0].GetProperty("bank"));
                var axes = Items(raw[0].GetProperty("indices"), 2, 1);
                if (axes.Length == 2)
                {
                    // Slot has already resolved spelling, dimensions and the actual head.
                    // Never call GetLength() without a dimension on a matrix.
                    bool matrix = token is UserDefinedVariableToken { IsArray2D: true, IsCharacterData: false, IsStatic: true }
                        && (token.IsPrivate || sharedNames.Contains(bank));
                    bool character = token.IsCharacterData && token.IsArray1D && !token.IsPrivate
                        && (token is UserDefinedCharaVariableToken ? sharedNames.Contains(bank)
                            : !sharedNames.Contains(bank) && token.Code.ToString() == bank);
                    Require(raw.Length == 3 && (matrix || character) && !token.IsReference && !token.IsForbid
                            && !token.IsConst && !token.IsCalc, "sumarray row");
                    int width = matrix ? token.GetLength(1) : token.GetLength();
                    Number(axes[1], width - 1);
                    if (axes[0].ValueKind == JsonValueKind.Number)
                        Number(axes[0], matrix ? token.GetLength(0) - 1 : int.MaxValue);
                    else
                    {
                        J source = axes[0];
                        if (source.ValueKind == JsonValueKind.Object)
                        {
                            Typed(source, "Index", "value");
                            J cell = source.GetProperty("value");
                            Typed(cell, "Slot", "bank", "indices");
                            Number(Items(cell.GetProperty("indices"), 1, 1)[0], 0);
                            source = cell.GetProperty("bank");
                        }
                        Require(Id(source) is "TARGET" or "MASTER" or "ASSI" or "PLAYER" or "ARG" or "LOCAL"
                                or "RESULT" or "FLAG" or "TFLAG" or "GLOBAL", "sumarray row bank");
                    }
                    Number(raw[1], width);
                    Number(raw[2], width);
                }
                else
                {
                    Require(token is { IsArray1D: true, IsCharacterData: false, IsReference: false, IsForbid: false, IsConst: false }
                            && (token.IsPrivate || sharedNames.Contains(bank)
                                || bank is "FLAG" or "TFLAG" or "GLOBAL" or "ITEM" or "RESULT" or "LOCAL" or "ARG"), "sumarray head");
                    // Slot checked the actual array bound. No computed or effectful head.
                    int axis = Number(axes[0], token.GetLength() - 1);
                    Require(axis == 0 || token.IsPrivate || sharedNames.Contains(bank)
                            || bank == "LOCAL" && parentProcess.scaningLine is FunctionLabelLine owner
                               && axis < owner.LocalLength, "sumarray axis");
                    for (int i = 1; i < raw.Length; ++i) CheckBuiltinBound(raw[i], token.GetLength());
                }
            }
            if (name is "MATCH" or "FINDELEMENT")
            {
                Require(raw[0].GetProperty("type").ValueEquals("Slot"), "array head");
                var head = ((VariableTerm)args[0]).Identifier;
                var cell = Items(raw[0].GetProperty("indices"), 1, 1)[0];
                if (head is UserDefinedVariableToken { IsConst: true, IsPrivate: false, IsStatic: true })
                {
                    // The checked head is not the start. Leave the array and ARG live.
                    Require(name == "FINDELEMENT" && raw.Length == 4 && head.IsInteger && !head.IsForbid
                            && args[1] is VariableTerm { isAllConst: true, Identifier.Code: VariableCode.ARG }
                            && raw[1].GetProperty("type").ValueEquals("Slot")
                            && raw[1].GetProperty("bank").ValueEquals("ARG"), "const vector search");
                    Number(cell, head.GetLength() - 1);
                    Number(Items(raw[1].GetProperty("indices"), 1, 1)[0], int.MaxValue);
                    Number(raw[2], 0);
                    Number(raw[3], head.GetLength(), 1);
                }
                else Number(cell, 0);
                if (head.IsPrivate || head is UserDefinedVariableToken)
                    for (int i = 2; i < raw.Length && i < 4; ++i) CheckBuiltinBound(raw[i], head.GetLength());
            }
            // The active registry also checks arity, types and array arguments. Do not fold or evaluate here.
            var term = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, name, args, false);
            Require(term is FunctionMethodTerm && (name switch {
                "CSVNAME" or "CSVNICKNAME" or "CSVMASTERNAME" or "TOLOWER" or "TOHALF" => term.IsString,
                "CSVMARK" or "CSVRELATION" or "CSVEQUIP" or "CSVJUEL" or "GETEXPLV"
                    or "GETBGCOLOR" or "GETDEFBGCOLOR" or "GETFOCUSCOLOR" or "ISSKIP" => term.IsInteger,
                "UNICODE" or "GETCONFIGS" => term.IsString,
                "VARSIZE" or "SUMARRAY" or "GETCONFIG" or "MESSKIP" => term.IsInteger,
                "STRFINDU" or "SPRITEHEIGHT" or "SPRITEWIDTH" or "MATCH" or "FINDELEMENT" or "SUMCARRAY" or "CSVTALENT" => term.IsInteger,
                _ => term.GetEraType() is EraType.Integer or EraType.String
            }), "builtin contract");
            return term;
        }

        // Match the complete MIN/MAX pair before binding. PricePair checks only
        // a typed binary Expr; it does not bind or authorize a price-table read.
        private static bool RangeExtreme(J value, string name, string op)
        {
            if (value.ValueKind != JsonValueKind.Object || !value.GetProperty("type").ValueEquals("Builtin")
                    || !value.GetProperty("name").ValueEquals(name)) return false;
            var args = Items(value.GetProperty("args"), 2, 2);
            static bool Cell(J x) => x.ValueKind == JsonValueKind.Object && x.GetProperty("type").ValueEquals("Slot")
                && x.GetProperty("indices").EnumerateArray().All(i => i.ValueKind is JsonValueKind.Number or JsonValueKind.String);
            return Cell(args[0]) && PricePair(args[1], op, out var delta) && delta.All(Cell);
        }

        private IOperandTerm Operand(J x) => BindOperand(x, returnRoot: false);

        private IOperandTerm BindOperand(J x, bool returnRoot)
        {
            if (x.ValueKind == JsonValueKind.Number) return new SingleTerm(x.GetInt64());
            switch (Text(x.GetProperty("type")))
            {
                case "Slot": return Slot(x);
                case "Literal": return Literal(x);
                case "ConditionalText": return FormPart(x); // Same lazy formatYenAt when used as a string argument.
                case "Builtin": return Builtin(x);
                case "GetNum": return GetNum(x);
                case "TextChoice":
                {
                    Typed(x, "TextChoice", "test", "yes", "no");
                    var test = Integer(x.GetProperty("test"));
                    var yes = Operand(x.GetProperty("yes"));
                    var no = Operand(x.GetProperty("no"));
                    Require(yes.IsString && no.IsString, "string choice arms");
                    // Bind both arms; only TernaryIntStrStr reads the selected value.
                    return OperatorMethodManager.ReduceTernaryTerm(test, yes, no);
                }
                case "Choice":
                    Typed(x, "Choice", "test", "yes", "no");
                    return OperatorMethodManager.ReduceTernaryTerm(Integer(x.GetProperty("test")),
                        Integer(x.GetProperty("yes")), Integer(x.GetProperty("no")));
                case "CsvText":
                    Typed(x, "CsvText", "number", "index");
                    // Template lookup is not CSTR on a live character. Let the host handle absent data and bounds.
                    J number = x.GetProperty("number");
                    IOperandTerm template;
                    if (number.ValueKind == JsonValueKind.Number)
                        template = new SingleTerm(Number(number, int.MaxValue));
                    else
                    {
                        Require(Items(number.GetProperty("indices"), 2).All(i => i.ValueKind == JsonValueKind.Number), "csv cell");
                        template = Slot(number);
                        Require(template.IsInteger, "csv template number");
                    }
                    var csv = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, "CSVCSTR", new IOperandTerm[] {
                        template,
                        new SingleTerm(Number(x.GetProperty("index"), int.MaxValue))
                    }, false);
                    Require(csv is FunctionMethodTerm && csv.GetEraType() == EraType.String, "csv text builtin");
                    return csv;
                case "StyleRead":
                    Typed(x, "StyleRead", "name");
                    string name = Text(x.GetProperty("name"));
                    Require(name is "GETCOLOR" or "GETSTYLE", "style read");
                    // Null label dictionary: use the selected built-in surface only, never lazy/user lookup.
                    var read = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, name, Array.Empty<IOperandTerm>(), false);
                    Require(read is FunctionMethodTerm && read.IsInteger, "style builtin");
                    return read;
                case "Method": case "TextMethod":
                    var (label, actuals) = Bind(x, x.GetProperty("type").ValueEquals("Method") ? EraType.Integer : EraType.String);
                    return UserDefinedMethodTerm.Create(label, actuals, out _) ?? throw Reject("method binding");
                case "RandomRange":
                    Typed(x, "RandomRange", "low", "high");
                    Require(!Config.CompatiRAND && nativeBuiltins.Contains("RAND"), "random policy");
                    J lowValue = x.GetProperty("low"), highValue = x.GetProperty("high");
                    IOperandTerm low, upperSum = null;
                    if (lowValue.ValueKind == JsonValueKind.Number)
                        low = new SingleTerm(Number(lowValue, 1));
                    else if (RangeExtreme(lowValue, "MIN", "-"))
                    {
                        Require(PricePair(highValue, "+", out var sum) && RangeExtreme(sum[0], "MAX", "+")
                                && sum[1].ValueKind == JsonValueKind.Number && sum[1].GetInt64() >= 0, "min/max bounds");
                        low = Integer(lowValue);
                    }
                    else if (returnRoot && PricePair(highValue, "+", out var upperParts))
                    {
                        low = DirectIntCell(lowValue);
                        long delta = upperParts[1].GetInt64();
                        Require(delta >= 0, "upper offset");
                        upperSum = OperatorMethodManager.ReduceBinaryTerm(Binary("+"),
                            DirectIntCell(upperParts[0]), new SingleTerm(delta));
                    }
                    else
                    {
                        Require(lowValue.GetProperty("type").ValueEquals("Slot") && AllowedIndex(lowValue)
                                && highValue.GetProperty("type").ValueEquals("Slot") && AllowedIndex(highValue), "live bounds");
                        low = Integer(lowValue);
                    }
                    var high = upperSum ?? Integer(highValue);
                    Require(high is not SingleTerm fixedHigh || low is SingleTerm fixedLow && fixedHigh.Int > fixedLow.Int,
                            "random interval");
                    if (highValue.ValueKind == JsonValueKind.Object && highValue.GetProperty("type").ValueEquals("Expr"))
                        Require(!highValue.GetProperty("op").ValueEquals("-") || highValue.GetProperty("args").GetArrayLength() != 1,
                                "random bound");
                    // RandMethod evaluates both bounds in order, checks the interval, then draws once.
                    var range = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, "RAND",
                        new IOperandTerm[] { low, high }, false);
                    Require(range is FunctionMethodTerm && range.IsInteger, "random builtin");
                    return range;
                case "RandomIndex":
                    Typed(x, "RandomIndex", "bound");
                    var upper = Integer(x.GetProperty("bound"));
                    Require(!Config.CompatiRAND && (upper is not SingleTerm fixedLimit || fixedLimit.Int > 0), "random bound");
                    // RandToken evaluates the bound once and rejects a nonpositive runtime value.
                    return new VariableTerm(GlobalStatic.IdentifierDictionary.GetVariableToken("RAND", null, false),
                        new[] { upper });
                case "Draw":
                    Typed(x, "Draw", "bound", "modulo");
                    long bound = x.GetProperty("bound").GetInt64();
                    J modulo = x.GetProperty("modulo");
                    Require(Config.CompatiRAND ? bound == 32768 && !Nil(modulo) : Nil(modulo), "random policy");
                    long limit = Nil(modulo) ? bound : modulo.GetInt64();
                    Require(limit > 0, "random limit");
                    return new VariableTerm(GlobalStatic.IdentifierDictionary.GetVariableToken("RAND", null, false),
                        new IOperandTerm[] { new SingleTerm(limit) });
                case "Expr":
                    Typed(x, "Expr", "op", "args");
                    string op = Text(x.GetProperty("op"));
                    var args = Items(x.GetProperty("args"), 2, 1).Select(Operand).ToArray();
                    if (args.Length == 1)
                    {
                        Require(args[0].IsInteger, "unary type");
                        return OperatorMethodManager.ReduceUnaryTerm(op switch {
                            "+" => OperatorCode.Plus, "-" => OperatorCode.Minus, "!" => OperatorCode.Not,
                            "~" => OperatorCode.BitNot, _ => throw Reject("unary operator")
                        }, args[0]);
                    }
                    Require((args[0].GetEraType(), args[1].GetEraType()) switch {
                        (EraType.Integer, EraType.Integer) => true,
                        (EraType.String, EraType.String) => op is "+" or "==" or "!=" or "<" or "<=" or ">" or ">=",
                        (EraType.Integer, EraType.String) or (EraType.String, EraType.Integer) => op == "*",
                        _ => false
                    }, "binary type");
                    return OperatorMethodManager.ReduceBinaryTerm(Binary(op), args[0], args[1]);
                default: throw Reject("unsupported operand");
            }
        }

        // CALLFORM with arguments binds its suffix through Integer, not Form.
        // Reject a hidden text choice even in a nested argument or slot index.
        private static bool RestrictedTerm(J x, bool dynamicName = false) => x.ValueKind switch {
            JsonValueKind.Array => x.EnumerateArray().Any(v => RestrictedTerm(v, dynamicName)),
            // The first FINDELEMENT argument is an existing search head, validated
            // by SearchHead. Only its value arguments can contain new cell reads.
            JsonValueKind.Object when dynamicName && x.GetProperty("type").ValueEquals("Builtin")
                && x.GetProperty("name").ValueEquals("FINDELEMENT")
                && x.GetProperty("args").GetArrayLength() >= 2
                && x.GetProperty("args")[0].ValueKind == JsonValueKind.Object
                && x.GetProperty("args")[0].GetProperty("type").ValueEquals("Slot")
                && DirectNameTable(Id(x.GetProperty("args")[0].GetProperty("bank")))
                => x.GetProperty("args").EnumerateArray().Skip(1).Any(v => RestrictedTerm(v, true)),
            JsonValueKind.Object => x.GetProperty("type").ValueEquals("TextChoice") || dynamicName && (PriceSlot(x)
                || x.GetProperty("type").ValueEquals("Slot") && DirectNameTable(Id(x.GetProperty("bank"))))
                || x.EnumerateObject().Any(field => RestrictedTerm(field.Value, dynamicName)),
            _ => false
        };

        private IOperandTerm Integer(J x)
        {
            Require(!RestrictedTerm(x), "text choice in integer context");
            var term = Operand(x);
            Require(term.IsInteger, "integer required");
            return term;
        }

        // Leave both evaluations to formatPercent. Check the live width at
        // the host's read site, never by evaluating it while binding a form.
        private sealed class FormatWidth(VariableTerm slot) : IOperandTerm(EraType.Integer)
        {
            public override long GetIntValue(ExpressionMediator exm)
            {
                long width = slot.GetIntValue(exm);
                return width is >= 0 and <= 4096 ? width : throw new CodeEE("N01 format width outside 0..4096");
            }
        }

        // A padded call is evaluated by formatPercent, never as a stable index.
        // Follow every bound operand edge; a shared descendant is not a cycle.
        private void CheckFormatGraph(int root)
        {
            var active = new HashSet<int>();
            var done = new HashSet<int>();
            var pending = new Stack<int>();
            pending.Push(root);
            while (pending.TryPop(out int index))
            {
                if (index < 0)
                {
                    active.Remove(~index);
                    done.Add(~index);
                    continue;
                }
                if (done.Contains(index)) continue;
                var label = nativeLabels[index];
                J unit = nativeUnits[index];
                Require(active.Add(index) && label.IsMethod && !ReferenceMethod(label)
                        && label.Def.All(d => d != null) && unit.GetProperty("origins").GetArrayLength() == 0, "format reentry");
                pending.Push(~index);
                foreach (J op in unit.GetProperty("ops").EnumerateArray())
                {
                    string kind = Text(op.GetProperty("kind"));
                    J value = op.GetProperty("value");
                    if (kind is "store" or "text-store" or "string-store" or "append-text")
                    {
                        J dest = value.GetProperty("dest");
                        string bank = Id(dest.GetProperty("bank"));
                        Require(AllowedIndex(dest) && (bank is "LOCAL" or "LOCALS" or "ARG" or "ARGS"
                                || unit.GetProperty("private").EnumerateArray().Any(d => d.GetProperty("name").ValueEquals(bank))),
                                "format destination");
                    }
                    else if (kind == "call-method")
                    {
                        // Bind checks the static CALLF target, spelling and signature in its own
                        // scope. Visit the whole call below, including methods nested in actuals.
                        Require(Text(value.GetProperty("type")) is "Method" or "TextMethod", "format static method");
                    }
                    else Require(kind is "if" or "if-flag" or "elseif" or "else" or "end" or "select" or "case"
                                 or "default" or "end-select" or "return-method" or "return-text-method" or "throw", "format effect");
                    CheckReferenceCalls(value, pending);
                }
            }
        }

        private void CheckFormatLeaf(J call, bool padded = false)
        {
            int index = Number(call.GetProperty("target"), nativeLabels.Length - 1);
            var label = nativeLabels[index];
            var unit = nativeUnits[index];
            Require(label.IsMethod && !ReferenceMethod(label) && unit.GetProperty("origins").GetArrayLength() == 0
                    && call.GetProperty("args").EnumerateArray().All(a => AllowedIndex(a)), "format method");
            if (padded && label.MethodType == EraType.String && label.Arg.Length == 2 && label.Arg.All(a => a.IsInteger))
            {
                CheckFormatGraph(index);
                return;
            }
            foreach (J op in unit.GetProperty("ops").EnumerateArray())
            {
                string kind = Text(op.GetProperty("kind"));
                if (kind is "else" or "end") continue;
                Require(kind is "if" or "elseif" or "return-method" or "return-text-method", "format effect");
                J term = op.GetProperty("value");
                if (term.ValueKind == JsonValueKind.Object && term.GetProperty("type").ValueEquals("GetNum"))
                    term = term.GetProperty("key");
                Require(AllowedIndex(term), "format callback");
            }
        }

        private static void CheckPaddingMask(J raw)
        {
            // Inspect the wire shape only. Operand binds the entire expression once.
            J[] product = Items(raw.GetProperty("args"), 2, 2);
            J quotient = product[1];
            Require(raw.GetProperty("op").ValueEquals("*") && product[0].GetProperty("type").ValueEquals("Literal")
                    && product[0].GetProperty("text").ValueEquals("*") && quotient.GetProperty("type").ValueEquals("Expr")
                    && quotient.GetProperty("op").ValueEquals("/"), "format mask");
            J[] division = Items(quotient.GetProperty("args"), 2, 2);
            J length = division[0];
            Require(division[1].GetInt64() == 2 && length.GetProperty("type").ValueEquals("Builtin")
                    && length.GetProperty("name").ValueEquals("STRLENS"), "format length");
            J cell = Items(length.GetProperty("args"), 1, 1)[0];
            Number(Items(cell.GetProperty("indices"), 1, 1)[0], int.MaxValue);
            string bank = Id(cell.GetProperty("bank"));
            var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true);
            Require(cell.GetProperty("type").ValueEquals("Slot") && token is { IsString: true, IsReference: false,
                    IsArray1D: true, IsCharacterData: false } && (token.IsPrivate
                    || bank is "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR" or "GLOBALS"), "format mask text");
        }

        private IOperandTerm PaddedTextPart(J part, bool ordinary)
        {
            Typed(part, "PaddedText", "value", "width", "align");
            J raw = part.GetProperty("value"), size = part.GetProperty("width"), align = part.GetProperty("align");
            bool left = !Nil(align), constant = size.ValueKind == JsonValueKind.Number;
            string kind = Text(raw.GetProperty("type"));
            string tableName = kind == "Slot" ? Text(raw.GetProperty("bank")) : null;
            if (DirectNameTable(tableName))
            {
                Require(constant && Items(raw.GetProperty("indices"), 1, 1)[0].ValueKind
                        is JsonValueKind.Number or JsonValueKind.String, "name table width");
                return PaddedPart(part, Slot(raw));
            }
            VariableCode? tableCode = tableName switch {
                "ITEMNAME" => VariableCode.ITEMNAME,
                "TALENTNAME" => VariableCode.TALENTNAME,
                "ABLNAME" => VariableCode.ABLNAME,
                "TRAINNAME" => VariableCode.TRAINNAME,
                "BASENAME" => VariableCode.BASENAME,
                "EQUIPNAME" => VariableCode.EQUIPNAME,
                "FLAGNAME" => VariableCode.FLAGNAME,
                "TFLAGNAME" => VariableCode.TFLAGNAME,
                "CFLAGNAME" => VariableCode.CFLAGNAME,
                _ => null
            };
            if (tableCode is VariableCode expected)
            {
                // Slot binds a bare integer bank as bank:0, never as a sampled value.
                J axis = Items(raw.GetProperty("indices"), 1, 1)[0];
                Require(constant && axis.ValueKind is JsonValueKind.Number or JsonValueKind.String,
                        "name table padding axis");
                var cell = Slot(raw);
                Require(cell.Identifier is { IsString: true, IsArray1D: true, IsCharacterData: false,
                    IsConst: true, IsPrivate: false, IsReference: false, IsForbid: false }
                    && cell.Identifier.Code == expected, "padded name table");
                return PaddedPart(part, cell);
            }
            // Only ordinary output, never a dynamic name, button, assignment or call argument.
            if (ordinary && constant && kind == "Slot" && (Nil(align) || align.ValueEquals("RIGHT")))
            {
                string bank = Id(raw.GetProperty("bank"));
                bool local = bank == "LOCALS" || privateNames.Contains(bank);
                Require(local || bank is "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR" or "GLOBALS",
                        "output text bank");
                Number(Items(raw.GetProperty("indices"), 1, 1)[0], local ? int.MaxValue : 0);
                var cell = Slot(raw);
                Require(cell.Identifier is { IsString: true, IsArray1D: true, IsReference: false,
                        IsCharacterData: false, IsForbid: false } && !sharedNames.Contains(bank), "output text cell");
                return PaddedPart(part, cell);
            }
            if (ordinary && constant && kind == "Builtin" && raw.GetProperty("name").ValueEquals("TOSTR")
                    && raw.GetProperty("args").GetArrayLength() == 1)
            {
                J source = raw.GetProperty("args")[0];
                if (source.ValueKind == JsonValueKind.Number) Require(source.GetInt64() >= 0, "output integer");
                else
                {
                    Typed(source, "Slot", "bank", "indices");
                    string bank = Id(source.GetProperty("bank"));
                    Require((bank is "LOCAL" or "ARG" or "RESULT" or "FLAG" or "TFLAG" or "GLOBAL")
                            && !privateNames.Contains(bank) && !sharedNames.Contains(bank), "output integer bank");
                    Number(Items(source.GetProperty("indices"), 1, 1)[0], int.MaxValue);
                }
                // Bind once, leaving conversion and language-aware padding to the native terms.
                var converted = Builtin(raw);
                Require(converted.IsString, "output conversion");
                return PaddedPart(part, converted);
            }
            Require(!left || align.ValueEquals("LEFT"), "text alignment");
            if (kind == "Slot")
            {
                string bank = Id(raw.GetProperty("bank"));
                Require(left == constant && (left ? privateNames.Contains(bank)
                        || bank is "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR" or "GLOBALS"
                        : bank == "ARGS"), "text slot");
                Number(Items(raw.GetProperty("indices"), 1, 1)[0], left ? int.MaxValue : 0);
            }
            else if (kind == "Expr")
            {
                Require(left && constant, "mask width");
                CheckPaddingMask(raw);
            }
            else
            {
                Require(left && kind is ("TextMethod" or "Builtin"), "text padding");
                Items(raw.GetProperty("args"), 2, 2);
                if (kind == "TextMethod") CheckFormatLeaf(raw, padded: true);
                else Require(AllowedIndex(raw), "format arguments");
            }
            var value = Operand(raw);
            Require(value.IsString && value is not VariableTerm { Identifier.IsReference: true }, "text required");
            if (constant) return PaddedPart(part, value);
            Number(Items(size.GetProperty("indices"), 1, 1)[0], int.MaxValue);
            var width = Slot(size);
            Require(width.IsInteger && width.Identifier is { IsArray1D: true, IsCharacterData: false, IsReference: false },
                    "format width slot");
            return StrForm.NativePart(value, new FormatWidth(width), left ? new SingleTerm(1) : null);
        }

        private static bool PriceCell(IOperandTerm term) => term is VariableTerm { IsInteger: true, isAllConst: true,
            Identifier: { IsArray1D: true, IsCharacterData: false, IsReference: false, IsForbid: false } };

        private static bool PriceSlot(J part) => part.ValueKind == JsonValueKind.Object
            && part.GetProperty("type").ValueEquals("Slot") && part.GetProperty("bank").ValueEquals("ITEMPRICE");

        private IOperandTerm FormPart(J part, bool ordinary = false)
        {
            string kind = part.ValueKind == JsonValueKind.Object ? Text(part.GetProperty("type")) : null;
            if (kind == "PaddedText") return PaddedTextPart(part, ordinary);
            if (kind == "ConditionalText")
            {
                Typed(part, kind, "test", "yes", "no");
                return StrForm.NativeConditional(Integer(part.GetProperty("test")),
                    Form(part.GetProperty("yes")), Form(part.GetProperty("no")));
            }
            if (kind == "PaddedInteger")
            {
                Typed(part, kind, "value", "width", "align");
                J raw = part.GetProperty("value");
                if (raw.GetProperty("type").ValueEquals("Builtin"))
                {
                    J[] args = Items(raw.GetProperty("args"), 3, 3);
                    Require(raw.GetProperty("name").ValueEquals("LIMIT") && args[0].GetProperty("type").ValueEquals("Slot")
                            && args[1].GetInt64() == 0 && args[2].GetInt64() == 999
                            && part.GetProperty("width").GetInt32() == 3 && Nil(part.GetProperty("align")), "padded limit");
                    Number(Items(args[0].GetProperty("indices"), 1, 1)[0], int.MaxValue);
                    string bank = Id(args[0].GetProperty("bank"));
                    var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true);
                    Require(token is { IsInteger: true, IsReference: false, IsArray1D: true, IsCharacterData: false }
                            && (token.IsPrivate || Banks.Contains(bank)), "format limit cell");
                    return PaddedPart(part, Integer(raw));
                }
                var slot = Slot(raw);
                Require(slot.IsInteger, "padded integer slot");
                return PaddedPart(part, slot);
            }
            // Only unpadded format reads; no grant in Banks, destinations or general operands.
            if (PriceSlot(part)) return StrForm.NativePart(Slot(part, priceField: true));
            if (kind == "Expr" && part.GetProperty("op").ValueEquals("/"))
            {
                var quotient = Items(part.GetProperty("args"), 2, 2);
                J product = quotient[0];
                if (product.ValueKind == JsonValueKind.Object && product.GetProperty("type").ValueEquals("Expr")
                        && product.GetProperty("op").ValueEquals("*"))
                {
                    var pair = Items(product.GetProperty("args"), 2, 2);
                    if (PriceSlot(pair[0]))
                    {
                        Typed(part, "Expr", "op", "args");
                        Typed(product, "Expr", "op", "args");
                        var price = Slot(pair[0], priceField: true);
                        var scale = Slot(pair[1]);
                        long divisor = quotient[1].GetInt64();
                        Require(PriceCell(scale) && divisor > 0, "price scaling");
                        var scaled = OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Mult, price, scale);
                        return StrForm.NativePart(OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Div, scaled, new SingleTerm(divisor)));
                    }
                }
            }
            if (kind != "PaddedLiteral") return StrForm.NativePart(Operand(part));
            Typed(part, "PaddedLiteral", "text", "width", "align");
            string text = Text(part.GetProperty("text"));
            Require(text.All(c => c == ' ' || (c is not ('"' or '\\' or '%' or '{' or '}' or '[' or ']') && !char.IsSeparator(c)
                && char.GetUnicodeCategory(c) is not (UnicodeCategory.Control or UnicodeCategory.Format
                    or UnicodeCategory.Surrogate or UnicodeCategory.PrivateUse or UnicodeCategory.OtherNotAssigned))), "padded text");
            return PaddedPart(part, new SingleTerm(text));
        }

        private static IOperandTerm PaddedPart(J part, IOperandTerm value)
        {
            int width = Number(part.GetProperty("width"), 4096);
            J align = part.GetProperty("align");
            string direction = Nil(align) ? null : Text(align);
            Require(direction is null or "LEFT" or "RIGHT", "padding alignment");
            // Both native formatters use a non-null third operand for LEFT, not a boolean.
            return StrForm.NativePart(value, new SingleTerm(width), direction == "LEFT" ? new SingleTerm(1) : null);
        }

        private IOperandTerm FirstCallForm(J x)
        {
            var parts = Items(x.GetProperty("fragments"), 16, 1);
            CheckReferenceCalls(x); // Includes both arms and every subscript; no calls out.
            bool special = false;
            foreach (J part in parts)
            {
                if (part.ValueKind == JsonValueKind.String) continue;
                string kind = Text(part.GetProperty("type"));
                Require(kind is "Slot" or "PaddedInteger" or "ConditionalText", "call form fragment");
                if (PriceSlot(part))
                {
                    J axis = Items(part.GetProperty("indices"), 1, 1)[0];
                    if (axis.ValueKind != JsonValueKind.Number) CheckLivePriceAxis(axis);
                    special = true;
                }
                else if (kind == "PaddedInteger") special = true;
                else if (kind == "ConditionalText")
                    Require(!NestedPrice(part), "nested price field");
            }
            Require(special, "call form");
            return Form(x); // Typed Format -> FormPart -> native formatters. No eager reads.

            static bool NestedPrice(J node) => node.ValueKind switch {
                JsonValueKind.Array => node.EnumerateArray().Any(NestedPrice),
                JsonValueKind.Object => PriceSlot(node) || node.EnumerateObject().Any(f => NestedPrice(f.Value)),
                _ => false
            };
        }

        private IOperandTerm ButtonCaption(J x)
        {
            if (x.ValueKind != JsonValueKind.Object || !x.GetProperty("type").ValueEquals("Format")) return Operand(x);
            var parts = Items(x.GetProperty("fragments"), 16, 1);
            Require(parts.Any(p => p.ValueKind == JsonValueKind.Object && p.GetProperty("type").ValueEquals("PaddedInteger")),
                    "button format");
            return Form(x);
        }

        // Only DynamicName supplies an explicit procedure-mode flag (including false).
        private IOperandTerm Form(J x, bool compoundProcedure)
        {
            Require(!RestrictedTerm(x, dynamicName: true), "restricted term in dynamic name");
            return BindForm(x, compoundProcedure);
        }

        private IOperandTerm Form(J x) => BindForm(x, false);

        private IOperandTerm BindForm(J x, bool compoundProcedure, bool ordinary = false)
        {
            if (!compoundProcedure && x.ValueKind == JsonValueKind.String) return new SingleTerm(Text(x));
            Typed(x, "Format", "fragments");
            var parts = Items(x.GetProperty("fragments"), 65536, compoundProcedure ? 3 : 1);
            if (compoundProcedure) Id(parts[0]);
            bool text = false, number = false;
            var literals = new List<string> { "" };
            var values = new List<IOperandTerm>();
            bool literal = false;
            foreach (J part in parts)
            {
                if (part.ValueKind == JsonValueKind.String)
                {
                    Require(!literal, "adjacent literals");
                    literals[^1] = Text(part);
                    if (compoundProcedure)
                        Require(literals[^1].Length > 0 && literals[^1].All(c => c == '_' || char.IsLetterOrDigit(c)), "procedure literal");
                    literal = true;
                }
                else
                {
                    if (compoundProcedure)
                    {
                        // No methods or draws, even inside an index. The same bound slot
                        // supplies its type here and its live value at native dispatch.
                        Require(AllowedIndex(part), "procedure hole");
                        var slot = Slot(part);
                        text |= slot.IsString;
                        number |= slot.IsInteger;
                        values.Add(StrForm.NativePart(slot));
                    }
                    else values.Add(FormPart(part, ordinary));
                    literals.Add("");
                    literal = false;
                }
            }
            Require(!compoundProcedure || text && number, "procedure format");
            return StrForm.NativeFormat(literals.ToArray(), values.ToArray());
        }
    }
}
