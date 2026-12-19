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
            if (IntegerVectorMethod(target))
            {
                Require(position == 0, "integer vector position");
                Typed(raw, "BorrowedIntVector", "bank");
                string bank = Id(raw.GetProperty("bank"));
                var owner = parentProcess.scaningLine as FunctionLabelLine;
                Require(owner != null && !ReferenceMethod(owner), "integer vector owner");
                var privateToken = owner.GetPrivateVariable(Config.ICVariable ? bank.ToUpper() : bank);
                bool shared = sharedNames.TryGetValue(bank, out var spelling);
                Require(shared ? privateToken == null && spelling == bank : privateToken != null, "integer vector bank");
                var actual = Variable(bank, new IOperandTerm[] { new SingleTerm(0) }, false, shared: shared);
                var vectorToken = actual.Identifier;
                Require(vectorToken is UserDefinedVariableToken { IsStatic: true, IsArray1D: true,
                            IsInteger: true, IsCharacterData: false, IsReference: false, IsConst: false,
                            IsCalc: false, IsForbid: false } && vectorToken.IsPrivate == !shared
                        && (shared || vectorToken == privateToken) && vectorToken.GetLength() >= 1, "integer vector actual");
                return actual;
            }
            if (target.IsMethod && target.MethodType == EraType.Integer && target.Arg.Length == 1)
            {
                Typed(raw, "BorrowedIntVector", "bank");
                string bank = Id(raw.GetProperty("bank"));
                var owner = parentProcess.scaningLine as FunctionLabelLine;
                Require(owner != null && !ReferenceMethod(owner), "leaf reference owner");
                var ownedHead = Variable(bank, new IOperandTerm[] { new SingleTerm(0) }, false);
                var ownedToken = ownedHead.Identifier;
                var privateToken = owner.GetPrivateVariable(Config.ICVariable ? bank.ToUpper() : bank);
                Require(ownedToken is UserDefinedVariableToken {
                            IsPrivate: true, IsStatic: true, IsArray1D: true, IsInteger: true,
                            IsCharacterData: false, IsReference: false, IsConst: false,
                            IsCalc: false, IsForbid: false }
                        && ownedToken == privateToken && ownedToken.GetLength() >= 1, "leaf reference vector");
                return ownedHead;
            }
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
                var owner = parentProcess.scaningLine as FunctionLabelLine;
                bool firstBorrowed = owner != null && IntegerVectorMethod(owner)
                    && owner.Arg.Length == 2 && owner.Arg[0].Identifier == token;
                bool ordered = owner != null && (OrderedWriter(owner) || OrderedReferenceMethod(owner))
                    && owner.Arg.Any(p => p.Identifier == token);
                // The caller's length is unavailable until IntoFunction installs the array.
                Require((!write || firstBorrowed || ordered) && !parameter
                        && token is ReferenceToken { IsPrivate: true, IsOut: false }
                        && (token.Dimension == 1 || ordered && token.Dimension == 2)
                        && indices.Length == token.Dimension, "reference read");
                foreach (var index in indices)
                    Require(index is VariableTerm { IsInteger: true } || (ordered && index.IsInteger && index is not SingleTerm)
                            || (index is SingleTerm literal
                            && literal.Int >= 0 && literal.Int < (token.IsString ? 65536 : 1_000_000)), "reference index");
                return new VariableTerm(token, indices);
            }
            if (token.IsArray3D)
            {
                Require(shared && !parameter && !token.IsCharacterData && token.IsInteger && !token.IsSavedata
                        && indices.Length == 3, "array3 dimension");
                for (int i = 0; i < 3; i++)
                    if (indices[i] is SingleTerm cell)
                        Require(cell.Int >= 0 && cell.Int < token.GetLength(i), "array3 range");
            }
            else if (token.IsArray2D)
            {
                Require((shared || token is UserDefinedVariableToken { IsPrivate: true } localMatrix
                            && (localMatrix.IsStatic || orderedWriters != null))
                        && !parameter && !token.IsCharacterData && (shared || token.IsInteger && !token.IsSavedata)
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
                "Builtin" when LiveBuiltin(Text(x.GetProperty("name"))) => false,
                "Expr" or "Builtin" => x.GetProperty("args").EnumerateArray().All(Child),
                "Choice" => Child(x.GetProperty("test")) && Child(x.GetProperty("yes")) && Child(x.GetProperty("no")),
                _ => false
            };
        }

        private bool LookupUpdateAxis(J expr)
        {
            if (NodeType(expr) != "Method") return false;
            var arg = Items(expr.GetProperty("args"), 1, 1)[0];
            if (NodeType(arg) != "Slot" || arg.GetProperty("indices").GetArrayLength() != 1) return false;
            string sourceBank = Id(arg.GetProperty("bank"));
            return sourceBank == "FLAG" || sharedNames.Contains(sourceBank);
        }

        private VariableTerm Slot(J value, bool write = false, bool parameter = false, bool textDestination = false,
                                  bool expUpdate = false, bool priceField = false, bool plainSet = false, bool textSet = false, bool nativeUpdate = false,
                                  bool ablKeywordAdd = false)
        {
            Typed(value, "Slot", "bank", "indices");
            string bank = CellId(value.GetProperty("bank"));
            var indices = Items(value.GetProperty("indices"), 3);
            bool shared = sharedNames.TryGetValue(bank, out var spelling);
            if (shared) Require(!parameter && spelling == bank, "shared slot");
            bool liveAxis = false, postIncrement = false;
            var args = indices.Select<J, IOperandTerm>((i, position) =>
            {
                if (i.ValueKind == JsonValueKind.Number) return new SingleTerm(Number(i, int.MaxValue));
                if (i.ValueKind == JsonValueKind.String)
                {
                    var index = Variable(Id(i), new IOperandTerm[] { new SingleTerm(0) }, false);
                    Require(index.IsInteger && !index.Identifier.IsPrivate && !index.Identifier.IsCharacterData, "index bank");
                    return index;
                }
                if (i.GetProperty("type").ValueEquals("PostIncrementIndex"))
                {
                    Typed(i, "PostIncrementIndex", "counter");
                    var owner = parentProcess.scaningLine as FunctionLabelLine;
                    Require(textSet && textDestination && !write && !parameter && !shared && indices.Length == 1
                        && OrderedWriter(owner), "post-increment destination");
                    J cell = i.GetProperty("counter");
                    Number(Items(cell.GetProperty("indices"), 1, 1)[0], 0);
                    var counter = Slot(cell, write: true);
                    Require(counter.Identifier is ReferenceToken { IsInteger: true, Dimension: 1, IsOut: false }
                        && owner.Arg.Any(p => p.Identifier == counter.Identifier), "post-increment counter");
                    postIncrement = true;
                    // The native SET asks for the RHS first and then evaluates this axis once.
                    return OperatorMethodManager.ReduceUnaryAfterTerm(OperatorCode.Increment, counter);
                }
                J expr = i.GetProperty("value");
                if ((write || textDestination) && !AllowedIndex(expr, expUpdate && bank == "EXP"))
                {
                    // Ordinary SET evaluates the RHS before SetValue reads its indices once.
                    // A call may re-enter this line: no earlier live cell may be in transit.
                    Require(orderedWriters != null && write && !parameter && !textDestination
                            && (plainSet || nativeUpdate && indices.Length == 1 && LookupUpdateAxis(expr))
                            && !liveAxis && i.GetProperty("type").ValueEquals("Index")
                            && indices.Take(position).All(axis => axis.ValueKind == JsonValueKind.Number)
                            && (NodeType(expr) switch {
                                "Method" => expr.GetProperty("args").EnumerateArray().All(a => AllowedIndex(a)),
                                "GetNum" => AllowedIndex(expr.GetProperty("key")),
                                _ => false
                            }), "effectful destination index");
                    liveAxis = true;
                }
                if (i.GetProperty("type").ValueEquals("KeywordIndex"))
                {
                    Typed(i, "KeywordIndex", "value");
                    if (bank is "TCVAR" or "ABL")
                    {
                        Require(!shared && !parameter && !textDestination && position == 1 && !privateNames.Contains(bank)
                                && (write ? plainSet && (bank == "TCVAR" || orderedWriters != null)
                                    // Native AddConst resolves the dynamic column once. Do not extend this to
                                    // assignments whose RHS can change the actor or private keyword.
                                    || bank == "ABL" && ablKeywordAdd && indices[0].ValueEquals("ARG")
                                    && !privateNames.Contains("ARG") && !sharedNames.Contains("ARG")
                                    : orderedWriters != null), "keyword slot");
                        if (bank == "TCVAR" || write)
                        {
                            J actor = indices[0];
                            if (actor.ValueKind == JsonValueKind.String)
                                Require(actor.ValueEquals("ARG") && !privateNames.Contains("ARG") && !sharedNames.Contains("ARG"),
                                        "keyword slot ARG");
                            else
                            {
                                Typed(actor, "Index", "value");
                                J row = actor.GetProperty("value");
                                Typed(row, "Slot", "bank", "indices");
                                Require(privateNames.Contains(Id(row.GetProperty("bank"))), "keyword slot private actor");
                                Number(Items(row.GetProperty("indices"), 1, 1)[0], 0);
                            }
                        }
                        Typed(expr, "Slot", "bank", "indices");
                        Number(Items(expr.GetProperty("indices"), 1, 1)[0], 0);
                        var column = Slot(expr);
                        Require(column.IsString && column.Identifier is UserDefinedVariableToken {
                            IsPrivate: true, IsArray1D: true, IsReference: false, IsCharacterData: false,
                            IsConst: false, IsForbid: false }, "private keyword cell");
                        return new VariableStrArgTerm(bank == "ABL" ? VariableCode.ABL : VariableCode.TCVAR,
                                                      column, position, bank);
                    }
                    var code = (bank, position) switch {
                        ("FLAG", 0) => VariableCode.FLAG,
                        ("EQUIP", 1) => VariableCode.EQUIP,
                        ("TALENT", 1) => VariableCode.TALENT,
                        ("CFLAG", 1) => VariableCode.CFLAG,
                        ("BASE", 1) => VariableCode.BASE,
                        ("MAXBASE", 1) => VariableCode.MAXBASE,
                        ("ITEM", 0) => VariableCode.ITEM,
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
                if (orderedWriters != null && indices[0].ValueKind == JsonValueKind.Object
                    && args[0] is VariableTerm { IsInteger: true, Identifier: { IsArray1D: true,
                        IsPrivate: false, IsCharacterData: false, IsReference: false, IsForbid: false } } systemAxis)
                {
                    J cell = indices[0].GetProperty("value");
                    Require(cell.GetProperty("type").ValueEquals("Slot") && Banks.Contains(Id(cell.GetProperty("bank")))
                            && systemAxis.Identifier.Code.ToString() == Id(cell.GetProperty("bank")), "name table system axis");
                    Number(Items(cell.GetProperty("indices"), 1, 1)[0], int.MaxValue);
                }
                else if (indices[0].ValueKind == JsonValueKind.Object)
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
            if (orderedWriters != null && (bank is "GAMEBASE_VERSION" or "LASTLOAD_VERSION"
                    or "GAMEBASE_TITLE" or "GAMEBASE_INFO" or "GAMEBASE_YEAR" or "DRAWLINESTR" or "WINDOW_TITLE"))
            {
                Require(!shared && !write && !parameter && !textDestination && !priceField && args.Length == 0
                        && !privateNames.Contains(bank), "system scalar");
                var scalar = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, false);
                Require(scalar is { Dimension: 0, IsCharacterData: false, IsPrivate: false, IsReference: false,
                            IsForbid: false } && scalar.Code.ToString() == bank
                        && ((bank is "GAMEBASE_VERSION" or "LASTLOAD_VERSION") ? scalar.IsInteger : scalar.IsString),
                        "system scalar type");
                return new VariableTerm(scalar, args);
            }
            if (priceField || orderedWriters != null && bank == "ITEMPRICE")
            {
                Require(bank == "ITEMPRICE" && !write && !parameter && !textDestination && !shared
                        && !privateNames.Contains(bank) && args.Length == 1, "price field");
                J axis = indices[0].ValueKind == JsonValueKind.Object ? indices[0].GetProperty("value") : default;
                bool lookup = orderedWriters != null && axis.ValueKind == JsonValueKind.Object && NodeType(axis) == "GetNum"
                    && axis.GetProperty("bank").ValueEquals("ITEM");
                return PriceTable(args[0], lookup);
            }
            var term = Variable(bank, args, write, parameter, shared);
            if (postIncrement)
                Require(term.Identifier is ReferenceToken { IsString: true, Dimension: 1, IsOut: false },
                    "post-increment reference");
            else if (orderedWriters != null && term.Identifier.IsReference)
                Require(AllowedIndex(value), "reference index");
            if (liveAxis)
                Require(!term.Identifier.IsReference && !term.Identifier.IsForbid && term.Identifier.IsArray1D,
                        "live store destination");
            if (bank == "ABL" && args.Length == 2 && args[1] is VariableStrArgTerm)
                Require(term.Identifier is { Code: VariableCode.ABL, IsInteger: true, IsCharacterData: true,
                    IsArray1D: true, IsReference: false, IsForbid: false } && term.Identifier.GetLength() > 0, "ABL table");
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
                var writer = parentProcess.scaningLine as FunctionLabelLine;
                Require(term.Identifier is { IsString: true, IsConst: false, IsCalc: false }
                        && (!term.Identifier.IsReference || (OrderedWriter(writer) || OrderedReferenceMethod(writer)) && writer.Arg.Any(p => p.Identifier == term.Identifier))
                        && (term.Identifier.IsArray1D || shared && term.Identifier.IsArray2D)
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
                IOperandTerm left;
                if (orderedWriters != null && NodeType(pair[0]) == "Builtin")
                {
                    Require(pair[0].GetProperty("name").ValueEquals("GETBGCOLOR")
                            && pair[0].GetProperty("args").GetArrayLength() == 0, "color query");
                    left = Integer(pair[0]);
                }
                else left = DirectIntCell(pair[0]);
                var test = OperatorMethodManager.ReduceBinaryTerm(Binary("=="), left, right);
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

        // Kept separate from the legacy allowlist. The active native registry still
        // validates each term; these narrower contracts exclude float overloads.
        private static readonly Dictionary<string, (string[] Args, bool Text, bool Live)> OrderedScalars = new()
        {
            ["HTML_ESCAPE"] = (new[] { "s" }, true, true),
            ["HTML_TOPLAINTEXT"] = (new[] { "s" }, true, true),
            ["CONVERT"] = (new[] { "ii" }, true, false),
            ["COLOR_FROMRGB"] = (new[] { "iii" }, false, false),
            ["PRINTCPERLINE"] = (new[] { "" }, false, false),
            ["CLIENTWIDTH"] = (new[] { "" }, false, true),
            ["LOG10"] = (new[] { "i" }, false, false),
            ["GETCHARA"] = (new[] { "i", "ii" }, false, true),
            ["CHKDATA"] = (new[] { "i" }, false, true),
            ["FIND_CHARADATA"] = (new[] { "", "s" }, false, true),
        };
        private static readonly string[] OrderedArrays = { "MINARRAY", "FINDLASTELEMENT", "INRANGEARRAY", "INRANGECARRAY" };
        private static bool LiveBuiltin(string name) => name is "GETTIME" or "GETKEY" or "MAXARRAY" or "MAXCARRAY"
            or "MINARRAY" or "INRANGEARRAY" or "INRANGECARRAY" || OrderedScalars.TryGetValue(name, out var rule) && rule.Live;

        private static readonly string[] PureBuiltins = {
            "VARSIZE", "SUMARRAY",
            "STRLENS", "STRFIND", "STRFINDU", "UNICODE", "SUBSTRING", "SUBSTRINGU", "REPLACE", "TOSTR", "TOINT", "ISNUMERIC",
            "SPRITEHEIGHT", "SPRITEWIDTH", "GCREATED", "MESSKIP", "GETCONFIG", "GETCONFIGS",
            "MAX", "MIN", "LIMIT", "ABS", "INRANGE", "GETBIT", "FINDELEMENT", "GROUPMATCH", "STRCOUNT",
            "CSVNAME", "CSVNICKNAME", "CSVMASTERNAME", "CSVMARK", "CSVRELATION", "CSVEQUIP", "CSVJUEL",
            "TOLOWER", "TOHALF", "GETEXPLV", "GETBGCOLOR", "GETDEFBGCOLOR", "GETFOCUSCOLOR", "ISSKIP",
            "GETDEFCOLOR", "GETFONT", "GETMILLISECOND", "CURRENTREDRAW", "TOUPPER", "CHARATU", "STRLENSU",
            "GETPALAMLV", "CHKFONT", "SPRITECREATED", "CSVEXP", "CSVABL", "CSVBASE", "CSVCFLAG", "CSVTALENT", "CSVCALLNAME", "POWER", "SQRT", "SIGN", "MATCH",
            "FINDCHARA", "CMATCH", "SUMCARRAY", "MAXCARRAY", "EXISTCSV", "NOSAMES", "ALLSAMES", "LINEISEMPTY", "GETNUM", "ESCAPE", "TOFULL", "MONEYSTR",
            "GETTIME", "GETKEY", "ENCODETOUNI", "MAXARRAY"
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

        private bool MatchFixedCflag(J[] raw, IOperandTerm[] args)
        {
            if (raw.Length != 4 || raw[0].ValueKind != JsonValueKind.Object
                    || !raw[0].TryGetProperty("type", out var kind) || !kind.ValueEquals("Slot")
                    || !raw[0].TryGetProperty("bank", out var bank) || !bank.ValueEquals("CFLAG")
                    || sharedNames.Contains("CFLAG") || privateNames.Contains("CFLAG", StringComparer.OrdinalIgnoreCase)
                    || sharedNames.Contains("MATCH") || privateNames.Contains("MATCH", StringComparer.OrdinalIgnoreCase))
                return false;
            var cells = Items(raw[0].GetProperty("indices"), 2, 2);
            Require(cells[0].ValueKind == JsonValueKind.Number && cells[1].ValueKind == JsonValueKind.Number
                    && cells[1].GetInt64() == 0, "match cflag indices");
            Number(cells[0], int.MaxValue);
            Require(args[0] is VariableTerm { IsInteger: true, Identifier: { Code: VariableCode.CFLAG,
                    IsCharacterData: true, IsArray1D: true, IsReference: false } }, "match cflag head");
            Require(args[1].IsInteger && AllowedIndex(raw[1]), "match cflag value");
            Require(raw[2].ValueKind == JsonValueKind.Number && raw[3].ValueKind == JsonValueKind.Number,
                    "match cflag bounds");
            Number(raw[2], int.MaxValue);
            Number(raw[3], int.MaxValue);
            Require(raw[2].GetInt64() < raw[3].GetInt64(), "match cflag interval");
            return true;
        }

        private bool CsvTalentDirect(J[] raw, IOperandTerm[] args)
        {
            if (orderedWriters != null && raw.Length == 2 && raw[1].ValueKind == JsonValueKind.Number
                    && args[0] is VariableTerm { IsInteger: true, Identifier: { IsPrivate: true,
                        IsReference: false, IsArray1D: true, IsForbid: false } } owner
                    && owner.Identifier.GetLength() == 1 && NodeType(raw[0]) == "Slot")
            {
                Number(Items(raw[0].GetProperty("indices"), 1, 1)[0], 0);
                Number(raw[1], int.MaxValue);
                return true;
            }
            if (raw.Length != 2 || raw[1].ValueKind != JsonValueKind.Number
                    || raw[0].ValueKind != JsonValueKind.Object
                    || !raw[0].TryGetProperty("type", out var kind) || !kind.ValueEquals("Slot")
                    || !raw[0].TryGetProperty("bank", out var bank) || !bank.ValueEquals("ARG")
                    || sharedNames.Contains("ARG") || privateNames.Contains("ARG", StringComparer.OrdinalIgnoreCase)
                    || sharedNames.Contains("CSVTALENT") || privateNames.Contains("CSVTALENT", StringComparer.OrdinalIgnoreCase))
                return false;
            var indices = raw[0].GetProperty("indices");
            Require(indices.ValueKind == JsonValueKind.Array && indices.GetArrayLength() == 1
                    && indices[0].ValueKind == JsonValueKind.Number && indices[0].GetInt64() == 0,
                    "csvtalent arg index");
            Require(args[0] is VariableTerm { IsInteger: true, Identifier: { Code: VariableCode.ARG,
                    IsReference: false, IsForbid: false } }, "csvtalent arg term");
            Require(raw[1].ValueKind == JsonValueKind.Number, "csvtalent literal column");
            Number(raw[1], int.MaxValue);
            return true;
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

        private IOperandTerm OrderedBuiltin(string name, J operands)
        {
            Require(orderedWriters != null && !sharedNames.Contains(name)
                    && !privateNames.Contains(name, StringComparer.OrdinalIgnoreCase), "ordered builtin binding");
            bool scalar = OrderedScalars.TryGetValue(name, out var rule);
            var raw = Items(operands, scalar ? 3 : 5, scalar ? 0 : 1);
            var args = raw.Select(Operand).ToArray();
            if (scalar)
            {
                string signature = new string(args.Select(a => a.IsInteger ? 'i' : a.IsString ? 's' : '?').ToArray());
                Require(rule.Args.Contains(signature), "ordered scalar signature");
            }
            else
            {
                Require(args.All(a => a.IsInteger) && raw[0].GetProperty("type").ValueEquals("Slot")
                        && args[0] is VariableTerm { Identifier: { IsArray1D: true, IsReference: false, IsForbid: false } },
                        "ordered query head");
                var token = ((VariableTerm)args[0]).Identifier;
                string bank = Id(raw[0].GetProperty("bank"));
                J axes = raw[0].GetProperty("indices");
                if (name is "INRANGEARRAY" or "INRANGECARRAY")
                    Require(args.Length is >= 3 and <= 5 && token.IsCharacterData && token.Code.ToString() == bank
                            && !sharedNames.Contains(bank) && axes.GetArrayLength() == 2 && AllowedIndex(raw[0]), "range row");
                else
                {
                    bool search = name == "FINDLASTELEMENT";
                    Require((search ? args.Length is >= 2 and <= 5 : name == "MINARRAY" && args.Length <= 3)
                            && token is UserDefinedVariableToken { IsCharacterData: false, IsConst: false }
                            && (token.IsPrivate || token is UserDefinedVariableToken { IsStatic: true } && sharedNames.Contains(bank)), "query vector");
                    Number(Items(axes, 1, 1)[0], 0);
                    int first = search ? 2 : 1;
                    for (int i = first; i < Math.Min(first + 2, raw.Length); ++i) CheckBuiltinBound(raw[i], token.GetLength());
                }
            }
            var term = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, name, args, false);
            Require(term is FunctionMethodTerm && (scalar && rule.Text ? term.IsString : term.IsInteger), "ordered builtin result");
            return term;
        }

        private IOperandTerm Builtin(J x)
        {
            Typed(x, "Builtin", "name", "args");
            string name = Text(x.GetProperty("name"));
            Require(name is not ("GETNUM" or "RAND") && nativeBuiltins.Contains(name), "unsupported or shadowed builtin");
            if (OrderedScalars.ContainsKey(name) || OrderedArrays.Contains(name))
                return OrderedBuiltin(name, x.GetProperty("args"));
            bool noArgs = name is "GETDEFCOLOR" or "GETFONT" or "GETMILLISECOND" or "CURRENTREDRAW" or "LINEISEMPTY" or "MESSKIP"
                or "GETBGCOLOR" or "GETDEFBGCOLOR" or "GETFOCUSCOLOR" or "ISSKIP" or "GETTIME";
            var raw = Items(x.GetProperty("args"), noArgs ? 0 : 256, noArgs ? 0 : 1);
            if (name == "GCREATED")
            {
                Require(raw.Length == 1 && !sharedNames.Contains(name)
                        && !privateNames.Contains(name, StringComparer.OrdinalIgnoreCase), "gcreated binding");
                if (raw[0].ValueKind == JsonValueKind.Number) Number(raw[0], int.MaxValue);
                else
                {
                    Typed(raw[0], "Slot", "bank", "indices");
                    Require(AllowedIndex(raw[0]), "gcreated gid");
                }
            }
            if (name == "VARSIZE")
            {
                Require(raw.Length is 1 or 2, "varsize arity");
                if (raw.Length == 2) Number(raw[1], 0);
                Typed(raw[0], "Literal", "text");
                string bank = Text(raw[0].GetProperty("text"));
                var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true);
                if (sharedNames.TryGetValue(bank, out var exact))
                {
                    Require(exact == bank && !privateNames.Contains(bank, StringComparer.OrdinalIgnoreCase)
                        && token is UserDefinedVariableToken { IsStatic: true, IsPrivate: false, IsCharacterData: false,
                            IsArray1D: true, IsReference: false, IsConst: false, IsForbid: false }
                        && (token.IsString || raw.Length == 2), "shared varsize identity");
                }
                else if (token is ReferenceToken { IsPrivate: true, IsOut: false, Dimension: 1 }
                         || token is UserDefinedVariableToken { IsPrivate: true, IsArray1D: true,
                             IsCharacterData: false, IsForbid: false, IsCalc: false })
                {
                    // A private 1D REF/vector is resolved from the current label at runtime.
                }
                else
                {
                    Require(bank is "TALENT" or "ABL" or "EXP" or "PALAM" or "MARK" or "BASE" or "EQUIP" or "TEQUIP"
                        or "FLAG" or "TFLAG" or "CFLAG" or "TCVAR" or "SOURCE" or "EX" or "STAIN" or "CSTR" or "ITEM"
                        or "ABLNAME" or "BASENAME" or "GLOBAL" or "GLOBALS" or "SAVESTR" or "TSTR" or "STR" or "RESULT"
                            || SearchNames.Contains(bank) || orderedWriters != null && bank is ("MAXBASE" or "JUEL" or "RELATION" or "GOTJUEL" or "NOWEX"), "varsize bank");
                    Require(token is { IsArray1D: true, IsForbid: false, IsPrivate: false, IsReference: false }
                            && token.Code.ToString() == bank && !sharedNames.Contains(bank), "varsize identity");
                }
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
            bool localColumn = orderedWriters != null && name == "CSVTALENT" && raw.Length == 2
                && raw[1].ValueKind == JsonValueKind.Object && raw[1].GetProperty("type").ValueEquals("Slot")
                && raw[1].GetProperty("bank").ValueEquals("LOCAL") && !sharedNames.Contains("LOCAL")
                && !privateNames.Contains("LOCAL", StringComparer.OrdinalIgnoreCase);
            if (localColumn) Number(Items(raw[1].GetProperty("indices"), 1, 1)[0], int.MaxValue);
            // Only FINDELEMENT(array, match, start, , exact) may omit an operand. The
            // native method reads the current array length for the null end at execution.
            var args = raw.Select((arg, i) => name == "FINDELEMENT" && raw.Length == 5 && i == 3 && Nil(arg)
                ? null : (name is "FINDELEMENT" or "MATCH") && i == 0 ? SearchHead(arg)
                : name == "CSVTALENT" && !localColumn && i == 1 && raw[1].ValueKind != JsonValueKind.Number
                    ? GetNum(arg, csvTalent: true) : Operand(arg)).ToArray();
            bool csvTalentDirect = name == "CSVTALENT" && CsvTalentDirect(raw, args);
            bool matchCflag = name == "MATCH" && MatchFixedCflag(raw, args);
            bool referenceSearch = orderedWriters != null && name == "FINDELEMENT"
                && args[0] is VariableTerm { Identifier: ReferenceToken { IsPrivate: true, Dimension: 1, IsOut: false } };
            // A character vector has a separate actor axis, not a matrix dimension.
            // Leave the bound head intact: FindElement fixes the actor at execution.
            bool findRow = orderedWriters != null && name == "FINDELEMENT" && args.Length == 3
                && args[0] is VariableTerm { Identifier: UserDefinedCharaVariableToken {
                    IsInteger: true, IsCharacterData: true, IsArray1D: true, IsReference: false,
                    IsConst: false, IsForbid: false } };
            if (findRow)
            {
                Typed(raw[0], "Slot", "bank", "indices");
                Require(sharedNames.Contains(Id(raw[0].GetProperty("bank"))) && !sharedNames.Contains(name)
                        && !privateNames.Contains(name, StringComparer.OrdinalIgnoreCase)
                        && raw[1].ValueKind == JsonValueKind.Number && args[1].IsInteger, "character search");
                Number(raw[2], 0);
                var axes = Items(raw[0].GetProperty("indices"), 2, 2);
                Number(axes[1], 0);
                Typed(axes[0], "Index", "value");
                J actor = axes[0].GetProperty("value");
                Typed(actor, "Slot", "bank", "indices");
                string actorBank = Id(actor.GetProperty("bank"));
                Require(privateNames.Contains(actorBank) && !sharedNames.Contains(actorBank)
                        && (parentProcess.scaningLine as FunctionLabelLine)?.GetPrivateVariable(
                            Config.ICVariable ? actorBank.ToUpper() : actorBank) is UserDefinedVariableToken {
                                IsInteger: true, IsArray1D: true, IsPrivate: true, IsCharacterData: false,
                                IsReference: false, IsForbid: false }, "character search actor");
                Number(Items(actor.GetProperty("indices"), 1, 1)[0], 0);
            }
            bool matchRow = orderedWriters != null && name == "MATCH" && args.Length is >= 2 and <= 4
                && args.All(a => a.IsInteger) && args[0] is VariableTerm { Identifier: { Code: VariableCode.TCVAR,
                    IsCharacterData: true, IsArray1D: true, IsReference: false, IsForbid: false } };
            if (matchRow)
            {
                Typed(raw[0], "Slot", "bank", "indices");
                Require(raw[0].GetProperty("bank").ValueEquals("TCVAR"), "match row identity");
                var axes = Items(raw[0].GetProperty("indices"), 2, 2);
                Number(axes[0], int.MaxValue);
                Number(axes[1], 0);
            }
            // Some dialect projections check only arity or also advertise non-scalar overloads.
            Require(name switch {
                "GCREATED" => args[0].IsInteger,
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
                    && (localColumn ? args[1] is VariableTerm { Identifier.Code: VariableCode.LOCAL, IsInteger: true }
                        : csvTalentDirect || raw[1].ValueKind != JsonValueKind.Number
                        && (args[0] is SingleTerm || args[0] is VariableTerm { isAllConst: true, Identifier.IsReference: false })),
                "CSVCALLNAME" or "CSVNAME" or "CSVNICKNAME" or "CSVMASTERNAME"
                    => args.Length is 1 or 2 && args.All(a => a.IsInteger),
                "NOSAMES" or "ALLSAMES" => args.Length >= 2 && args.All(a => a.GetEraType() == args[0].GetEraType()),
                // Pass the live head, not its first value.
                "MATCH" or "FINDELEMENT" => findRow || matchRow || (name == "MATCH" && matchCflag)
                    || referenceSearch && args.Length is >= 2 and <= 5 && args[0].GetEraType() == args[1].GetEraType()
                    && args.Skip(2).All(a => a == null || a.IsInteger)
                    || args.Length >= 2 && args.Length <= (name == "MATCH" ? 4 : 5)
                    && args[0] is VariableTerm { Identifier: { IsArray1D: true, IsCharacterData: false, IsReference: false },
                        isAllConst: true } array
                    && (array.Identifier.IsPrivate || SearchNames.Contains(Id(raw[0].GetProperty("bank")))
                        || sharedNames.Contains(Id(raw[0].GetProperty("bank")))
                           && array.Identifier is UserDefinedVariableToken { IsStatic: true, IsPrivate: false }
                           && (!array.Identifier.IsConst || name == "FINDELEMENT" && array.IsInteger)
                        || Id(raw[0].GetProperty("bank")) is
                        ("ABLNAME" or "BASENAME" or "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR"
                        or "GLOBALS" or "FLAG" or "TFLAG" or "LOCAL" or "ARG" or "RESULT" or "TARGET" or "ITEM"))
                    && (array.IsInteger || array.IsString) && array.GetEraType() == args[1].GetEraType()
                    && args.Skip(2).All(a => a == null || a.IsInteger),
                // Slot already checks the fixed column against the live table length.
                // Keep the VariableTerm intact for the host's character-range checks.
                "SUMCARRAY" or "MAXCARRAY" => args.Length is >= 1 and <= 3 && args.All(a => a.IsInteger)
                    && args[0] is VariableTerm { IsInteger: true,
                    Identifier: { IsCharacterData: true, IsArray1D: true, IsReference: false, IsForbid: false } } sum
                    && (sum.Identifier is not UserDefinedCharaVariableToken || orderedWriters != null
                            && sharedNames.Contains(Id(raw[0].GetProperty("bank"))))
                        && raw[0].GetProperty("type").ValueEquals("Slot")
                    && raw[0].GetProperty("indices").GetArrayLength() == 2
                    && raw[0].GetProperty("indices")[1].ValueKind == JsonValueKind.Number
                    && (raw[0].GetProperty("indices")[0].ValueKind == JsonValueKind.Number
                        || raw[0].GetProperty("indices")[0].ValueKind == JsonValueKind.String
                           && raw[0].GetProperty("indices")[0].GetString() is
                               "TARGET" or "MASTER" or "ASSI" or "PLAYER" or "ARG" or "LOCAL" or "RESULT" or "FLAG" or "TFLAG" or "GLOBAL"),
                "FINDCHARA" or "CMATCH" => args.Length is >= 2 and <= 4 && args[0] is VariableTerm { Identifier.IsCharacterData: true } field
                               && field.Identifier is not UserDefinedCharaVariableToken
                               && args[0].GetEraType() == args[1].GetEraType() && args.Skip(2).All(a => a.IsInteger),
                "TOINT" => args.Length == 1 && args[0].GetEraType() == EraType.String,
                "REPLACE" => args.Length == 3 && args.All(a => a.GetEraType() == EraType.String),
                "GETTIME" => args.Length == 0,
                "GETKEY" => args.Length == 1 && args[0].IsInteger,
                "SIGN" => args.Length == 1 && args[0].IsInteger,
                "ENCODETOUNI" => args[0].IsString && (args.Length == 1
                    || orderedWriters != null && args.Length == 2 && args[1].IsInteger),
                "MAXARRAY" => args.Length is >= 1 and <= 3 && args.All(a => a.IsInteger)
                    && raw[0].ValueKind == JsonValueKind.Object && raw[0].GetProperty("type").ValueEquals("Slot")
                    && ((args.Length == 3 && !sharedNames.Contains("TCVAR") && !privateNames.Contains("TCVAR", StringComparer.OrdinalIgnoreCase)
                         && args[0] is VariableTerm { Identifier: { Code: VariableCode.TCVAR, IsCharacterData: true,
                             IsArray1D: true, IsReference: false, IsForbid: false } }
                         && raw[0].GetProperty("indices").GetArrayLength() == 2
                         && raw[0].GetProperty("indices")[1].ValueKind == JsonValueKind.Number
                         && (raw[0].GetProperty("indices")[0].ValueKind == JsonValueKind.Number
                             || raw[0].GetProperty("indices")[0].ValueKind == JsonValueKind.String
                                && raw[0].GetProperty("indices")[0].GetString() is "TARGET" or "MASTER" or "PLAYER" or "ASSI")
                         && raw[0].GetProperty("bank").ValueEquals("TCVAR"))
                        || (args[0] is VariableTerm { IsInteger: true,
                                Identifier: { IsArray1D: true, IsCharacterData: false, IsReference: false, IsForbid: false } } maxHead
                            && raw[0].GetProperty("indices").GetArrayLength() == 1
                            && raw[0].GetProperty("indices")[0].ValueKind == JsonValueKind.Number
                            && raw[0].GetProperty("indices")[0].GetInt32() == 0
                            && (maxHead.Identifier is UserDefinedVariableToken { IsPrivate: true, IsConst: false }
                                || sharedNames.Contains(Id(raw[0].GetProperty("bank")))
                                && maxHead.Identifier is UserDefinedVariableToken { IsStatic: true, IsPrivate: false, IsConst: false }
                                || Id(raw[0].GetProperty("bank")) is
                                    ("ABLNAME" or "BASENAME" or "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR"
                                     or "GLOBALS" or "FLAG" or "TFLAG" or "LOCAL" or "ARG" or "RESULT" or "TARGET" or "ITEM")))),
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
                                or "RESULT" or "FLAG" or "TFLAG" or "GLOBAL" || orderedWriters != null && Id(source) == "COUNT", "sumarray row bank");
                    }
                    Number(raw[1], width);
                    Number(raw[2], width);
                }
                else
                {
                    var borrower = parentProcess.scaningLine as FunctionLabelLine;
                    bool borrowedHead = token is ReferenceToken {
                            IsPrivate: true, IsOut: false, Dimension: 1, IsString: false }
                        && borrower != null && IntegerVectorMethod(borrower) && borrower.Arg[0].Identifier == token;
                    Require(borrowedHead && raw.Length == 3
                            || token is { IsArray1D: true, IsCharacterData: false, IsReference: false, IsForbid: false, IsConst: false }
                               && (token.IsPrivate || sharedNames.Contains(bank)
                                   || bank is "FLAG" or "TFLAG" or "GLOBAL" or "ITEM" or "RESULT" or "LOCAL" or "ARG"), "sumarray head");
                    if (borrowedHead)
                    {
                        // The live length is installed by the caller; never call GetLength() here.
                        Require(axes.Length == 1 && axes[0].ValueKind == JsonValueKind.Number
                                && Number(axes[0], int.MaxValue) == 0 && Number(raw[1], 0) == 0, "sumarray reference");
                    }
                    else
                    {
                        // Slot checked the actual array bound. No computed or effectful head.
                        int axis = Number(axes[0], token.GetLength() - 1);
                        Require(axis == 0 || token.IsPrivate || sharedNames.Contains(bank)
                                || bank == "LOCAL" && parentProcess.scaningLine is FunctionLabelLine owner
                                   && axis < owner.LocalLength, "sumarray axis");
                        for (int i = 1; i < raw.Length; ++i) CheckBuiltinBound(raw[i], token.GetLength());
                    }
                }
            }
            if ((name is "MATCH" or "FINDELEMENT") && !matchCflag && !matchRow && !findRow)
            {
                Require(raw[0].GetProperty("type").ValueEquals("Slot"), "array head");
                var head = ((VariableTerm)args[0]).Identifier;
                var cell = Items(raw[0].GetProperty("indices"), 1, 1)[0];
                if (head is UserDefinedVariableToken { IsConst: true, IsPrivate: false, IsStatic: true })
                {
                    // The checked head is not the start. Leave the array and needle live.
                    bool argNeedle = args[1] is VariableTerm { isAllConst: true, Identifier.Code: VariableCode.ARG }
                        && raw[1].GetProperty("type").ValueEquals("Slot")
                        && raw[1].GetProperty("bank").ValueEquals("ARG");
                    bool privateNeedle = orderedWriters != null && args[1] is VariableTerm { IsInteger: true, isAllConst: true,
                            Identifier: UserDefinedVariableToken { IsPrivate: true, IsArray1D: true,
                                IsCharacterData: false, IsReference: false, IsConst: false, IsForbid: false } }
                        && raw[1].GetProperty("type").ValueEquals("Slot")
                        && raw[1].GetProperty("bank").ValueKind == JsonValueKind.String
                        && privateNames.Contains(Id(raw[1].GetProperty("bank")));
                    Require(name == "FINDELEMENT" && raw.Length is >= 2 and <= 4 && head.IsInteger && !head.IsForbid
                            && (argNeedle || privateNeedle), "const vector search");
                    Number(cell, head.GetLength() - 1);
                    Number(Items(raw[1].GetProperty("indices"), 1, 1)[0],
                           argNeedle ? int.MaxValue : ((VariableTerm)args[1]).Identifier.GetLength() - 1);
                    if (raw.Length >= 3) Number(raw[2], 0);
                    if (raw.Length >= 4) Number(raw[3], head.GetLength(), 1);
                }
                else Number(cell, 0);
                if (!referenceSearch && (head.IsPrivate || head is UserDefinedVariableToken))
                    for (int i = 2; i < raw.Length && i < 4; ++i) CheckBuiltinBound(raw[i], head.GetLength());
            }
            // The active registry also checks arity, types and array arguments. Do not fold or evaluate here.
            var term = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, name, args, false);
            Require(term is FunctionMethodTerm && (name switch {
                "CSVNAME" or "CSVNICKNAME" or "CSVMASTERNAME" or "TOLOWER" or "TOHALF" => term.IsString,
                "CSVMARK" or "CSVRELATION" or "CSVEQUIP" or "CSVJUEL" or "GETEXPLV"
                    or "GETBGCOLOR" or "GETDEFBGCOLOR" or "GETFOCUSCOLOR" or "ISSKIP" => term.IsInteger,
                "UNICODE" or "GETCONFIGS" => term.IsString,
                "VARSIZE" or "SUMARRAY" or "GETCONFIG" or "MESSKIP" or "GETMILLISECOND" or "GCREATED" => term.IsInteger,
                "STRFINDU" or "SPRITEHEIGHT" or "SPRITEWIDTH" or "MATCH" or "FINDELEMENT" or "SUMCARRAY" or "MAXCARRAY" or "CSVTALENT" => term.IsInteger,
                "GETTIME" or "GETKEY" or "ENCODETOUNI" or "MAXARRAY" or "SIGN" => term.IsInteger,
                _ => term.GetEraType() is EraType.Integer or EraType.String
            }), "builtin contract");
            return term;
        }

        private static bool OrderedBound(J x)
        {
            if (x.ValueKind == JsonValueKind.Number) return x.TryGetInt32(out int n) && n >= 0;
            if (x.ValueKind != JsonValueKind.Object) return false;
            string type = Text(x.GetProperty("type"));
            if (type == "Slot") return AllowedIndex(x);
            int arity = type switch {
                "Expr" when Text(x.GetProperty("op")) is "+" or "-" or "*" => 2,
                "Builtin" when x.GetProperty("name").ValueEquals("LIMIT") => 3,
                _ => 0
            };
            return arity != 0 && Items(x.GetProperty("args"), arity, arity).All(OrderedBound);
        }

        // Construct the same left-associated native tree, not a pre-evaluated list.
        private IOperandTerm OrderedInteger(J x)
        {
            if (x.ValueKind != JsonValueKind.Object || !x.GetProperty("type").ValueEquals("LeftFold"))
                return Integer(x);
            Require(orderedWriters != null, "ordered fold");
            Typed(x, "LeftFold", "op", "args");
            string op = Text(x.GetProperty("op"));
            Require(op is "+" or "&&" or "||", "fold operator");
            var parts = Items(x.GetProperty("args"), op == "+" ? 32 : 48, 16);
            IOperandTerm result = Integer(parts[0]);
            for (int i = 1; i < parts.Length; i++)
                result = OperatorMethodManager.ReduceBinaryTerm(Binary(op), result, Integer(parts[i]));
            return result;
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

        private IOperandTerm BindOperand(J x, bool returnRoot, bool directReturn = false)
        {
            if (x.ValueKind == JsonValueKind.Number) return new SingleTerm(x.GetInt64());
            switch (Text(x.GetProperty("type")))
            {
                case "Slot": return Slot(x);
                case "Literal": return Literal(x);
                case "Format" when orderedWriters != null:
                    return StringOperand(x);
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
                    J csvIndex = x.GetProperty("index");
                    IOperandTerm csvColumn;
                    if (csvIndex.ValueKind == JsonValueKind.Number)
                        csvColumn = new SingleTerm(Number(csvIndex, int.MaxValue));
                    else
                    {
                        Require(orderedWriters != null && csvIndex.GetProperty("bank").ValueEquals("LOCAL"), "csv column");
                        Number(Items(csvIndex.GetProperty("indices"), 1, 1)[0], int.MaxValue);
                        var localColumn = Slot(csvIndex);
                        Require(localColumn.Identifier is { Code: VariableCode.LOCAL, IsInteger: true, IsPrivate: false,
                                IsReference: false, IsCharacterData: false }, "csv local column");
                        csvColumn = localColumn;
                    }
                    var csv = GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, "CSVCSTR", new[] {
                        template, csvColumn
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
                    var (label, actuals) = Bind(x, x.GetProperty("type").ValueEquals("Method") ? EraType.Integer : EraType.String,
                        allowLeaf: directReturn || returnRoot);
                    return UserDefinedMethodTerm.Create(label, actuals, out _) ?? throw Reject("method binding");
                case "RandomRange":
                    Typed(x, "RandomRange", "low", "high");
                    Require(!Config.CompatiRAND && nativeBuiltins.Contains("RAND"), "random policy");
                    J lowValue = x.GetProperty("low"), highValue = x.GetProperty("high");
                    IOperandTerm low, upperSum = null;
                    bool orderedInterval = orderedWriters != null && OrderedBound(lowValue) && OrderedBound(highValue)
                        && (lowValue.ValueKind == JsonValueKind.Number || lowValue.GetProperty("type").ValueEquals("Slot"));
                    if (lowValue.ValueKind == JsonValueKind.Number)
                        low = new SingleTerm(Number(lowValue, int.MaxValue));
                    else if (orderedInterval)
                        low = Integer(lowValue);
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
                    else if (lowValue.ValueKind == JsonValueKind.Object
                             && lowValue.GetProperty("type").ValueEquals("Slot")
                             && lowValue.GetProperty("bank").ValueEquals("LOCAL")
                             && highValue.ValueKind == JsonValueKind.Number)
                    {
                        J[] localAxis = Items(lowValue.GetProperty("indices"), 1, 1);
                        Number(localAxis[0], int.MaxValue);
                        Number(highValue, int.MaxValue, 1);
                        low = Integer(lowValue);
                        Require(low is VariableTerm { IsInteger: true, Identifier.IsReference: false },
                                "random local bound");
                    }
                    else
                    {
                        Require(lowValue.GetProperty("type").ValueEquals("Slot") && AllowedIndex(lowValue)
                                && highValue.GetProperty("type").ValueEquals("Slot") && AllowedIndex(highValue), "live bounds");
                        low = Integer(lowValue);
                    }
                    var high = upperSum ?? Integer(highValue);
                    Require(high is not SingleTerm fixedHigh
                            || orderedInterval && low is VariableTerm && highValue.ValueKind == JsonValueKind.Number
                               && fixedHigh.Int > 0
                            || low is SingleTerm fixedLow && fixedHigh.Int > fixedLow.Int
                            || low is VariableTerm { Identifier.Code: VariableCode.LOCAL, isAllConst: true }
                               && highValue.ValueKind == JsonValueKind.Number && fixedHigh.Int > 0,
                            "random interval");
                    Require(orderedInterval || low is not SingleTerm wideLow || wideLow.Int <= 1
                            || high is SingleTerm wideHigh && wideHigh.Int > wideLow.Int && wideHigh.Int <= int.MaxValue,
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
        private sealed class FormatWidth(IOperandTerm slot) : IOperandTerm(EraType.Integer)
        {
            public override long GetIntValue(ExpressionMediator exm)
            {
                long width = slot.GetIntValue(exm);
                return width is >= 0 and <= 4096 ? width : throw new CodeEE("N01 format width outside 0..4096");
            }
        }

        private static bool FormatPublicStore(J unit, J value)
        {
            Typed(value, "Store", "dest", "operator", "value");
            Require(Text(value.GetProperty("operator")) == "=", "format store");
            J rhs = value.GetProperty("value");
            Require(rhs.ValueKind == JsonValueKind.Number && rhs.TryGetInt64(out long written) && written == 1,
                    "format store value");
            J dest = value.GetProperty("dest");
            Typed(dest, "Slot", "bank", "indices");
            Require(Text(dest.GetProperty("bank")) == "CFLAG", "format store bank");
            J[] axes = Items(dest.GetProperty("indices"), 2, 2);
            J owner = axes[0], column = axes[1];
            Require(column.ValueKind == JsonValueKind.Number && column.TryGetInt64(out long col)
                    && col >= 0 && col <= int.MaxValue, "format store column");
            J[] parameters = Items(unit.GetProperty("params"), 1, 1);
            J[] privates = Items(unit.GetProperty("private"), 1, 1);
            J param = parameters[0], decl = privates[0];
            Typed(decl, "Private", "name", "size", "dynamic", "at", "initial", "const");
            Require(!decl.GetProperty("dynamic").GetBoolean() && !decl.GetProperty("const").GetBoolean()
                    && decl.GetProperty("size").GetInt32() == 1
                    && decl.GetProperty("initial").GetArrayLength() == 0, "format parameter declaration");
            string name = Id(decl.GetProperty("name"));
            Typed(param, "Parameter", "dest", "default");
            J paramDest = param.GetProperty("dest");
            Typed(paramDest, "Slot", "bank", "indices");
            Require(Id(paramDest.GetProperty("bank")) == name
                    && Items(paramDest.GetProperty("indices"), 1, 1)[0] is { ValueKind: JsonValueKind.Number } idx
                    && idx.GetInt32() == 0, "format parameter slot");
            J fallback = param.GetProperty("default");
            Require(fallback.ValueKind == JsonValueKind.Number && fallback.TryGetInt64(out _),
                    "format parameter default");
            Typed(owner, "Index", "value");
            J inner = owner.GetProperty("value");
            Typed(inner, "Slot", "bank", "indices");
            Require(Id(inner.GetProperty("bank")) == name
                    && Items(inner.GetProperty("indices"), 1, 1)[0] is { ValueKind: JsonValueKind.Number } axis
                    && axis.GetInt32() == 0, "format parameter owner");
            return true;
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
                bool extended = orderedWriters != null && index != root && nativeLabels[root].MethodType == EraType.String;
                bool Local(string key) => key is "LOCAL" or "LOCALS" or "ARG" or "ARGS"
                    || unit.GetProperty("private").EnumerateArray().Any(d => d.GetProperty("name").ValueEquals(key));
                J ops = unit.GetProperty("ops");
                for (int i = 0; i < ops.GetArrayLength(); ++i)
                {
                    J op = ops[i];
                    string kind = Text(op.GetProperty("kind"));
                    J value = op.GetProperty("value");
                    if (kind is "store" or "text-store" or "string-store" or "append-text")
                    {
                        J dest = value.GetProperty("dest");
                        string bank = Id(dest.GetProperty("bank"));
                        Require(AllowedIndex(dest) && (Local(bank) || index != root && nativeLabels[root].MethodType == EraType.String
                                && label.MethodType == EraType.Integer && kind == "store" && bank == "CFLAG"
                                && FormatPublicStore(unit, value)), "format destination");
                    }
                    else if (kind == "call-method")
                    {
                        // Bind checks the static CALLF target, spelling and signature in its own
                        // scope. Visit the whole call below, including methods nested in actuals.
                        Require(Text(value.GetProperty("type")) is "Method" or "TextMethod", "format static method");
                        // Assemble checks CheckReferenceBody and Bind verifies every private borrow.
                        if (extended && i > 0 && i + 1 < ops.GetArrayLength()
                            && ops[i - 1].GetProperty("kind").ValueEquals("debug-if")
                            && ops[i + 1].GetProperty("kind").ValueEquals("debug-end")
                            && value.GetProperty("type").ValueEquals("TextMethod")
                            && ReferenceMethod(nativeLabels[Number(value.GetProperty("target"), nativeLabels.Length - 1)]))
                        {
                            CheckReferenceCalls(value.GetProperty("args"));
                            continue;
                        }
                    }
                    else if (extended && kind == "call-form-method")
                    {
                        // PackageMethodName resolves the real label before evaluating actuals.
                        var parts = Items(value.GetProperty("form").GetProperty("fragments"), 2, 2);
                        foreach (var part in parts.Concat(value.GetProperty("args").EnumerateArray()))
                            Require(part.GetProperty("type").ValueEquals("Slot") && Local(Id(part.GetProperty("bank")))
                                    && AllowedIndex(part), "format method cell");
                    }
                    else if (extended && kind is ("remove-array" or "clear-array" or "for"))
                    {
                        string bank = kind == "clear-array" ? Id(value) : kind == "remove-array" ? Id(value.GetProperty("bank"))
                            : Id(value.GetProperty("counter").GetProperty("bank"));
                        Require(Local(bank), "format local array or counter");
                    }
                    else if (extended && kind is ("next" or "while" or "wend" or "break" or "debug-if" or "debug-end"))
                    {
                        // Assemble checks loop and debug block pairing; still inspect nested calls below.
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

        private bool SharedPaddingText(string bank, long index, out UserDefinedVariableToken token)
        {
            token = null;
            if (!sharedNames.Contains(bank)) return false;
            if (GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, false) is UserDefinedVariableToken t
                && t is { IsStatic: true, IsPrivate: false, IsReference: false, IsForbid: false,
                         IsString: true, IsArray1D: true, IsCharacterData: false, IsConst: false }
                && 0 <= index && index < t.GetLength())
            {
                token = t;
                return true;
            }
            return false;
        }

        private void CheckPaddingMask(J raw)
        {
            // Inspect the wire shape only. Operand binds the entire expression once.
            J[] product = Items(raw.GetProperty("args"), 2, 2);
            J quotient = product[1];
            Require(raw.GetProperty("op").ValueEquals("*") && product[0].GetProperty("type").ValueEquals("Literal")
                    && (Text(product[0].GetProperty("text")) is "*" or "？")
                    && quotient.GetProperty("type").ValueEquals("Expr")
                    && quotient.GetProperty("op").ValueEquals("/"), "format mask");
            J[] division = Items(quotient.GetProperty("args"), 2, 2);
            J length = division[0];
            Require(division[1].GetInt64() == 2 && length.GetProperty("type").ValueEquals("Builtin")
                    && length.GetProperty("name").ValueEquals("STRLENS"), "format length");
            J cell = Items(length.GetProperty("args"), 1, 1)[0];
            long index = Number(Items(cell.GetProperty("indices"), 1, 1)[0], int.MaxValue);
            string bank = Id(cell.GetProperty("bank"));
            bool shared = sharedNames.Contains(bank);
            var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, !shared);
            Require(cell.GetProperty("type").ValueEquals("Slot") && token is { IsString: true, IsReference: false,
                    IsArray1D: true, IsCharacterData: false } && (token.IsPrivate
                    || bank is "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR" or "GLOBALS"
                    || shared && token is UserDefinedVariableToken { IsStatic: true, IsPrivate: false, IsForbid: false,
                        IsConst: false } && index < token.GetLength()), "format mask text");
        }

        private IOperandTerm OrderedPadding(J part, bool text)
        {
            Typed(part, text ? "PaddedText" : "PaddedInteger", "value", "width", "align");
            J raw = part.GetProperty("value"), width = part.GetProperty("width"), align = part.GetProperty("align");
            if (text && raw.ValueKind == JsonValueKind.Object && raw.GetProperty("type").ValueEquals("TextMethod"))
            {
                int target = Number(raw.GetProperty("target"), nativeLabels.Length - 1);
                var label = nativeLabels[target];
                Require(!ReferenceMethod(label), "format reference method");
                if (label.Arg.Length == 2 && label.Arg.All(a => a.IsInteger)) CheckFormatLeaf(raw, padded: true);
            }
            var value = Operand(raw);
            Require(text ? value.IsString : value.IsInteger, "format field type");
            if (width.ValueKind == JsonValueKind.Number) return PaddedPart(part, value);
            string kind = Text(width.GetProperty("type"));
            Require(kind is ("Slot" or "Expr" or "Builtin") && AllowedIndex(width)
                    && !(kind == "Expr" && width.GetProperty("op").ValueEquals("-")
                         && width.GetProperty("args").GetArrayLength() == 1), "live width");
            Require(Nil(align) || Text(align) is "LEFT" or "RIGHT", "padding alignment");
            // NativePart reads value before width. FormatWidth checks the live result once.
            return StrForm.NativePart(value, new FormatWidth(Integer(width)),
                !Nil(align) && align.ValueEquals("LEFT") ? new SingleTerm(1) : null);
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
            if (tableName == "CALLNAME")
            {
                J axis = Items(raw.GetProperty("indices"), 1, 1)[0];
                Require(constant && !sharedNames.Contains(tableName)
                        && !privateNames.Contains(tableName, StringComparer.OrdinalIgnoreCase), "callname padding");
                if (axis.ValueKind == JsonValueKind.String)
                {
                    string owner = Id(axis);
                    Require(Banks.Contains(owner) && !sharedNames.Contains(owner)
                            && !privateNames.Contains(owner, StringComparer.OrdinalIgnoreCase), "callname owner");
                }
                else Number(axis, int.MaxValue);
                // Slot binds a system owner as an integer cell zero, not a sampled character id.
                var cell = Slot(raw);
                Require(cell.Identifier is { Code: VariableCode.CALLNAME, IsString: true, IsArray1D: false,
                    IsCharacterData: true, IsConst: false, IsPrivate: false, IsReference: false, IsForbid: false },
                    "padded callname");
                return PaddedPart(part, cell);
            }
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
                long index = Number(Items(raw.GetProperty("indices"), 1, 1)[0], left ? int.MaxValue : 0);
                bool sharedText = left && constant && SharedPaddingText(bank, index, out _);
                bool known = left && (privateNames.Contains(bank)
                        || bank is "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR" or "GLOBALS");
                Require(left == constant && (left ? known || sharedText : bank == "ARGS"), "text slot");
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

        private VariableTerm PriceTable(IOperandTerm axis, bool itemLookup = false)
        {
            var price = GlobalStatic.IdentifierDictionary.GetVariableToken("ITEMPRICE", null, false);
            Require(price is { Code: VariableCode.ITEMPRICE, IsInteger: true, IsArray1D: true, IsConst: true,
                IsForbid: false, IsCharacterData: false, IsReference: false }, "price table");
            if (axis is SingleTerm fixedIndex)
                Require(fixedIndex.Int >= 0 && fixedIndex.Int < price.GetLength(), "price index");
            else Require(itemLookup ? axis is FunctionMethodTerm && axis.IsInteger : PriceCell(axis), "price axis");
            return new VariableTerm(price, new[] { axis });
        }


        // Only (ITEMPRICE:axis / literal) * factor. Keep both cell reads live.
        private IOperandTerm SalePrice(J raw, bool formatted)
        {
            if (!PricePair(raw, "*", out var product) || !PricePair(product[0], "/", out var quotient)
                    || !PriceSlot(quotient[0])) return null;
            Typed(quotient[0], "Slot", "bank", "indices");
            Require(!sharedNames.Contains("ITEMPRICE") && !privateNames.Contains("ITEMPRICE", StringComparer.OrdinalIgnoreCase),
                    "sale price table");
            long divisor = quotient[1].GetInt64();
            Require(formatted ? divisor > 0 : divisor >= 0, "sale price divisor");

            VariableTerm StableCell(J rawCell)
            {
                Typed(rawCell, "Slot", "bank", "indices");
                string bank = Id(rawCell.GetProperty("bank"));
                Number(Items(rawCell.GetProperty("indices"), 1, 1)[0], int.MaxValue);
                Require(!sharedNames.Contains(bank), "shared price cell");
                var cell = Slot(rawCell);
                Require(PriceCell(cell) && !cell.Identifier.IsConst && !cell.Identifier.IsCalc, "sale price cell");
                if (privateNames.Contains(bank))
                    Require(cell.Identifier is UserDefinedVariableToken { IsPrivate: true }, "private price cell");
                else
                {
                    if (bank != "COUNT") CheckLivePriceAxis(rawCell.GetProperty("bank"));
                    Require(!cell.Identifier.IsPrivate && cell.Identifier.Code.ToString() == bank, "system price cell");
                }
                return cell;
            }

            J axis = Items(quotient[0].GetProperty("indices"), 1, 1)[0];
            VariableTerm price;
            if (axis.ValueKind == JsonValueKind.Object)
            {
                Typed(axis, "Index", "value");
                price = PriceTable(StableCell(axis.GetProperty("value")));
            }
            else
            {
                if (axis.ValueKind == JsonValueKind.String) CheckLivePriceAxis(axis);
                else Number(axis, int.MaxValue);
                price = Slot(quotient[0], priceField: true);
            }
            Require(price.Identifier.GetLength() > 0, "empty price table");
            IOperandTerm factor = product[1].ValueKind == JsonValueKind.Number
                ? new SingleTerm(product[1].GetInt64()) : StableCell(product[1]);
            var divided = OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Div, price, new SingleTerm(divisor));
            return OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Mult, divided, factor);
        }

        private IOperandTerm FormPart(J part, bool ordinary = false)
        {
            string kind = part.ValueKind == JsonValueKind.Object ? Text(part.GetProperty("type")) : null;
            if (orderedWriters != null && kind is ("PaddedText" or "PaddedInteger"))
                return OrderedPadding(part, kind == "PaddedText");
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
            // In ordered packets the regular typed operand path binds price reads too.
            if (orderedWriters != null && kind == "Expr") return StrForm.NativePart(Operand(part));
            if (PriceSlot(part)) return StrForm.NativePart(Slot(part, priceField: true));
            if (kind == "Expr" && SalePrice(part, formatted: true) is { } sale) return StrForm.NativePart(sale);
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

        private IOperandTerm StringOperand(J x)
        {
            var parts = Items(x.GetProperty("fragments"), 256, 1);
            Require(parts.Length > 16 || parts.Any(p => p.ValueKind == JsonValueKind.Object
                    && Text(p.GetProperty("type")) is ("PaddedInteger" or "PaddedText")), "quoted format");
            return Form(x);
        }

        private IOperandTerm FirstCallForm(J x)
        {
            if (orderedWriters != null && !NestedPrice(x)) return StringOperand(x);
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
            if (orderedWriters != null || x.ValueKind != JsonValueKind.Object
                || !x.GetProperty("type").ValueEquals("Format")) return Operand(x);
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
