using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;
using System.Text.RegularExpressions;
using MinorShift.Emuera.GameData;
using MinorShift.Emuera.GameData.Expression;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.GameProc.Function;
using MinorShift.Emuera.Sub;
using J = System.Text.Json.JsonElement;

namespace MinorShift.Emuera.GameProc;

internal sealed partial class ErbLoader
{
    private static bool ReferenceMethod(FunctionLabelLine label) => label.Arg.Any(p => p.Identifier.IsReference);

    private VariableTerm ProcedureBorrow(J raw, VariableToken formal, bool method = false)
    {
        Typed(raw, formal.IsString ? "BorrowedTextVector" : "BorrowedIntVector", "bank");
        string bank = Id(raw.GetProperty("bank"));
        var owner = parentProcess.scaningLine as FunctionLabelLine;
        if (bank == "LOCAL" || !method && bank is ("LOCALS" or "TARGET"))
        {
            var local = Variable(bank, new IOperandTerm[] { new SingleTerm(0) }, false);
            var code = bank switch { "LOCAL" => VariableCode.LOCAL, "LOCALS" => VariableCode.LOCALS, _ => VariableCode.TARGET };
            Require(owner != null && !sharedNames.Contains(bank) && !privateNames.Contains(bank)
                    && formal.Dimension == 1 && formal.GetEraType() == local.GetEraType()
                    && local.Identifier.Code == code && local.Identifier is { IsArray1D: true,
                        IsCharacterData: false, IsPrivate: false, IsReference: false, IsCalc: false,
                        IsConst: false, IsForbid: false }, "system reference identity");
            return local;
        }
        if (method && formal.IsInteger && formal.Dimension == 1 && sharedNames.TryGetValue(bank, out var spelling))
        {
            var shared = Variable(bank, new IOperandTerm[] { new SingleTerm(0) }, false, shared: true);
            Require(spelling == bank && shared.Identifier is UserDefinedVariableToken { IsStatic: true,
                    IsInteger: true, IsArray1D: true, IsPrivate: false, IsCharacterData: false, IsReference: false,
                    IsCalc: false, IsConst: false, IsForbid: false }, "shared reference identity");
            return shared;
        }
        return PrivateBorrow(bank, formal.Dimension, formal.GetEraType());
    }

    private VariableTerm PrivateBorrow(string bank, int rank, EraType type)
    {
        var owner = parentProcess.scaningLine as FunctionLabelLine;
        var token = owner?.GetPrivateVariable(Config.ICVariable ? bank.ToUpper() : bank);
        Require(privateNames.Contains(bank) && !sharedNames.Contains(bank)
                && token is UserDefinedVariableToken { IsPrivate: true, IsCharacterData: false,
                    IsConst: false, IsCalc: false, IsForbid: false }
                && token.Dimension == rank && token.GetEraType() == type
                && (!token.IsReference || (OrderedWriter(owner) || OrderedReferenceMethod(owner))
                    && owner.Arg.Any(p => p.Identifier == token)),
                "procedure reference identity");
        // ConvertArg and SetTransporter take the whole array. Never evaluate a cell here.
        return new VariableTerm(token, Enumerable.Repeat<IOperandTerm>(new SingleTerm(0), token.Dimension).ToArray());
    }

    // Ordered two-parameter integer vector methods borrow one caller-owned/private vector by REF.
    private static bool IntegerVectorMethod(FunctionLabelLine label) =>
        label.IsMethod && label.MethodType == EraType.Integer && label.Arg.Length == 2
        && label.Arg[0].Identifier.IsReference && label.Arg[0].Identifier.IsInteger
        && !label.Arg[0].Identifier.IsString
        && label.Arg[1].IsInteger && !label.Arg[1].Identifier.IsReference;

    private bool OrderedReferenceMethod(FunctionLabelLine label) => orderedWriters != null &&
        label != null && label.IsMethod && label.MethodType == EraType.Integer
        && label.Arg.Length is >= 1 and <= 256 && ReferenceMethod(label);

    private (FunctionLabelLine, IOperandTerm[]) Bind(J value, EraType result, J exact = default,
                                                          bool directCallF = false, bool firstForm = false, bool allowLeaf = false)
    {
        bool method = result != EraType.Void;
        Typed(value, result switch { EraType.String => "TextMethod", EraType.Integer => "Method", _ => "Call" }, "name", "args", "target");
        int index = Number(value.GetProperty("target"), nativeLabels.Length - 1);
        var label = nativeLabels[index];
        Require(!label.IsEvent && label.IsMethod == method && (!method || label.MethodType == result), "dispatch");
        Require(labelDic.GetNonEventLabel(label.LabelName) == label, "static label target");
        // A resolved call must use the same identifier grammar as its target.
        bool orderedName = orderedWriters != null;
        string spelling = LabelId(nativeUnits[index].GetProperty("name"), method, orderedName);
        Require(LabelId(value.GetProperty("name"), method, orderedName) == spelling.ToLowerInvariant()
                && (method || Nil(exact) || LabelId(exact, false, orderedName) == spelling), "call spelling");
        var raw = Items(value.GetProperty("args"), label.Arg.Length);
        Require(!method || raw.Length == label.Arg.Length, "method arity");
        bool byRef = ReferenceMethod(label);
        bool mixed = byRef && result == EraType.Integer && !OrderedReferenceMethod(label);
        Require(!mixed || label.Arg.Length != 1 || allowLeaf, "leaf return position");
        bool ordered = OrderedWriter(label) || OrderedReferenceMethod(label);
        if (ordered)
        {
            // Method operands have no exact-target field and Bind receives the default JsonElement.
            // Procedure instructions still require an explicit null or an approved writer target.
            bool unqualified = Nil(exact) || (method && exact.ValueKind == JsonValueKind.Undefined);
            Require((unqualified || OrderedWriter(label)) && label.Def.Skip(raw.Length).All(v => v != null), "reference arity");
        }
        if (byRef && !method && !ordered)
        {
            Require(Nil(exact) && raw.Length == label.Arg.Length, "writer arity");
            var owner = parentProcess.scaningLine as FunctionLabelLine;
            var sizes = writerExtents[label];
            var actuals = new IOperandTerm[raw.Length];
            for (int j = 0; j < sizes.Length; ++j)
            {
                Typed(raw[j], label.Arg[j].IsString ? "BorrowedTextVector" : "BorrowedIntVector", "bank");
                string bank = Id(raw[j].GetProperty("bank"));
                var head = Variable(bank, new IOperandTerm[] { new SingleTerm(0) }, false);
                Require(owner != null && !ReferenceMethod(owner) && !sharedNames.Contains(bank)
                        && head.GetEraType() == label.Arg[j].GetEraType()
                        && head.Identifier is UserDefinedVariableToken { IsArray1D: true, IsStatic: true,
                            IsPrivate: true, IsCharacterData: false, IsReference: false, IsConst: false, IsCalc: false }
                        && head.Identifier == owner.GetPrivateVariable(Config.ICVariable ? bank.ToUpper() : bank)
                        && head.Identifier.GetLength() >= sizes[j], "writer vector");
                actuals[j] = head; // TransporterRef takes the array, not its current cell zero.
            }
            if (raw.Length > sizes.Length) actuals[1] = new SingleTerm(raw[1].GetInt64());
            return (label, actuals);
        }
        Require(!byRef || ordered || mixed || directCallF && result == EraType.String, "reference dispatch");
        var args = new IOperandTerm[raw.Length];
        for (int i = 0; i < args.Length; ++i)
        {
            if (label.Arg[i].Identifier.IsReference)
                args[i] = ordered ? ProcedureBorrow(raw[i], label.Arg[i].Identifier, method) : ReferenceActual(raw[i], label, i);
            else
            {
                if (mixed) CheckReferenceCalls(raw[i]);
                args[i] = firstForm && i == 0 && !byRef && !method && raw[i].ValueKind == JsonValueKind.Object
                        && raw[i].GetProperty("type").ValueEquals("Format") ? FirstCallForm(raw[i]) : Operand(raw[i]);
            }
            Require(args[i].GetEraType() == label.Arg[i].GetEraType(), "argument type");
        }
        return (label, args);
    }

    private static bool NumericComProcedure(string key)
    {
        if (!key.StartsWith("COM", StringComparison.OrdinalIgnoreCase)) return false;
        string tail = key.Substring(3);
        if (tail.StartsWith("_ABLE", StringComparison.OrdinalIgnoreCase)) tail = tail.Substring(5);
        return tail.Length > 0 && tail.All(c => c is >= '0' and <= '9');
    }

    private void StableIntegerShape(J x)
    {
        if (x.ValueKind == JsonValueKind.Number)
        {
            long value = x.GetInt64();
            Require(value >= int.MinValue && value <= int.MaxValue, "timed wait condition");
            return;
        }
        Require(x.ValueKind == JsonValueKind.Object, "timed wait condition");
        string kind = Text(x.GetProperty("type"));
        if (kind == "Slot")
        {
            Require(AllowedIndex(x), "integer operand index");
            var cell = Slot(x);
            Require(cell.IsInteger && cell is VariableTerm { Identifier.IsReference: false }, "integer operand cell");
            return;
        }
        Typed(x, "Expr", "op", "args");
        string op = Text(x.GetProperty("op"));
        Require(op is "==" or "!=" or "<" or ">" or "<=" or ">=" or "&&" or "||" or "!"
                or "+" or "-" or "*" or "/" or "%", "timed wait condition operator");
        J[] args = Items(x.GetProperty("args"), 2, 1);
        foreach (var arg in args) StableIntegerShape(arg);
    }

    private bool TimedWaitTerm(J x, ref bool live)
    {
        if (x.ValueKind == JsonValueKind.Number)
        {
            Number(x, int.MaxValue, 0);
            return true;
        }
        Require(x.ValueKind == JsonValueKind.Object, "timed wait term");
        string kind = Text(x.GetProperty("type"));
        if (kind == "Expr" && x.GetProperty("op").ValueEquals("+"))
        {
            J[] sum = Items(x.GetProperty("args"), 2, 2);
            return TimedWaitTerm(sum[0], ref live) && TimedWaitTerm(sum[1], ref live);
        }
        if (kind == "Expr" && x.GetProperty("op").ValueEquals("*"))
        {
            J[] product = Items(x.GetProperty("args"), 2, 2);
            Require(product[1].ValueKind == JsonValueKind.Number, "timed wait factor");
            Number(product[1], int.MaxValue, 0);
            Require(product[0].ValueKind != JsonValueKind.Number, "timed wait live factor");
            StableIntegerShape(product[0]);
            live = true;
            return true;
        }
        StableIntegerShape(x);
        live = true;
        return true;
    }

    private IOperandTerm TimedWaitExpression(J x)
    {
        Typed(x, "Expr", "op", "args");
        Require(x.GetProperty("op").ValueEquals("+"), "timed wait expression");
        bool live = false;
        Require(TimedWaitTerm(x, ref live) && live, "timed wait expression");
        var term = Integer(x);
        Require(term.IsInteger, "timed wait expression type");
        return term;
    }

    private static bool RoleProcedure(FunctionLabelLine label) =>
        !label.IsMethod && label.Arg.Length == 1 && label.Arg[0].Identifier.Code is VariableCode.PLAYER or VariableCode.TARGET;

    private SpCallArgment BindCall(J value, J exact, string kind, bool engineOrder)
    {
        if (engineOrder && kind is ("trycall" or "tryjump" or "call") && value.GetProperty("target").ValueKind == JsonValueKind.Null)
        {
            Typed(value, "Call", "name", "args", "target");
            string spelling = LabelId(exact, false);
            string key = Config.ICFunction ? spelling.ToUpper() : spelling;
            Require(LabelId(value.GetProperty("name"), false) == spelling.ToLowerInvariant()
                    && labelDic.GetNonEventLabel(key) == null && labelDic.GetEventLabels(key) == null, "missing call identity");
            // A required CALL with no target raises the native missing-function
            // error only when reached. It is never converted to TRY or a no-op.
            if (kind == "call")
                Require(value.GetProperty("args").GetArrayLength() == 0
                        && !IdentifierDictionary.IsEventLabelName(key) && !IdentifierDictionary.IsSystemLabelName(key),
                        "missing procedure shape");
            var terms = Items(value.GetProperty("args"), 256).Select(Operand).ToArray();
            var missing = new SpCallArgment(new SingleTerm(spelling), Array.Empty<IOperandTerm>(), terms)
                { IsConst = true, ConstStr = spelling };
            if (kind == "call") n01DeferredMissing.Add(missing);
            return missing;
        }
        if (kind is "trycall" or "tryjump") Require(!Nil(exact), "missing static TRY spelling");
        bool firstForm = kind == "call" && Nil(exact);
        if (kind == "trycall")
        {
            // A static TRY still requires a bound target. Inspect shape only;
            // the native transporter evaluates actuals at dispatch, not here.
            J actuals = value.GetProperty("args");
            if (actuals.GetArrayLength() > 0 && actuals[0].ValueKind == JsonValueKind.Object
                    && actuals[0].GetProperty("type").ValueEquals("Format"))
            {
                var parts = Items(actuals[0].GetProperty("fragments"), 16, 1);
                Require(parts.Any(p => p.ValueKind == JsonValueKind.Object && p.GetProperty("type").ValueEquals("PaddedInteger"))
                        && !parts.Any(PriceSlot), "static TRY padding");
                foreach (var tail in actuals.EnumerateArray().Skip(1)) CheckReferenceCalls(tail);
                firstForm = true;
            }
        }
        var (label, args) = Bind(value, EraType.Void, exact, firstForm: firstForm);
        // Do not rely on CompatiFuncArgOptional or TRY's surplus-argument policy.
        if (ReferenceMethod(label))
            Require(kind == "call" && Nil(exact) || engineOrder && kind == "trycall" && OrderedWriter(label)
                    && !label.IsError && label.VariadicArgIndex < 0, "static writer call");
        if (RoleProcedure(label))
            Require(kind == "call" && Nil(exact) && args.Length == 1, "static role call");
        return new SpCallArgment(new SingleTerm(label.LabelName), Array.Empty<IOperandTerm>(), args)
            { IsConst = true, ConstStr = label.LabelName };
    }

    private StrFormTerm DynamicName(J value, string kind = null, bool engineOrder = false)
    {
        // Inspect structure only. The native CALL instruction evaluates the name once at dispatch.
        static bool Dynamic(J part) => part.ValueKind == JsonValueKind.Object && Text(part.GetProperty("type")) switch
        {
            "Slot" or "Method" or "TextMethod" or "Draw" or "RandomIndex" or "RandomRange" or "StyleRead" or "CsvText" => true,
            "Expr" or "Builtin" => part.GetProperty("args").EnumerateArray().Any(Dynamic),
            "Choice" => Dynamic(part.GetProperty("test")) || Dynamic(part.GetProperty("yes")) || Dynamic(part.GetProperty("no")),
            _ => false
        };
        // A valid dynamic fragment must not hide a padded integer elsewhere in the name,
        // including in conditional arms or nested method arguments.
        static bool HasPaddedInteger(J part) => part.ValueKind switch {
            JsonValueKind.Array => part.EnumerateArray().Any(HasPaddedInteger),
            JsonValueKind.Object => part.GetProperty("type").ValueEquals("PaddedInteger")
                || part.GetProperty("type").ValueEquals("PaddedText")
                || part.EnumerateObject().Any(field => HasPaddedInteger(field.Value)),
            _ => false
        };
        Require(!HasPaddedInteger(value), "padded dynamic name");
        if (kind == "call-form" && value.GetProperty("fragments").GetArrayLength() == 2)
        {
            Typed(value, "Format", "fragments");
            var parts = Items(value.GetProperty("fragments"), 2, 2);
            string prefix = Id(parts[0]);
            if (engineOrder && NodeType(parts[1]) == "Expr")
            {
                J sum = parts[1];
                var operands = Items(sum.GetProperty("args"), 2, 2);
                Require(sum.GetProperty("op").ValueEquals("+") && operands[0].ValueKind == JsonValueKind.Number
                        && operands[0].GetInt64() >= 0 && NodeType(operands[1]) == "Slot"
                        && Id(operands[1].GetProperty("bank")) is ("FLAG" or "TFLAG"), "CALLFORM offset");
                Number(Items(operands[1].GetProperty("indices"), 1, 1)[0], int.MaxValue);
                return StrForm.NativeFormat(new[] { prefix, "" }, new[] { StrForm.NativePart(Integer(sum)) });
            }
            Require(NodeType(parts[1]) == "Slot" && AllowedIndex(parts[1]), "CALLFORM numeric slot");
            var localSlot = Slot(parts[1]);
            Require(localSlot.IsInteger && !localSlot.Identifier.IsReference
                    && localSlot.Identifier.IsArray1D && !localSlot.Identifier.IsCharacterData,
                    "CALLFORM numeric type");
            return StrForm.NativeFormat(new[] { prefix, "" }, new[] { StrForm.NativePart(localSlot) });
        }
        if (kind == "call-form" && value.GetProperty("fragments").GetArrayLength() == 3
                && value.GetProperty("fragments")[2].ValueKind == JsonValueKind.String)
        {
            Typed(value, "Format", "fragments");
            var parts = Items(value.GetProperty("fragments"), 3, 3);
            string prefix = Id(parts[0]), suffix = Text(parts[2]);
            Require(suffix.Length > 0 && suffix.All(c => c == '_' || char.IsLetterOrDigit(c)), "procedure suffix");
            Require(parts[1].GetProperty("bank").ValueEquals("SELECTCOM"), "command slot");
            Number(Items(parts[1].GetProperty("indices"), 1, 1)[0], 0);
            return StrForm.NativeFormat(new[] { prefix, suffix }, new[] { StrForm.NativePart(Slot(parts[1])) });
        }
        if (kind == "call-compound-args" && value.GetProperty("fragments").GetArrayLength() == 2)
        {
            // This prefixless form is exactly %string-slot%{integer-slot}.
            Typed(value, "Format", "fragments");
            var pair = Items(value.GetProperty("fragments"), 2, 2);
            Require(AllowedIndex(pair[0]) && AllowedIndex(pair[1]), "compound procedure axes");
            var first = Slot(pair[0]);
            var last = Slot(pair[1]);
            Require(first.IsString && last.IsInteger, "compound procedure slots");
            return StrForm.NativeFormat(new[] { "", "", "" }, new[] { StrForm.NativePart(first), StrForm.NativePart(last) });
        }
        if (engineOrder && kind == "call-form-args" && value.GetProperty("fragments").GetArrayLength() == 3)
        {
            Typed(value, "Format", "fragments");
            var parts = Items(value.GetProperty("fragments"), 3, 3);
            string prefix = Id(parts[0]), suffix = Id(parts[2]);
            Require(parts[1].GetProperty("bank").ValueEquals("ARGS"), "CALLFORM text parameter");
            Number(Items(parts[1].GetProperty("indices"), 1, 1)[0], 0);
            var text = Slot(parts[1]);
            Require(text.IsString && text.Identifier.Code == VariableCode.ARGS, "CALLFORM text type");
            return StrForm.NativeFormat(new[] { prefix, suffix }, new[] { StrForm.NativePart(text) });
        }
        if (kind == "call-form-args")
        {
            Typed(value, "Format", "fragments");
            var parts = Items(value.GetProperty("fragments"), 2, 2);
            string prefix = Id(parts[0]);
            Require(Dynamic(parts[1]), "CALLFORM dynamic suffix");
            return StrForm.NativeFormat(new[] { prefix, "" }, new[] { StrForm.NativePart(Integer(parts[1])) });
        }
        var name = Form(value, kind is "call-form" or "call-compound-args" or "try-catch-jump-form" or "try-catch-jump-form-args");
        Require(name is StrFormTerm && value.GetProperty("fragments").EnumerateArray().Any(Dynamic), "dynamic name");
        return (StrFormTerm)name;
    }

    private sealed class PackageProcedureName(StrFormTerm form, IOperandTerm[] args, bool required, bool jumping,
        IReadOnlyDictionary<FunctionLabelLine, string[]> routes = null, IOperandTerm[] row = null,
        HashSet<FunctionLabelLine> referenceTargets = null, bool selectorOmission = false) : IOperandTerm(EraType.String)
    {
        internal bool Required => required;

        public override string GetStrValue(ExpressionMediator exm)
        {
            string name = form.GetStrValue(exm);
            string key = Config.ICFunction ? name.ToUpper() : name;
            var labels = GlobalStatic.LabelDictionary;
            var target = labels.GetNonEventLabel(key);
            if ((required || jumping) && (labels.GetEventLabels(key) != null || target is { IsEvent: true }
                    || target is { IsSystem: true } && !NumericComProcedure(key)))
                throw new CodeEE("N01 FORM: invalid package procedure");
            if (target == null)
            {
                if (required) throw new CodeEE("N01 CALLFORM: unknown package procedure");
                return name;
            }
            if (routes != null)
            {
                // CallFunction must still raise its native wrong-kind error, before reading args.
                if (target.IsMethod) return name;
                if (target.IsError || !routes.TryGetValue(target, out var steps))
                    throw new CodeEE("N01 TRY: unbound procedure");
                // LabelId forbids an empty declaration. This produces the real TRY/CATCH miss.
                if (steps == null) return string.Empty;

                // An actual can re-enter this instruction. Publish only the finished outer row.
                var values = new IOperandTerm[target.Arg.Length];
                for (int i = 0; i < steps.Length; ++i)
                {
                    if (steps[i] == "borrow")
                    {
                        values[i] = args[i]; // SetTransporter captures the caller's array before entering the callee.
                        continue;
                    }
                    if (steps[i] == "omitted") continue; // Keep a null slot for native ConvertArg.
                    if (steps[i] == "default")
                    {
                        values[i] = target.Def[i];
                        continue;
                    }
                    if (args[i].IsString)
                    {
                        string text = args[i].GetStrValue(exm);
                        if (steps[i] != "drop") values[i] = new SingleTerm(text);
                    }
                    else
                    {
                        long number = args[i].GetIntValue(exm);
                        if (steps[i] != "drop") values[i] = steps[i] == "text"
                            ? new SingleTerm(number.ToString(CultureInfo.InvariantCulture)) : new SingleTerm(number);
                    }
                }
                // SpCallArgment.RowArgs is readonly. TRY ConvertArg copies exactly
                // target.Arg.Length terms to a fresh frame before IntoFunction.
                values.CopyTo(row, 0);
                Array.Clear(row, values.Length, row.Length - values.Length);
                return name;
            }
            if (referenceTargets != null)
            {
                if (!required && target.IsMethod) return name;
                if (target.IsError || !referenceTargets.Contains(target))
                    throw new CodeEE("N01 FORM: unbound reference target");
                return name; // ConvertArg and SetTransporter borrow the actual variables, not copies.
            }
            if (!target.IsMethod && ReferenceMethod(target)) throw new CodeEE("N01 FORM: REF requires static CALL");
            if (selectorOmission && !target.IsError && RoleProcedure(target)
                && target.Arg[0].Identifier.Code == VariableCode.PLAYER && target.Def[0] == null)
                return name; // Required CALLFORM still throws on conversion failure.
            if (RoleProcedure(target)) throw new CodeEE("N01 FORM: role requires static CALL");
            if (target.IsMethod || target.IsError || args.Length > target.Arg.Length
                || target.Def.Skip(args.Length).Any(d => d == null))
                throw new CodeEE(required ? "N01 CALLFORM: invalid procedure or arity" : "N01 TRY: invalid procedure or arity");
            for (int i = 0; i < args.Length; i++)
                if (args[i].GetEraType() != target.Arg[i].GetEraType())
                    throw new CodeEE(required ? "N01 CALLFORM: argument type mismatch" : "N01 TRY: argument type mismatch");
            return name;
        }
    }

    private StrFormTerm TryName(J form, string kind)
    {
        J parts = form.GetProperty("fragments");
        if (kind is ("try-catch-form" or "try-catch-form-args") && parts.GetArrayLength() == 1
            && parts[0].ValueKind == JsonValueKind.String)
        {
            Typed(form, "Format", "fragments");
            return StrForm.NativeFormat(new[] { Id(parts[0]) }, Array.Empty<IOperandTerm>());
        }
        return DynamicName(form, kind);
    }

    private SpCallArgment RoutedTry(J value, string kind, bool jumping)
    {
        Typed(value, "FormCall", "form", "args", "routes");
        bool hasArgs = kind.EndsWith("-args", StringComparison.Ordinal);
        var actuals = Items(value.GetProperty("args"), !hasArgs ? 0 : jumping ? 1 : 256, hasArgs ? 1 : 0);
        bool borrowed = actuals.Any(a => a.ValueKind == JsonValueKind.Object && a.GetProperty("type").ValueEquals("BorrowedTextVector"));
        Require(!borrowed || !jumping && actuals.Length is 1 or 2, "TRY borrow shape");
        var args = actuals.Select(a =>
        {
            if (!borrowed) return Operand(a);
            Typed(a, "BorrowedTextVector", "bank");
            return (IOperandTerm)PrivateBorrow(Id(a.GetProperty("bank")), 1, EraType.String);
        }).ToArray();
        Require(args.All(a => a.IsInteger || a.IsString), "TRY argument");
        var form = value.GetProperty("form");
        var pattern = TryName(form, kind);
        var holes = form.GetProperty("fragments").EnumerateArray().Where(v => v.ValueKind != JsonValueKind.String).ToArray();
        bool selector = holes.Length == 1 && holes[0].ValueKind == JsonValueKind.Object
            && holes[0].GetProperty("type").ValueEquals("Slot") && holes[0].GetProperty("bank").ValueEquals("SELECTCOM")
            && holes[0].GetProperty("indices").GetArrayLength() == 1 && holes[0].GetProperty("indices")[0].ValueKind == JsonValueKind.Number
            && holes[0].GetProperty("indices")[0].GetInt32() == 0;
        bool variableRows = !jumping && (hasArgs || holes.Length > 1 || selector);
        var routes = new Dictionary<FunctionLabelLine, string[]>();
        int? width = null;
        bool hasWriter = false;
        foreach (J route in Items(value.GetProperty("routes"), nativeLabels.Length))
        {
            Fields(route, "target", "steps");
            var target = nativeLabels[Number(route.GetProperty("target"), nativeLabels.Length - 1)];
            Require(!target.IsMethod && !target.IsEvent && !target.IsError && target.VariadicArgIndex < 0
                    && labelDic.GetNonEventLabel(target.LabelName) == target
                    && (!jumping || !target.IsSystem || NumericComProcedure(target.LabelName)), "TRY target");
            if (RoleProcedure(target))
            {
                bool supplied = kind == "try-form-args" && args.Length == 1 && args[0].IsInteger;
                string step = supplied ? "pass" : "omitted";
                Require((supplied || kind == "try-catch-form") && selector && !target.IsSystem
                        && form.GetProperty("fragments").GetArrayLength() == 2
                        && form.GetProperty("fragments")[0].ValueKind == JsonValueKind.String
                        && target.Arg[0].Identifier.Code == VariableCode.PLAYER && target.Def[0] == null
                        && Items(route.GetProperty("steps"), 1, 1)[0].ValueEquals(step)
                        && routes.TryAdd(target, new[] { step }), "selector argument");
                width = Math.Max(width ?? 0, 1);
                continue;
            }
            int count = target.Arg.Length;
            bool writer = ReferenceMethod(target);
            if (writer)
            {
                Require(borrowed && OrderedWriter(target) && !target.IsSystem && count == args.Length
                        && target.Arg.All(p => p.Identifier is ReferenceToken { IsString: true, Dimension: 1 }), "TRY writer");
                hasWriter = true;
            }
            bool incompatible = false;
            for (int i = 0; i < Math.Min(count, args.Length); ++i)
                incompatible |= args[i].IsString && target.Arg[i].IsInteger;
            J raw = route.GetProperty("steps");
            Require(Nil(raw) == incompatible, "TRY incompatible route");
            string[] steps = null;
            if (!incompatible)
            {
                Require((variableRows || width == null || width == count) && (!jumping || count <= 1), "TRY row width");
                width = Math.Max(width ?? 0, count);
                int size = Math.Max(count, args.Length);
                steps = Items(raw, size, size).Select(Text).ToArray();
                for (int i = 0; i < size; ++i)
                {
                    if (writer) Require(steps[i] == "borrow", "TRY borrow");
                    else if (i >= count) Require(steps[i] == "drop", "TRY surplus");
                    else if (i >= args.Length) Require(steps[i] == "default" && target.Def[i] != null
                            && target.Def[i].GetEraType() == target.Arg[i].GetEraType(), "TRY default");
                    else if (args[i].GetEraType() == target.Arg[i].GetEraType()) Require(steps[i] == "pass", "TRY pass");
                    else Require(steps[i] == "text" && args[i].IsInteger && target.Arg[i].IsString, "TRY conversion");
                }
            }
            Require(routes.TryAdd(target, steps), "duplicate TRY target");
        }
        Require(borrowed == hasWriter, "TRY reference domain");
        var row = new IOperandTerm[width ?? 0];
        var name = new PackageProcedureName(pattern, args, false, jumping, routes, row);
        return new SpCallArgment(name, Array.Empty<IOperandTerm>(), row);
    }

    private SpCallArgment FormCall(J value, string kind, bool engineOrder)
    {
        bool required = kind is "call-form" or "call-form-args" or "call-compound-args";
        bool jumping = kind is "try-catch-jump-form" or "try-catch-jump-form-args";
        var args = Array.Empty<IOperandTerm>();
        bool singleWriter = engineOrder && kind == "call-form-args" && value.TryGetProperty("targets", out _)
            && value.GetProperty("args").GetArrayLength() == 1 && NodeType(value.GetProperty("args")[0]) == "BorrowedTextVector";
        if (engineOrder && (singleWriter || kind == "call-compound-args" && value.GetProperty("args").GetArrayLength() == 2
                || kind is ("try-form-args" or "try-catch-form-args") && value.TryGetProperty("targets", out _)))
        {
            Typed(value, "FormCall", "form", "args", "targets");
            var targets = new HashSet<FunctionLabelLine>();
            var raw = Items(value.GetProperty("args"), singleWriter ? 1 : 2, required && !singleWriter ? 2 : 1);
            if (singleWriter)
            {
                var selector = Items(value.GetProperty("form").GetProperty("fragments"), 2, 2)[1];
                Number(Items(selector.GetProperty("indices"), 1, 1)[0], 0);
                var source = Slot(selector);
                Require(source.Identifier is UserDefinedVariableToken { IsPrivate: false, IsCharacterData: false,
                        IsConst: false, IsReference: false, IsArray1D: true, IsInteger: true }
                        && source.Identifier.GetLength() == 1, "writer selector");
            }
            foreach (J index in Items(value.GetProperty("targets"), nativeLabels.Length, 1))
            {
                var target = nativeLabels[Number(index, nativeLabels.Length - 1)];
                Require(OrderedWriter(target) && !target.IsError && !target.IsSystem && !target.IsEvent
                    && !target.IsMethod && target.VariadicArgIndex < 0 && target.Arg.Length == raw.Length
                    && target.Arg.All(p => p.Identifier is ReferenceToken { IsString: true, Dimension: 1 })
                    && labelDic.GetNonEventLabel(target.LabelName) == target && targets.Add(target), "reference target");
                if (args.Length == 0)
                    args = raw.Select((item, i) => (IOperandTerm)ProcedureBorrow(item, target.Arg[i].Identifier)).ToArray();
            }
            var form = TryName(value.GetProperty("form"), kind);
            var selected = new PackageProcedureName(form, args, required, false, referenceTargets: targets);
            return new SpCallArgment(selected, Array.Empty<IOperandTerm>(), args);
        }
        if (engineOrder && kind == "call-form-args" && (value.TryGetProperty("targets", out var registered)
            || value.TryGetProperty("lookup", out _)))
        {
            bool indexed = value.TryGetProperty("lookup", out var lookup);
            Typed(value, "FormCall", "form", "args", indexed ? "lookup" : "targets");
            var form = value.GetProperty("form");
            Typed(form, "Format", "fragments");
            var parts = Items(form.GetProperty("fragments"), 2, 1);
            bool suffix = parts.Length == 2;
            string prefix = suffix ? Id(parts[0]) : "";
            var cell = parts[^1];
            Number(Items(cell.GetProperty("indices"), 1, 1)[0], 0);
            var token = Slot(cell);
            Require(parentProcess.scaningLine is FunctionLabelLine owner && !owner.IsMethod && !owner.IsEvent && !owner.IsSystem
                    && token.IsString && owner.Arg.Any(p => p.Identifier == token.Identifier && p.getEl1forArg == 0)
                    && (suffix ? token.Identifier.Code == VariableCode.ARGS
                        : token.Identifier is { IsPrivate: true, IsReference: false, IsArray1D: true }
                          && token.Identifier.GetLength() == 1), "callback parameter");
            var actuals = Items(value.GetProperty("args"), indexed ? 1 : 2, suffix ? 2 : 1);
            if (indexed)
            {
                Require(!suffix && lookup.ValueEquals("indexed-text"), "callback lookup");
                var axis = Items(actuals[0].GetProperty("indices"), 1, 1)[0];
                Typed(axis, "Index", "value");
                var counter = axis.GetProperty("value");
                Number(Items(counter.GetProperty("indices"), 1, 1)[0], 0);
                var cursor = Slot(counter);
                var element = Slot(actuals[0]);
                Require(cursor.Identifier is UserDefinedVariableToken { IsPrivate: true, IsInteger: true,
                        IsArray1D: true, IsReference: false, IsConst: false } && cursor.Identifier.GetLength() == 1
                        && element.Identifier is UserDefinedVariableToken { IsPrivate: true, IsString: true,
                        IsArray1D: true, IsReference: false } && element.Identifier != token.Identifier, "callback element");
                // Do not read the element here. The sorted package winner must pass
                // the same procedure/signature checks before native ConvertArg runs.
                var liveName = StrForm.NativeFormat(new[] { "", "" }, new[] { StrForm.NativePart(token) });
                args = new IOperandTerm[] { element };
                var live = new PackageProcedureName(liveName, args, true, false);
                return new SpCallArgment(live, Array.Empty<IOperandTerm>(), args);
            }
            if (suffix)
                for (int i = 0; i < actuals.Length; ++i)
                {
                    Require(NodeType(actuals[i]) == "Slot" && actuals[i].GetProperty("bank").ValueEquals(i == 0 ? "RESULT" : "ARG"),
                            "suffix argument");
                    Number(Items(actuals[i].GetProperty("indices"), 1, 1)[0], 0);
                }
            args = actuals.Select(Operand).ToArray();
            Require(args.All(a => suffix ? a.IsInteger : a.IsString), "callback arguments");
            var targets = new HashSet<FunctionLabelLine>();
            foreach (var index in Items(registered, nativeLabels.Length, 1))
            {
                var target = nativeLabels[Number(index, nativeLabels.Length - 1)];
                Require(!target.IsMethod && !target.IsError && !target.IsEvent && !target.IsSystem && target.VariadicArgIndex < 0
                        && !ReferenceMethod(target) && !RoleProcedure(target) && target.Arg.Length >= args.Length
                        && (!suffix || target.LabelName.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                        && target.Arg.Take(args.Length).All(p => suffix ? p.IsInteger : p.IsString)
                        && target.Def.Skip(args.Length).All(d => d != null)
                        && labelDic.GetNonEventLabel(target.LabelName) == target && targets.Add(target), "callback target");
            }
            var pattern = StrForm.NativeFormat(new[] { prefix, "" }, new[] { StrForm.NativePart(token) });
            var selected = new PackageProcedureName(pattern, args, true, false, referenceTargets: targets);
            return new SpCallArgment(selected, Array.Empty<IOperandTerm>(), args);
        }
        if (engineOrder && !required) return RoutedTry(value, kind, jumping);
        if (kind is not ("call-form" or "try-form" or "try-catch-form" or "try-catch-jump-form"))
        {
            Typed(value, "FormCall", "form", "args");
            int arity = kind == "call-compound-args" ? 3 : jumping ? 1 : 0;
            args = Items(value.GetProperty("args"), arity == 0 ? 256 : arity, arity == 0 ? 1 : arity).Select(Operand).ToArray();
            value = value.GetProperty("form");
        }
        var fragments = value.GetProperty("fragments");
        bool selectorOmission = engineOrder && kind == "call-form"
            && fragments.GetArrayLength() == 2 && fragments[0].ValueKind == JsonValueKind.String
            && fragments[1].ValueKind == JsonValueKind.Object && NodeType(fragments[1]) == "Slot"
            && fragments[1].GetProperty("bank").ValueEquals("SELECTCOM")
            && Items(fragments[1].GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number
            && fragments[1].GetProperty("indices")[0].GetInt32() == 0;
        var name = new PackageProcedureName(DynamicName(value, kind, engineOrder), args, required, jumping,
                                            selectorOmission: selectorOmission);
        return new SpCallArgment(name, Array.Empty<IOperandTerm>(), args);
    }

    // CALLFORMF normally folds case, may convert integers to strings and can ignore extra
    // arguments. Check identity and signature before that lookup, without evaluating actuals.
    private sealed class PackageMethodName(StrFormTerm form, IOperandTerm[] args,
        IReadOnlyDictionary<string, FunctionLabelLine> methods) : IOperandTerm(EraType.String)
    {
        public override string GetStrValue(ExpressionMediator exm)
        {
            string name = form.GetStrValue(exm);
            if (!methods.TryGetValue(name, out var target) || GlobalStatic.LabelDictionary.GetNonEventLabel(target.LabelName) != target)
                throw new CodeEE("N01 CALLFORMF: unknown package method");
            if (ReferenceMethod(target)) throw new CodeEE("N01 CALLFORMF: reference method requires direct CALLF");
            if (args.Length > target.Arg.Length) throw new CodeEE("N01 CALLFORMF: too many arguments");
            if (target.Def.Skip(args.Length).Any(d => d == null))
                throw new CodeEE("N01 CALLFORMF: missing required argument");
            for (int i = 0; i < args.Length; i++)
                if (args[i].GetEraType() != target.Arg[i].GetEraType())
                    throw new CodeEE("N01 CALLFORMF: argument type mismatch");
            return target.LabelName;
        }
    }

    private SpCallFArgment FormMethod(J value)
    {
        Typed(value, "FormMethod", "form", "args");
        var form = DynamicName(value.GetProperty("form"));
        var args = Items(value.GetProperty("args"), 256).Select(Operand).ToArray();
        return new SpCallFArgment(new PackageMethodName(form, args, packageMethods), Array.Empty<IOperandTerm>(), args);
    }

    private MethodArgument MethodInstruction(string name, IOperandTerm[] operands, EraType result)
    {
        var instruction = GlobalStatic.IdentifierDictionary.GetFunctionIdentifier(name);
        Require(instruction?.Method != null && instruction.Name == name
                && MinorShift.Emuera.GameData.Function.FunctionMethodCreator.GetLegacyHandlerMethodList()
                    .TryGetValue(name, out var handler) && ReferenceEquals(instruction.Method, handler)
                && labelDic.GetNonEventLabel(name) == null && !sharedNames.Contains(name)
                && !privateNames.Contains(name, StringComparer.OrdinalIgnoreCase), "method instruction binding");
        Require(instruction.Method.CheckArgumentType(instruction.Name, operands) == null,
                "method instruction arguments");
        var term = new MinorShift.Emuera.GameData.Function.FunctionMethodTerm(instruction.Method, operands);
        Require(result == EraType.Integer ? term.IsInteger : term.IsString, "method instruction result");
        return new MethodArgument(term);
    }

    private (FunctionIdentifier, SpSetArgument) TextStore(J value, string kind)
    {
        Typed(value, "TextStore", "dest", "value");
        J target = value.GetProperty("dest");
        VariableTerm dest;
        if (orderedWriters != null && target.GetProperty("bank").ValueEquals("WINDOW_TITLE"))
        {
            Require(kind == "text-store" && !Config.SystemIgnoreStringSet, "title SET");
            dest = Slot(target);
            Require(dest.Identifier is { Code: VariableCode.WINDOW_TITLE, IsString: true, IsConst: false },
                    "title destination");
        }
        else if (orderedWriters != null
                 && Text(target.GetProperty("bank")) is "NAME" or "CALLNAME" or "NICKNAME" or "MASTERNAME")
        {
            string bank = Id(target.GetProperty("bank"));
            Require((kind is "text-store" or "string-store" or "append-text")
                    && (kind != "text-store" || !Config.SystemIgnoreStringSet)
                    && !privateNames.Contains(bank) && !sharedNames.Contains(bank), "character name SET");
            Items(target.GetProperty("indices"), 1, 1);
            dest = Slot(target);
            Require(dest.Identifier is { IsCharacterData: true, IsString: true, IsArray1D: false,
                        IsPrivate: false, IsReference: false, IsConst: false, IsCalc: false, IsForbid: false }
                    && dest.Identifier.Code.ToString() == bank, "character name destination");
        }
        else if (target.GetProperty("bank").ValueEquals("MASTERNAME"))
        {
            // Unlike CSTR this is a character scalar. Check only the wire
            // index here; SET resolves the roster after evaluating the form.
            Require(kind == "text-store" && !Config.SystemIgnoreStringSet
                    && !privateNames.Contains("MASTERNAME") && !sharedNames.Contains("MASTERNAME"), "master name SET");
            Number(Items(target.GetProperty("indices"), 1, 1)[0], int.MaxValue);
            dest = Slot(target);
            Require(dest.Identifier is { Code: VariableCode.MASTERNAME, IsCharacterData: true, IsString: true,
                        IsArray1D: false, IsPrivate: false, IsReference: false, IsConst: false, IsCalc: false,
                        IsForbid: false }, "master name destination");
        }
        else dest = Slot(target, textDestination: true, textSet: kind == "text-store");
        J source = value.GetProperty("value");
        var rhs = kind == "text-store" ? Form(source) : Operand(source);
        Require(rhs.GetEraType() == EraType.String, "string assignment");
        if (kind == "append-text")
        {
            // A pure index can still change during the RHS. Pass the suffix alone to the fixed update.
            if (!dest.isAllConst) return (FunctionIdentifier.N01FixedUpdate(OperatorCode.Plus), new SpSetArgument(dest, rhs));
            rhs = OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Plus, dest, rhs);
        }
        return (FunctionIdentifier.SETFunction, new SpSetArgument(dest, rhs));
    }

    private (FunctionIdentifier, SpSetArgument) CharacterUpdate(J value)
    {
        Typed(value, "Store", "dest", "value", "operator");
        J target = value.GetProperty("dest");
        string update = Text(value.GetProperty("operator"));
        if (orderedWriters != null && update == "+=" && target.GetProperty("bank").ValueEquals("ITEM"))
        {
            J axis = Items(target.GetProperty("indices"), 1, 1)[0];
            Typed(axis, "Index", "value");
            J selector = axis.GetProperty("value");
            Require(NodeType(selector) == "Method" && selector.GetProperty("args").GetArrayLength() == 0,
                    "item selector");
            // Bind once; FixedUpdateInstruction captures the cell before reading its delta.
            var item = Slot(target, write: true, plainSet: true);
            J amount = value.GetProperty("value");
            Number(Items(amount.GetProperty("indices"), 1, 1)[0], 0);
            var delta = Slot(amount);
            Require(item.Identifier.Code == VariableCode.ITEM && !item.Identifier.IsPrivate
                    && delta.Identifier is UserDefinedVariableToken { IsPrivate: true, IsInteger: true,
                        IsArray1D: true, IsCharacterData: false, IsConst: false, IsReference: false, IsForbid: false }
                    && delta.Identifier.GetLength() == 1, "item delta");
            return (FunctionIdentifier.N01FixedUpdate(OperatorCode.Plus), new SpSetArgument(item, delta));
        }
        bool additive = update is "+=" or "-=";
        var cell = Slot(target, write: true, expUpdate: additive);
        var axes = target.GetProperty("indices").EnumerateArray();
        bool bitOr = update == "|=" && cell.Identifier.Code != VariableCode.STAIN;
        Require((cell.ArgumentCount == 2 || bitOr && cell.ArgumentCount == 1)
                && axes.All(i => i.ValueKind != JsonValueKind.Object
                    || i.GetProperty("type").ValueEquals("Index")), "fixed update indices");
        J rhs = value.GetProperty("value");
        bool LocalOnly(J x)
        {
            if (x.ValueKind == JsonValueKind.Number) return true;
            if (x.ValueKind == JsonValueKind.String) return x.GetString() is "LOCAL" or "ARG";
            if (x.ValueKind != JsonValueKind.Object) return false;
            string kind = NodeType(x);
            if (kind is "Index" or "KeywordIndex") return LocalOnly(x.GetProperty("value"));
            if (kind == "Slot")
            {
                string bank = Id(x.GetProperty("bank"));
                bool local = bank is "LOCAL" or "ARG" || privateNames.Contains(bank, StringComparer.OrdinalIgnoreCase);
                return local && x.GetProperty("indices").EnumerateArray().All(LocalOnly);
            }
            if (kind == "Expr")
                return x.GetProperty("args").EnumerateArray().All(LocalOnly);
            return false;
        }
        static bool HasCall(J x)
        {
            if (x.ValueKind == JsonValueKind.Array)
                return x.EnumerateArray().Any(HasCall);
            if (x.ValueKind != JsonValueKind.Object) return false;
            string kind = NodeType(x);
            if (kind is "Method" or "Call") return true;
            foreach (var p in x.EnumerateObject())
                if (HasCall(p.Value)) return true;
            return false;
        }
        if (bitOr)
        {
            // A fixed cell survives RHS calls. A live axis must not be changed by the RHS.
            Require(!cell.Identifier.IsReference && (cell.isAllConst || AllowedIndex(rhs)), "bit-or update");
            if (cell.isAllConst)
            {
                var calls = new Stack<int>();
                CheckReferenceCalls(rhs, calls);
                Require(calls.All(i => !ReferenceMethod(nativeLabels[i])), "bit-or reference");
            }
        }
        else Require(cell.Identifier.Code switch {
            VariableCode.SOURCE or VariableCode.BASE or VariableCode.MAXBASE or VariableCode.EXP =>
                additive && !cell.isAllConst,
            VariableCode.CFLAG => additive && !cell.isAllConst || update == "^=" && rhs.ValueKind == JsonValueKind.Number,
            VariableCode.PALAM or VariableCode.JUEL =>
                additive && !cell.isAllConst
                && (!HasCall(rhs) || axes.All(LocalOnly)),
            VariableCode.STAIN => update is "|=" or "&=" or "^=",
            _ => false
        }, "character update");
        return (FunctionIdentifier.N01FixedUpdate(Binary(update[..1])), new SpSetArgument(cell, Integer(rhs)));
    }

    private SpSetArgument IndexedStore(J value)
    {
        Typed(value, "Store", "dest", "value", "operator");
        long constant = value.GetProperty("value").GetInt64();
        Require(value.GetProperty("operator").ValueEquals("=") && constant >= 0, "indexed assignment");
        J dest = value.GetProperty("dest");
        Typed(dest, "Slot", "bank", "indices");
        string bank = Id(dest.GetProperty("bank"));
        Require(sharedNames.TryGetValue(bank, out var spelling) && spelling == bank, "indexed shared bank");
        J axis = Items(dest.GetProperty("indices"), 1, 1)[0];
        Typed(axis, "Index", "value");
        J call = axis.GetProperty("value");
        int target = Number(call.GetProperty("target"), nativeLabels.Length - 1);
        var label = nativeLabels[target];
        Require(call.GetProperty("type").ValueEquals("Method") && nativeUnits[target].GetProperty("origins").GetArrayLength() == 0
                && label.Arg.Length == 2 && !ReferenceMethod(label) && label.Arg[0].IsInteger && label.Arg[1].IsString,
                "indexed method signature");
        var args = Items(call.GetProperty("args"), 2, 2);
        Require(args[0].GetProperty("type").ValueEquals("Slot") && AllowedIndex(args[0])
                && args[1].GetProperty("type").ValueEquals("Literal"), "indexed method arguments");
        // Integer binds the unique package method and checks spelling and actual types.
        // SET takes the constant first, then SetValue evaluates this one axis exactly once.
        var cell = Variable(bank, new[] { Integer(call) }, write: true, shared: true);
        Require(cell.Identifier is { IsArray1D: true, IsCharacterData: false, IsReference: false }, "indexed vector");
        return new SpSetArgument(cell, null) { IsConst = true, ConstInt = constant };
    }

    // Ordered packs also admit ordinary read-only price slots via PriceTable.
    private static bool PricePair(J raw, string op, out J[] args)
    {
        args = null;
        if (raw.ValueKind != JsonValueKind.Object || !raw.GetProperty("type").ValueEquals("Expr")
                || !raw.GetProperty("op").ValueEquals(op)) return false;
        Typed(raw, "Expr", "op", "args");
        args = Items(raw.GetProperty("args"), 2, 2);
        return true;
    }

    private void CheckLivePriceAxis(J axis)
    {
        if (axis.ValueKind == JsonValueKind.Object)
        {
            Typed(axis, "Index", "value");
            J cell = axis.GetProperty("value");
            Typed(cell, "Slot", "bank", "indices");
            Require(Items(cell.GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number, "price cell");
            axis = cell.GetProperty("bank");
        }
        string bank = Id(axis);
        // VariableData registers A-Z as ordinary Int1DVariableToken banks.
        bool letter = bank.Length == 1 && bank[0] is >= 'A' and <= 'Z';
        Require((letter || bank is "LOCAL" or "ARG" or "RESULT" or "FLAG" or "TFLAG" or "GLOBAL" or "ITEM")
                && !privateNames.Contains(bank) && !sharedNames.Contains(bank), "price index bank");
    }

    // Keep multiply-before-divide: the native operations truncate at division.
    private IOperandTerm DiscountPrice(J raw)
    {
        if (!PricePair(raw, "/", out var quotient) || !PricePair(quotient[0], "*", out var product)
                || !PriceSlot(product[0])) return null;
        long divisor = quotient[1].GetInt64();
        Require(divisor >= 0 && AllowedIndex(product[1]), "discount operands");
        var price = Slot(product[0], priceField: true);
        var scaled = OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Mult, price, Integer(product[1]));
        return OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Div, scaled, new SingleTerm(divisor));
    }

    private IOperandTerm PriceComparison(J raw)
    {
        if (orderedWriters != null)
        {
            if (NodeType(raw) != "PostGuard") return OrderedInteger(raw);
            Typed(raw, "PostGuard", "dest", "equals");
            J target = raw.GetProperty("dest"), expected = raw.GetProperty("equals");
            var counter = Slot(target, write: true);
            var axes = Items(target.GetProperty("indices"), 2, 1);
            Require(counter.Identifier is { IsArray1D: true, IsInteger: true, IsReference: false,
                        IsConst: false, IsCalc: false, IsForbid: false }
                    && (counter.Identifier.Code == VariableCode.LOCAL && axes.Length == 1
                        || counter.Identifier.Code == VariableCode.TCVAR && axes.Length == 2), "postfix guard");
            foreach (var guardIndex in axes) Number(guardIndex, int.MaxValue);
            var previous = OperatorMethodManager.ReduceUnaryAfterTerm(OperatorCode.Increment, counter);
            if (Nil(expected)) return previous;
            long expectedValue = expected.GetInt64();
            Require(expectedValue >= 0, "postfix comparison");
            return OperatorMethodManager.ReduceBinaryTerm(Binary("=="), previous, new SingleTerm(expectedValue));
        }
        if (NodeType(raw) == "Expr" && Text(raw.GetProperty("op")) is "<" or ">" or "<=" or ">=" or "==" or "!=")
        {
            Typed(raw, "Expr", "op", "args");
            J[] compare = Items(raw.GetProperty("args"), 2, 2);
            if (DiscountPrice(compare[0]) is { } discounted)
            {
                Require(AllowedIndex(compare[1]), "discount threshold");
                return OperatorMethodManager.ReduceBinaryTerm(Binary(Text(raw.GetProperty("op"))), discounted, Integer(compare[1]));
            }
        }
        bool less = PricePair(raw, "<", out var pair);
        if ((!less && !PricePair(raw, ">", out pair)) || !PriceSlot(pair[0])) return Integer(raw);
        J axis = Items(pair[0].GetProperty("indices"), 1, 1)[0];
        if (less && axis.ValueKind == JsonValueKind.String && axis.ValueEquals("COUNT")
                && pair[1].ValueKind == JsonValueKind.Number)
        {
            // Check identity and capacity only. Slot binds a live COUNT:0
            // VariableTerm; REPEAT/REND may change it before every lookup.
            var counter = GlobalStatic.IdentifierDictionary.GetVariableToken("COUNT", null, true);
            Require(!privateNames.Contains("COUNT") && !sharedNames.Contains("COUNT")
                    && counter is { Code: VariableCode.COUNT, IsInteger: true, IsArray1D: true,
                        IsPrivate: false, IsCharacterData: false, IsReference: false, IsForbid: false }
                    && counter.GetLength() > 0, "price count axis");
        }
        else CheckLivePriceAxis(axis);
        var price = Slot(pair[0], priceField: true);
        if (PriceSlot(pair[1]))
        {
            Require(!less && Items(pair[1].GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number,
                    "price comparison");
            return OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Greater, price, Slot(pair[1], priceField: true));
        }
        Require(axis.ValueKind == JsonValueKind.String && price.Identifier.GetLength() > 0, "price threshold");
        J limit = pair[1];
        if (limit.ValueKind == JsonValueKind.Number) Require(limit.GetInt64() >= 0, "price threshold literal");
        else
        {
            Typed(limit, "Slot", "bank", "indices");
            Number(Items(limit.GetProperty("indices"), 1, 1)[0], int.MaxValue);
            string bank = Id(limit.GetProperty("bank"));
            if (!less && axis.ValueEquals("LOCAL") && privateNames.Contains(bank))
            {
                // Assemble installed this label's private names. Slot checks
                // the actual length. Bind once, never sample the threshold here.
                var threshold = Slot(limit);
                Require(!sharedNames.Contains(bank) && PriceCell(threshold)
                        && threshold.Identifier is UserDefinedVariableToken { IsPrivate: true, IsStatic: true, IsConst: false },
                        "private price threshold");
                return OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Greater, price, threshold);
            }
            CheckLivePriceAxis(limit.GetProperty("bank"));
        }
        return OperatorMethodManager.ReduceBinaryTerm(less ? OperatorCode.Less : OperatorCode.Greater,
            price, Integer(limit));
    }

    private IOperandTerm MoneyDelta(J raw)
    {
        if (SalePrice(raw, formatted: false) is { } sale) return sale;
        return DiscountPrice(raw) ?? Integer(raw);
    }

    private bool SafeSharedRandomUpdate(J target, J source, string op, VariableTerm dest)
    {
        if (op is not ("+=" or "-=")) return false;
        static bool SafeRandom(J x)
        {
            if (x.ValueKind == JsonValueKind.Number) return x.TryGetInt64(out _);
            if (x.ValueKind != JsonValueKind.Object) return false;
            string kind = NodeType(x);
            if (kind == "RandomIndex")
            {
                J bound = x.GetProperty("bound");
                return bound.ValueKind == JsonValueKind.Number && bound.TryGetInt64(out long n)
                    && n > 0 && n <= int.MaxValue;
            }
            if (kind == "Draw")
            {
                J bound = x.GetProperty("bound");
                return Nil(x.GetProperty("modulo"))
                    && bound.ValueKind == JsonValueKind.Number && bound.TryGetInt64(out long n)
                    && n > 0 && n <= int.MaxValue;
            }
            if (kind == "RandomRange")
            {
                J low = x.GetProperty("low"), high = x.GetProperty("high");
                return low.ValueKind == JsonValueKind.Number && high.ValueKind == JsonValueKind.Number
                    && low.TryGetInt64(out long lo) && high.TryGetInt64(out long hi)
                    && 0 <= lo && lo < hi && hi <= int.MaxValue;
            }
            if (kind == "Expr")
            {
                string symbol = Text(x.GetProperty("op"));
                var args = x.GetProperty("args").EnumerateArray().ToArray();
                if (symbol is "+" or "-" && args.Length == 1) return SafeRandom(args[0]);
                return (symbol is "+" or "-" or "*" or "/" or "%") && args.Length == 2
                    && args.All(SafeRandom);
            }
            return false;
        }
        if (!SafeRandom(source)) return false;
        if (dest.Identifier is not UserDefinedVariableToken {
                IsArray1D: true, IsInteger: true, IsCharacterData: false, IsStatic: true,
                IsPrivate: false, IsConst: false, IsCalc: false, IsReference: false, IsForbid: false })
            return false;
        J indices = target.GetProperty("indices");
        if (indices.GetArrayLength() != 1) return false;
        return AllowedIndex(target);
    }

    private SpSetArgument Store(J value)
    {
        Typed(value, "Store", "dest", "value", "operator");
        J target = value.GetProperty("dest"), source = value.GetProperty("value");
        string op = Text(value.GetProperty("operator"));
        bool nativeUpdate = orderedWriters != null && (op is "+=" or "-=" or "&=")
            && !target.GetProperty("bank").ValueEquals("EXP") && !target.GetProperty("bank").ValueEquals("STAIN");
        bool ablKeywordAdd = nativeUpdate && op is ("+=" or "-=")
            && source.ValueKind == JsonValueKind.Number && source.TryGetInt64(out long deltaValue) && deltaValue >= 0;
        var dest = Slot(target, true, plainSet: op == "=", nativeUpdate: nativeUpdate, ablKeywordAdd: ablKeywordAdd);
        var rhs = orderedWriters != null ? (op == "=" ? OrderedInteger(source) : Integer(source))
            : op == "+=" && dest.Identifier.Code == VariableCode.MONEY
                && target.GetProperty("indices")[0] is { ValueKind: JsonValueKind.Number } first && first.GetInt32() == 0
            ? MoneyDelta(source) : op == "=" ? DiscountPrice(source) ?? Integer(source) : Integer(source);
        if (op == "=") return new SpSetArgument(dest, rhs);
        if (nativeUpdate)
        {
            // Mirror SP_SET: PlusValue visits the axis once for a constant;
            // otherwise SET reads the cell, evaluates RHS, then resolves it again.
            if (op is "+=" or "-=" && rhs is SingleTerm amount)
                return new SpSetArgument(dest, null) { IsConst = true, AddConst = true,
                    ConstInt = op == "+=" ? amount.Int : -amount.Int };
            return new SpSetArgument(dest, OperatorMethodManager.ReduceBinaryTerm(Binary(op[..1]), dest, rhs));
        }
        Require(op is "+=" or "-=" or "*=" or "/=" or "%=", "assignment");
        if (!dest.isAllConst)
        {
            if (op is "+=" or "-=" && rhs is SingleTerm { Int: >= 0 } delta)
                return new SpSetArgument(dest, null) { IsConst = true, AddConst = true, ConstInt = op == "+=" ? delta.Int : -delta.Int };
            // Slot(write: true) already checks the entire index tree. SET reads it again
            // after the RHS. A single fixed-bound draw cannot change a system index.
            Require(AllowedIndex(value.GetProperty("value"))
                    || SafeSharedRandomUpdate(target, source, op, dest), "effectful dynamic update");
        }
        return new SpSetArgument(dest, OperatorMethodManager.ReduceBinaryTerm(Binary(op[..1]), dest, rhs));
    }

    private VariableTerm ArrayHead(string name, bool write, bool declaredOnly = false)
    {
        bool shared = sharedNames.TryGetValue(name, out var spelling);
        Require(!shared || name == spelling, "shared array spelling");
        var probe = GlobalStatic.IdentifierDictionary.GetVariableToken(name, null, !shared);
        bool matrix = probe?.IsArray2D == true;
        var indices = matrix ? new IOperandTerm[] { new SingleTerm(0), new SingleTerm(0) } : new IOperandTerm[] { new SingleTerm(0) };
        var head = Variable(name, indices, false, shared: shared);
        var token = head.Identifier;
        var owner = parentProcess.scaningLine as FunctionLabelLine;
        bool integerRef = owner != null && IntegerVectorMethod(owner) && token == owner.Arg[0].Identifier;
        bool orderedRef = owner != null
            && (OrderedWriter(owner) || OrderedReferenceMethod(owner))
            && owner.Arg.Any(p => p.Identifier == token);
        Require((token.IsArray1D || token.IsArray2D && matrix) && !token.IsCharacterData && !token.IsCalc
                && (!token.IsReference || integerRef || orderedRef) && (!write || !token.IsConst), "array capability");
        if (!shared && !token.IsPrivate)
            Require(!declaredOnly && (token.IsInteger || name is "LOCALS" or "ARGS" or "RESULTS" or "STR" or "SAVESTR" or "TSTR" or "GLOBALS"),
                    "array bank");
        return head;
    }

    private SpSplitArgument SplitText(J value)
    {
        Typed(value, "SplitText", "text", "delimiter", "dest", "count");
        var text = Operand(value.GetProperty("text"));
        var delimiter = Operand(value.GetProperty("delimiter"));
        var dest = ArrayHead(Id(value.GetProperty("dest")), true);
        Require(text.IsString && delimiter.IsString && dest.IsString, "split type");
        J count = value.GetProperty("count");
        var number = Nil(count) ? Variable("RESULT", new IOperandTerm[] { new SingleTerm(0) }, true) : Slot(count, true);
        return new SpSplitArgument(text, delimiter, dest.Identifier, number);
    }

    private SpCopyArrayArgument CopyArray(J value)
    {
        Typed(value, "CopyArray", "source", "dest");
        string source = Id(value.GetProperty("source")), dest = Id(value.GetProperty("dest"));
        var from = ArrayHead(source, false).Identifier;
        var to = ArrayHead(dest, true).Identifier;
        Require(from.GetEraType() == to.GetEraType() && from.Dimension == to.Dimension, "array type");
        if (from.IsArray2D) Require(from.GetLength(0) == to.GetLength(0) && from.GetLength(1) == to.GetLength(1), "matrix shape");
        return new SpCopyArrayArgument(new SingleTerm(source), new SingleTerm(dest));
    }

    // Check the public tree without reading any operands. Integer() binds types,
    // real method targets, arity and RAND policy; the native loop samples them.
    private static bool CountTerm(J x, bool stride = false)
    {
        if (x.ValueKind == JsonValueKind.Number) return x.GetInt64() >= 0;
        switch (NodeType(x))
        {
            case "Slot":
                string bank = Text(x.GetProperty("bank"));
                int rank = bank == "CFLAG" ? 2 : 1;
                return (bank is "ARG" or "LOCAL" or "RESULT" || !stride && bank == "CFLAG")
                    && Items(x.GetProperty("indices"), rank, rank).All(i =>
                        i.ValueKind == JsonValueKind.Number && i.GetInt64() is >= 0 and <= int.MaxValue);
            case "Expr":
                string op = Text(x.GetProperty("op"));
                return (op is "+" or "-" or "*" or "/" || !stride && op is ("==" or "!=" or "<" or "<=" or ">" or ">="))
                    && Items(x.GetProperty("args"), 2, 2).All(a => CountTerm(a, stride));
            case "Builtin" when !stride:
                return Text(x.GetProperty("name")) is ("MAX" or "MIN")
                    && x.GetProperty("args").GetArrayLength() >= 2
                    && x.GetProperty("args").EnumerateArray().All(a => CountTerm(a));
            case "Method" when !stride:
                // A zero-actual call can carry explicit defaults after linking.
                return x.GetProperty("args").EnumerateArray().All(a => a.ValueKind == JsonValueKind.Number
                    || NodeType(a) == "Literal" || NodeType(a) == "Expr" && a.GetProperty("op").ValueEquals("-")
                    && Items(a.GetProperty("args"), 1, 1)[0].ValueKind == JsonValueKind.Number);
            case "Draw" when !stride: return Nil(x.GetProperty("modulo")) && x.GetProperty("bound").GetInt64() > 0;
            default: return false;
        }
    }

    private SpForNextArgment Counted(J value, bool repeat)
    {
        Typed(value, "Counted", "counter", "start", "limit", "step");
        var counter = Slot(value.GetProperty("counter"), true);
        var start = Integer(value.GetProperty("start"));
        var limit = Integer(value.GetProperty("limit"));
        Require(counter.isAllConst && !counter.Identifier.IsCharacterData, "loop counter");
        J rawStep = value.GetProperty("step");
        IOperandTerm step;
        if (rawStep.ValueKind == JsonValueKind.Number)
        {
            long stride = rawStep.GetInt64();
            Require(stride != 0 && stride != long.MinValue, "loop step range");
            step = new SingleTerm(stride);
        }
        else if (!repeat && orderedWriters != null && NodeType(rawStep) == "Expr")
        {
            Require(CountTerm(rawStep, true) && rawStep.GetProperty("args").EnumerateArray()
                .Any(a => NodeType(a) == "Slot"), "loop stride");
            step = Integer(rawStep);
        }
        else
        {
            // FOR samples this slot once, after assigning the counter and reading the limit.
            // A zero read skips the body; do not read or normalize it during assembly.
            Require(!repeat && Items(rawStep.GetProperty("indices"), 2).All(i => i.ValueKind == JsonValueKind.Number),
                    "loop step indices");
            var source = Slot(rawStep);
            Require(source.IsInteger && !source.Identifier.IsCharacterData, "loop step slot");
            step = source;
        }
        if (repeat)
        {
            // The host reads End once after resetting COUNT. A live nonpositive limit skips the body.
            bool live = limit is VariableTerm { isAllConst: true, Identifier: { Code: VariableCode.ARG or VariableCode.LOCAL,
                IsPrivate: false, IsReference: false, IsForbid: false } }
                && Items(value.GetProperty("limit").GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number;
            J bound = value.GetProperty("limit");
            if (orderedWriters != null && bound.ValueKind == JsonValueKind.Object
                && bound.GetProperty("type").ValueEquals("Builtin") && bound.GetProperty("name").ValueEquals("VARSIZE"))
            {
                string bank = Text(Items(bound.GetProperty("args"), 1, 1)[0].GetProperty("text"));
                // Builtin has already checked exact, permanent 1D token identity.
                live = !sharedNames.Contains(bank) && GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true)
                    is { IsPrivate: false, IsReference: false, IsArray1D: true } extent
                    && (extent.IsInteger && (extent.IsCharacterData || bank is "FLAG" or "TFLAG" or "ITEM")
                        || extent.IsString && bank is ("STR" or "CSTR" or "TSTR" or "TRAINNAME"));
            }
            else if (orderedWriters != null && NodeType(bound) is ("Slot" or "Expr" or "Builtin"))
                live = CountTerm(bound);
            Require(counter.Identifier.Name == "COUNT" && counter.Identifier.Code == VariableCode.COUNT
                    && counter.getEl1forArg == 0 && step is SingleTerm { Int: 1 }
                    && start is SingleTerm { Int: 0 } && (limit is SingleTerm { Int: > 0 }
                        || live), "repeat");
        }
        return new SpForNextArgment(counter, start, limit, step);
    }

    // SelectCaseJumpTable tries Restructure(null) on normal arms. A live CASE
    // must stay opaque until the selector has been read and earlier arms miss.
    private sealed class LiveCase(IOperandTerm term) : IOperandTerm(term.GetEraType())
    {
        public override long GetIntValue(ExpressionMediator exm) => term.GetIntValue(exm);
        public override string GetStrValue(ExpressionMediator exm) => term.GetStrValue(exm);
    }

    private CaseExpression Test(J v, bool numeric)
    {
        bool ordered = orderedWriters != null;
        if (!numeric && ordered && NodeType(v) == "TextMethod")
        {
            var text = Operand(v);
            Require(text.IsString, "case text method");
            return new CaseExpression { LeftTerm = new LiveCase(text) };
        }
        if (!numeric) return new CaseExpression { LeftTerm = Literal(v) };
        if (v.ValueKind == JsonValueKind.Number) return new CaseExpression { LeftTerm = new SingleTerm(v.GetInt64()) };
        static bool CaseChoice(J x, bool signed = false)
        {
            Typed(x, "Choice", "test", "yes", "no");
            J test = x.GetProperty("test");
            Typed(test, "Expr", "op", "args");
            var parts = Items(test.GetProperty("args"), 2, 2);
            J n = parts[1];
            return (Text(test.GetProperty("op")) is "==" or "!=")
                && NodeType(parts[0]) == "Slot" && AllowedIndex(parts[0])
                && CaseBoolAtom(n)
                && (signed ? CaseBoolAtom(x.GetProperty("yes")) && CaseBoolAtom(x.GetProperty("no"))
                           : x.GetProperty("yes").ValueKind == JsonValueKind.Number
                             && x.GetProperty("no").ValueKind == JsonValueKind.Number);
        }
        static bool CaseBoundValue(J x) => x.ValueKind == JsonValueKind.Number || NodeType(x) switch {
            "Slot" => x.GetProperty("indices").EnumerateArray().All(i =>
                i.ValueKind is JsonValueKind.Number or JsonValueKind.String
                || i.GetProperty("type").ValueEquals("Index") && CaseBoundValue(i.GetProperty("value"))),
            "Expr" => Text(x.GetProperty("op")) is "+" or "-" or "*" or "/" or "%"
                      && x.GetProperty("args").EnumerateArray().All(CaseBoundValue),
            "Choice" => CaseChoice(x),
            _ => false
        };
        static bool CaseNormalValue(J x, bool side = false)
        {
            if (x.ValueKind == JsonValueKind.Number) return true;
            switch (NodeType(x))
            {
                case "Slot" when side:
                    return Items(x.GetProperty("indices"), 2, 1).All(i =>
                        i.ValueKind is JsonValueKind.Number or JsonValueKind.String
                        || NodeType(i) == "Index" && CaseBoundValue(i.GetProperty("value")));
                case "Method": case "GetNum": return true;
                case "Choice": return CaseChoice(x);
                case "Draw" when side:
                case "RandomIndex" when side:
                    return (NodeType(x) != "Draw" || Nil(x.GetProperty("modulo")))
                        && x.GetProperty("bound").ValueKind == JsonValueKind.Number
                        && x.GetProperty("bound").GetInt64() is > 0 and <= int.MaxValue;
                case "RandomRange" when side:
                    return x.GetProperty("low").ValueKind == JsonValueKind.Number
                        && x.GetProperty("high").ValueKind == JsonValueKind.Number
                        && x.GetProperty("low").GetInt64() >= 0
                        && x.GetProperty("high").GetInt64() > x.GetProperty("low").GetInt64()
                        && x.GetProperty("high").GetInt64() <= int.MaxValue;
                case "Expr":
                    return (Text(x.GetProperty("op")) is "+" or "-" or "*" or "/" or "%")
                        && x.GetProperty("args").EnumerateArray().All(a => CaseNormalValue(a, side));
                default: return false;
            }
        }
        static bool CaseBoolAtom(J x) => x.ValueKind == JsonValueKind.Number
            || NodeType(x) == "Expr" && Text(x.GetProperty("op")) == "-"
                && Items(x.GetProperty("args"), 1, 1)[0].ValueKind == JsonValueKind.Number;
        bool LogicalAtom(J x)
        {
            if (CaseBoolAtom(x)) return true;
            if (!ordered) return false;
            if (NodeType(x) == "Expr" && x.GetProperty("op").ValueEquals("!"))
            {
                Typed(x, "Expr", "op", "args");
                x = Items(x.GetProperty("args"), 1, 1)[0];
                if (NodeType(x) == "Expr" && Text(x.GetProperty("op")) is "&&" or "||")
                    return CaseConditionShape(x);
            }
            return NodeType(x) == "Slot" && CaseNormalValue(x, true);
        }
        bool CaseConditionShape(J node)
        {
            if (NodeType(node) != "Expr") return false;
            Typed(node, "Expr", "op", "args");
            var sides = Items(node.GetProperty("args"), 2, 2);
            string symbol = Text(node.GetProperty("op"));
            if (symbol is "&&" or "||")
                return sides.All(s => LogicalAtom(s) || CaseConditionShape(s));
            return (symbol is "==" or "!=" or "<" or ">" or "<=" or ">=")
                && sides.All(s => CaseNormalValue(s, true)) && sides.Any(s => s.ValueKind == JsonValueKind.Object);
        }
        if (NodeType(v) is "GetNum" or "Method" or "Expr" or "Choice")
        {
            Require(CaseConditionShape(v) || CaseNormalValue(v)
                || ordered && NodeType(v) == "Choice" && CaseChoice(v, true), "case value");
            // Operand constructs native short-circuit operators, not a comparison
            // against the selector. The normal CASE compares the resulting integer.
            var term = Integer(v);
            return new CaseExpression { LeftTerm = ordered ? new LiveCase(term) : term };
        }
        if (v.GetProperty("type").ValueEquals("Slot"))
        {
            Require(AllowedIndex(v), "case slot index");
            var item = Slot(v);
            Require(item.IsInteger && !item.Identifier.IsReference, "case slot type");
            // SELECTCASE reads the live slot when the arm is visited.
            return new CaseExpression { LeftTerm = ordered ? new LiveCase(item) : item };
        }
        if (Text(v.GetProperty("type")) == "Inclusive")
        {
            Typed(v, "Inclusive", "low", "high");
            // The front end encodes static bounds as integers, never as arithmetic trees.
            static bool ConstantTree(J x) => x.ValueKind == JsonValueKind.Number || Text(x.GetProperty("type")) switch {
                "Literal" => true,
                "Expr" => x.GetProperty("args").EnumerateArray().All(ConstantTree),
                _ => false
            };
            IOperandTerm Bound(J x)
            {
                Require(x.ValueKind == JsonValueKind.Number || !ConstantTree(x), "static case expression");
                return Integer(x);
            }
            var low = Bound(v.GetProperty("low"));
            var high = Bound(v.GetProperty("high"));
            if (low is SingleTerm first && high is SingleTerm last) Require(first.Int <= last.Int, "case bounds");
            // CaseExpression.GetBool evaluates low first and skips high when low exceeds the selector.
            return new CaseExpression { CaseType = CaseExpressionType.To, LeftTerm = low, RightTerm = high };
        }
        // IS admits live arithmetic and proven choice trees, never arbitrary expressions.
        Typed(v, "CaseTest", "operator", "value");
        string op = Text(v.GetProperty("operator"));
        Require((op is "==" or "!=" or "<" or ">" or "<=" or ">=") || ordered && op == "&", "case operator");
        J bound = v.GetProperty("value");
        Require(CaseBoundValue(bound), "case arithmetic");
        return new CaseExpression { CaseType = CaseExpressionType.Is, Operator = Binary(op), LeftTerm = Integer(bound) };
    }

    // Validation only: native nestCheck/setJumpTo build and execute all control transfers.
    private sealed class Scope(string kind, bool numeric = true)
    {
        internal readonly string Kind = kind;
        internal readonly bool Numeric = numeric;
        // The opening op index uniquely identifies a live arm and all of its parents.
        internal int Arm;
        internal bool HasCase, Fallback;
        internal VariableTerm Counter;
        private HashSet<object> constantCases;

        internal CaseArgument BindCases(CaseExpression[] predicates, bool engineOrder)
        {
            if (engineOrder)
                foreach (var predicate in predicates)
                {
                    if (predicate.CaseType != CaseExpressionType.Normal ||
                        predicate.LeftTerm is not SingleTerm literal ||
                        !(literal.IsInteger || literal.IsString)) continue;
                    object key = literal.IsInteger ? literal.Int : literal.Str;
                    if (!(constantCases ??= new()).Add(key))
                    {
                        // Duplicate selectors require the native ordered scan, not a jump table.
                        // Keep the arm, its predicate and its local jump anchors intact.
                        predicate.LeftTerm = new LiveCase(literal);
                    }
                }
            return new CaseArgument(predicates);
        }
    }

    private void CheckIntegerVectorBody(J unit, FunctionLabelLine label)
    {
        Require(IntegerVectorMethod(label), "integer vector signature");
        Require(Nil(unit.GetProperty("localSize")) && Nil(unit.GetProperty("localsSize")), "integer vector locals");
        var parameters = Items(unit.GetProperty("params"), 2, 2);
        Typed(parameters[0], "Parameter", "dest", "default");
        Typed(parameters[0].GetProperty("dest"), "Slot", "bank", "indices");
        Typed(parameters[1], "Parameter", "dest", "default");
        Typed(parameters[1].GetProperty("dest"), "Slot", "bank", "indices");
        string vector = Id(parameters[0].GetProperty("dest").GetProperty("bank"));
        string scalar = Id(parameters[1].GetProperty("dest").GetProperty("bank"));
        Require(Items(parameters[0].GetProperty("dest").GetProperty("indices"), 1, 1)[0].GetInt32() == 0
                && Nil(parameters[0].GetProperty("default"))
                && Items(parameters[1].GetProperty("dest").GetProperty("indices"), 1, 1)[0].GetInt32() == 0
                && parameters[1].GetProperty("default").ValueKind == JsonValueKind.Number
                && parameters[1].GetProperty("default").GetInt64() == 0, "integer vector parameter");
        var owned = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int refs = 0;
        bool firstText = true;
        foreach (J d in Items(unit.GetProperty("private"), 1024, 1))
        {
            if (NodeType(d) == "PrivateRef")
            {
                Typed(d, "PrivateRef", "name", "text", "at");
                refs++;
                Require(StringComparer.OrdinalIgnoreCase.Equals(Id(d.GetProperty("name")), vector),
                        "integer vector reference identity");
                firstText = d.GetProperty("text").GetBoolean();
            }
            else
            {
                Require(NodeType(d) == "Private" && d.GetProperty("dynamic").ValueKind == JsonValueKind.False
                        && d.GetProperty("const").ValueKind == JsonValueKind.False, "integer vector private");
                owned.Add(Id(d.GetProperty("name")));
            }
        }
        Require(refs == 1 && !firstText && owned.Contains(scalar), "integer vector declarations");
        Require(StringComparer.OrdinalIgnoreCase.Equals(label.Arg[0].Identifier.Name, vector)
                && StringComparer.OrdinalIgnoreCase.Equals(label.Arg[1].Identifier.Name, scalar),
                "integer vector identity");
        bool Read(J x, bool condition = false)
        {
            if (x.ValueKind == JsonValueKind.Number) return true;
            if (x.ValueKind != JsonValueKind.Object) return false;
            switch (NodeType(x))
            {
                case "Slot":
                    Typed(x, "Slot", "bank", "indices");
                    var indices = x.GetProperty("indices").EnumerateArray().ToArray();
                    string bank = Id(x.GetProperty("bank"));
                    if (indices.Length != 1
                            || !StringComparer.OrdinalIgnoreCase.Equals(bank, vector)
                            && !StringComparer.OrdinalIgnoreCase.Equals(bank, "LOCAL")
                            && !owned.Contains(bank)) return false;
                    return Read(indices[0], condition);
                case "Index":
                    Typed(x, "Index", "value");
                    return Read(x.GetProperty("value"), condition);
                case "Expr":
                    Typed(x, "Expr", "op", "args");
                    string op = Text(x.GetProperty("op"));
                    if (op is not ("==" or "!=" or "<" or ">" or "<=" or ">=" or "&&" or "||" or "!"
                            or "+" or "-" or "*" or "/" or "%")) return false;
                    var args = x.GetProperty("args").EnumerateArray().ToArray();
                    if (args.Length is < 1 or > 2) return false;
                    foreach (J arg in args) if (!Read(arg, condition)) return false;
                    return true;
                case "Builtin":
                    Typed(x, "Builtin", "name", "args");
                    string name = Text(x.GetProperty("name"));
                    var builtin = x.GetProperty("args").EnumerateArray().ToArray();
                    if (name == "SUMARRAY")
                    {
                        if (builtin.Length is < 1 or > 3 || NodeType(builtin[0]) != "Slot") return false;
                        Typed(builtin[0], "Slot", "bank", "indices");
                        var head = builtin[0].GetProperty("indices").EnumerateArray().ToArray();
                        if (head.Length != 1
                                || !StringComparer.OrdinalIgnoreCase.Equals(Id(builtin[0].GetProperty("bank")), vector)
                                || !Read(head[0], condition)) return false;
                        for (int i = 1; i < builtin.Length; i++) if (!Read(builtin[i], condition)) return false;
                        return true;
                    }
                    if ((name is "MAX" or "MIN") && builtin.Length == 2)
                        return builtin.All(a => Read(a, condition));
                    if (name == "LIMIT" && builtin.Length == 3)
                        return builtin.All(a => Read(a, condition));
                    if (name == "ABS" && builtin.Length == 1)
                        return Read(builtin[0], condition);
                    return false;
                case "RandomRange":
                    Typed(x, "RandomRange", "low", "high");
                    return x.GetProperty("low").ValueKind == JsonValueKind.Number
                           && x.GetProperty("low").GetInt64() == 0
                           && Read(x.GetProperty("high"), condition);
                default:
                    return false;
            }
        }
        bool Writable(J x)
        {
            if (NodeType(x) != "Slot") return false;
            Typed(x, "Slot", "bank", "indices");
            var indices = x.GetProperty("indices").EnumerateArray().ToArray();
            if (indices.Length != 1) return false;
            string bank = Id(x.GetProperty("bank"));
            if (!StringComparer.OrdinalIgnoreCase.Equals(bank, vector)
                    && !StringComparer.OrdinalIgnoreCase.Equals(bank, "LOCAL")
                    && !owned.Contains(bank)) return false;
            return Read(indices[0]);
        }
        bool Counter(J x)
        {
            if (NodeType(x) != "Slot") return false;
            Typed(x, "Slot", "bank", "indices");
            var indices = x.GetProperty("indices").EnumerateArray().ToArray();
            if (indices.Length != 1) return false;
            string bank = Id(x.GetProperty("bank"));
            if (StringComparer.OrdinalIgnoreCase.Equals(bank, vector)) return false;
            return (owned.Contains(bank) || StringComparer.OrdinalIgnoreCase.Equals(bank, "LOCAL"))
                   && Read(indices[0]);
        }
        J[] ops = Items(unit.GetProperty("ops"), 1000000, 1);
        var blocks = new Stack<string>();
        bool hasReturn = false;
        string kind = null;
        for (int i = 0; i < ops.Length; i++)
        {
            J op = ops[i];
            Fields(op, "kind", "value", "at", "exact_target");
            kind = Text(op.GetProperty("kind"));
            J v = op.GetProperty("value");
            Require(Nil(op.GetProperty("exact_target")), "integer vector target");
            switch (kind)
            {
                case "fill":
                    Typed(v, "Fill", "bank", "value");
                    Require((StringComparer.OrdinalIgnoreCase.Equals(Id(v.GetProperty("bank")), vector)
                             || owned.Contains(Id(v.GetProperty("bank")))) && Read(v.GetProperty("value")),
                            "integer vector fill");
                    break;
                case "clear-array":
                    Require(StringComparer.OrdinalIgnoreCase.Equals(Id(v), vector) || owned.Contains(Id(v)),
                            "integer vector clear");
                    break;
                case "store":
                    Typed(v, "Store", "dest", "value", "operator");
                    Require((Text(v.GetProperty("operator")) is "=" or "+=" or "-=")
                            && Writable(v.GetProperty("dest")) && Read(v.GetProperty("value")),
                            "integer vector store");
                    break;
                case "for":
                    Typed(v, "Counted", "counter", "start", "limit", "step");
                    Require(Counter(v.GetProperty("counter")) && Read(v.GetProperty("start"))
                            && Read(v.GetProperty("limit")) && Read(v.GetProperty("step")),
                            "integer vector loop");
                    blocks.Push("for");
                    break;
                case "next":
                    Require(Nil(v) && blocks.Count != 0 && blocks.Peek() == "for", "integer vector loop pair");
                    blocks.Pop();
                    break;
                case "if":
                    Require(Read(v), "integer vector condition");
                    blocks.Push("if");
                    break;
                case "elseif":
                    Require(blocks.Count != 0 && blocks.Peek() == "if" && Read(v), "integer vector elseif");
                    break;
                case "else":
                    Require(Nil(v) && blocks.Count != 0 && blocks.Peek() == "if", "integer vector else");
                    break;
                case "end":
                    Require(Nil(v) && blocks.Count != 0 && blocks.Peek() == "if", "integer vector end");
                    blocks.Pop();
                    break;
                case "return-method":
                    Require(Read(v), "integer vector return");
                    hasReturn = true;
                    break;
                default:
                    throw Reject("integer vector operation");
            }
        }
        Require(blocks.Count == 0 && hasReturn && kind == "return-method", "integer vector closure");
    }

    private void CheckLeafBody(J unit, FunctionLabelLine label)
    {
        Require(label.IsMethod && label.MethodType == EraType.Integer
                && label.Arg.Length == 1 && label.Arg[0].Identifier.IsReference
                && label.Arg[0].Identifier.IsInteger && !label.Arg[0].Identifier.IsString,
                "leaf signature");
        Require(Nil(unit.GetProperty("localSize")) && Nil(unit.GetProperty("localsSize")), "leaf locals");
        var parameters = Items(unit.GetProperty("params"), 1, 1);
        Typed(parameters[0], "Parameter", "dest", "default");
        J dest = parameters[0].GetProperty("dest");
        Typed(dest, "Slot", "bank", "indices");
        string bank = Id(dest.GetProperty("bank"));
        Require(Items(dest.GetProperty("indices"), 1, 1)[0] is { ValueKind: JsonValueKind.Number } axis
                && axis.GetInt32() == 0 && Nil(parameters[0].GetProperty("default")), "leaf parameter");
        var privateJson = Items(unit.GetProperty("private"), 1, 1)[0];
        Typed(privateJson, "PrivateRef", "name", "text", "at");
        Require(Id(privateJson.GetProperty("name")) == bank
                && privateJson.GetProperty("text").ValueKind == JsonValueKind.False, "leaf private");
        J[] ops = Items(unit.GetProperty("ops"), 1_000_000, 1);
        int end = ops.Length;
        if (Text(ops[end - 1].GetProperty("kind")) == "return-method")
        {
            J tail = ops[end - 1].GetProperty("value");
            Require(end >= 2 && tail.ValueKind == JsonValueKind.Number
                    && tail.TryGetInt64(out long zero) && zero == 0, "leaf trailing return");
            --end;
        }
        Require(end >= 3 && Text(ops[end - 1].GetProperty("kind")) == "end-select"
                && Nil(ops[end - 1].GetProperty("value")), "leaf end");
        Require(Text(ops[0].GetProperty("kind")) == "select", "leaf select");
        J selector = ops[0].GetProperty("value");
        Typed(selector, "Slot", "bank", "indices");
        Require(Id(selector.GetProperty("bank")) == bank
                && Items(selector.GetProperty("indices"), 1, 1)[0] is { ValueKind: JsonValueKind.Number } sel
                && sel.GetInt32() == 0, "leaf selector");
        bool cases = false, fallback = false;
        for (int i = 1; i < end - 1; )
        {
            string kind = Text(ops[i].GetProperty("kind"));
            J value = ops[i].GetProperty("value");
            if (kind == "case")
            {
                Require(!fallback, "leaf case order");
                foreach (J test in Items(value, 4096, 1))
                {
                    if (test.ValueKind == JsonValueKind.Number)
                    {
                        Require(test.TryGetInt64(out _), "leaf case constant");
                        continue;
                    }
                    Typed(test, "Inclusive", "low", "high");
                    J lo = test.GetProperty("low"), hi = test.GetProperty("high");
                    Require(lo.ValueKind == JsonValueKind.Number && hi.ValueKind == JsonValueKind.Number
                            && lo.TryGetInt64(out long low) && hi.TryGetInt64(out long high)
                            && low <= high, "leaf case range");
                }
                cases = true;
            }
            else if (kind == "default")
            {
                Require(!fallback && Nil(value), "leaf default");
                fallback = true;
            }
            else Require(false, "leaf branch");
            ++i;
            Require(i < end - 1 && Text(ops[i].GetProperty("kind")) == "return-method", "leaf return");
            J result = ops[i].GetProperty("value");
            Require(result.ValueKind == JsonValueKind.Number && result.TryGetInt64(out _), "leaf return value");
            ++i;
        }
        Require(cases && fallback, "leaf branches");
    }

    // A REF token is writable in the host. Admit only the read-only debug subset, including
    // nested indices and format operands, before binding any instructions of this method.
    private void CheckReferenceBody(J unit, J[] ops)
    {
        Require(Nil(unit.GetProperty("localSize")) && Nil(unit.GetProperty("localsSize")), "reference locals");
        var counters = new HashSet<string>(StringComparer.Ordinal);
        foreach (J d in unit.GetProperty("private").EnumerateArray())
        {
            if (d.GetProperty("type").ValueEquals("PrivateRef")) continue;
            Require(d.GetProperty("type").ValueEquals("Private") && !d.GetProperty("dynamic").GetBoolean()
                    && d.GetProperty("size").GetInt32() == 1 && d.GetProperty("initial").GetArrayLength() == 0,
                    "reference counter");
            counters.Add(Id(d.GetProperty("name")));
        }
        bool Read(J x)
        {
            if (x.ValueKind == JsonValueKind.Number) return true;
            if (x.ValueKind != JsonValueKind.Object) return false;
            return Text(x.GetProperty("type")) switch {
                "Literal" => true,
                "Slot" => privateNames.Contains(Id(x.GetProperty("bank"))) && Read(Items(x.GetProperty("indices"), 1, 1)[0]),
                "Index" => Read(x.GetProperty("value")),
                "Expr" => x.GetProperty("args").EnumerateArray().All(Read),
                "Builtin" => x.GetProperty("name").ValueEquals("STRLENS") && x.GetProperty("args").EnumerateArray().All(Read),
                _ => false
            };
        }
        string Kind(int i) => Text(ops[i].GetProperty("kind"));
        Require(Kind(ops.Length - 1) == "return-text-method", "reference result");
        for (int i = 0; i < ops.Length; ++i)
        {
            J v = ops[i].GetProperty("value");
            Require(Kind(i) switch {
                "for" => counters.Contains(Id(v.GetProperty("counter").GetProperty("bank")))
                    && v.GetProperty("counter").GetProperty("indices")[0].GetInt32() == 0
                    && Read(v.GetProperty("start")) && Read(v.GetProperty("limit")) && Read(v.GetProperty("step")),
                "if" => i + 2 < ops.Length && Kind(i + 1) == "break" && Kind(i + 2) == "end" && Read(v),
                "break" => i > 0 && Kind(i - 1) == "if",
                "end" or "next" => true,
                "debug-format" or "debug-format-line" => v.ValueKind == JsonValueKind.String
                    || v.GetProperty("fragments").EnumerateArray().All(part => part.ValueKind == JsonValueKind.String || Read(part)),
                "return-text-method" => i == ops.Length - 1 && v.GetProperty("type").ValueEquals("Literal") && v.GetProperty("text").ValueEquals(""),
                _ => false
            }, "reference body");
        }
    }

    // Inspect even nested/short-circuited arguments. Dynamic targets cannot prove that
    // a predicate will not re-enter a borrower and overwrite its private state.
    private void CheckReferencePredicate(int target)
    {
        var predicate = nativeLabels[target];
        Require(predicate.IsMethod && predicate.MethodType == EraType.Integer && predicate.Arg.Length == 1
                && predicate.Arg[0].IsInteger && nativeUnits[target].GetProperty("origins").GetArrayLength() == 0,
                "reference predicate");
        var pending = new Stack<int>();
        var seen = new HashSet<int>();
        pending.Push(target);
        while (pending.Count != 0)
        {
            int index = pending.Pop();
            if (!seen.Add(index)) continue;
            var label = nativeLabels[index];
            Require(label.IsMethod && !ReferenceMethod(label), "reference callback");
            foreach (J op in nativeUnits[index].GetProperty("ops").EnumerateArray())
            {
                Require(Text(op.GetProperty("kind")) is not ("call-form-method" or "call-form" or "call-form-args" or "call-compound-args"
                        or "try-form" or "try-form-args" or "try-catch-form" or "try-catch-form-args"
                        or "try-catch-jump-form" or "try-catch-jump-form-args"), "dynamic reference callback");
                CheckReferenceCalls(op.GetProperty("value"), pending);
            }
        }
    }

    // Seal every writer before assembling any caller. Only a checked IF can call out.
    private int[] WriterExtent(J unit, FunctionLabelLine label)
    {
        var parameters = unit.GetProperty("params");
        string Bank(int i) => Id(parameters[i].GetProperty("dest").GetProperty("bank"));
        bool textWriter = label.Arg[0].IsString;
        bool pair = label.Arg.Length == 2 && label.Arg[1].Identifier.IsReference;
        int[] sizes = pair ? new[] { 2, 2 } : new[] { 2 };
        void Cell(J x, bool destination)
        {
            Typed(x, "Slot", "bank", "indices");
            int axis = Number(Items(x.GetProperty("indices"), 1, 1)[0], textWriter ? 65535 : 999999);
            string bank = Id(x.GetProperty("bank"));
            if (bank == Bank(0)) sizes[0] = Math.Max(sizes[0], axis + 1);
            else if (pair && bank == Bank(1)) sizes[1] = Math.Max(sizes[1], axis + 1);
            else Require(!destination && parameters.GetArrayLength() == 2 && bank == Bank(1) && axis == 0, "writer scalar");
        }
        void Read(J x)
        {
            if (x.ValueKind == JsonValueKind.Number) x.GetInt64();
            else Cell(x, false);
        }
        void TextAtom(J part)
        {
            if (part.GetProperty("type").ValueEquals("Literal")) Literal(part);
            else
            {
                // A single text REF may have an integer second parameter.
                // Never count that scalar as a text cell or a second borrow.
                Require(pair || Id(part.GetProperty("bank")) == Bank(0), "writer text reference");
                Cell(part, false);
            }
        }
        void IntegerCell(J x)
        {
            Typed(x, "Slot", "bank", "indices");
            string bank = Id(x.GetProperty("bank"));
            J axis = Items(x.GetProperty("indices"), 1, 1)[0];
            if (!pair && label.Arg.Length == 2 && bank == Bank(1))
            {
                Require(label.Arg[1].IsInteger && !label.Arg[1].Identifier.IsReference, "writer value parameter");
                Number(axis, 0);
                return;
            }
            Require(bank is "FLAG" or "TFLAG" or "GLOBAL" or "ITEM" or "RESULT", "writer integer bank");
            // These public banks cannot be redeclared. Slot also checks live length at assembly.
            var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true);
            Require(token is { IsInteger: true, IsArray1D: true, IsPrivate: false, IsCharacterData: false,
                IsReference: false, IsForbid: false } && token.Code.ToString() == bank, "writer integer identity");
            Number(axis, token.GetLength() - 1);
        }
        bool PublicCell(J x, bool liveActor = false)
        {
            if (x.ValueKind != JsonValueKind.Object || !x.GetProperty("type").ValueEquals("Slot")) return false;
            string bank = Id(x.GetProperty("bank"));
            bool character = bank is "CFLAG" or "TALENT";
            if (!character && bank is not ("LOCAL" or "ARG") && !(bank.Length == 1 && bank[0] is >= 'A' and <= 'Z'))
                return false;
            Typed(x, "Slot", "bank", "indices");
            int count = character ? 2 : 1;
            var axes = Items(x.GetProperty("indices"), count, count);
            Require(!Bank(0).Equals(bank) && (!pair || Bank(1) != bank) && !sharedNames.Contains(bank), "writer public slot");
            // LOCAL and ARG are function-relative. Variable() checks their live
            // length under the writer's own label during assembly, not here.
            int limit = 1_000_000;
            if (character)
            {
                if (axes[0].ValueKind == JsonValueKind.String)
                {
                    if (!liveActor) return false;
                    Require(Id(axes[0]) is "MASTER" or "TARGET" or "PLAYER" or "ASSI", "writer actor");
                }
                else Number(axes[0], int.MaxValue);
            }
            if (bank is not ("LOCAL" or "ARG"))
            {
                var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true);
                Require(token is { IsInteger: true, IsArray1D: true, IsPrivate: false, IsReference: false, IsForbid: false }
                        && token.IsCharacterData == character && token.Code.ToString() == bank, "writer public identity");
                limit = Math.Min(limit, token.GetLength());
            }
            Number(axes[^1], limit - 1);
            return true;
        }
        bool RootCell(J x)
        {
            if (PublicCell(x)) return true;
            if (x.ValueKind != JsonValueKind.Object || !x.GetProperty("type").ValueEquals("Slot")
                || !sharedNames.Contains(Id(x.GetProperty("bank")))) return false;
            // DeclareShared seals the identity and length; Slot checks exact
            // spelling and bounds without reading the cell. Only IF evaluates it.
            Require(Items(x.GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number,
                    "writer shared axis");
            Require(Slot(x).Identifier is UserDefinedVariableToken { IsStatic: true, IsInteger: true,
                    IsArray1D: true, IsCharacterData: false, IsPrivate: false, IsReference: false,
                    IsConst: false, IsCalc: false, IsForbid: false }, "writer shared integer");
            return true;
        }
        void Guard(J x, bool compound)
        {
            void Scalar(J item)
            {
                if (!compound || !PublicCell(item, true)) IntegerCell(item);
            }
            if (x.GetProperty("type").ValueEquals("Slot")) { Scalar(x); return; }
            if (compound && x.GetProperty("type").ValueEquals("Builtin"))
            {
                Typed(x, "Builtin", "name", "args");
                string name = Text(x.GetProperty("name"));
                Require(name != "RAND" && !LiveBuiltin(name) && nativeBuiltins.Contains(name), "writer pure builtin");
                // Integer -> Operand -> Builtin checks signature, result and shadowing at assembly.
                foreach (J arg in Items(x.GetProperty("args"), 256, 1))
                    if (arg.ValueKind == JsonValueKind.Number) arg.GetInt64(); else Scalar(arg);
                return;
            }
            Typed(x, "Expr", "op", "args");
            var sides = Items(x.GetProperty("args"), 2, 2);
            string op = Text(x.GetProperty("op"));
            if (op == "||")
            {
                // Validate every borrow now. Only the host operator evaluates the arms.
                Guard(sides[0], compound);
                Guard(sides[1], compound);
                return;
            }
            Require(op is "==" or "!=", "writer comparison");
            if (sides[1].ValueKind == JsonValueKind.Number)
            {
                Scalar(sides[0]);
                sides[1].GetInt64();
                return;
            }
            Require(sides.Any(a => a.GetProperty("type").ValueEquals("Slot")), "writer text comparison");
            foreach (J side in sides) TextAtom(side);
        }
        bool wrote = false;
        int depth = 0;
        var ops = Items(unit.GetProperty("ops"), 1000000, 1);
        for (int i = 0; i < ops.Length; ++i)
        {
            string kind = Text(ops[i].GetProperty("kind"));
            J v = ops[i].GetProperty("value");
            if (i > 0 && i == ops.Length - 1 && kind == "return")
            {
                if (textWriter) v.GetInt64(); else Read(v);
                continue;
            }
            if (textWriter)
            {
                // Match _writer_extent before opening this IF; arms do not change depth.
                bool rootIf = depth == 0 && kind == "if";
                if (kind is "if" or "if-flag") ++depth;
                else if (kind == "end") --depth;
                if (kind == "if-flag")
                {
                    // Assemble binds Variable("FLAG", ...) against the actual
                    // token length, then the ordinary IF reads it at runtime.
                    Number(v, int.MaxValue);
                    continue;
                }
                bool compound = false;
                if (rootIf)
                {
                    if (pair && RootCell(v)) continue;
                    if (v.GetProperty("type").ValueEquals("Expr") && v.GetProperty("args").GetArrayLength() == 2)
                    {
                        J args = v.GetProperty("args");
                        string guardOp = Text(v.GetProperty("op"));
                        if (pair && guardOp is ("==" or "!=") && args[1].ValueKind == JsonValueKind.Number && RootCell(args[0]))
                        {
                            Typed(v, "Expr", "op", "args");
                            args[1].GetInt64();
                            continue;
                        }
                        compound = guardOp == "||" && i + 2 < ops.Length && ops[i + 1].GetProperty("kind").ValueEquals("text-store")
                            && ops[i + 2].GetProperty("kind").ValueEquals("end")
                            && args[0].ValueKind == JsonValueKind.Object && args[0].GetProperty("type").ValueEquals("Expr")
                            && args[1].ValueKind == JsonValueKind.Object && args[1].GetProperty("type").ValueEquals("Builtin");
                    }
                }
                if (pair && rootIf && v.GetProperty("type").ValueEquals("Expr") && v.GetProperty("op").ValueEquals("!="))
                {
                    Typed(v, "Expr", "op", "args");
                    var sides = Items(v.GetProperty("args"), 2, 2);
                    J left = sides[0];
                    if (sides[1].ValueKind == JsonValueKind.Number && left.ValueKind == JsonValueKind.Object
                            && left.GetProperty("type").ValueEquals("Slot") && left.GetProperty("bank").ValueEquals("CFLAG"))
                    {
                        Typed(left, "Slot", "bank", "indices");
                        var axes = Items(left.GetProperty("indices"), 2, 2);
                        Require(axes[0].ValueEquals("MASTER") && sides[1].GetInt64() >= 0, "writer master comparison");
                        var table = GlobalStatic.IdentifierDictionary.GetVariableToken("CFLAG", null, true);
                        Require(table is { Code: VariableCode.CFLAG, IsCharacterData: true, IsArray1D: true,
                                IsInteger: true, IsForbid: false, IsReference: false }, "writer character bank");
                        Number(axes[1], Math.Min(table.GetLength(), 1_000_000) - 1);
                        // Ordinary Integer -> Slot resolves MASTER:0 when the condition executes.
                        continue;
                    }
                }
                if (pair && rootIf && v.GetProperty("type").ValueEquals("Method"))
                {
                    // Validate only. Assemble -> Integer -> Bind keeps the live IF and checks spelling.
                    Typed(v, "Method", "name", "args", "target");
                    var args = Items(v.GetProperty("args"), 2, 2);
                    args[0].GetInt64();
                    Literal(args[1]);
                    int target = Number(v.GetProperty("target"), nativeLabels.Length - 1);
                    var predicate = nativeLabels[target];
                    Require(predicate.IsMethod && predicate.MethodType == EraType.Integer && predicate.Arg.Length == 2
                            && predicate.Arg[0].IsInteger && predicate.Arg[1].IsString, "writer predicate");
                    CheckFormatGraph(target);
                    continue;
                }
                if (kind is "if" or "elseif")
                {
                    Guard(v, compound);
                    continue;
                }
                if (kind is "else" or "end") { Require(Nil(v)); continue; }
                Require(kind == "text-store" || pair && kind == "string-store", "text writer body");
                Typed(v, "TextStore", "dest", "value");
                Cell(v.GetProperty("dest"), true);
                J rhs = v.GetProperty("value");
                if (kind == "string-store") Cell(rhs, false);
                else if (pair && rhs.ValueKind == JsonValueKind.Object)
                {
                    Typed(rhs, "Format", "fragments");
                    foreach (J part in Items(rhs.GetProperty("fragments"), 65536, 1))
                    {
                        if (part.ValueKind == JsonValueKind.String) Text(part);
                        else if (part.ValueKind == JsonValueKind.Number) part.GetInt64();
                        else TextAtom(part);
                    }
                }
                else Text(rhs);
                wrote = true;
                continue;
            }
            Require(kind == "store", "writer body");
            Typed(v, "Store", "dest", "operator", "value");
            Cell(v.GetProperty("dest"), true);
            string op = Text(v.GetProperty("operator"));
            if (op == "=") Read(v.GetProperty("value"));
            else Require(op is "+=" or "-=" && v.GetProperty("value").GetInt64() >= 0, "writer delta");
        }
        Require(!textWriter || wrote, "empty text writer");
        return sizes;
    }

    // Each reader has exactly two conditions targeting the same remover and counter.
    private int CheckMixedBody(J unit, bool leaf)
    {
        Require(Nil(unit.GetProperty("localSize")) && Nil(unit.GetProperty("localsSize")), "reference locals");
        var parameters = unit.GetProperty("params");
        string Bank(int i) => Id(parameters[i].GetProperty("dest").GetProperty("bank"));
        string vector = Bank(0), scalar = Bank(1);
        var owned = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (J d in unit.GetProperty("private").EnumerateArray())
        {
            if (d.GetProperty("type").ValueEquals("PrivateRef")) continue;
            Require(d.GetProperty("type").ValueEquals("Private") && !d.GetProperty("dynamic").GetBoolean()
                    && !d.GetProperty("const").GetBoolean() && (!leaf || d.GetProperty("initial").GetArrayLength() == 0), "mixed private");
            owned.Add(Id(d.GetProperty("name")), d.GetProperty("size").GetInt32());
        }
        static bool Head(J slot, string bank)
        {
            Typed(slot, "Slot", "bank", "indices");
            return Id(slot.GetProperty("bank")) == bank && Items(slot.GetProperty("indices"), 1, 1)[0].GetInt32() == 0;
        }
        int extent = 2, calls = 0, removals = 0, traces = 0, helper = -1;
        bool Read(J x, bool condition = false)
        {
            if (x.ValueKind == JsonValueKind.Number) return true;
            if (x.ValueKind != JsonValueKind.Object) return false;
            switch (Text(x.GetProperty("type")))
            {
                case "Slot":
                    string name = Id(x.GetProperty("bank"));
                    if (leaf && name == Bank(2)) return Head(x, name);
                    return owned.ContainsKey(name) && Read(Items(x.GetProperty("indices"), 1, 1)[0]);
                case "Index": return Read(x.GetProperty("value"));
                case "Expr": return x.GetProperty("args").EnumerateArray().All(a => Read(a, condition));
                case "Builtin":
                    if (Text(x.GetProperty("name")) is not ("TOINT" or "STRLENS")) return false;
                    J cell = Items(x.GetProperty("args"), 1, 1)[0];
                    Typed(cell, "Slot", "bank", "indices");
                    J axis = Items(cell.GetProperty("indices"), 1, 1)[0];
                    if (axis.ValueKind == JsonValueKind.Object && axis.GetProperty("type").ValueEquals("Index"))
                        axis = axis.GetProperty("value");
                    if (axis.ValueKind == JsonValueKind.Number) extent = Math.Max(extent, Number(axis, 65535) + 1);
                    return Id(cell.GetProperty("bank")) == vector && Read(axis);
                case "RandomRange": return !leaf && x.GetProperty("low").GetInt32() == 0 && Read(x.GetProperty("high"));
                case "Method" when !leaf && condition:
                    int index = Number(x.GetProperty("target"), nativeLabels.Length - 1);
                    var callee = nativeLabels[index];
                    if (callee.Arg.Length != 3 || !referenceExtents.TryGetValue(callee, out int minimum)) return false;
                    var args = Items(x.GetProperty("args"), 3, 3);
                    if (!Head(args[0], vector) || !Read(args[1]) || !Head(args[2], scalar)) return false;
                    if (args[1].ValueKind == JsonValueKind.Number) minimum = Math.Max(minimum, Number(args[1], 65535) + 1);
                    extent = Math.Max(extent, minimum);
                    if (calls++ == 0) helper = index;
                    return helper == index;
                default: return false;
            }
        }
        bool Owned(J slot) => owned.ContainsKey(Id(slot.GetProperty("bank"))) && Read(slot);
        void Guard(J test)
        {
            // Exactly !predicate(TOINT(vector:index)), using the removal index itself.
            Typed(test, "Expr", "op", "args");
            Require(test.GetProperty("op").ValueEquals("!"), "reference guard");
            J call = Items(test.GetProperty("args"), 1, 1)[0];
            Typed(call, "Method", "name", "target", "args");
            J convert = Items(call.GetProperty("args"), 1, 1)[0];
            Typed(convert, "Builtin", "name", "args");
            Require(convert.GetProperty("name").ValueEquals("TOINT") && Read(convert), "reference guard conversion");
            J axis = convert.GetProperty("args")[0].GetProperty("indices")[0];
            Typed(axis, "Index", "value");
            Require(Head(axis.GetProperty("value"), scalar), "reference guard index");
            CheckReferencePredicate(Number(call.GetProperty("target"), nativeLabels.Length - 1));
        }
        var ops = Items(unit.GetProperty("ops"), 1_000_000, 1);
        for (int i = 0; i < ops.Length; i++)
        {
            J v = ops[i].GetProperty("value");
            string kind = Text(ops[i].GetProperty("kind"));
            if (!leaf && kind is "debug-format" or "debug-format-line")
            {
                Typed(v, "Format", "fragments");
                var parts = Items(v.GetProperty("fragments"), 4, 4);
                Require(++traces == 1 && parts.Count(p => p.ValueKind == JsonValueKind.String) == 2
                        && parts.All(p => p.ValueKind == JsonValueKind.String || p.GetProperty("type").ValueEquals("Slot")
                            && Owned(p) && AllowedIndex(p)), "reference trace");
                continue;
            }
            if (leaf && kind == "if" && !Read(v))
            {
                Require(i + 1 < ops.Length && ops[i + 1].GetProperty("kind").ValueEquals("remove-array"), "reference guard position");
                Guard(v);
                continue;
            }
            if (leaf && kind == "remove-array")
            {
                Require(++removals == 1 && Id(v.GetProperty("bank")) == vector && Head(v.GetProperty("start"), scalar)
                        && v.GetProperty("count").GetInt64() == 1 && i + 1 < ops.Length
                        && ops[i + 1].GetProperty("kind").ValueEquals("store"), "reference remove");
                J decrement = ops[++i].GetProperty("value");
                Typed(decrement, "Store", "dest", "value", "operator");
                Require(Head(decrement.GetProperty("dest"), Bank(2)) && decrement.GetProperty("operator").ValueEquals("-=")
                        && decrement.GetProperty("value").GetInt64() == 1, "reference decrement");
                continue;
            }
            int before = calls;
            Require(kind switch {
                "if" => Read(v, true) && calls <= before + 1,
                "elseif" or "return-method" => Read(v),
                "else" or "end" => true,
                "store" => !leaf && Owned(v.GetProperty("dest")) && Read(v.GetProperty("value")),
                "for" => !leaf && Owned(v.GetProperty("counter")) && Read(v.GetProperty("start"))
                         && Read(v.GetProperty("limit")) && Read(v.GetProperty("step")),
                "next" or "break" or "continue" => !leaf,
                "clear-array" => !leaf && owned.ContainsKey(Id(v)),
                "fill" => !leaf && owned.ContainsKey(Id(v.GetProperty("bank"))) && Read(v.GetProperty("value")),
                _ => false
            }, "mixed reference body");
        }
        Require(leaf ? removals == 1 : calls == 2, "reference closure");
        return extent;
    }

    private static string LocalLabelId(J value, bool ordered = false)
    {
        string name = Text(value);
        static bool Word(char c) => char.IsLetterOrDigit(c) || c is '_' or '＿';
        Require(name.Length is > 0 and <= 512 && !char.IsDigit(name[0]), "local identifier");
        if (ordered && name[0] == '「')
        {
            int end = name.IndexOf('」');
            Require(end > 1 && name[1..end].All(Word) && name[(end + 1)..].All(Word), "quoted local identifier");
        }
        else Require(name.All(Word), "local identifier");
        return name;
    }

    private static bool SafeTryKind(string kind) =>
        kind is "trycall" or "try-form" or "try-form-args";

    private void ValidateLocalRetry(J[] ops)
    {
        bool hasRetry = false;
        foreach (J item in ops)
            if (Text(item.GetProperty("kind")) is "local-retry-point" or "local-retry-edge")
            {
                hasRetry = true;
                break;
            }
        if (!hasRetry) return;
        var armInfo = new Dictionary<int, (int Parent, int Opener)>();
        var points = new Dictionary<string, (int Pc, int Arm, int[] Loop, string Name)>(StringComparer.OrdinalIgnoreCase);
        var edges = new List<(int Pc, string Name, int Arm, int[] Loop)>();
        int arm = -1;
        var loops = new List<int>();
        var armAt = new int[ops.Length];
        for (int i = 0; i < ops.Length; i++)
        {
            string kind = Text(ops[i].GetProperty("kind"));
            armAt[i] = arm;
            Require(kind is not ("forward" or "local-anchor" or "case-point" or "case-goto" or "local-point"
                    or "local-edge" or "placeholder" or "fallthrough" or "catch" or "end-catch")
                    && !(kind.StartsWith("try", StringComparison.Ordinal) && !SafeTryKind(kind))
                    && !kind.StartsWith("debug-", StringComparison.Ordinal)
                    && !kind.StartsWith("restart-", StringComparison.Ordinal), "local retry mixed");
            if (kind is "for" or "repeat" or "while" or "do") loops.Add(i);
            else if (kind is "next" or "rend" or "wend" or "loop")
            {
                Require(loops.Count > 0, "local retry loop");
                int opener = loops[^1];
                loops.RemoveAt(loops.Count - 1);
                string expected = kind switch
                {
                    "next" => "for", "rend" => "repeat", "wend" => "while", "loop" => "do", _ => ""
                };
                Require(Text(ops[opener].GetProperty("kind")) == expected, "local retry loop");
            }
            if (kind is "if" or "if-flag" or "select")
            {
                armInfo[i] = (arm, i);
                arm = i;
            }
            else if (kind is "else" or "elseif" or "case" or "default")
            {
                Require(arm != -1 && armInfo.ContainsKey(arm), "local retry arm");
                armInfo[i] = armInfo[arm];
                arm = i;
            }
            else if (kind is "end" or "end-select")
            {
                Require(arm != -1 && armInfo.ContainsKey(arm), "local retry arm");
                arm = armInfo[arm].Parent;
            }
            else if (kind is "local-retry-point")
            {
                string spelling = LocalLabelId(ops[i].GetProperty("value"));
                Require(points.Count < 32 && !points.ContainsKey(spelling) && i + 1 < ops.Length
                        && !ops[i + 1].GetProperty("kind").ValueEquals("local-retry-point"), "local retry point");
                points[spelling] = (i, arm, loops.ToArray(), spelling);
            }
            else if (kind is "local-retry-edge")
            {
                Require(edges.Count < 32, "local retry edge count");
                edges.Add((i, LocalLabelId(ops[i].GetProperty("value")), arm, loops.ToArray()));
            }
        }
        Require(arm == -1 && loops.Count == 0 && points.Count is >= 1 and <= 32 && edges.Count is >= 1 and <= 32,
                "local retry structure");
        // A point may be unreferenced, but each jump must have an exact target
        // even when the runtime's label dictionary folds case.
        Require(edges.All(e => points.TryGetValue(e.Name, out var p) && p.Name == e.Name), "local retry target");
        static bool SameLoops(int[] a, int[] b) => a.SequenceEqual(b);
        bool ArmAncestorOrSelf(int ancestor, int node)
        {
            while (node != -1)
            {
                if (node == ancestor) return true;
                node = armInfo.TryGetValue(node, out var info) ? info.Parent : -1;
            }
            return ancestor == -1;
        }
        static bool Forbidden(string kind) => kind is "forward" or "local-anchor"
            or "case-point" or "case-goto" or "local-point" or "local-edge"
            or "placeholder" or "fallthrough" or "catch" or "end-catch"
            || kind.StartsWith("try", StringComparison.Ordinal) && !SafeTryKind(kind)
            || kind.StartsWith("debug-", StringComparison.Ordinal)
            || kind.StartsWith("restart-", StringComparison.Ordinal);
        foreach (var edge in edges)
        {
            var point = points[edge.Name];
            Require(SameLoops(edge.Loop, point.Loop), "local retry loop boundary");
            if (edge.Arm == point.Arm)
            {
                if (edge.Loop.Length == 0) Require(edge.Pc > point.Pc, "local retry direction");
            }
            else
            {
                int cur = edge.Arm;
                while (cur != point.Arm && cur != -1)
                    cur = armInfo.TryGetValue(cur, out var info) ? info.Parent : -1;
                Require(cur == point.Arm, "local retry scope");
            }
            int low = Math.Min(edge.Pc, point.Pc), high = Math.Max(edge.Pc, point.Pc);
            for (int j = low; j <= high; j++)
            {
                string kind = Text(ops[j].GetProperty("kind"));
                if (kind is "for" or "next" or "repeat" or "rend" or "while" or "wend" or "do" or "loop"
                        or "break" or "continue")
                {
                    int owner = armAt[j];
                    Require(!ArmAncestorOrSelf(owner, edge.Arm) && !ArmAncestorOrSelf(owner, point.Arm),
                            "local retry loop crossing");
                    continue;
                }
                Require(!Forbidden(kind), "local retry crossing");
            }
        }
    }

    // One non-constant operand, evaluated by the native print instruction after
    // SkipPrint and style selection. The second stage grants no symbol lookup.
    private sealed class MethodDisplay(IOperandTerm source) : IOperandTerm(EraType.String)
    {
        public override string GetStrValue(ExpressionMediator exm)
        {
            string value = source.GetStrValue(exm);
            if (string.IsNullOrEmpty(value)) return value;
            var result = new System.Text.StringBuilder(value.Length);
            for (int i = 0; i < value.Length; ++i)
            {
                char c = value[i];
                if (c is '\n' or '\0') break;
                // Combined CheckEscape + EoL literal pass: unknown escapes retain
                // the slash. In particular, backslash-n is not a line break.
                if (c == '\\' && i + 1 < value.Length)
                {
                    char next = value[i + 1];
                    if (next == '@') throw new CodeEE("N01 display: unbound conditional");
                    if (next is '\\' or '{' or '}' or '%')
                    {
                        result.Append(next);
                        ++i;
                        continue;
                    }
                }
                if (c is '%' or '{' || (!Config.SystemIgnoreTripleSymbol && c is ('*' or '+' or '=' or '/' or '$')
                        && i + 2 < value.Length && value[i + 1] == c && value[i + 2] == c))
                    throw new CodeEE("N01 display: unbound format field");
                result.Append(c);
            }
            return result.ToString();
        }
    }

    private IOperandTerm BindMethodDisplay(J value)
    {
        var raw = Items(value.GetProperty("args"), 1, 1)[0];
        Require(NodeType(raw) == "Slot", "display cell");
        var axes = Items(raw.GetProperty("indices"), 2, 1);
        if (axes.Length == 2)
            Require(raw.GetProperty("bank").ValueEquals("CFLAG") && Id(axes[0]) is ("ARG" or "MASTER"), "display owner");
        Number(axes[^1], int.MaxValue);
        var (target, args) = Bind(value, EraType.String);
        Require(!target.IsError && target.VariadicArgIndex < 0 && !ReferenceMethod(target)
                && args[0] is VariableTerm { IsInteger: true, Identifier: { IsReference: false } }, "display signature");
        var source = MinorShift.Emuera.GameData.Function.UserDefinedMethodTerm.Create(target, args, out _)
            ?? throw Reject("display method");
        return new MethodDisplay(source);
    }

    private void Assemble(J unit, FunctionLabelLine label, bool engineOrder)
    {
        int src = unit.GetProperty("source").GetInt32();
        var blocks = new Stack<Scope>();
        LogicalLine last = label;
        parentProcess.scaningLine = label;
        privateNames = unit.GetProperty("private").EnumerateArray()
            .Select(d => CellId(d.GetProperty("name"))).ToHashSet(StringComparer.Ordinal);
        J[] ops = Items(unit.GetProperty("ops"), 1000000, 1);
        ValidateLocalRetry(ops);
        bool writer = !label.IsMethod && ReferenceMethod(label) && !OrderedWriter(label);
        bool removalLeaf = label.Arg.Length == 3 && referenceExtents.ContainsKey(label);
        if (!writer && ReferenceMethod(label) && label.MethodType == EraType.String) CheckReferenceBody(unit, ops);
        Dictionary<int, int?> pending = null;
        bool forbidForward = false, hasFor = false, legacyExit = false;
        bool extendedRestart = false, hasDebugSif = false, yielded = false;
        int rootAnchors = 0;
        List<(int Pc, string Name, int Depth)> casePoints = null;
        List<(int Pc, string Name)> caseEdges = null;
        Dictionary<string, int> localPoints = null;
        List<(int Pc, string Name)> localEdges = null;
        // Scope identity, not just depth: two sibling loops or two handlers
        // cannot share their live state. IF/SELECT arms have no such state.
        var localScopes = new Dictionary<int, (Scope[] Loops, (Scope, bool)[] Handlers)>();
        void RememberLocal(int pc) => localScopes.Add(pc, (
            blocks.Where(b => b.Kind is "for" or "repeat" or "while" or "do").Reverse().ToArray(),
            blocks.Where(b => b.Kind == "try-catch-form").Select(b => (b, b.Fallback)).ToArray()));
        Dictionary<int, int[]> casePaths = null;
        Dictionary<int, int[]> caseIfPaths = null;
        static string Anchor(int index) => "N01_" + index;
        for (int index = 0; index < ops.Length; index++)
        {
            packageOpIndex = index;
            J op = ops[index];
            Fields(op, "kind", "value", "at", "exact_target");
            string kind = Text(op.GetProperty("kind"));
            J v = op.GetProperty("value"), exact = op.GetProperty("exact_target");
            var pos = Position(src, op.GetProperty("at"));
            var top = blocks.Count == 0 ? null : blocks.Peek();
            if (engineOrder && !yielded && kind is ("input-int" or "input-text" or "timed-input" or "wait"
                    or "timed-int" or "timed-text" or "timed-one-text"
                    or "timed-wait" or "wait-any-key" or "force-wait" or "default-pause-line")
                    && !blocks.Any(b => b.Kind == "debug-if")) yielded = true;
            Require(blocks.Count <= 256 && (top?.Kind != "select" || top.HasCase
                    || kind is "case" or "default" or "end-select"), "nesting");
            if (kind is not ("call" or "jump" or "trycall" or "tryjump")) Require(Nil(exact), "unexpected target");
            if (kind is "repeat" or "do" or "while" or "debug-if" or "try-catch-form" or "try-catch-form-args"
                    or "try-catch-jump-form" or "try-catch-jump-form-args")
                forbidForward = true;
            // No outstanding edge may enter, leave or skip even a complete FOR.
            if (kind is "for" or "next") Require(pending is not { Count: > 0 }, "forward across for");
            if (pending != null && pending.Remove(index, out int? sourceArm))
            {
                // IR24 allowed conditional exits to the root in loop-free procedures only.
                if (top == null) legacyExit |= sourceArm != -1;
                else Require(top.Arm == sourceArm, "forward arm");
                Require(kind is not ("if" or "if-flag" or "else" or "elseif" or "end" or "select" or "case" or "default"
                        or "end-select" or "break" or "continue" or "forward" or "newline" or "fallthrough"), "forward destination");
                // JumpTo advances to the next line. Put a native local label immediately before the target.
                var anchor = new GotoLabelLine(pos, Anchor(index)) { ParentLabelLine = label };
                Require(labelDic.AddLabelDollar(anchor), "forward label");
                last = addLine(anchor, last);
            }
            void EmitBound(FunctionIdentifier instruction, Argument arg)
            {
                Require(instruction != null && (!label.IsMethod || instruction.IsMethodSafe()), "unsupported instruction");
                var line = new InstructionLine(pos, instruction, null) { ParentLabelLine = label, Argument = arg };
                last = addLine(line, last);
            }
            void Emit(string name, Argument arg = null)
            {
                if (arg == null) Require(Nil(v), "unexpected value");
                var instruction = name == "SET" ? FunctionIdentifier.SETFunction : GlobalStatic.IdentifierDictionary.GetFunctionIdentifier(name);
                EmitBound(instruction, arg ?? new VoidArgument());
            }
            switch (kind)
            {
                case "event-priority":
                    Require(engineOrder && index == 0 && label.IsEvent && label.IsPri && !label.IsLater
                            && !label.IsMethod && Nil(v), "event priority placement");
                    break;
                case "event-later":
                    Require(index == 0 && label.IsLater && Nil(v), "event-later placement");
                    break;
                case "text": Emit("PRINT", new ExpressionArgument(new SingleTerm(Text(v)))); break;
                case "format": Emit("PRINTFORM", new ExpressionArgument(BindForm(v, false, ordinary: true))); break;
                case "plain-text": Emit("PRINTPLAIN", new ExpressionArgument(new SingleTerm(Text(v)))); break;
                case "indexed-display":
                {
                    Require(engineOrder && NodeType(v) == "Slot" && v.GetProperty("bank").ValueEquals("STR")
                            && !privateNames.Contains("STR") && !sharedNames.Contains("STR"), "display array");
                    J axis = Items(v.GetProperty("indices"), 1, 1)[0];
                    Typed(axis, "Index", "value");
                    J cell = axis.GetProperty("value");
                    Require(NodeType(cell) == "Slot" && privateNames.Contains(CellId(cell.GetProperty("bank")))
                            && Number(Items(cell.GetProperty("indices"), 1, 1)[0], 0) == 0
                            && Slot(cell) is { IsInteger: true, Identifier: { IsReference: false, IsPrivate: true } } indexCell
                            && indexCell.Identifier.GetLength() == 1,
                            "private display index");
                    Emit("PRINTS", new ExpressionArgument(new MethodDisplay(Slot(v)))); break;
                }
                case "method-display":
                    Require(engineOrder, "method display profile");
                    Emit("PRINTS", new ExpressionArgument(BindMethodDisplay(v))); break;
                case "single-format":
                    Require(engineOrder, "single format profile");
                    // The author bound every field. Never hand the engine a FORMS program.
                    Emit("PRINTSINGLEFORM", new ExpressionArgument(Form(v))); break;
                case "default-string":
                {
                    Require(engineOrder, "default string profile");
                    var displayText = Operand(v);
                    Require(displayText.IsString, "default string");
                    Emit("PRINTSD", new ExpressionArgument(displayText)); break;
                }
                case "print-rect": case "print-space":
                    Require(engineOrder, "shape profile");
                    Emit(kind == "print-rect" ? "PRINT_RECT" : "PRINT_SPACE", new SpPrintShapeArgument(
                        new[] { new MixedIntegerExprTerm { Num = Integer(v), IsPx = false } })); break;
                case "foreground-rgb": case "print-bar":
                {
                    Require(engineOrder, "triple output profile");
                    var channels = Items(v, 3, 3).Select(Integer).ToArray();
                    // Native SETCOLOR reads all three terms before checking their ranges.
                    if (kind == "foreground-rgb") Emit("SETCOLOR", new SpColorArgument(channels[0], channels[1], channels[2]));
                    else Emit("BAR", new SpBarArgument(channels[0], channels[1], channels[2]));
                    break;
                }
                case "tooltip-delay":
                    Require(engineOrder, "tooltip profile");
                    Emit("TOOLTIP_SETDELAY", new ExpressionArgument(Integer(v))); break;
                case "debug-clear":
                    Require(engineOrder, "debug clear profile");
                    Emit("DEBUGCLEAR"); break;
                case "current-redraw":
                    Require(engineOrder && Nil(v), "redraw query");
                    Emit("CURRENTREDRAW", MethodInstruction("CURRENTREDRAW", Array.Empty<IOperandTerm>(), EraType.Integer)); break;
                case "literal-bar":
                {
                    Require(engineOrder && v.ValueKind == JsonValueKind.String, "literal line profile");
                    string barSeed = Text(v);
                    Require(barSeed.Length > 0 && !barSeed.StartsWith(';'), "literal line seed");
                    string rowText = GlobalStatic.Console.getStBar(barSeed);
                    Emit("CUSTOMDRAWLINE", new ExpressionArgument(new SingleTerm(rowText)) { IsConst = true, ConstStr = rowText });
                    break;
                }
                case "plain-format": Emit("PRINTPLAINFORM", new ExpressionArgument(Form(v))); break;
                case "format-c": case "format-lc": case "format-ck": case "format-lck": case "format-cd": case "format-lcd":
                case "format-k": case "format-kl": case "format-kw":
                    // Keep column alignment, kana conversion, color scope and wait on the native instruction.
                    Emit("PRINTFORM" + kind[7..].ToUpperInvariant(), new ExpressionArgument(Form(v))); break;
                case "reuse-line": Emit("REUSELASTLINE", new ExpressionArgument(Form(v))); break;
                case "button": case "button-c": case "button-lc":
                    Typed(v, "Button", "text", "value");
                    J captionSource = v.GetProperty("text");
                    var caption = kind == "button" ? ButtonCaption(captionSource) : Operand(captionSource);
                    var word = Operand(v.GetProperty("value"));
                    Require(caption.IsString && (word.IsInteger || word.IsString), "button type");
                    Emit(kind switch { "button" => "PRINTBUTTON", "button-c" => "PRINTBUTTONC", _ => "PRINTBUTTONLC" },
                        new SpButtonArgument(caption, word)); break;
                case "print-values": case "print-values-line": case "print-values-wait":
                    // Bind the entire list so the native instruction evaluates it once, in order, before printing.
                    Emit(kind switch {
                        "print-values" => "PRINTV", "print-values-line" => "PRINTVL", _ => "PRINTVW"
                    }, new SpPrintVArgument(Items(v, 256, 1).Select(Operand).ToArray())); break;
                case "set-font": case "print-string": case "print-string-line": case "print-string-wait":
                    var text = Operand(v);
                    Require(text.IsString, "string operand");
                    Emit(kind switch {
                        "set-font" => "SETFONT", "print-string" => "PRINTS",
                        "print-string-line" => "PRINTSL", _ => "PRINTSW"
                    }, new ExpressionArgument(text)); break;
                case "print-data": case "print-data-line":
                    // Keep the original one-choice-per-DATAFORM encoding.
                    Require(!label.IsMethod, "print data in method");
                    Emit(kind == "print-data" ? "PRINTDATA" : "PRINTDATAL", new PrintDataArgument(null));
                    foreach (var choice in Items(v, 65536, 1)) Emit("DATAFORM", new ExpressionArgument(Form(choice)));
                    Emit("ENDDATA", new VoidArgument()); break;
                case "data-groups": case "data-groups-line": case "data-groups-wait":
                case "data-groups-d": case "data-groups-d-line": case "data-groups-d-wait":
                    Require(!label.IsMethod, "print data in method");
                    Typed(v, "DataGroups", "groups", "dest");
                    J dest = v.GetProperty("dest");
                    Emit(kind switch {
                        "data-groups" => "PRINTDATA", "data-groups-line" => "PRINTDATAL", "data-groups-wait" => "PRINTDATAW",
                        // PRINT_DATA_Instruction owns color restoration and the final newline/wait.
                        "data-groups-d" => "PRINTDATAD", "data-groups-d-line" => "PRINTDATADL", "data-groups-d-wait" => "PRINTDATADW",
                        _ => throw Reject("print data kind")
                    }, new PrintDataArgument(Nil(dest) ? null : Slot(dest, write: true)));
                    // nestCheck collects each list as one candidate. The native instruction draws
                    // once, writes its zero-based index, then evaluates only that group's lines.
                    int remaining = 65536;
                    foreach (J group in Items(v.GetProperty("groups"), remaining, 1))
                    {
                        var rows = Items(group, remaining, 1);
                        remaining -= rows.Length;
                        if (rows.Length > 1) Emit("DATALIST", new VoidArgument());
                        foreach (J row in rows)
                            Emit(row.ValueKind == JsonValueKind.String ? "DATA" : "DATAFORM", new ExpressionArgument(Form(row)));
                        if (rows.Length > 1) Emit("ENDLIST", new VoidArgument());
                    }
                    Emit("ENDDATA", new VoidArgument()); break;
                case "newline": Require(Nil(v)); Emit("PRINTL", new ExpressionArgument(new SingleTerm(""))); break;
                case "default-text": Emit("PRINTFORMD", new ExpressionArgument(Form(v))); break;
                case "default-line": Emit("PRINTFORMDL", new ExpressionArgument(Form(v))); break;
                case "default-pause-line": Emit("PRINTFORMDW", new ExpressionArgument(Form(v))); break;
                case "input-int": case "input-text":
                    Require(Nil(v)); Emit(kind == "input-int" ? "INPUT" : "INPUTS", new ExpressionArgument(null)); break;
                case "begin":
                {
                    string beginScene = Text(v);
                    string beginEntry = beginScene switch {
                        "TITLE" => "SYSTEM_TITLE", "FIRST" => "EVENTFIRST",
                        "AFTERTRAIN" => "EVENTEND", "TURNEND" => "EVENTTURNEND",
                        "ABLUP" => "SHOW_JUEL",
                        "SHOP" when engineOrder => "SHOW_SHOP",
                        "TRAIN" when engineOrder => "SHOW_STATUS",
                        _ => throw Reject("begin scene")
                    };
                    Require(!label.IsMethod, "begin method");
                    if (beginScene is "SHOP" or "TRAIN")
                    {
                        bool shop = beginScene == "SHOP";
                        bool SceneProcedure(FunctionLabelLine proc, bool isEvent) =>
                            proc.IsSystem && proc.IsEvent == isEvent && !proc.IsMethod && !proc.IsError
                            && proc.Arg.Length == 0 && proc.VariadicArgIndex < 0 && !ReferenceMethod(proc);
                        var mandatory = shop ? new[] { beginEntry, "USERSHOP" }
                            : new[] { beginEntry, "SHOW_USERCOM", "USERCOM", "SOURCE_CHECK" };
                        IEnumerable<string> optional = shop ? new[] { "SYSTEM_AUTOSAVE", "SAVEINFO" }
                            : labelDic.NoneventKeys.Where(NumericComProcedure).Append("CALLTRAINEND");
                        foreach (string entry in mandatory.Concat(optional))
                        {
                            var proc = labelDic.GetNonEventLabel(entry);
                            Require(proc == null ? !mandatory.Contains(entry) : SceneProcedure(proc, false),
                                    "begin procedure");
                        }
                        var sceneEvents = shop ? new[] { "EVENTSHOP", "EVENTBUY" }
                            : new[] { "EVENTTRAIN", "EVENTCOM", "EVENTCOMEND" };
                        foreach (string entry in sceneEvents)
                        {
                            var groups = labelDic.GetEventLabels(entry);
                            Require(groups == null || groups.All(g => g.All(proc => SceneProcedure(proc, true))),
                                    "begin event");
                        }
                    }
                    else if (beginScene == "ABLUP")
                    {
                        foreach (string entry in new[] { "SHOW_JUEL", "SHOW_ABLUP_SELECT", "USERABLUP" })
                        {
                            var procedure = labelDic.GetNonEventLabel(entry);
                            Require(procedure != null && !procedure.IsMethod && procedure.IsSystem
                                    && procedure.Arg.Length == 0 && procedure.VariadicArgIndex < 0
                                    && !ReferenceMethod(procedure), "ablup entry");
                        }
                        for (int number = 0; number < 100; ++number)
                        {
                            var candidate = labelDic.GetNonEventLabel("ABLUP" + number);
                            if (candidate != null)
                                Require(!candidate.IsMethod && candidate.IsSystem && candidate.Arg.Length == 0
                                        && candidate.VariadicArgIndex < 0 && !ReferenceMethod(candidate),
                                        "ablup candidate");
                        }
                    }
                    else
                        Require(beginScene == "TITLE"
                                ? labelDic.GetNonEventLabel(beginEntry) is { IsMethod: false, IsSystem: true }
                                : labelDic.GetEventLabels(beginEntry)?.Any(group => group.Any()) == true,
                                "begin entry");
                    // Host BEGIN owns pending state, event progression, Return(0) and style reset.
                    Emit("BEGIN", new ExpressionArgument(new SingleTerm(beginScene)) { IsConst = true, ConstStr = beginScene });
                    break;
                }
                case "quit": Emit("QUIT"); break;
                case "get-time": Emit("GETTIME"); break;
                case "gcreate":
                {
                    // Bind the visible METHOD instruction, not an arbitrary package function.
                    var create = GlobalStatic.IdentifierDictionary.GetFunctionIdentifier("GCREATE");
                    Require(create?.Method != null && create.Name == "GCREATE"
                            && MinorShift.Emuera.GameData.Function.FunctionMethodCreator.GetLegacyHandlerMethodList()
                                .TryGetValue("GCREATE", out var handler) && ReferenceEquals(create.Method, handler)
                            && labelDic.GetNonEventLabel("GCREATE") == null && !sharedNames.Contains("GCREATE")
                            && !privateNames.Contains("GCREATE", StringComparer.OrdinalIgnoreCase), "gcreate binding");
                    var spec = Items(v, 3, 3);
                    IOperandTerm gid;
                    if (spec[0].ValueKind == JsonValueKind.Number)
                        gid = new SingleTerm(Number(spec[0], int.MaxValue));
                    else
                    {
                        // Keep the identifier live until ReadGraphics; no calls or draws in its axes.
                        gid = Slot(spec[0]);
                        Require(gid.IsInteger && AllowedIndex(spec[0]), "gcreate gid");
                    }
                    IOperandTerm Size(J x)
                    {
                        if (x.ValueKind == JsonValueKind.Number)
                            return new SingleTerm(Number(x, 8192, 1));
                        Require(engineOrder, "gcreate live size");
                        var term = Integer(x);
                        Require(term.IsInteger && AllowedIndex(x), "gcreate size");
                        return term;
                    }
                    var operands = new IOperandTerm[] { gid, Size(spec[1]), Size(spec[2]) };
                    Require(create.Method.CheckArgumentType(create.Name, operands) == null, "gcreate arguments");
                    var term = new MinorShift.Emuera.GameData.Function.FunctionMethodTerm(create.Method, operands);
                    Require(term.IsInteger, "gcreate result");
                    EmitBound(create, new MethodArgument(term));
                    break;
                }
                case "reset-stain":
                    Number(Items(v.GetProperty("indices"), 1, 1)[0], 0);
                    var actorCell = Slot(v);
                    Require(actorCell.Identifier is { IsInteger: true, IsArray1D: true, IsPrivate: false,
                        IsCharacterData: false, IsReference: false, IsForbid: false } && !sharedNames.Contains(Id(v.GetProperty("bank"))),
                        "stain actor");
                    Emit("RESET_STAIN", new ExpressionArgument(actorCell)); break;
                case "character-column":
                    var cv = Items(v, 5, 3);
                    var cvAxes = Items(cv[0].GetProperty("indices"), 2, 2);
                    Require(Text(cvAxes[0]) == "TARGET", "character owner");
                    Require(cv.Length is 3 or 5, "character column arity");
                    Number(cvAxes[1], 0);
                    var cvDest = Slot(cv[0], write: true);
                    string cvBank = Id(cv[0].GetProperty("bank"));
                    if (engineOrder && cv.Length == 3 && (cv[1].ValueKind == JsonValueKind.Number
                        || NodeType(cv[1]) == "Slot"))
                    {
                        Require(cvDest.Identifier is { IsCharacterData: true, IsArray1D: true, IsInteger: true,
                                IsPrivate: false, IsReference: false, IsForbid: false }
                                && (cvDest.Identifier.Code.ToString() == cvBank
                                    || cvDest.Identifier is UserDefinedCharaVariableToken && sharedNames.Contains(cvBank)),
                                "integer character column");
                        IOperandTerm ColumnArgument(J raw)
                        {
                            if (raw.ValueKind == JsonValueKind.Number) return new SingleTerm(Number(raw, int.MaxValue));
                            var cell = DirectIntCell(raw);
                            Require(cell.Identifier is UserDefinedVariableToken { IsPrivate: true, IsArray1D: true,
                                IsForbid: false, IsCharacterData: false }, "column cell");
                            return cell;
                        }
                        Emit("CVARSET", new SpCVarSetArgument(cvDest, ColumnArgument(cv[1]), ColumnArgument(cv[2]), null, null));
                        break;
                    }
                    Require(cvDest.Identifier is { IsCharacterData: true, IsArray1D: true, IsPrivate: false,
                        IsReference: false, IsForbid: false } && cvDest.Identifier.Code.ToString() == cvBank
                        && Id(cv[1].GetProperty("bank")) == cvBank && cv[1].GetProperty("key").GetProperty("type").ValueEquals("Literal"),
                        "character column");
                    int cvValue = Number(cv[2], 255);
                    IOperandTerm cvStart = null, cvEnd = null;
                    if (cv.Length == 5)
                    {
                        cvStart = new SingleTerm(Number(cv[3], int.MaxValue));
                        if (!Nil(cv[4])) cvEnd = new SingleTerm(Number(cv[4], int.MaxValue));
                    }
                    Emit("CVARSET", new SpCVarSetArgument(cvDest, GetNum(cv[1]), new SingleTerm(cvValue), cvStart, cvEnd)); break;
                case "graphics-clear": case "sprite-anime-create": case "sprite-anime-add-frame": case "html-tag-split":
                case "save-scene": case "load-scene": case "save-global": case "load-global":
                case "check-save": case "delete-save": case "reset-data":
                case "save-count": case "load-live":
                case "swap-characters": case "save-text-index": case "check-character":
                case "add-copy-character": case "pick-up-character": case "init-rand": case "do-train":
                case "save-live": case "save-character": case "load-character": case "load-text-index":
                {
                    Require(engineOrder && (!label.IsMethod || kind != "save-live"), "core action context");
                    var (coreCommand, coreArgument) = BindCoreAction(kind, v);
                    Emit(coreCommand, coreArgument); break;
                }
                case "timed-int": case "timed-text": case "timed-one-text":
                {
                    Require(engineOrder && !label.IsMethod, "timed input profile");
                    var (inputCommand, inputArgument) = BindTimedInput(kind, v);
                    Emit(inputCommand, inputArgument); break;
                }
                case "timed-input":
                    var timedInput = Items(v, 3, 3);
                    Emit("TINPUT", new SpTInputsArgument(new SingleTerm(Number(timedInput[0], 0xffffff)),
                        new SingleTerm(Number(timedInput[1], 255)), new SingleTerm(Number(timedInput[2], 255)), null)); break;
                case "timed-wait":
                {
                    var timedWait = Items(v, 2, 2);
                    J waitValue = timedWait[0];
                    IOperandTerm timedTime;
                    if (waitValue.ValueKind == JsonValueKind.Number)
                    {
                        timedTime = new SingleTerm(Number(waitValue, int.MaxValue));
                    }
                    else
                    {
                        Require(waitValue.ValueKind == JsonValueKind.Object, "timed wait value");
                        string waitKind = Text(waitValue.GetProperty("type"));
                        if (waitKind == "Slot")
                        {
                            J[] waitIndices = Items(waitValue.GetProperty("indices"), 1, 1);
                            if (waitIndices[0].ValueKind == JsonValueKind.Number)
                            {
                                Number(waitIndices[0], int.MaxValue);
                                timedTime = Slot(waitValue);
                                Require(timedTime.IsInteger && timedTime is VariableTerm { Identifier.IsReference: false },
                                        "timed wait cell");
                            }
                            else
                            {
                                Require(waitIndices.Length == 1 && waitIndices[0].ValueKind == JsonValueKind.Object
                                        && waitIndices[0].GetProperty("type").ValueEquals("Index"),
                                        "timed wait vector index");
                                J vectorAxis = waitIndices[0].GetProperty("value");
                                J countAxis = vectorAxis;
                                if (!engineOrder || NodeType(vectorAxis) != "Slot")
                                {
                                    Typed(vectorAxis, "Expr", "op", "args");
                                    Require(vectorAxis.GetProperty("op").ValueEquals("-"), "timed wait vector axis");
                                    J[] axisArgs = Items(vectorAxis.GetProperty("args"), 2, 2);
                                    Require(axisArgs[1].ValueKind == JsonValueKind.Number && axisArgs[1].GetInt32() == 1,
                                            "timed wait vector step");
                                    countAxis = axisArgs[0];
                                }
                                Require(NodeType(countAxis) == "Slot" && countAxis.GetProperty("bank").ValueEquals("COUNT")
                                        && Items(countAxis.GetProperty("indices"), 1, 1)[0].GetInt32() == 0,
                                        "timed wait vector count");
                                timedTime = Slot(waitValue);
                                Require(timedTime is VariableTerm { IsInteger: true,
                                            Identifier: UserDefinedVariableToken { IsPrivate: true, IsArray1D: true,
                                                IsConst: false, IsReference: false, IsForbid: false } } vector
                                        && vector.Identifier.GetLength() > 1, "timed wait vector");
                            }
                        }
                        else if (waitKind == "Expr")
                        {
                            Typed(waitValue, "Expr", "op", "args");
                            J[] sum = waitValue.GetProperty("op").ValueEquals("+")
                                ? Items(waitValue.GetProperty("args"), 2, 2) : Array.Empty<J>();
                            bool randomShape = sum.Length == 2 && sum[0].ValueKind == JsonValueKind.Number
                                && sum[1].ValueKind == JsonValueKind.Object
                                && sum[1].GetProperty("type").ValueEquals("Expr")
                                && sum[1].GetProperty("op").ValueEquals("*")
                                && Items(sum[1].GetProperty("args"), 2, 2)[0] is J first
                                && first.ValueKind == JsonValueKind.Object
                                && first.GetProperty("type").ValueEquals("RandomRange");
                            if (engineOrder && sum.Length == 2 && sum[0].ValueKind == JsonValueKind.Number
                                && NodeType(sum[1]) == "RandomRange")
                            {
                                Number(sum[0], int.MaxValue);
                                Number(sum[1].GetProperty("low"), int.MaxValue);
                                Require(OrderedBound(sum[1].GetProperty("high")), "timed wait interval");
                                timedTime = Integer(waitValue);
                            }
                            else if (!randomShape)
                            {
                                timedTime = TimedWaitExpression(waitValue);
                            }
                            else
                            {
                                Require(sum[0].ValueKind == JsonValueKind.Number, "timed wait base");
                                Number(sum[0], int.MaxValue);
                                J[] product = Items(sum[1].GetProperty("args"), 2, 2);
                                Require(product[0].ValueKind == JsonValueKind.Object
                                        && product[0].GetProperty("type").ValueEquals("RandomRange"), "timed wait random");
                                Typed(product[0], "RandomRange", "low", "high");
                                Require(product[0].GetProperty("low").ValueKind == JsonValueKind.Number
                                        && product[0].GetProperty("high").ValueKind == JsonValueKind.Number,
                                        "timed wait random bounds");
                                long low = Number(product[0].GetProperty("low"), int.MaxValue, 1);
                                long high = Number(product[0].GetProperty("high"), int.MaxValue, 1);
                                Require(low < high, "timed wait random interval");
                                Require(product[1].ValueKind == JsonValueKind.Number, "timed wait factor");
                                Number(product[1], int.MaxValue);
                                timedTime = Integer(waitValue);
                                Require(timedTime.IsInteger, "timed wait expression type");
                            }
                        }
                        else
                        {
                            throw Reject("timed wait value");
                        }
                    }
                    Emit("TWAIT", new SpSwapCharaArgument(timedTime,
                        new SingleTerm(Number(timedWait[1], 1))));
                    break;
                }
                case "gdispose":
                {
                    IOperandTerm gid;
                    if (v.ValueKind == JsonValueKind.Number)
                    {
                        gid = new SingleTerm(Number(v, int.MaxValue));
                    }
                    else
                    {
                        Require(v.ValueKind == JsonValueKind.Object
                                && v.GetProperty("type").ValueEquals("Slot")
                                && AllowedIndex(v), "gdispose gid");
                        gid = Slot(v);
                        Require(gid.IsInteger && gid is VariableTerm { Identifier.IsReference: false },
                                "gdispose gid cell");
                    }
                    Emit("GDISPOSE", MethodInstruction("GDISPOSE", new[] { gid }, EraType.Integer));
                    break;
                }
                case "set-anime-timer":
                    Require(v.ValueKind == JsonValueKind.Number, "set anime timer literal");
                    Emit("SETANIMETIMER", new ExpressionArgument(
                        new SingleTerm(Number(v, short.MaxValue))));
                    break;
                case "save-description": case "unicode-form-length":
                {
                    Require(engineOrder, "ordered formatted instruction");
                    bool description = kind == "save-description";
                    if (description)
                        Require(label.IsSystem && !label.IsMethod && label.LabelName == "SAVEINFO",
                                "save description context");
                    Emit(description ? "PUTFORM" : "STRLENFORMU", new ExpressionArgument(BindForm(v, false)));
                    break;
                }
                case "strlen-form":
                {
                    var strlenText = BindForm(v, false);
                    Require(strlenText.IsString, "strlen form");
                    Emit("STRLENFORM", new ExpressionArgument(strlenText));
                    break;
                }
                case "get-millisecond":
                    Require(Nil(v), "millisecond arguments");
                    Emit("GETMILLISECOND", MethodInstruction("GETMILLISECOND",
                        Array.Empty<IOperandTerm>(), EraType.Integer));
                    break;
                case "html-print":
                    IOperandTerm htmlText = v.ValueKind == JsonValueKind.Object
                        && v.GetProperty("type").ValueEquals("Format") ? BindForm(v, false) : Operand(v);
                    Require(htmlText.IsString, "html argument");
                    Emit("HTML_PRINT", new ExpressionArgument(htmlText)); break;
                case "sprite-create":
                {
                    var spec = Items(v, 2, 2);
                    var name = Operand(spec[0]);
                    Require(name.IsString, "sprite create arguments");
                    Emit("SPRITECREATE", MethodInstruction("SPRITECREATE",
                        new[] { name, Integer(spec[1]) }, EraType.Integer)); break;
                }
                case "sprite-dispose":
                {
                    var name = Operand(v.ValueKind == JsonValueKind.Array ? Items(v, 1, 1)[0] : v);
                    Require(name.IsString, "sprite dispose argument");
                    Emit("SPRITEDISPOSE", MethodInstruction("SPRITEDISPOSE",
                        new[] { name }, EraType.Integer)); break;
                }
                case "gdraw-sprite":
                {
                    var spec = Items(v, 7, 2);
                    Require(spec.Length is 2 or 6 || engineOrder && spec.Length == 7, "gdraw sprite arity");
                    var image = Integer(spec[0]);
                    var name = Operand(spec[1]);
                    Require(image.IsInteger && name.IsString, "gdraw sprite arguments");
                    IOperandTerm[] operands;
                    if (spec.Length == 2)
                        operands = new IOperandTerm[] { image, name };
                    else
                    {
                        operands = new IOperandTerm[] { image, name, Integer(spec[2]), Integer(spec[3]),
                            Integer(spec[4]), Integer(spec[5]) };
                        if (spec.Length == 7)
                        {
                            var matrix = Slot(spec[6]);
                            string matrixName = Id(spec[6].GetProperty("bank"));
                            Require(AllowedIndex(spec[6]) && matrix.Identifier is
                                    { IsInteger: true, IsReference: false, IsCharacterData: false }
                                    && (matrix.Identifier.IsArray2D || matrix.Identifier.IsArray3D && !matrix.Identifier.IsPrivate)
                                    && (matrix.Identifier.IsPrivate ? privateNames.Contains(matrixName)
                                        : sharedNames.Contains(matrixName)),
                                "gdraw sprite matrix");
                            operands = operands.Append(matrix).ToArray();
                        }
                    }
                    Require(operands.Skip(2).All(a => a.IsInteger), "gdraw sprite axes");
                    Emit("GDRAWSPRITE", MethodInstruction("GDRAWSPRITE", operands, EraType.Integer)); break;
                }
                case "limit":
                {
                    var operands = Items(v, 3, 3).Select(Integer).ToArray();
                    Require(operands.All(a => a.IsInteger), "limit arguments");
                    Emit("LIMIT", MethodInstruction("LIMIT", operands, EraType.Integer)); break;
                }
                case "string-data-groups":
                {
                    Require(engineOrder || !label.IsMethod, "string data in method");
                    Typed(v, "DataGroups", "groups", "dest");
                    J stringDest = v.GetProperty("dest");
                    Require(stringDest.ValueKind == JsonValueKind.Object
                            && stringDest.GetProperty("type").ValueEquals("Slot"),
                            "string data destination");
                    var stringTarget = Slot(stringDest, textDestination: true);
                    Require(stringTarget.Identifier is { IsString: true, IsArray1D: true, IsConst: false, IsCalc: false,
                            IsReference: false, IsForbid: false }, "string data destination type");
                    Emit("STRDATA", new StrDataArgument(stringTarget));
                    int stringRemaining = 65536;
                    foreach (J stringGroup in Items(v.GetProperty("groups"), stringRemaining, 1))
                    {
                        var stringRows = Items(stringGroup, stringRemaining, 1);
                        stringRemaining -= stringRows.Length;
                        if (stringRows.Length > 1) Emit("DATALIST", new VoidArgument());
                        foreach (J stringRow in stringRows)
                            Emit(stringRow.ValueKind == JsonValueKind.String ? "DATA" : "DATAFORM",
                                new ExpressionArgument(Form(stringRow)));
                        if (stringRows.Length > 1) Emit("ENDLIST", new VoidArgument());
                    }
                    Emit("ENDDATA", new VoidArgument()); break;
                }
                case "wait": Emit("WAIT"); break;
                case "wait-any-key": Emit("WAITANYKEY"); break;
                case "force-wait": Require(!label.IsMethod && Nil(v), "force wait"); Emit("FORCEWAIT"); break;
                case "alignment":
                {
                    Require(v.ValueKind == JsonValueKind.String, "alignment value");
                    string alignment = Text(v);
                    Require(alignment is "LEFT" or "CENTER" or "RIGHT", "alignment value");
                    Emit("ALIGNMENT", new ExpressionArgument(new SingleTerm(alignment))
                        { IsConst = true, ConstStr = alignment });
                    break;
                }
                case "dump-rand": Emit("DUMPRAND"); break;
                case "randomize":
                    Require(engineOrder, "seed profile");
                    Emit("RANDOMIZE", new ExpressionArgument(Integer(v)));
                    break;
                case "skip-display": Emit("SKIPDISP", new ExpressionArgument(Integer(v))); break;
                case "redraw": Emit("REDRAW", new ExpressionArgument(Integer(v))); break;
                case "debug-format": case "debug-format-line":
                    Emit(kind == "debug-format" ? "DEBUGPRINTFORM" : "DEBUGPRINTFORML", new ExpressionArgument(Form(v))); break;
                case "debug-sif":
                {
                    // A real SIF skips one instruction, not an IR expansion or a branch boundary.
                    Require(!ReferenceMethod(label) && blocks.All(b => b.Kind == "if" || b is { Kind: "select", HasCase: true })
                            && index + 1 < ops.Length, "debug SIF scope");
                    J body = ops[index + 1];
                    Require(Position(src, body.GetProperty("at")).LineNo == pos.LineNo + 1
                            && Text(body.GetProperty("kind")) is "store" or "string-store" or "text-store" or "append-text"
                                or "call" or "call-method" or "text" or "format" or "sif-line" or "print-string" or "print-string-line",
                            "debug SIF body");
                    // A split PRINTL or a row of stores cannot be skipped as one instruction.
                    if (index + 2 < ops.Length)
                    {
                        J after = ops[index + 2];
                        string following = Text(after.GetProperty("kind"));
                        Require(following != "newline" && (Position(src, after.GetProperty("at")).LineNo > pos.LineNo + 1
                                || following is "return-method" or "return-text-method"), "debug SIF expansion");
                    }
                    if (!hasDebugSif)
                        Require(!ops.Any(o => Text(o.GetProperty("kind")) is "restart-method" or "restart-text-method"
                                or "restart-procedure" or "forward"), "debug SIF transfer");
                    hasDebugSif = true;
                    Typed(v, "Expr", "op", "args");
                    Require(v.GetProperty("op").ValueEquals("=="), "debug SIF comparison");
                    J[] cells = Items(v.GetProperty("args"), 2, 2);
                    VariableTerm Cell(J raw)
                    {
                        Number(Items(raw.GetProperty("indices"), 1, 1)[0], int.MaxValue);
                        var cell = Slot(raw);
                        Require(cell.IsInteger && cell.Identifier is { IsArray1D: true, IsCharacterData: false, IsReference: false },
                                "debug SIF cell");
                        return cell;
                    }
                    // Validate both cells in every mode. Never read them on the release path.
                    var left = Cell(cells[0]);
                    var right = Cell(cells[1]);
                    Emit("SIF", new ExpressionArgument(Program.DebugMode
                        ? OperatorMethodManager.ReduceBinaryTerm(Binary("=="), left, right) : new SingleTerm(1)));
                    break;
                }
                case "sif-line":
                    Require(index > 0 && ops[index - 1].GetProperty("kind").ValueEquals("debug-sif"), "unguarded SIF line");
                    Emit(v.ValueKind == JsonValueKind.String ? "PRINTL" : "PRINTFORML", new ExpressionArgument(BindForm(v, false, ordinary: true)));
                    break;
                case "debug-if":
                    // An exact three-line debug CALL cannot cross an IF arm.
                    if (!engineOrder && blocks.Count == 1 && top.Kind == "if" && index + 2 < ops.Length
                            && ops[index + 1].GetProperty("kind").ValueEquals("call")
                            && ops[index + 2].GetProperty("kind").ValueEquals("debug-end"))
                        Require(!label.IsMethod && !writer
                                && Position(src, ops[index + 1].GetProperty("at")).LineNo == pos.LineNo + 1
                                && Position(src, ops[index + 2].GetProperty("at")).LineNo == pos.LineNo + 2,
                                "debug call spans");
                    else if (!engineOrder && blocks.Count == 1 && top.Kind == "if")
                    {
                        string KindAt(int n) => Text(ops[index + n].GetProperty("kind"));
                        int Offset(int n) => Position(src, ops[index + n].GetProperty("at")).LineNo - pos.LineNo;
                        Require(!label.IsMethod && !writer && index + 5 < ops.Length && KindAt(1) == "if"
                                && KindAt(2) is ("text" or "format") && KindAt(3) == "newline"
                                && KindAt(4) == "end" && KindAt(5) == "debug-end", "paired debug body");
                        // Original two-line spans or the five-line author expansion.
                        Require((Offset(1), Offset(2), Offset(3), Offset(4), Offset(5)) is
                                (0, 1, 1, 0, 1) or (1, 2, 2, 3, 4), "paired debug spans");
                        Require(PricePair(ops[index + 1].GetProperty("value"), "==", out var pairCells)
                                && pairCells.All(c => c.GetProperty("type").ValueEquals("Slot")
                                    && Items(c.GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number),
                                "paired debug comparison");
                    }
                    else Require(engineOrder || top == null
                            || (blocks.Count == 1 && !label.IsMethod && top is { Kind: "for" }
                                && !ops.Any(x => Text(x.GetProperty("kind")) is "forward" or "local-anchor"
                                    or "local-goto" or "local-point" or "local-edge"))
                            || (blocks.Count == 1 && top is { Kind: "select", HasCase: true }), "debug boundary");
                    Require(Nil(v), "debug guard");
                    blocks.Push(new Scope(kind));
                    Emit("IF", new ExpressionArgument(new SingleTerm(Program.DebugMode ? 1 : 0))); break;
                case "debug-end":
                    Require(top?.Kind == "debug-if", "debug pair");
                    blocks.Pop(); Emit("ENDIF"); break;
                case "save":
                    Require(v.GetArrayLength() == 2 && Text(v[1]).IndexOfAny(new[] { '\r', '\n' }) < 0, "save note");
                    Emit("SAVEDATA", new SpSaveDataArgument(new SingleTerm(Number(v[0], 9)), new SingleTerm(Text(v[1])))); break;
                case "load": Emit("LOADDATA", new ExpressionArgument(new SingleTerm(Number(v, 9)))); break;
                case "if": case "if-flag":
                    blocks.Push(new Scope("if") { Arm = index });
                    Emit("IF", new ExpressionArgument(kind == "if" ? PriceComparison(v) : Variable("FLAG", new IOperandTerm[] { new SingleTerm(Number(v, int.MaxValue)) }, false))); break;
                case "else": case "elseif":
                    Require(top?.Kind == "if" && !top.Fallback, "branch");
                    top.Arm = index;
                    if (kind == "else") { top.Fallback = true; Emit("ELSE"); }
                    else Emit("ELSEIF", new ExpressionArgument(PriceComparison(v)));
                    break;
                case "end": Require(blocks.Pop().Kind == "if"); Emit("ENDIF"); break;
                case "select":
                    var selector = Operand(v);
                    blocks.Push(new Scope(kind, selector.IsInteger));
                    Emit("SELECTCASE", new ExpressionArgument(selector)); break;
                case "case": case "default":
                    Require(top?.Kind == "select" && !top.Fallback, "case");
                    top.HasCase = true;
                    top.Arm = index;
                    if (kind == "default") { top.Fallback = true; Emit("CASEELSE"); }
                    else
                    {
                        var tests = Items(v, 4096, 1);
                        if (tests.Length == 1 && NodeType(tests[0]) == "DebugCase")
                        {
                            Require(engineOrder && top.Numeric && !label.IsMethod, "debug case");
                            Typed(tests[0], "DebugCase", "value");
                            long debugKey = tests[0].GetProperty("value").GetInt64();
                            Require(debugKey >= 0, "debug case key");
                            // Preserve the sibling boundary. Outside debug no Int64 can
                            // satisfy IS > Int64.MaxValue, including at the endpoints.
                            var debugArm = Program.DebugMode ? new CaseExpression { LeftTerm = new SingleTerm(debugKey) }
                                : new CaseExpression { CaseType = CaseExpressionType.Is, Operator = Binary(">"),
                                    LeftTerm = new SingleTerm(long.MaxValue) };
                            Emit("CASE", top.BindCases(new[] { debugArm }, engineOrder));
                        }
                        else Emit("CASE", top.BindCases(tests.Select(x => Test(x, top.Numeric)).ToArray(), engineOrder));
                    }
                    break;
                case "end-select": Require(blocks.Pop().Kind == "select"); Emit("ENDSELECT"); break;
                case "for": case "repeat":
                    hasFor |= kind == "for";
                    var counted = Counted(v, kind == "repeat");
                    Require(!blocks.Any(b => b.Counter != null && b.Counter.Identifier == counted.Cnt.Identifier
                        && b.Counter.getEl1forArg == counted.Cnt.getEl1forArg), "nested counter");
                    blocks.Push(new Scope(kind) { Arm = index, Counter = counted.Cnt });
                    Emit(kind.ToUpperInvariant(), counted); break;
                case "while": blocks.Push(new Scope(kind)); Emit("WHILE", new ExpressionArgument(Integer(v))); break;
                case "do": blocks.Push(new Scope(kind)); Emit("DO"); break;
                case "next": case "rend": case "wend": case "loop":
                    Require(blocks.Pop().Kind == (kind switch { "next" => "for", "rend" => "repeat", "wend" => "while", _ => "do" }), "loop pair");
                    if (kind == "loop") Emit("LOOP", new ExpressionArgument(Integer(v)));
                    else Emit(kind.ToUpperInvariant());
                    break;
                case "break": case "continue":
                    var loop = blocks.FirstOrDefault(b => b.Kind is "for" or "repeat" or "while" or "do");
                    Require(loop != null && loop.Kind == Text(v), "loop target");
                    Emit(kind.ToUpperInvariant(), new VoidArgument()); break;
                case "case-point": case "case-goto":
                {
                    // No synthetic loop or dispatch: the host resolves the same
                    // constant dollar label in this procedure at setJumpTo().
                    Require(!label.IsMethod && !label.IsEvent && !writer, "case transfer owner");
                    casePoints ??= new();
                    caseEdges ??= new();
                    Require(casePoints.Count + caseEdges.Count < 256, "case transfer scope");
                    caseIfPaths ??= new();
                    caseIfPaths.Add(index, blocks.Reverse().Where(b => b.Kind == "if").Select(b => b.Arm).ToArray());
                    casePaths ??= new();
                    casePaths.Add(index, blocks.Reverse().Where(b => b.Kind == "select").Select(b => b.Arm).ToArray());
                    string spelling = Id(v);
                    Require(Regex.IsMatch(spelling, @"\A[A-Za-z0-9_\u3040-\u30ff\u3400-\u9fff]+\z"), "case identifier");
                    string keyName = Config.ICVariable ? spelling.ToUpper() : spelling;
                    if (kind == "case-point")
                    {
                        Require(casePoints.Count < 2 && index + 1 < ops.Length && Text(ops[index + 1].GetProperty("kind"))
                            is not ("case-point" or "case" or "end-select" or "else" or "elseif" or "end"), "case landing");
                        casePoints.Add((index, spelling, blocks.Count(b => b.Kind == "select")));
                        var dollar = new GotoLabelLine(pos, keyName) { ParentLabelLine = label };
                        Require(labelDic.AddLabelDollar(dollar), "duplicate case point");
                        last = addLine(dollar, last);
                    }
                    else
                    {
                        caseEdges.Add((index, spelling));
                        Emit("GOTO", new VoidArgument { IsConst = true, ConstStr = keyName });
                    }
                    break;
                }
                case "local-edge":
                {
                    Require(engineOrder && !writer && (!ReferenceMethod(label) || OrderedWriter(label)), "local transfer owner");
                    RememberLocal(index);
                    string spelling = LocalLabelId(v, engineOrder);
                    string keyName = Config.ICVariable ? spelling.ToUpper() : spelling;
                    localEdges ??= new List<(int Pc, string Name)>();
                    Require(localEdges.Count < 100000, "local edge count");
                    localEdges.Add((index, keyName));
                    Emit("GOTO", new VoidArgument { IsConst = true, ConstStr = keyName });
                    break;
                }
                case "local-point":
                {
                    Require(engineOrder && !writer && (!ReferenceMethod(label) || OrderedWriter(label)), "local transfer owner");
                    RememberLocal(index);
                    Require(!blocks.Any(b => b.Kind == "debug-if"), "local point in debug");
                    string spelling = LocalLabelId(v, engineOrder);
                    string keyName = Config.ICVariable ? spelling.ToUpper() : spelling;
                    localPoints ??= new Dictionary<string, int>(StringComparer.Ordinal);
                    Require(localPoints.Count < 100000 && !localPoints.ContainsKey(keyName), "duplicate local point");
                    localPoints.Add(keyName, index);
                    var dollar = new GotoLabelLine(pos, keyName) { ParentLabelLine = label };
                    Require(labelDic.AddLabelDollar(dollar), "duplicate local point");
                    last = addLine(dollar, last);
                    break;
                }
                case "local-retry-point":
                {
                    Require(!label.IsMethod && !label.IsEvent && !writer, "local retry owner");
                    string spelling = LocalLabelId(v);
                    string keyName = Config.ICVariable ? spelling.ToUpper() : spelling;
                    var dollar = new GotoLabelLine(pos, keyName) { ParentLabelLine = label };
                    Require(labelDic.AddLabelDollar(dollar), "duplicate local retry point");
                    last = addLine(dollar, last);
                    break;
                }
                case "local-retry-edge":
                {
                    Require(!label.IsMethod && !label.IsEvent && !writer, "local retry owner");
                    string spelling = LocalLabelId(v);
                    string keyName = Config.ICVariable ? spelling.ToUpper() : spelling;
                    Emit("GOTO", new VoidArgument { IsConst = true, ConstStr = keyName });
                    break;
                }
                case "local-anchor":
                {
                    // Keep an actual logical line and its position. Only forward
                    // can emit a local jump; never mix its targets with this label.
                    string AnchorKind(J x) => Text(x.GetProperty("kind"));
                    int anchorCount = ops.Count(x => AnchorKind(x) == "local-anchor");
                    // A mixed root/arm set must use the same policy even when
                    // its first label precedes the IF. Use real scopes for each
                    // position below; nested DO alone is not an IF arm.
                    bool HasArmAnchor()
                    {
                        int depth = 0;
                        foreach (var entry in ops)
                        {
                            switch (AnchorKind(entry))
                            {
                                case "if": case "if-flag": depth++; break;
                                case "end": depth--; break;
                                case "local-anchor" when depth > 0: return true;
                            }
                        }
                        return false;
                    }
                    Require(anchorCount <= 4, "local label count");
                    if (HasArmAnchor())
                    {
                        Require(ops.Where(x => AnchorKind(x) == "local-anchor").Select(x => LocalLabelId(x.GetProperty("value")))
                                .Distinct(StringComparer.OrdinalIgnoreCase).Count() == anchorCount, "duplicate arm label");
                        Require(top == null ? ++rootAnchors == 1 : blocks.Any(b => b.Kind == "if")
                                && blocks.All(b => b.Kind != "select"), "local label arm");
                        Require(ops.Any(x => (AnchorKind(x) is "break" or "continue")
                                && Text(x.GetProperty("value")) == "do")
                                || anchorCount == 1 && !ops.Any(x => AnchorKind(x) is "do" or "loop" or "break" or "continue"
                                    or "for" or "repeat" or "while"), "structured arm transfer");
                    }
                    else if (anchorCount == 2)
                    {
                        // Only one counter-free retry. No raw branch targets or
                        // original loops can coexist with this anchor pair.
                        var anchorNames = ops.Where(x => AnchorKind(x) == "local-anchor")
                            .Select(x => LocalLabelId(x.GetProperty("value"))).ToArray();
                        int opening = Array.FindIndex(ops, x => AnchorKind(x) == "do");
                        int closing = Array.FindIndex(ops, x => AnchorKind(x) == "loop");
                        Require(!StringComparer.OrdinalIgnoreCase.Equals(anchorNames[0], anchorNames[1])
                                && (top == null || blocks.Count == 1 && top.Kind == "do")
                                && opening > 0 && closing > opening && AnchorKind(ops[opening - 1]) == "local-anchor"
                                && AnchorKind(ops[closing - 1]) == "break" && ops[closing].GetProperty("value").GetInt64() == 1
                                && ops.Select(AnchorKind).Where(k => k is "do" or "continue" or "break" or "loop"
                                    or "for" or "repeat" or "while" or "select")
                                    .SequenceEqual(new[] { "do", "continue", "break", "loop" }), "anchored retry");
                    }
                    else Require(anchorCount == 1 && (top == null || (blocks.Count == 1 && top.Kind == "do"
                            && ops.Count(x => AnchorKind(x) == "do") == 1
                            && ops.Any(x => AnchorKind(x) == "continue" && Text(x.GetProperty("value")) == "do")
                            && Enumerable.Range(index + 1, ops.Length - index - 1).Any(i => AnchorKind(ops[i]) == "loop"
                                && ops[i].GetProperty("value").ValueKind == JsonValueKind.Number
                                && ops[i].GetProperty("value").GetInt64() == 1 && AnchorKind(ops[i - 1]) == "break"))),
                            "single local label");
                    Require(!label.IsMethod && !writer && ops.Length > 1
                            && !ops.Any(x => {
                                string k = Text(x.GetProperty("kind"));
                                return k == "forward" || k == "local-goto"
                                    || k == "local-point" || k == "local-edge"
                                    || (k.StartsWith("try", StringComparison.Ordinal) && !SafeTryKind(k))
                                    || k.StartsWith("debug-", StringComparison.Ordinal)
                                    || (k.StartsWith("restart-", StringComparison.Ordinal) && k != "restart-procedure");
                            }), "isolated local label");
                    var localAnchor = new GotoLabelLine(pos, LocalLabelId(v)) { ParentLabelLine = label };
                    Require(labelDic.AddLabelDollar(localAnchor), "duplicate local label");
                    last = addLine(localAnchor, last);
                    break;
                }
                case "forward":
                    Require(!label.IsMethod && !forbidForward, "forward source");
                    int target = Number(v, ops.Length - 1, index + 1);
                    pending ??= new Dictionary<int, int?>();
                    // -1 denotes the root; null denotes multiple distinct incoming arms.
                    int arm = top?.Arm ?? -1;
                    if (!pending.TryAdd(target, arm) && pending[target] != arm) pending[target] = null;
                    Emit("GOTO", new VoidArgument { IsConst = true, ConstStr = Anchor(target) }); break;
                case "call": case "jump": case "trycall": case "tryjump":
                    Emit(kind.ToUpperInvariant(), BindCall(v, exact, kind, engineOrder)); break;
                case "call-form-method": Emit("CALLFORMF", FormMethod(v)); break;
                case "call-method":
                    var (method, actuals) = Bind(v, v.GetProperty("type").ValueEquals("Method") ? EraType.Integer : EraType.String,
                        directCallF: true);
                    Emit("CALLF", new SpCallFArgment(new SingleTerm(method.LabelName), Array.Empty<IOperandTerm>(), actuals)
                        { IsConst = true, ConstStr = method.LabelName }); break;
                case "call-form": case "call-form-args": case "call-compound-args":
                    Emit("CALLFORM", FormCall(v, kind, engineOrder)); break;
                case "try-form": case "try-form-args":
                    Emit("TRYCALLFORM", FormCall(v, kind, engineOrder)); break;
                case "try-catch-form": case "try-catch-form-args":
                case "try-catch-jump-form": case "try-catch-jump-form-args":
                    blocks.Push(new Scope("try-catch-form"));
                    Emit(kind is "try-catch-jump-form" or "try-catch-jump-form-args" ? "TRYCJUMPFORM" : "TRYCCALLFORM",
                         FormCall(v, kind, engineOrder)); break;
                case "catch":
                    Require(Nil(v) && top?.Kind == "try-catch-form" && !top.Fallback, "catch pair");
                    top.Fallback = true; Emit("CATCH"); break;
                case "end-catch":
                    Require(Nil(v) && top?.Kind == "try-catch-form" && top.Fallback, "missing catch");
                    blocks.Pop(); Emit("ENDCATCH"); break;
                case "throw": Emit("THROW", new ExpressionArgument(Form(v))); break;
                case "return":
                {
                    var returnedValue = NodeType(v) == "Method"
                        ? BindOperand(v, returnRoot: false, directReturn: true) : Integer(v);
                    Require(returnedValue.IsInteger, "integer required");
                    Emit("RETURN", new ExpressionArrayArgument(new List<IOperandTerm> { returnedValue })); break;
                }
                case "return-values":
                    var returned = Items(v, 256, 2);
                    // SetResultX otherwise silently truncates. Native RETURN evaluates the entire list first.
                    Require(returned.Length <= GlobalStatic.VariableData.DataIntegerArray[
                        (int)(VariableCode.RESULT & VariableCode.__LOWERCASE__)].Length, "RESULT capacity");
                    Emit("RETURN", new ExpressionArrayArgument(returned.Select(Integer).ToList())); break;
                case "restart-procedure": case "restart-text-method":
                    // Never reclassify a system label. The host resumes this exact
                    // ParentLabelLine; neither the caller nor its budget is reset.
                    bool numbered = Regex.IsMatch(label.LabelName, @"\A(?:COM|COM_ABLE|ABLUP)[0-9]+\z",
                        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
                    if (engineOrder && kind == "restart-procedure")
                    {
                        Require(yielded || !ReferenceMethod(label) && (!numbered || blocks.Any(b => b.Kind == "if"))
                                && !blocks.Any(b => b.Kind is "for" or "repeat" or "while" or "do"), "restart without input");
                        Require(Nil(v) && !label.IsMethod && !label.IsEvent && (!ReferenceMethod(label) || OrderedWriter(label))
                                && (numbered ? label.IsSystem && label.Arg.Length == 0 : !label.IsSystem)
                                && blocks.All(b => b.Kind is "if" or "for" or "repeat" or "while" or "do"
                                    || b is { Kind: "select", HasCase: true }), "ordered restart context");
                        extendedRestart = true;
                        Emit("RESTART"); break;
                    }
                    if (numbered)
                    {
                        Require(label.IsSystem && kind == "restart-procedure" && Nil(v) && label.Arg.Length == 0
                                && blocks.Count > 0 && blocks.All(b => b.Kind == "if"), "numbered restart");
                        // One scan per unit, including closed loops and later edges.
                        if (!extendedRestart)
                            Require(!ops.Any(o => Text(o.GetProperty("kind")) is "for" or "repeat" or "while" or "do"
                                    or "forward" or "local-anchor" or "case-point" or "case-goto" or "debug-sif"
                                    or "local-point" or "local-edge"),
                                    "numbered restart scope");
                    }
                    Require(!label.IsEvent && (!label.IsSystem || numbered) && !ReferenceMethod(label)
                            && (kind == "restart-procedure" ? !label.IsMethod
                                : label.IsMethod && label.MethodType == EraType.String)
                            && blocks.All(b => b.Kind == "if" || b is { Kind: "select", HasCase: true }), "restart context");
                    extendedRestart = true;
                    Emit("RESTART"); break;
                case "restart-method":
                    Require(label.IsMethod && label.MethodType == EraType.Integer && blocks.All(b => b.Kind == "if"),
                            "restart context");
                    // Native RESTART jumps to the parent label without pushing a frame or resetting the line budget.
                    Emit("RESTART"); break;
                case "return-method": case "return-text-method":
                    var result = BindOperand(v, returnRoot: kind == "return-method");
                    Require(label.IsMethod && label.MethodType == (kind == "return-method" ? EraType.Integer : EraType.String)
                            && result.GetEraType() == label.MethodType, "method result");
                    Emit("RETURNF", new ExpressionArgument(result)); break;
                case "fallthrough": Require(!label.IsMethod && ops.Length == 1 && v.GetInt64() == 0); break;
                case "times":
                    var times = Items(v, 2, 2);
                    string factor = Text(times[1]);
                    double multiplier;
                    if (Regex.IsMatch(factor, @"\A-?(?:0|[1-9][0-9]{0,14})\.[0-9]{1,15}\z"))
                    {
                        multiplier = double.Parse(factor, NumberStyles.Float, CultureInfo.InvariantCulture);
                    }
                    else
                    {
                        Require(Regex.IsMatch(factor, @"\A(?:0|[1-9][0-9]{0,14})\z")
                                && times[0].ValueKind == JsonValueKind.Object
                                && times[0].GetProperty("type").ValueEquals("Slot")
                                && (engineOrder && AllowedIndex(times[0]) || times[0].GetProperty("bank").ValueEquals("LOCAL")
                                && Items(times[0].GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number),
                                "times factor");
                        multiplier = long.Parse(factor, NumberStyles.None, CultureInfo.InvariantCulture);
                    }
                    // Match LiteralFloatWord conversion only. The host owns multiplication, truncation and overflow.
                    Emit("TIMES", new SpTimesArgument(Slot(times[0], write: true), new SingleTerm(multiplier))); break;
                case "power":
                    var power = Items(v, 3, 3);
                    Emit("POWER", new SpPowerArgument(Slot(power[0], write: true), Integer(power[1]), Integer(power[2]))); break;
                case "text-store" when writer:
                case "string-store" when writer:
                {
                    // WriterExtent sealed both axes. Resolve the actual token for each
                    // cell, leaving reads live until SET executes (including aliases).
                    VariableTerm WriterCell(J rawCell)
                    {
                        var term = Slot(rawCell);
                        Require(term.IsString && term.Identifier.IsReference
                                && label.Arg.Any(p => p.Identifier == term.Identifier), "text writer identity");
                        return term;
                    }
                    var cell = WriterCell(v.GetProperty("dest"));
                    J rawValue = v.GetProperty("value");
                    // WriterExtent has already checked every fragment. NativeFormat reads
                    // each slot in order before SET mutates even an aliased destination.
                    IOperandTerm live = kind == "string-store" ? WriterCell(rawValue) : Form(rawValue);
                    Emit("SET", new SpSetArgument(cell, live));
                    break;
                }
                case "store" when writer:
                {
                    // WriterExtent verified the destination and exact literal axis. Keep
                    // the general Slot write gate closed; use the bound REF token itself.
                    var cell = Slot(v.GetProperty("dest"));
                    Require(cell.Identifier == label.Arg[0].Identifier, "writer identity");
                    string update = Text(v.GetProperty("operator"));
                    J rhs = v.GetProperty("value");
                    Emit("SET", update == "=" ? new SpSetArgument(cell, Integer(rhs))
                        : new SpSetArgument(cell, null) { IsConst = true, AddConst = true,
                            ConstInt = update == "+=" ? rhs.GetInt64() : -rhs.GetInt64() });
                    break;
                }
                case "store" when removalLeaf && index > 0 && ops[index - 1].GetProperty("kind").ValueEquals("remove-array"):
                    // Only the verified adjacent count[0] -= 1 writes through a REF.
                    // A failed removal never executes this instruction.
                    Emit("SET", new SpSetArgument(label.Arg[2], null) { IsConst = true, AddConst = true, ConstInt = -1 }); break;
                case "store": Emit("SET", Store(v)); break;
                case "indexed-store": Emit("SET", IndexedStore(v)); break;
                case "character-update":
                    var (updateInstruction, updateArgument) = CharacterUpdate(v);
                    EmitBound(updateInstruction, updateArgument); break;
                case "text-store": case "string-store": case "append-text":
                    var (textInstruction, textArgument) = TextStore(v, kind);
                    EmitBound(textInstruction, textArgument); break;
                case "swap-int": case "swap-text":
                {
                    var cells = Items(v, 2, 2);
                    bool strings = kind == "swap-text";
                    var firstCell = Slot(cells[0], write: !strings, textDestination: strings);
                    var secondCell = Slot(cells[1], write: !strings, textDestination: strings);
                    Emit("SWAP", new SpSwapVarArgument(firstCell, secondCell));
                    break;
                }
                case "replace-result":
                {
                    // The METHOD instruction writes RESULTS:0 only after GetStrValue succeeds.
                    // Keep the three operands live: an invalid pattern precedes the third read.
                    Typed(v, "Builtin", "name", "args");
                    Require(v.GetProperty("name").ValueEquals("REPLACE") && nativeBuiltins.Contains("REPLACE"), "replace builtin");
                    var projection = GlobalStatic.IdentifierDictionary.GetFunctionIdentifier("REPLACE");
                    var operands = Items(v.GetProperty("args"), 3, 3).Select(Operand).ToArray();
                    Require(projection?.Method != null && operands.All(a => a.IsString)
                            && projection.Method.CheckArgumentType(projection.Name, operands) == null, "replace arguments");
                    var term = new MinorShift.Emuera.GameData.Function.FunctionMethodTerm(projection.Method, operands);
                    Require(term.IsString, "replace result");
                    EmitBound(projection, new MethodArgument(term)); break;
                }
                case "split-text": Emit("SPLIT", SplitText(v)); break;
                case "copy-array": Emit("ARRAYCOPY", CopyArray(v)); break;
                case "integer-list-store":
                {
                    var pair = Items(v, 2, 2);
                    Typed(pair[0], "Slot", "bank", "indices");
                    string storeBank = Id(pair[0].GetProperty("bank"));
                    var axes = Items(pair[0].GetProperty("indices"), 3, 1);
                    int startColumn = Number(axes[^1], int.MaxValue);
                    var destCell = Slot(pair[0], write: true);
                    var tokenList = destCell.Identifier;
                    bool hostList = engineOrder && axes.Length == 1 && tokenList.IsArray1D
                        && tokenList.Code is VariableCode.LOCAL or VariableCode.RESULT;
                    Require(tokenList is { IsInteger: true, IsCharacterData: false, IsReference: false,
                                IsConst: false, IsCalc: false, IsForbid: false }
                            && (hostList || startColumn == 0 && tokenList is UserDefinedVariableToken
                                && (tokenList.IsArray1D && (tokenList.IsPrivate || sharedNames.Contains(storeBank))
                                    || engineOrder && sharedNames.Contains(storeBank)
                                        && (tokenList.IsArray2D && axes.Length == 2 || tokenList.IsArray3D && axes.Length == 3))),
                            "integer list destination");
                    var valuesJson = Items(pair[1], 65536, 2);
                    int rowCapacity = tokenList.IsArray1D ? tokenList.GetLength() : tokenList.GetLength(axes.Length - 1);
                    Require(startColumn <= rowCapacity - valuesJson.Length, "integer list capacity");
                    var terms = new IOperandTerm[valuesJson.Length];
                    var numbers = new long[valuesJson.Length];
                    bool fixedList = true;
                    for (int i = 0; i < valuesJson.Length; ++i)
                    {
                        J sourceItem = valuesJson[i];
                        if (sourceItem.ValueKind == JsonValueKind.Number)
                        {
                            numbers[i] = sourceItem.GetInt64();
                            terms[i] = new SingleTerm(numbers[i]);
                            continue;
                        }
                        Require(engineOrder && AllowedIndex(sourceItem) && (NodeType(sourceItem) == "Slot"
                            || NodeType(sourceItem) == "Builtin" && (Text(sourceItem.GetProperty("name")) is "GETDEFCOLOR" or "TOINT")
                            || NodeType(sourceItem) == "Expr" && Text(sourceItem.GetProperty("op")) is ("-" or "*")
                                && sourceItem.GetProperty("args").GetArrayLength() == 2),
                            "integer list value");
                        terms[i] = Integer(sourceItem);
                        fixedList = false;
                    }
                    Emit("SET", new SpSetArrayArgument(destCell, terms, numbers) { IsConst = fixedList });
                    break;
                }
                case "text-list-store":
                {
                    var pair = Items(v, 2, 2);
                    Typed(pair[0], "Slot", "bank", "indices");
                    string storeBank = Id(pair[0].GetProperty("bank"));
                    var literalsJson = Items(pair[1], 65536, 2);
                    var destCell = Slot(pair[0], textDestination: true);
                    bool localText = storeBank == "LOCALS";
                    bool matrixText = engineOrder && sharedNames.Contains(storeBank) && destCell.Identifier.IsArray2D;
                    Require(destCell.Identifier is { IsString: true, IsCharacterData: false, IsConst: false,
                                IsCalc: false, IsReference: false, IsForbid: false }
                            && (matrixText || !sharedNames.Contains(storeBank) && destCell.Identifier.IsArray1D
                                && (localText || destCell.Identifier is UserDefinedVariableToken { IsPrivate: true })),
                            "text list destination");
                    int dimensions = matrixText ? 2 : 1;
                    var textAxes = Items(pair[0].GetProperty("indices"), dimensions, dimensions);
                    if (matrixText)
                    {
                        Number(textAxes[0], destCell.Identifier.GetLength(0) - 1);
                        Require(literalsJson.All(t => t.ValueKind == JsonValueKind.String)
                                && textAxes[1].ValueKind == JsonValueKind.Number, "text matrix row");
                    }
                    long capacity = matrixText ? destCell.Identifier.GetLength(1) : destCell.Identifier.GetLength();
                    Require(literalsJson.Length <= capacity, "text list capacity");
                    J rawAxis = textAxes[^1];
                    if (rawAxis.ValueKind == JsonValueKind.Number)
                    {
                        long start = Number(rawAxis, int.MaxValue);
                        Require(start + literalsJson.Length <= capacity, "text list range");
                    }
                    else
                    {
                        Typed(rawAxis, "Index", "value");
                        J inner = rawAxis.GetProperty("value");
                        Typed(inner, "Slot", "bank", "indices");
                        J innerAxis = Items(inner.GetProperty("indices"), 1, 1)[0];
                        Require(innerAxis.ValueKind == JsonValueKind.Number && innerAxis.GetInt32() == 0,
                                "text list index");
                        string indexBank = Id(inner.GetProperty("bank"));
                        var indexCell = Slot(inner);
                        Require(indexCell.Identifier is UserDefinedVariableToken {
                                    IsPrivate: true, IsArray1D: true, IsInteger: true,
                                    IsReference: false, IsConst: false, IsCalc: false, IsForbid: false }
                                && indexCell.Identifier.GetLength() == 1,
                                "text list index cell");
                        Require(top != null && top.Kind == "if" && top.Arm == index - 1 && index > 0
                                && Text(ops[index - 1].GetProperty("kind")) == "if",
                                "text list guard");
                        J condition = ops[index - 1].GetProperty("value");
                        J comparison = condition;
                        if (condition.ValueKind == JsonValueKind.Object
                                && condition.GetProperty("type").ValueEquals("Expr")
                                && condition.GetProperty("op").ValueEquals("&&"))
                        {
                            var both = Items(condition.GetProperty("args"), 2, 2);
                            comparison = both[1];
                        }
                        Require(comparison.ValueKind == JsonValueKind.Object
                                && comparison.GetProperty("type").ValueEquals("Expr"), "text list guard comparison");
                        string cmp = Text(comparison.GetProperty("op"));
                        bool forwardCmp = cmp is "<=" or "<";
                        Require(forwardCmp || cmp is ">=" or ">", "text list guard comparison");
                        var operands = Items(comparison.GetProperty("args"), 2, 2);
                        J slotSide = forwardCmp ? operands[0] : operands[1];
                        J boundSide = forwardCmp ? operands[1] : operands[0];
                        Require(slotSide.ValueKind == JsonValueKind.Object
                                && slotSide.GetProperty("type").ValueEquals("Slot")
                                && Id(slotSide.GetProperty("bank")) == indexBank, "text list guard index");
                        J guardAxis = Items(slotSide.GetProperty("indices"), 1, 1)[0];
                        Require(guardAxis.ValueKind == JsonValueKind.Number && guardAxis.GetInt32() == 0,
                                "text list guard index");
                        Require(boundSide.ValueKind == JsonValueKind.Number, "text list guard bound");
                        long boundValue = Number(boundSide, int.MaxValue);
                        if (cmp is "<" or ">") --boundValue;
                        Require(boundValue >= 0 && boundValue <= capacity - literalsJson.Length,
                                "text list guard range");
                    }
                    var terms = new IOperandTerm[literalsJson.Length];
                    var literals = new string[literalsJson.Length];
                    bool allConst = true;
                    for (int i = 0; i < literalsJson.Length; ++i)
                    {
                        J item = literalsJson[i];
                        if (item.ValueKind == JsonValueKind.String)
                        {
                            literals[i] = Text(item);
                            terms[i] = new SingleTerm(literals[i]);
                        }
                        else
                        {
                            allConst = false;
                            Require(rawAxis.ValueKind == JsonValueKind.Number, "fixed template list axis");
                            IOperandTerm term;
                            if (engineOrder && localText && NodeType(item) == "Builtin")
                            {
                                Require(item.GetProperty("name").ValueEquals("TOSTR") && AllowedIndex(item), "text list conversion");
                                term = Operand(item);
                            }
                            else
                            {
                                Typed(item, "Format", "fragments");
                                term = Form(item);
                            }
                            Require(term.IsString, "text list value");
                            terms[i] = term;
                        }
                    }
                    Emit("SET", new SpSetArrayArgument(destCell, terms, literals) { IsConst = allConst });
                    break;
                }
                case "sort-vectors":
                {
                    Require(engineOrder, "ordered multi-sort");
                    var names = Items(v, 2, 2);
                    var heads = new IOperandTerm[2];
                    for (int i = 0; i < heads.Length; i++)
                    {
                        var vectorHead = ArrayHead(Id(names[i]), write: true, declaredOnly: true);
                        Require(vectorHead.Identifier is { IsArray1D: true, IsReference: false, IsForbid: false }
                                && (vectorHead.IsInteger || i == 1 && vectorHead.IsString), "multi-sort vector");
                        heads[i] = vectorHead;
                    }
                    // The native method computes one permutation and applies it in operand order.
                    Emit("ARRAYMSORT", MethodInstruction("ARRAYMSORT", heads, EraType.Integer)); break;
                }
                case "array-sort":
                {
                    var sort = Items(v, 4, 4);
                    Typed(sort[0], "Slot", "bank", "indices");
                    var axis = Items(sort[0].GetProperty("indices"), 1, 1)[0];
                    Require(axis.ValueKind == JsonValueKind.Number && axis.GetInt32() == 0, "array sort head");
                    string order = Text(sort[1]);
                    Require(order is "FORWARD" or "BACK", "array sort order");
                    var sortHead = Slot(sort[0]);
                    Require(sortHead.Identifier is { IsArray1D: true, IsCharacterData: false,
                                IsReference: false, IsConst: false, IsCalc: false, IsForbid: false },
                            "array sort target");
                    var sortStart = Integer(sort[2]);
                    IOperandTerm sortCount = Nil(sort[3]) ? null : Integer(sort[3]);
                    Emit("ARRAYSORT", new SpArraySortArgument(sortHead,
                        order == "BACK" ? SortOrder.DESENDING : SortOrder.ASCENDING,
                        sortStart, sortCount));
                    break;
                }
                case "clear-array":
                    var array = ArrayHead(Id(v), true, declaredOnly: true);
                    Emit("VARSET", new SpVarSetArgument(array, array.IsString ? new SingleTerm("") : new SingleTerm(0), null, null)); break;
                case "clear-text":
                    string local = Text(v);
                    Require(local is "LOCALS" or "ARGS", "clear bank");
                    var column = Variable(local, new IOperandTerm[] { new SingleTerm(0) }, false);
                    Require(column.Identifier is { IsString: true, IsArray1D: true, IsLocal: true, IsConst: false, IsCalc: false }, "clear column");
                    Emit("VARSET", new SpVarSetArgument(column, new SingleTerm(""), null, null)); break;
                case "remove-array":
                    Typed(v, "RemoveArray", "bank", "start", "count");
                    var head = removalLeaf ? label.Arg[0] : ArrayHead(Id(v.GetProperty("bank")), true);
                    Require(head.Identifier.IsArray1D, "remove dimension");
                    Emit("ARRAYREMOVE", new SpArrayControlArgument(head, Integer(v.GetProperty("start")), Integer(v.GetProperty("count")))); break;
                case "fill-row":
                {
                    Typed(v, "RowFill", "dest", "value", "start", "end");
                    var rowValue = Operand(v.GetProperty("value"));
                    var rowDest = Slot(v.GetProperty("dest"), write: rowValue.IsInteger, textDestination: rowValue.IsString);
                    var axes = Items(v.GetProperty("dest").GetProperty("indices"), 2, 1);
                    bool characterRow = rowDest.Identifier is { IsCharacterData: true, IsArray1D: true }
                        && axes.Length == 2 && axes[1].ValueKind == JsonValueKind.Number
                        && Number(axes[1], rowDest.Identifier.GetLength() - 1) >= 0;
                    bool scalarVector = rowDest.Identifier is { IsCharacterData: false, IsArray1D: true,
                            IsReference: false, IsConst: false, IsCalc: false, IsForbid: false }
                        && (rowDest.Identifier.IsInteger || orderedWriters != null && rowDest.Identifier.IsString)
                        && axes.Length == 1 && axes[0].ValueKind == JsonValueKind.Number
                        && axes[0].GetInt32() == 0;
                    if (rowDest.Identifier is UserDefinedVariableToken { IsArray2D: true, IsInteger: true,
                            IsStatic: true, IsPrivate: false, IsCharacterData: false } && axes.Length == 2)
                    {
                        Require(rowValue is SingleTerm { IsInteger: true, Int: 0 } && Nil(v.GetProperty("start"))
                                && Nil(v.GetProperty("end")), "matrix clear");
                        Emit("VARSET", new SpVarSetArgument(rowDest, rowValue, null, null));
                        break;
                    }
                    Require(characterRow || scalarVector, "row target");
                    Require(rowDest.GetEraType() == rowValue.GetEraType(), "row type");
                    J rowStart = v.GetProperty("start"), rowEnd = v.GetProperty("end");
                    if (characterRow) Require(!Nil(rowStart) || Nil(rowEnd), "row range");
                    else
                    {
                        int capacity = rowDest.Identifier.GetLength();
                        bool declared = sharedNames.Contains(Id(v.GetProperty("dest").GetProperty("bank")));
                        Require(capacity > 0 && AllowedIndex(v.GetProperty("value"))
                                && (declared || rowDest.Identifier.Code == VariableCode.TFLAG
                                    || orderedWriters != null && (rowDest.Identifier.IsPrivate
                                        || rowDest.Identifier.Code is VariableCode.FLAG or VariableCode.RESULT or VariableCode.ITEM)),
                                "row target");
                        if (orderedWriters != null && rowDest.IsString)
                        {
                            Require(AllowedIndex(rowStart) && AllowedIndex(rowEnd), "text range");
                            if (rowStart.ValueKind == JsonValueKind.Number) Number(rowStart, capacity);
                            if (rowEnd.ValueKind == JsonValueKind.Number) Number(rowEnd, capacity);
                        }
                        if (rowDest.IsInteger || (rowStart.ValueKind == JsonValueKind.Number && rowEnd.ValueKind == JsonValueKind.Number))
                        {
                            int lo = Number(rowStart, capacity), hi = Number(rowEnd, capacity);
                            Require(lo < hi && hi - lo <= 100000, "row range");
                        }
                    }
                    Emit("VARSET", new SpVarSetArgument(rowDest, rowValue, Nil(rowStart) ? null : Integer(rowStart),
                            Nil(rowEnd) ? null : Integer(rowEnd)));
                    break;
                }
                case "array-shift":
                {
                    var shiftArgs = Items(v, orderedWriters != null ? 4 : 3, 3);
                    var shiftFill = Operand(shiftArgs[2]);
                    bool shiftText = shiftFill.IsString;
                    Require(!shiftText || orderedWriters != null, "text array shift");
                    var shiftHead = Slot(shiftArgs[0], write: !shiftText, textDestination: shiftText);
                    Require(shiftHead.Identifier is { IsArray1D: true, IsCharacterData: false, IsReference: false,
                                IsForbid: false, IsConst: false, IsCalc: false }
                            && shiftHead.GetEraType() == shiftFill.GetEraType()
                            && Items(shiftArgs[0].GetProperty("indices"), 1, 1)[0] is { ValueKind: JsonValueKind.Number } headIndex
                            && headIndex.GetInt32() == 0, "array shift target");
                    int shiftCount = (int)Number(shiftArgs[1], int.MaxValue, int.MinValue);
                    if (shiftText) Require(AllowedIndex(shiftArgs[2]), "array shift fill");
                    else StableIntegerShape(shiftArgs[2]);
                    IOperandTerm shiftStart = new SingleTerm(0);
                    if (shiftArgs.Length == 4)
                    {
                        StableIntegerShape(shiftArgs[3]);
                        shiftStart = Integer(shiftArgs[3]);
                    }
                    Emit("ARRAYSHIFT", new SpArrayShiftArgument(shiftHead, new SingleTerm(shiftCount), shiftFill,
                        shiftStart, null));
                    break;
                }
                case "add-character":
                {
                    if (engineOrder && v.ValueKind == JsonValueKind.Number)
                    {
                        Emit("ADDCHARA", new ExpressionArrayArgument(new List<IOperandTerm> { new SingleTerm(Number(v, int.MaxValue)) }));
                        break;
                    }
                    Require(v.ValueKind == JsonValueKind.Object && v.GetProperty("type").ValueEquals("Slot"), "add character");
                    var characterId = Slot(v);
                    Require(characterId.IsInteger && characterId is VariableTerm { Identifier.IsReference: false }
                            && AllowedIndex(v), "add character");
                    Emit("ADDCHARA", new ExpressionArrayArgument(new List<IOperandTerm> { characterId }));
                    break;
                }
                case "delete-character":
                {
                    if (engineOrder && NodeType(v) == "Expr")
                    {
                        var removalArgs = Items(v.GetProperty("args"), 2, 2);
                        Require(v.GetProperty("op").ValueEquals("-") && NodeType(removalArgs[0]) == "Slot"
                                && removalArgs[0].GetProperty("bank").ValueEquals("CHARANUM")
                                && removalArgs[0].GetProperty("indices").GetArrayLength() == 0 && Number(removalArgs[1], 1) == 1,
                            "last character");
                        Emit("DELCHARA", new ExpressionArrayArgument(new List<IOperandTerm> { Integer(v) }));
                        break;
                    }
                    Require(v.ValueKind == JsonValueKind.Object && v.GetProperty("type").ValueEquals("Slot"), "delete character");
                    var characterId = Slot(v);
                    Require(characterId.IsInteger && AllowedIndex(v), "delete character");
                    Emit("DELCHARA", new ExpressionArrayArgument(new List<IOperandTerm> { characterId }));
                    break;
                }
                case "fill":
                    Typed(v, "Fill", "bank", "value");
                    var bank = ArrayHead(Id(v.GetProperty("bank")), true);
                    var fill = Operand(v.GetProperty("value"));
                    Require(bank.Identifier.IsArray1D && bank.GetEraType() == fill.GetEraType(), "fill target");
                    Emit("VARSET", new SpVarSetArgument(bank, fill, null, null)); break;
                case "setbit": case "clearbit": case "invertbit":
                    Typed(v, "BitWrite", "dest", "bits");
                    // SETBIT_Instruction reads and range-checks each position after the preceding write.
                    IOperandTerm BitPosition(J bit)
                    {
                        if (bit.ValueKind == JsonValueKind.Number) return new SingleTerm(Number(bit, 63));
                        if (engineOrder && NodeType(bit) == "Draw")
                        {
                            Require(!Config.CompatiRAND && Nil(bit.GetProperty("modulo")), "bit draw policy");
                            Number(bit.GetProperty("bound"), 64, 1);
                            return Integer(bit);
                        }
                        if (bit.ValueKind == JsonValueKind.Object
                                && bit.GetProperty("type").ValueEquals("Expr"))
                        {
                            Typed(bit, "Expr", "op", "args");
                            string bitOp = Text(bit.GetProperty("op"));
                            Require(bitOp == "%" || engineOrder && bitOp == "-", "bit position");
                            var args = Items(bit.GetProperty("args"), 2, 2);
                            Require(args[0].ValueKind == JsonValueKind.Object
                                    && args[0].GetProperty("type").ValueEquals("Slot")
                                    && AllowedIndex(args[0])
                                    && args[1].ValueKind == JsonValueKind.Number
                                    && args[1].GetInt32() >= 1 && args[1].GetInt32() <= (bitOp == "%" ? 64 : 63), "bit offset");
                            return Integer(bit);
                        }
                        var position = Slot(bit);
                        Require(position.IsInteger && AllowedIndex(bit), "bit position");
                        return position;
                    }
                    Emit(kind.ToUpperInvariant(), new BitArgument(Slot(v.GetProperty("dest"), true),
                        Items(v.GetProperty("bits"), 64, 1).Select(BitPosition).ToArray())); break;
                case "foreground":
                    Emit("SETCOLOR", new SpColorArgument(engineOrder && v.ValueKind == JsonValueKind.Object
                        && v.GetProperty("type").ValueEquals("Expr") ? Integer(v) : ColorValue(v, foreground: !label.IsMethod))); break;
                case "background": Emit("SETBGCOLOR", new SpColorArgument(ColorValue(v))); break;
                case "reset-background": Emit("RESETBGCOLOR"); break;
                case "reset-foreground": Emit("RESETCOLOR"); break;
                case "add-bold": Emit("FONTBOLD"); break;
                case "add-italic": Emit("FONTITALIC"); break;
                case "font-style":
                    Emit("FONTSTYLE", new ExpressionArgument(engineOrder && v.ValueKind == JsonValueKind.Object
                        && v.GetProperty("type").ValueEquals("Builtin") && v.GetProperty("name").ValueEquals("TOINT")
                        ? Integer(v) : StyleValue(v, 15))); break;
                case "clear-lines": Emit("CLEARLINE", new ExpressionArgument(Integer(v))); break;
                case "separator-line": Emit("DRAWLINE"); break;
                case "custom-bar": Emit("DRAWLINEFORM", new ExpressionArgument(Form(v))); break;
                default: throw Reject("unknown or unsupported operation");
            }
        }
        Require(blocks.Count == 0, "unterminated block");
        if (localPoints != null || localEdges != null)
        {
            Require(localPoints is { Count: > 0 }, "native local structure");
            if (localEdges != null)
                foreach (var edge in localEdges)
                {
                    Require(localPoints.TryGetValue(edge.Name, out int to), "native local target");
                    var source = localScopes[edge.Pc];
                    var dest = localScopes[to];
                    bool descend = dest.Loops.Length > source.Loops.Length
                        && dest.Loops.Take(source.Loops.Length).SequenceEqual(source.Loops)
                        && dest.Loops.Skip(source.Loops.Length).All(loop => loop.Kind == "do");
                    Require((descend || source.Loops.Take(dest.Loops.Length).SequenceEqual(dest.Loops))
                            && source.Handlers.SequenceEqual(dest.Handlers), "native local scope");
                }
            Require(!ops.Any(x =>
            {
                string k = Text(x.GetProperty("kind"));
                return k is "forward" or "local-anchor" or "case-point" or "case-goto"
                    or "local-retry-point" or "local-retry-edge" or "local-label" or "local-goto"
                    or "placeholder" or "fallthrough"
                    || k.StartsWith("try", StringComparison.Ordinal) && !SafeTryKind(k)
                    && k is not ("try-catch-form" or "try-catch-form-args" or "try-catch-jump-form" or "try-catch-jump-form-args")
                    || k.StartsWith("debug-", StringComparison.Ordinal)
                       && k is not ("debug-if" or "debug-end" or "debug-format" or "debug-format-line")
                    || k.StartsWith("restart-", StringComparison.Ordinal) && k != "restart-procedure";
            }), "native local mixed");
        }
        if (caseIfPaths != null)
        {
            Require(casePoints.Count == 2 && caseEdges.Count >= 2 && !ops.Any(x => {
                string k = Text(x.GetProperty("kind"));
                return k is "for" or "next" or "repeat" or "rend" or "while" or "wend" or "do" or "loop"
                    or "break" or "continue" or "forward" or "local-anchor" or "default" or "catch" or "end-catch"
                    or "placeholder" or "fallthrough" or "local-point" or "local-edge" || k.StartsWith("try", StringComparison.Ordinal)
                    || k.StartsWith("debug-", StringComparison.Ordinal) || k.StartsWith("restart-", StringComparison.Ordinal);
            }), "case transfer boundary");
            var innerPoint = casePoints[0];
            var outerPoint = casePoints[1];
            Require(!StringComparer.OrdinalIgnoreCase.Equals(innerPoint.Name, outerPoint.Name), "case names");
            bool mixedCrossing = innerPoint.Depth > outerPoint.Depth && caseEdges[0].Pc < innerPoint.Pc
                && outerPoint.Pc < caseEdges[^1].Pc
                && caseEdges.All(e => e.Name == (e.Pc < outerPoint.Pc ? outerPoint.Name : innerPoint.Name));
            if (!mixedCrossing)
            {
                Require(caseEdges[^1].Pc < innerPoint.Pc || outerPoint.Pc < caseEdges[0].Pc, "case direction");
                bool seenFirst = false, crossed = false;
                foreach (var edge in caseEdges)
                {
                    bool first = edge.Name == innerPoint.Name;
                    Require(first || edge.Name == outerPoint.Name, "case target");
                    seenFirst |= first;
                    crossed |= seenFirst && !first;
                    int[] destPath = casePaths[first ? innerPoint.Pc : outerPoint.Pc];
                    Require(casePaths[edge.Pc].Take(destPath.Length).SequenceEqual(destPath), "case arm entry");
                }
                Require(crossed, "case crossing");
            }
            // Resolve against the same two exact names as the direction proof.
            // Never enter another IF arm, including on a mixed SELECT retry.
            foreach (var edge in caseEdges)
            {
                int landing = edge.Name == innerPoint.Name ? innerPoint.Pc : outerPoint.Pc;
                int[] fromIf = caseIfPaths[edge.Pc], toIf = caseIfPaths[landing];
                Require((edge.Pc < landing || fromIf.Length == toIf.Length)
                    && fromIf.Take(toIf.Length).SequenceEqual(toIf), "case IF arm entry");
            }
        }
        // Ordered procedures restart via their native parent, not a fresh call.
        if (engineOrder && (extendedRestart && !label.IsMethod || localEdges != null))
        {
            // Reject cycles consisting solely of transfer instructions, without
            // evaluating any branch selector, input, or loop operand at load time.
            var hops = new Dictionary<int, int>();
            if (localPoints != null) foreach (int pc in localPoints.Values) hops.Add(pc, pc + 1);
            if (localEdges != null) foreach (var e in localEdges) hops.Add(e.Pc, localPoints[e.Name]);
            if (extendedRestart)
                for (int pc = 0; pc < ops.Length; ++pc)
                {
                    string step = Text(ops[pc].GetProperty("kind"));
                    Require(step is not ("tryjump" or "debug-sif"), "ordered restart scope");
                    if (step is "restart-procedure" or "restart-text-method") hops.Add(pc, 0);
                }
            var done = new HashSet<int>();
            foreach (int first in hops.Keys)
            {
                if (done.Contains(first)) continue;
                var path = new HashSet<int>();
                int pc = first;
                while (!done.Contains(pc) && hops.TryGetValue(pc, out int next))
                {
                    Require(path.Add(pc), "empty transfer cycle");
                    pc = next;
                }
                done.UnionWith(path);
            }
        }
        else if (extendedRestart)
            Require(!ops.Any(op => Text(op.GetProperty("kind")) is
                "trycall" or "tryjump" or "try-form" or "try-form-args" or "try-catch-form" or "try-catch-form-args"
                or "try-catch-jump-form" or "try-catch-jump-form-args"
                or "debug-if" or "debug-format" or "debug-format-line" or "local-point" or "local-edge"),
                "restart scope");
        Require(pending == null || (!forbidForward && pending.Count == 0 && !(hasFor && legacyExit)), "forward scope");
        Require(!label.IsMethod || Text(ops[^1].GetProperty("kind")) is "return-method" or "return-text-method", "method return");
        addLine(new NullLine(), last);
    }
}
