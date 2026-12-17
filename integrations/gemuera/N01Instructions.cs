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
    // Declare requires a leading REF for both all-REF debug methods and mixed integer methods.
    private static bool ReferenceMethod(FunctionLabelLine label) => label.Arg.Length != 0 && label.Arg[0].Identifier.IsReference;

    private (FunctionLabelLine, IOperandTerm[]) Bind(J value, EraType result, J exact = default,
                                                          bool directCallF = false, bool firstForm = false)
    {
        bool method = result != EraType.Void;
        Typed(value, result switch { EraType.String => "TextMethod", EraType.Integer => "Method", _ => "Call" }, "name", "args", "target");
        int index = Number(value.GetProperty("target"), nativeLabels.Length - 1);
        var label = nativeLabels[index];
        Require(!label.IsEvent && label.IsMethod == method && (!method || label.MethodType == result), "dispatch");
        string spelling = LabelId(nativeUnits[index].GetProperty("name"), method);
        Require(LabelId(value.GetProperty("name"), method) == spelling.ToLowerInvariant()
                && (method || Nil(exact) || LabelId(exact, false) == spelling), "call spelling");
        var raw = Items(value.GetProperty("args"), label.Arg.Length);
        Require(!method || raw.Length == label.Arg.Length, "method arity");
        bool byRef = ReferenceMethod(label);
        bool mixed = byRef && result == EraType.Integer;
        if (byRef && !method)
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
        Require(!byRef || mixed || directCallF && result == EraType.String, "reference dispatch");
        var args = new IOperandTerm[raw.Length];
        for (int i = 0; i < args.Length; ++i)
        {
            if (label.Arg[i].Identifier.IsReference)
                args[i] = ReferenceActual(raw[i], label, i);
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

    private static bool PlayerProcedure(FunctionLabelLine label) =>
        !label.IsMethod && label.Arg.Length == 1 && label.Arg[0].Identifier.Code == VariableCode.PLAYER;

    private SpCallArgment BindCall(J value, J exact, string kind)
    {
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
        if (ReferenceMethod(label)) Require(kind == "call", "static writer call");
        if (PlayerProcedure(label))
            Require(kind == "call" && Nil(exact) && args.Length == 1, "static PLAYER call");
        return new SpCallArgment(new SingleTerm(label.LabelName), Array.Empty<IOperandTerm>(), args)
            { IsConst = true, ConstStr = label.LabelName };
    }

    private StrFormTerm DynamicName(J value, string kind = null)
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

    // Native TRY can silently ignore surplus arguments or catch a conversion error as a miss.
    // Check a known package target before dispatch, without reading any argument values.
    private sealed class PackageProcedureName(StrFormTerm form, IOperandTerm[] args, bool required, bool jumping) : IOperandTerm(EraType.String)
    {
        internal bool Required => required;

        public override string GetStrValue(ExpressionMediator exm)
        {
            string name = form.GetStrValue(exm);
            // LoadN01 starts with an empty dictionary and verifies unique labels. Look up the
            // actual name using CALL's case policy before the host evaluates any arguments.
            string key = Config.ICFunction ? name.ToUpper() : name;
            var labels = GlobalStatic.LabelDictionary;
            var target = labels.GetNonEventLabel(key);
            // Events can be hidden from the non-event dictionary or published in both.
            // Neither case is a missing procedure that TRYCJUMPFORM may catch.
            if ((required || jumping) && (labels.GetEventLabels(key) != null || target is { IsSystem: true } or { IsEvent: true }))
                throw new CodeEE("N01 FORM: invalid package procedure");
            if (required && target == null)
                throw new CodeEE("N01 CALLFORM: unknown package procedure");
            if (target != null)
            {
                if (!target.IsMethod && ReferenceMethod(target)) throw new CodeEE("N01 FORM: REF requires static CALL");
                if (PlayerProcedure(target)) throw new CodeEE("N01 FORM: PLAYER requires static CALL");
                // Zero-argument TRY previously delegated all other cases to the host.
                if (!required && !jumping && args.Length == 0) return name;
                if (target.IsMethod || target.IsError || args.Length > target.Arg.Length
                    || (required || jumping) && target.Def.Skip(args.Length).Any(d => d == null))
                    throw new CodeEE(required ? "N01 CALLFORM: invalid procedure or arity" : "N01 TRY: invalid procedure or arity");
                for (int i = 0; i < args.Length; i++)
                    if (args[i].GetEraType() != target.Arg[i].GetEraType())
                        throw new CodeEE(required ? "N01 CALLFORM: argument type mismatch" : "N01 TRY: argument type mismatch");
            }
            return name;
        }
    }

    private SpCallArgment FormCall(J value, string kind)
    {
        bool required = kind is "call-form" or "call-form-args" or "call-compound-args";
        bool jumping = kind is "try-catch-jump-form" or "try-catch-jump-form-args";
        var args = Array.Empty<IOperandTerm>();
        if (kind is not ("call-form" or "try-form" or "try-catch-form" or "try-catch-jump-form"))
        {
            Typed(value, "FormCall", "form", "args");
            int arity = kind == "call-compound-args" ? 3 : jumping ? 1 : 0;
            args = Items(value.GetProperty("args"), arity == 0 ? 256 : arity, arity == 0 ? 1 : arity).Select(Operand).ToArray();
            value = value.GetProperty("form");
        }
        // Operand only binds terms. CALL resolves the live name before SetTransporter
        // reads any argument, so a miss cannot trigger argument side effects.
        var name = new PackageProcedureName(DynamicName(value, kind), args, required, jumping);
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

    private (FunctionIdentifier, SpSetArgument) TextStore(J value, string kind)
    {
        Typed(value, "TextStore", "dest", "value");
        J target = value.GetProperty("dest");
        VariableTerm dest;
        if (target.GetProperty("bank").ValueEquals("MASTERNAME"))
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
        else dest = Slot(target, textDestination: true);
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
        bool additive = update is "+=" or "-=";
        var cell = Slot(target, write: true, expUpdate: additive);
        var axes = target.GetProperty("indices").EnumerateArray();
        bool bitOr = update == "|=" && cell.Identifier.Code != VariableCode.STAIN;
        Require((cell.ArgumentCount == 2 || bitOr && cell.ArgumentCount == 1)
                && axes.All(i => i.ValueKind != JsonValueKind.Object
                    || i.GetProperty("type").ValueEquals("Index")), "fixed update indices");
        J rhs = value.GetProperty("value");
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
            VariableCode.SOURCE or VariableCode.BASE or VariableCode.CFLAG or VariableCode.EXP => additive && !cell.isAllConst,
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

    // No ITEMPRICE in Banks or Operand: only these complete trees can opt into Slot's
    // existing constant-table binding. All other integer expressions use the ordinary path.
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

    private IOperandTerm PriceComparison(J raw)
    {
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
        if (!PricePair(raw, "/", out var quotient) || !PricePair(quotient[0], "*", out var product)
                || !PriceSlot(product[0])) return Integer(raw);
        Require(Items(product[0].GetProperty("indices"), 1, 1)[0].ValueEquals("RESULT"), "price source");
        long scale = product[1].GetInt64(), divisor = quotient[1].GetInt64();
        Require(scale >= 0 && divisor >= 0, "price factors");
        var scaled = OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Mult,
            Slot(product[0], priceField: true), new SingleTerm(scale));
        return OperatorMethodManager.ReduceBinaryTerm(OperatorCode.Div, scaled, new SingleTerm(divisor));
    }

    private SpSetArgument Store(J value)
    {
        Typed(value, "Store", "dest", "value", "operator");
        J target = value.GetProperty("dest"), source = value.GetProperty("value");
        string op = Text(value.GetProperty("operator"));
        var dest = Slot(target, true, tcvarSet: op == "=");
        var rhs = op == "+=" && dest.Identifier.Code == VariableCode.MONEY
                && target.GetProperty("indices")[0] is { ValueKind: JsonValueKind.Number } first && first.GetInt32() == 0
            ? MoneyDelta(source) : Integer(source);
        if (op == "=") return new SpSetArgument(dest, rhs);
        Require(op is "+=" or "-=" or "*=" or "/=" or "%=", "assignment");
        if (!dest.isAllConst)
        {
            if (op is "+=" or "-=" && rhs is SingleTerm { Int: >= 0 } delta)
                return new SpSetArgument(dest, null) { IsConst = true, AddConst = true, ConstInt = op == "+=" ? delta.Int : -delta.Int };
            // Slot(write: true) already checks the entire index tree. SET reads it again
            // after evaluating the RHS, so neither side may call a method or draw RAND.
            Require(AllowedIndex(value.GetProperty("value")), "effectful dynamic update");
        }
        return new SpSetArgument(dest, OperatorMethodManager.ReduceBinaryTerm(Binary(op[..1]), dest, rhs));
    }

    private VariableTerm ArrayHead(string name, bool write, bool declaredOnly = false)
    {
        bool shared = sharedNames.TryGetValue(name, out var spelling);
        Require(!shared || name == spelling, "shared array spelling");
        bool matrix = shared && GlobalStatic.IdentifierDictionary.GetVariableToken(name, null, false)?.IsArray2D == true;
        var indices = matrix ? new IOperandTerm[] { new SingleTerm(0), new SingleTerm(0) } : new IOperandTerm[] { new SingleTerm(0) };
        var head = Variable(name, indices, false, shared: shared);
        var token = head.Identifier;
        Require((token.IsArray1D || matrix) && !token.IsCharacterData && !token.IsCalc && !token.IsReference
                && (!write || !token.IsConst), "array capability");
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
            Require(counter.Identifier.Name == "COUNT" && counter.getEl1forArg == 0 && step is SingleTerm { Int: 1 }
                    && start is SingleTerm { Int: 0 } && (limit is SingleTerm { Int: > 0 }
                        || live && counter.Identifier.Code == VariableCode.COUNT), "repeat");
        }
        return new SpForNextArgment(counter, start, limit, step);
    }

    private CaseExpression Test(J v, bool numeric)
    {
        if (!numeric) return new CaseExpression { LeftTerm = Literal(v) };
        if (v.ValueKind == JsonValueKind.Number) return new CaseExpression { LeftTerm = new SingleTerm(v.GetInt64()) };
        if (v.GetProperty("type").ValueEquals("GetNum")) return new CaseExpression { LeftTerm = GetNum(v) };
        if (v.GetProperty("type").ValueEquals("Method")) return new CaseExpression { LeftTerm = Integer(v) };
        if (v.GetProperty("type").ValueEquals("Expr"))
        {
            IOperandTerm CaseSide(J raw)
            {
                if (raw.ValueKind == JsonValueKind.Number)
                {
                    long number = raw.GetInt64();
                    Require(number >= 0, "case comparison number");
                    return new SingleTerm(number);
                }
                Require(Items(raw.GetProperty("indices"), 2, 1).All(x => x.ValueKind == JsonValueKind.Number),
                        "case comparison axes");
                var cell = Slot(raw);
                Require(cell.IsInteger && !cell.Identifier.IsReference && !cell.Identifier.IsForbid,
                        "case comparison cell");
                return cell;
            }
            IOperandTerm CaseCondition(J node)
            {
                Typed(node, "Expr", "op", "args");
                string symbol = Text(node.GetProperty("op"));
                var sides = Items(node.GetProperty("args"), 2, 2);
                // Bind in source order; only the host evaluates and short-circuits the terms.
                if (symbol is "&&" or "||")
                    return OperatorMethodManager.ReduceBinaryTerm(Binary(symbol), CaseCondition(sides[0]), CaseCondition(sides[1]));
                Require(symbol is "==" or "!=" or "<" or ">" or "<=" or ">=", "case comparison");
                Require(sides.Any(s => s.ValueKind == JsonValueKind.Object), "live case comparison");
                return OperatorMethodManager.ReduceBinaryTerm(Binary(symbol), CaseSide(sides[0]), CaseSide(sides[1]));
            }
            // Keep Normal: GetBool compares the live 0/1 result to the cached selector.
            return new CaseExpression { LeftTerm = CaseCondition(v) };
        }
        if (v.GetProperty("type").ValueEquals("Slot"))
        {
            Require(sharedNames.Contains(Id(v.GetProperty("bank")))
                    && Items(v.GetProperty("indices"), 1, 1)[0].ValueKind == JsonValueKind.Number, "case slot");
            var item = Slot(v);
            Require(item.IsInteger && item.Identifier is { IsArray1D: true, IsCharacterData: false }, "case slot type");
            // Only the index is fixed. SELECTCASE must read the current cell on each visit.
            return new CaseExpression { LeftTerm = item };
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
        // IS admits live arithmetic, not a general expression (even inside a subscript).
        static bool CaseArithmetic(J x) => x.ValueKind == JsonValueKind.Number || Text(x.GetProperty("type")) switch {
            "Slot" => x.GetProperty("indices").EnumerateArray().All(i =>
                i.ValueKind is JsonValueKind.Number or JsonValueKind.String
                || i.GetProperty("type").ValueEquals("Index") && CaseArithmetic(i.GetProperty("value"))),
            "Expr" => Text(x.GetProperty("op")) is "+" or "-" or "*" or "/" or "%"
                      && x.GetProperty("args").EnumerateArray().All(CaseArithmetic),
            _ => false
        };
        Typed(v, "CaseTest", "operator", "value");
        string op = Text(v.GetProperty("operator"));
        Require(op is "==" or "!=" or "<" or ">" or "<=" or ">=", "case operator");
        J bound = v.GetProperty("value");
        Require(CaseArithmetic(bound), "case arithmetic");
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
                Require(name != "RAND" && nativeBuiltins.Contains(name), "writer pure builtin");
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

    private void Assemble(J unit, FunctionLabelLine label)
    {
        int src = unit.GetProperty("source").GetInt32();
        var blocks = new Stack<Scope>();
        LogicalLine last = label;
        parentProcess.scaningLine = label;
        privateNames = unit.GetProperty("private").EnumerateArray()
            .Select(d => Id(d.GetProperty("name"))).ToHashSet(StringComparer.Ordinal);
        J[] ops = Items(unit.GetProperty("ops"), 1000000, 1);
        bool writer = !label.IsMethod && ReferenceMethod(label);
        bool removalLeaf = label.Arg.Length == 3 && referenceExtents.ContainsKey(label);
        if (!writer && ReferenceMethod(label) && label.MethodType == EraType.String) CheckReferenceBody(unit, ops);
        Dictionary<int, int?> pending = null;
        bool forbidForward = false, hasFor = false, legacyExit = false;
        bool extendedRestart = false, hasDebugSif = false;
        int rootAnchors = 0;
        List<(int Pc, string Name, int Depth)> casePoints = null;
        List<(int Pc, string Name)> caseEdges = null;
        Dictionary<int, int[]> casePaths = null;
        Dictionary<int, int[]> caseIfPaths = null;
        static string Anchor(int index) => "N01_" + index;
        for (int index = 0; index < ops.Length; index++)
        {
            J op = ops[index];
            Fields(op, "kind", "value", "at", "exact_target");
            string kind = Text(op.GetProperty("kind"));
            J v = op.GetProperty("value"), exact = op.GetProperty("exact_target");
            var pos = Position(src, op.GetProperty("at"));
            var top = blocks.Count == 0 ? null : blocks.Peek();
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
                case "text": Emit("PRINT", new ExpressionArgument(new SingleTerm(Text(v)))); break;
                case "format": Emit("PRINTFORM", new ExpressionArgument(BindForm(v, false, ordinary: true))); break;
                case "plain-text": Emit("PRINTPLAIN", new ExpressionArgument(new SingleTerm(Text(v)))); break;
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
                        _ => throw Reject("begin scene")
                    };
                    Require(!label.IsMethod && (beginScene == "TITLE"
                            ? labelDic.GetNonEventLabel(beginEntry) is { IsMethod: false, IsSystem: true }
                            : labelDic.GetEventLabels(beginEntry)?.Any(group => group.Any()) == true), "begin entry");
                    // Host BEGIN owns pending state, event progression, Return(0) and style reset.
                    Emit("BEGIN", new ExpressionArgument(new SingleTerm(beginScene)) { IsConst = true, ConstStr = beginScene });
                    break;
                }
                case "quit": Emit("QUIT"); break;
                case "get-time": Emit("GETTIME"); break;
                case "reset-stain":
                    Number(Items(v.GetProperty("indices"), 1, 1)[0], 0);
                    var actorCell = Slot(v);
                    Require(actorCell.Identifier is { IsInteger: true, IsArray1D: true, IsPrivate: false,
                        IsCharacterData: false, IsReference: false, IsForbid: false } && !sharedNames.Contains(Id(v.GetProperty("bank"))),
                        "stain actor");
                    Emit("RESET_STAIN", new ExpressionArgument(actorCell)); break;
                case "character-column":
                    var cv = Items(v, 3, 3);
                    var cvAxes = Items(cv[0].GetProperty("indices"), 2, 2);
                    Require(Text(cvAxes[0]) == "TARGET", "character owner");
                    Number(cvAxes[1], 0);
                    var cvDest = Slot(cv[0], write: true);
                    string cvBank = Id(cv[0].GetProperty("bank"));
                    Require(cvDest.Identifier is { IsCharacterData: true, IsArray1D: true, IsPrivate: false,
                        IsReference: false, IsForbid: false } && cvDest.Identifier.Code.ToString() == cvBank
                        && Id(cv[1].GetProperty("bank")) == cvBank && cv[1].GetProperty("key").GetProperty("type").ValueEquals("Literal"),
                        "character column");
                    Emit("CVARSET", new SpCVarSetArgument(cvDest, GetNum(cv[1]), new SingleTerm(Number(cv[2], 255)), null, null)); break;
                case "timed-input":
                    var timedInput = Items(v, 3, 3);
                    Emit("TINPUT", new SpTInputsArgument(new SingleTerm(Number(timedInput[0], 0xffffff)),
                        new SingleTerm(Number(timedInput[1], 255)), new SingleTerm(Number(timedInput[2], 255)), null)); break;
                case "timed-wait":
                    var timedWait = Items(v, 2, 2);
                    Emit("TWAIT", new SpSwapCharaArgument(new SingleTerm(Number(timedWait[0], int.MaxValue)),
                        new SingleTerm(Number(timedWait[1], 1)))); break;
                case "wait": Emit("WAIT"); break;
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
                    // In an IF arm only admit the complete adjacent SIF + output line.
                    // Both the inner END and the debug END must precede the next branch.
                    if (blocks.Count == 1 && top.Kind == "if")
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
                    else Require(top == null || blocks.Count == 1 && top is { Kind: "select", HasCase: true }, "debug boundary");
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
                    else Emit("ELSEIF", new ExpressionArgument(Integer(v)));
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
                    else Emit("CASE", new CaseArgument(Items(v, 4096, 1).Select(x => Test(x, top.Numeric)).ToArray()));
                    break;
                case "end-select": Require(blocks.Pop().Kind == "select"); Emit("ENDSELECT"); break;
                case "for": case "repeat":
                    hasFor |= kind == "for";
                    blocks.Push(new Scope(kind) { Arm = index }); Emit(kind.ToUpperInvariant(), Counted(v, kind == "repeat")); break;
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
                        Require(ops.Where(x => AnchorKind(x) == "local-anchor").Select(x => Id(x.GetProperty("value")))
                                .Distinct(StringComparer.OrdinalIgnoreCase).Count() == anchorCount, "duplicate arm label");
                        Require(top == null ? ++rootAnchors == 1 : blocks.Any(b => b.Kind == "if")
                                && blocks.All(b => b.Kind != "select"), "local label arm");
                        Require(ops.Any(x => (AnchorKind(x) is "break" or "continue")
                                && Text(x.GetProperty("value")) == "do"), "structured arm transfer");
                    }
                    else if (anchorCount == 2)
                    {
                        // Only one counter-free retry. No raw branch targets or
                        // original loops can coexist with this anchor pair.
                        var anchorNames = ops.Where(x => AnchorKind(x) == "local-anchor")
                            .Select(x => Id(x.GetProperty("value"))).ToArray();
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
                    else Require(anchorCount == 1 && top == null, "single local label");
                    Require(!label.IsMethod && !writer && ops.Length > 1
                            && !ops.Any(x => {
                                string k = Text(x.GetProperty("kind"));
                                return k == "forward" || k.StartsWith("try", StringComparison.Ordinal)
                                    || k.StartsWith("debug-", StringComparison.Ordinal)
                                    || k.StartsWith("restart-", StringComparison.Ordinal);
                            }), "isolated local label");
                    var localAnchor = new GotoLabelLine(pos, Id(v)) { ParentLabelLine = label };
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
                    Emit(kind.ToUpperInvariant(), BindCall(v, exact, kind)); break;
                case "call-form-method": Emit("CALLFORMF", FormMethod(v)); break;
                case "call-method":
                    var (method, actuals) = Bind(v, v.GetProperty("type").ValueEquals("Method") ? EraType.Integer : EraType.String,
                        directCallF: true);
                    Emit("CALLF", new SpCallFArgment(new SingleTerm(method.LabelName), Array.Empty<IOperandTerm>(), actuals)
                        { IsConst = true, ConstStr = method.LabelName }); break;
                case "call-form": case "call-form-args": case "call-compound-args":
                    Emit("CALLFORM", FormCall(v, kind)); break;
                case "try-form": case "try-form-args":
                    Emit("TRYCALLFORM", FormCall(v, kind)); break;
                case "try-catch-form": case "try-catch-form-args":
                case "try-catch-jump-form": case "try-catch-jump-form-args":
                    blocks.Push(new Scope("try-catch-form"));
                    Emit(kind is "try-catch-jump-form" or "try-catch-jump-form-args" ? "TRYCJUMPFORM" : "TRYCCALLFORM",
                         FormCall(v, kind)); break;
                case "catch":
                    Require(top?.Kind == "try-catch-form" && !top.Fallback, "catch pair");
                    top.Fallback = true; Emit("CATCH"); break;
                case "end-catch":
                    Require(top?.Kind == "try-catch-form" && top.Fallback, "missing catch");
                    blocks.Pop(); Emit("ENDCATCH"); break;
                case "throw": Emit("THROW", new ExpressionArgument(Form(v))); break;
                case "return": Emit("RETURN", new ExpressionArrayArgument(new List<IOperandTerm> { Integer(v) })); break;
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
                    if (numbered)
                    {
                        Require(label.IsSystem && kind == "restart-procedure" && Nil(v) && label.Arg.Length == 0
                                && blocks.Count > 0 && blocks.All(b => b.Kind == "if"), "numbered restart");
                        // One scan per unit, including closed loops and later edges.
                        if (!extendedRestart)
                            Require(!ops.Any(o => Text(o.GetProperty("kind")) is "for" or "repeat" or "while" or "do"
                                    or "forward" or "local-anchor" or "case-point" or "case-goto" or "debug-sif"),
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
                case "fallthrough": Require(!label.IsSystem && !label.IsMethod && ops.Length == 1 && v.GetInt64() == 0); break;
                case "times":
                    var times = Items(v, 2, 2);
                    string factor = Text(times[1]);
                    Require(Regex.IsMatch(factor, @"\A-?(?:0|[1-9][0-9]{0,14})\.[0-9]{1,15}\z"), "times factor");
                    // Match LiteralFloatWord conversion only. The host owns multiplication, truncation and overflow.
                    double multiplier = double.Parse(factor, NumberStyles.Float, CultureInfo.InvariantCulture);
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
                    var axes = Items(v.GetProperty("dest").GetProperty("indices"), 2, 2);
                    Require(rowDest.Identifier is { IsCharacterData: true, IsArray1D: true }
                            && rowDest.GetEraType() == rowValue.GetEraType() && axes[1].GetInt32() == 0, "row target");
                    J rowStart = v.GetProperty("start"), rowEnd = v.GetProperty("end");
                    Require(!Nil(rowStart) || Nil(rowEnd), "row range");
                    Emit("VARSET", new SpVarSetArgument(rowDest, rowValue, Nil(rowStart) ? null : Integer(rowStart),
                            Nil(rowEnd) ? null : Integer(rowEnd)));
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
                        var position = Slot(bit);
                        Require(position.IsInteger && AllowedIndex(bit), "bit position");
                        return position;
                    }
                    Emit(kind.ToUpperInvariant(), new BitArgument(Slot(v.GetProperty("dest"), true),
                        Items(v.GetProperty("bits"), 64, 1).Select(BitPosition).ToArray())); break;
                case "foreground": Emit("SETCOLOR", new SpColorArgument(ColorValue(v, foreground: !label.IsMethod))); break;
                case "background": Emit("SETBGCOLOR", new SpColorArgument(ColorValue(v))); break;
                case "reset-background": Emit("RESETBGCOLOR"); break;
                case "reset-foreground": Emit("RESETCOLOR"); break;
                case "add-bold": Emit("FONTBOLD"); break;
                case "add-italic": Emit("FONTITALIC"); break;
                case "font-style": Emit("FONTSTYLE", new ExpressionArgument(StyleValue(v, 15))); break;
                case "clear-lines": Emit("CLEARLINE", new ExpressionArgument(Integer(v))); break;
                case "separator-line": Emit("DRAWLINE"); break;
                case "custom-bar": Emit("DRAWLINEFORM", new ExpressionArgument(Form(v))); break;
                default: throw Reject("unknown or unsupported operation");
            }
        }
        Require(blocks.Count == 0, "unterminated block");
        if (caseIfPaths != null)
        {
            Require(casePoints.Count == 2 && caseEdges.Count >= 2 && !ops.Any(x => {
                string k = Text(x.GetProperty("kind"));
                return k is "for" or "next" or "repeat" or "rend" or "while" or "wend" or "do" or "loop"
                    or "break" or "continue" or "forward" or "local-anchor" or "default" or "catch" or "end-catch"
                    or "placeholder" or "fallthrough" || k.StartsWith("try", StringComparison.Ordinal)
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
        // RESTART cannot leave an active loop. Completed loops re-enter through
        // their headers; all local edges must still pass the forward proof below.
        if (extendedRestart)
            Require(!ops.Any(op => Text(op.GetProperty("kind")) is
                "trycall" or "tryjump" or "try-form" or "try-form-args" or "try-catch-form" or "try-catch-form-args"
                or "try-catch-jump-form" or "try-catch-jump-form-args" or "debug-if" or "debug-format" or "debug-format-line"),
                "restart scope");
        Require(pending == null || (!forbidForward && pending.Count == 0 && !(hasFor && legacyExit)), "forward scope");
        Require(!label.IsMethod || Text(ops[^1].GetProperty("kind")) is "return-method" or "return-text-method", "method return");
        addLine(new NullLine(), last);
    }
}
