using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using MinorShift.Emuera.GameData;
using MinorShift.Emuera.GameData.Expression;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.GameProc.Function;
using MinorShift.Emuera.Sub;
using J = System.Text.Json.JsonElement;

public partial class NextWorkbench
{
    internal static void RejectN01()
    {
        var tree = (Godot.SceneTree)Godot.Engine.GetMainLoop();
        if (tree.CurrentScene is NextWorkbench workbench) _ = workbench.CloseAsync(2);
        else tree.Quit(2);
    }
}

namespace MinorShift.Emuera.GameProc.Function
{
    internal sealed partial class FunctionIdentifier
    {
        // Bound IR only: do not register a command or change SET for other assignments.
        internal static FunctionIdentifier N01FixedUpdate(OperatorCode op) =>
            new("SET", FunctionCode.SET, new FixedUpdateInstruction(op), METHOD_SAFE);

        private sealed class FixedUpdateInstruction(OperatorCode op) : AbstractInstruction
        {
            public override void DoInstruction(ExpressionMediator exm, InstructionLine func, ProcessState state)
            {
                var arg = (SpSetArgument)func.Argument;
                // GetFixedVariableTerm stages both indices on the original term. An EXP column
                // method can re-enter this line, so capture the owner in this frame first.
                var dest = arg.VariableDest;
                var cell = dest.Identifier.Code == VariableCode.EXP
                    ? new FixedVariableTerm(dest.Identifier) {
                        Index1 = dest.GetElementInt(0, exm), Index2 = dest.GetElementInt(1, exm)
                    }
                    : dest.GetFixedVariableTerm(exm);
                if (cell.IsString)
                {
                    string prefix = cell.GetStrValue(exm);
                    string suffix = arg.Term.GetStrValue(exm);
                    cell.SetValue(prefix + suffix, exm);
                    return;
                }
                long before = cell.GetIntValue(exm);
                long delta = arg.Term.GetIntValue(exm);
                cell.SetValue(op switch {
                    OperatorCode.Plus => SafeArithmetic.SafeAdd(before, delta),
                    OperatorCode.Minus => SafeArithmetic.SafeSubtract(before, delta),
                    OperatorCode.BitOr => before | delta,
                    OperatorCode.BitAnd => before & delta,
                    OperatorCode.BitXor => before ^ delta,
                    _ => throw new InvalidOperationException("N01 fixed update operator")
                }, exm);
            }
        }
    }
}

namespace MinorShift.Emuera.GameProc
{
    // Mode is selected once per child process. Never retain a label, operand or packet across sessions.
    internal sealed partial class ErbLoader
    {
        private static readonly string PackPath = Environment.GetEnvironmentVariable("ERATW_N01_PACK");
        private static readonly string PackHash = Environment.GetEnvironmentVariable("ERATW_N01_SHA256");
        internal static bool N01Selected => PackPath != null || PackHash != null;
        private static InvalidDataException Reject(string reason) => new("N01: " + reason);
        private static void Require(bool ok, string reason = "invalid shape")
        {
            if (!ok) throw Reject(reason);
        }

        private static bool Hex(string s) => s is { Length: 64 } && s.All(c => c is >= '0' and <= '9' or >= 'a' and <= 'f');
        private static bool Nil(J x) => x.ValueKind == JsonValueKind.Null;
        private static string Text(J x)
        {
            string s = x.GetString();
            Require(s != null && !s.Contains('\0'));
            return s;
        }
        private static string Id(J x)
        {
            string s = Text(x);
            Require(s.Length is > 0 and <= 512 && !char.IsDigit(s[0]) && s.All(c => char.IsLetterOrDigit(c) || c == '_'), "identifier");
            return s;
        }
        // Only ordinary procedure labels and their direct Call records admit U+FF06.
        private static string LabelId(J x, bool method)
        {
            if (method) return Id(x);
            string s = Text(x);
            Require(s.Length is > 0 and <= 512 && !char.IsDigit(s[0]) && s[0] != '＆' && s[^1] != '＆'
                    && !s.Contains("＆＆") && s.All(c => char.IsLetterOrDigit(c) || c is '_' or '＆'), "procedure identifier");
            return s;
        }
        private static int Number(J x, int max, int min = 0)
        {
            int n = x.GetInt32();
            Require(n >= min && n <= max, "range");
            return n;
        }
        private static J[] Items(J x, int max, int min = 0)
        {
            Require(x.GetArrayLength() >= min && x.GetArrayLength() <= max, "array size");
            return x.EnumerateArray().ToArray();
        }
        private static void Fields(J x, params string[] keys)
        {
            var expected = new HashSet<string>(keys, StringComparer.Ordinal);
            foreach (var p in x.EnumerateObject()) Require(expected.Remove(p.Name), "duplicate/unknown field");
            Require(expected.Count == 0, "missing field");
        }
        private static void Typed(J x, string kind, params string[] keys)
        {
            Fields(x, keys.Prepend("type").ToArray());
            Require(Text(x.GetProperty("type")) == kind, "operand kind");
        }
        private static ScriptPosition Position(int source, J span)
        {
            Require(span.GetArrayLength() == 3 && span[1].GetInt32() >= 0 && span[2].GetInt32() > span[1].GetInt32(), "span");
            // Diagnostic-only synthetic IDs: a source name must never become a filesystem lookup.
            return new ScriptPosition("N01-" + source + ".ir39", Number(span[0], int.MaxValue, 1));
        }

        // Aliases carry positions only. They must never enter the executable label dictionary.
        private static void CheckOrigins(J unit, FunctionLabelLine label, HashSet<int> executable,
                                         HashSet<(int, int)> headers)
        {
            int source = unit.GetProperty("source").GetInt32();
            int offset = unit.GetProperty("header")[1].GetInt32();
            Require(headers.Add((source, offset)), "duplicate header");
            var origins = Items(unit.GetProperty("origins"), 100000);
            var placeholders = Items(unit.GetProperty("placeholders"), 1);
            if (origins.Length == 0 && placeholders.Length == 0) return;
            if (label.IsMethod)
            {
                Require(!label.IsSystem && !label.IsEvent && label.MethodType == EraType.Integer
                        && placeholders.Length == 0, "method origin");
                CheckMethodOrigins(unit, origins, executable, headers);
                return;
            }
            Require(!label.IsSystem && !label.IsEvent && unit.GetProperty("private").GetArrayLength() == 0,
                    "non-ordinary origin");
            J ops = unit.GetProperty("ops");
            int count = ops.GetArrayLength();
            if (placeholders.Length != 0)
            {
                J empty = placeholders[0];
                Fields(empty, "source", "header");
                J at = empty.GetProperty("header");
                Position(source, at);
                Require(origins.Length == 0 && unit.GetProperty("params").GetArrayLength() == 0 && count > 0
                        && Nil(unit.GetProperty("localSize")) && Nil(unit.GetProperty("localsSize"))
                        && Text(ops[0].GetProperty("kind")) is not ("fallthrough" or "placeholder")
                        && empty.GetProperty("source").GetInt32() == source && headers.Add((source, at[1].GetInt32())),
                        "placeholder pair");
            }
            foreach (var origin in origins)
            {
                Fields(origin, "source", "header", "ops");
                int src = Number(origin.GetProperty("source"), int.MaxValue);
                J header = origin.GetProperty("header");
                Position(src, header);
                int start = header[1].GetInt32();
                Require(executable.Contains(src) && (src > source || src == source && start > offset)
                        && headers.Add((src, start)), "origin order");
                foreach (var span in Items(origin.GetProperty("ops"), count, count))
                {
                    Position(src, span);
                    Require(span[0].GetInt32() >= header[0].GetInt32() && span[1].GetInt32() >= start, "origin position");
                }
                source = src;
                offset = start;
            }
        }

        private static void CheckMethodOrigins(J unit, J[] origins, HashSet<int> executable, HashSet<(int, int)> headers)
        {
            // Declare checks parameter identity, type and slot zero. No other private state may be shared.
            var parameters = Items(unit.GetProperty("params"), 256)
                .Select(p => Id(p.GetProperty("dest").GetProperty("bank"))).ToHashSet(StringComparer.Ordinal);
            var declarations = Items(unit.GetProperty("private"), 17);
            J primary = unit.GetProperty("header"), method = unit.GetProperty("method");
            static bool After(J a, J b) => a[0].GetInt32() > b[0].GetInt32() && a[1].GetInt32() > b[2].GetInt32();
            Require(After(method, primary), "method position");
            J previous = primary;
            foreach (J d in declarations)
            {
                Require((d.GetProperty("type").ValueEquals("PrivateText") || d.GetProperty("type").ValueEquals("Private"))
                        && !d.GetProperty("dynamic").GetBoolean()
                        && !d.GetProperty("const").GetBoolean() && d.GetProperty("size").GetInt32() == 1
                        && d.GetProperty("initial").GetArrayLength() == 0 && parameters.Contains(Id(d.GetProperty("name"))),
                        "method origin private");
                J at = d.GetProperty("at");
                Require(After(at, previous) && (After(at, method) || After(method, at)), "private position");
                previous = at;
            }
            J ops = unit.GetProperty("ops");
            int count = ops.GetArrayLength();
            Require(count is >= 1 and <= 1_000_000, "method operation count");
            foreach (J op in ops.EnumerateArray())
            {
                J at = op.GetProperty("at");
                Require(!op.GetProperty("kind").ValueEquals("placeholder"), "method placeholder");
                // An empty method's synthesized RETURNF 0 can share the #FUNCTION span.
                if (count == 1 && op.GetProperty("kind").ValueEquals("return-method")
                        && op.GetProperty("value").ValueKind == JsonValueKind.Number && op.GetProperty("value").GetInt64() == 0
                        && at[0].GetInt32() == method[0].GetInt32() && at[1].GetInt32() == method[1].GetInt32()
                        && at[2].GetInt32() == method[2].GetInt32()) continue;
                Require(After(at, previous) && After(at, method), "method operation position");
            }

            // The compiler proves byte and typed-IR identity. Only the line and byte origins
            // can shift in a byte-identical block; no source lookup or second binding is needed.
            int lastSource = unit.GetProperty("source").GetInt32();
            foreach (J origin in origins)
            {
                Fields(origin, "source", "header", "method", "private", "ops");
                int src = Number(origin.GetProperty("source"), int.MaxValue);
                J header = origin.GetProperty("header");
                Position(src, header);
                Require(src > lastSource && executable.Contains(src) && headers.Add((src, header[1].GetInt32())), "method origin source");
                int lines = header[0].GetInt32() - primary[0].GetInt32();
                int bytes = header[1].GetInt32() - primary[1].GetInt32();
                void CheckSpan(J at, J original)
                {
                    Position(src, at);
                    Require(at[0].GetInt32() - original[0].GetInt32() == lines && at[1].GetInt32() - original[1].GetInt32() == bytes
                            && at[2].GetInt32() - original[2].GetInt32() == bytes, "method origin position");
                }
                CheckSpan(header, primary);
                CheckSpan(origin.GetProperty("method"), method);
                var spans = Items(origin.GetProperty("private"), declarations.Length, declarations.Length);
                for (int i = 0; i < spans.Length; i++) CheckSpan(spans[i], declarations[i].GetProperty("at"));
                var positions = Items(origin.GetProperty("ops"), count, count);
                int index = 0;
                foreach (J op in ops.EnumerateArray()) CheckSpan(positions[index++], op.GetProperty("at"));
                lastSource = src;
            }
        }

        // Fixed instruction-only surface shared with symbols.INSTRUCTION_METHODS.
        private static readonly HashSet<string> InstructionMethods = new(StringComparer.Ordinal)
        {
            "ADDCHARA", "ADDCOPYCHARA", "ADDDEFCHARA", "ADDSPCHARA", "ADDVOIDCHARA", "ALIGNMENT", "ARRAYSHIFT",
            "ARRAYSORT", "ASSERT", "AWAIT", "BAR", "BARL", "BEGIN", "BINPUT", "BINPUTS", "BREAKBUTTON", "CALLEVENT",
            "CALLSHARP", "CALLSTR", "CALLTRAIN", "CLEARBGIMAGE", "CLEARIMAGELAYER", "CLEARIMAGELAYER_ALL",
            "CLEARTEXTBOX", "COPYCHARA", "CUPCHECK", "CUSTOMDRAWLINE", "CVARSET", "DEBUGCLEAR", "DEBUGPRINT",
            "DEBUGPRINTL", "DELALLCHARA", "DELCHARA", "DELDATA", "DOTRAIN", "DT_COLUMN_OPTIONS", "DUMPRAND",
            "ENDFUNC", "ENDNOSKIP", "FORCEKANA", "FORCEWAIT", "FORCE_BEGIN", "FORCE_QUIT", "FORCE_QUIT_AND_RESTART",
            "FUNC", "GOTO", "GOTOFORM", "HTML_PRINT", "HTML_PRINTC", "HTML_PRINTLC", "HTML_PRINT_ISLAND",
            "HTML_PRINT_ISLAND_CLEAR", "HTML_TAGSPLIT", "INITRAND", "INPUTANY", "INPUTMOUSEKEY", "JUMPSTR",
            "LOADCHARA", "LOADGAME", "LOADGLOBAL", "LOADVAR", "NOSKIP", "ONEBINPUT", "ONEBINPUTS", "ONEINPUT",
            "ONEINPUTS", "PICKUPCHARA", "PLAYBGM", "PLAYSOUND", "PRINT_ABL", "PRINT_EXP", "PRINT_IMG", "PRINT_ITEM",
            "PRINT_MARK", "PRINT_PALAM", "PRINT_RECT", "PRINT_SHOPITEM", "PRINT_SPACE", "PRINT_TALENT", "PUTFORM",
            "QUIT_AND_RESTART", "RANDOMIZE", "REFBYNAME", "REMOVEBGIMAGE", "RESETDATA", "RESETGLOBAL",
            "RESET_STAIN", "RETURNFORM", "SAVECHARA", "SAVEGAME", "SAVEGLOBAL", "SAVEVAR", "SETBGCOLORBYNAME",
            "SETBGIMAGE", "SETBGMVOLUME", "SETCOLORBYNAME", "SETIMAGELAYER", "SETIMAGELAYERL", "SETSOUNDVOLUME",
            "SET_SKIA_QUALITY", "SET_TEXT_DRAWING_MODE", "SKIPLOG", "SORTCHARA", "STOPBGM", "STOPCALLTRAIN",
            "STOPSOUND", "STRDATA", "STRICT_FONT_FALLBACK", "STRLEN", "STRLENFORM", "STRLENFORMU", "STRLENU",
            "SWAPCHARA", "TEXT_BGC_OFF", "TEXT_BGC_ON", "TINPUT", "TINPUTNF", "TINPUTS", "TINPUTSNF", "TONEINPUT",
            "TONEINPUTNF", "TONEINPUTS", "TONEINPUTSNF", "TOOLTIP_CUSTOM", "TOOLTIP_FORMAT", "TOOLTIP_IMG",
            "TOOLTIP_SETCOLOR", "TOOLTIP_SETDELAY", "TOOLTIP_SETDURATION", "TOOLTIP_SETFONT", "TOOLTIP_SETFONTSIZE",
            "TRYCALLF", "TRYCALLFORMF", "TRYCALLLIST", "TRYCALLSTR", "TRYCCALL", "TRYCCALLSTR", "TRYCGOTO",
            "TRYCGOTOFORM", "TRYCJUMP", "TRYCJUMPSTR", "TRYGOTO", "TRYGOTOFORM", "TRYGOTOLIST", "TRYJUMPLIST",
            "TRYJUMPSTR", "UPCHECK", "UPDATECHECK", "VARI", "VARS", "WAITANYKEY"
        };

        // Only available during assembly. Native method terms keep the bound call, not the document.
        private FunctionLabelLine[] nativeLabels;
        private Dictionary<FunctionLabelLine, int> referenceExtents;
        private Dictionary<FunctionLabelLine, int[]> writerExtents;
        private Dictionary<string, FunctionLabelLine> packageMethods;
        private J[] nativeUnits;
        private HashSet<string> nativeBuiltins;
        private HashSet<string> sharedNames;
        private HashSet<string> privateNames;

        private void DeclareShared(J declarations, J[] sources, HashSet<string> builtins, ref int cells)
        {
            // Only keep spelling evidence during assembly. The host owns all storage, reset and save operations.
            sharedNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var locations = new HashSet<(int, int)>();
            var ids = GlobalStatic.IdentifierDictionary;
            var variables = parentProcess.VEvaluator.VariableData;
            foreach (var d in Items(declarations, 100000))
            {
                bool globalSave = d.TryGetProperty("global_save", out J globalFlag);
                bool initialized = d.TryGetProperty("initial", out J initial);
                bool constant = d.TryGetProperty("const_values", out J values);
                // Each extension has exactly one extra field; Fields also rejects the pair.
                if (globalSave) Fields(d, "name", "kind", "size", "second", "save", "chara", "source", "line", "global_save");
                else if (constant) Fields(d, "name", "kind", "size", "second", "save", "chara", "source", "line", "const_values");
                else if (initialized) Fields(d, "name", "kind", "size", "second", "save", "chara", "source", "line", "initial");
                else Fields(d, "name", "kind", "size", "second", "save", "chara", "source", "line");
                int source = Number(d.GetProperty("source"), sources.Length - 1);
                int line = Number(d.GetProperty("line"), int.MaxValue, 1);
                Require(Text(sources[source].GetProperty("path")).EndsWith(".erh", StringComparison.OrdinalIgnoreCase)
                        && locations.Add((source, line)), "shared source");
                string name = Id(d.GetProperty("name")), kind = Text(d.GetProperty("kind"));
                bool save = d.GetProperty("save").GetBoolean(), chara = d.GetProperty("chara").GetBoolean();
                J second = d.GetProperty("second");
                // CHARADATA has one declared dimension. Its owner is a live character, not a matrix row.
                Require(kind is "int" or "str" && (Nil(second) || (kind == "int" && !save && !chara)), "shared declaration");
                int size = Number(d.GetProperty("size"), (chara || constant) && kind == "int" && Nil(second) ? 1_000_000 : 65536, 1);
                int[] lengths = Nil(second) ? new[] { size } : new[] { size, Number(second, 65536, 1) };
                long total = (long)size * (Nil(second) ? 1 : lengths[1]);
                Require(total + cells <= 8000000, "shared limits");
                cells += (int)total;
                Require(!save || Config.SystemSaveInBinary, "shared save format");
                if (globalSave || initialized || constant)
                    Require(kind == "int" && !chara && Nil(second), "shared integer vector");
                if (globalSave)
                    Require(globalFlag.ValueKind == JsonValueKind.True && save, "global save declaration");
                long[] defaults = null;
                if (constant)
                {
                    Require(!save, "shared constant save");
                    defaults = Items(values, size, size).Select(n => n.GetInt64()).ToArray();
                }
                else if (initialized)
                {
                    // Ordinary binary SAVEDATA overlays this default after SetDefaultLocalValue.
                    Require(!globalSave && size == 1 && initial.ValueKind == JsonValueKind.Number, "shared initializer");
                    long value = initial.GetInt64();
                    Require(value >= 0, "shared initializer range");
                    defaults = new[] { value };
                }
                string error = "";
                int severity = 0;
                ids.CheckUserVarName(ref error, ref severity, name.ToUpperInvariant());
                Require(severity == 0 && !Banks.Contains(name.ToUpperInvariant()) && !builtins.Contains(name)
                        && sharedNames.Add(name), "shared name conflict");
                // The factory routes globals away from normal saves and local resets. DefaultInt
                // seeds both construction and SetDefault; a one-time SET would lose the reset value.
                var data = new UserDefinedVariableData {
                    Name = Config.ICVariable ? name.ToUpper() : name, TypeIsStr = kind == "str", Dimension = lengths.Length,
                    Lengths = lengths, Save = save, CharaData = chara, Global = globalSave, Const = constant, DefaultInt = defaults
                };
                // The character factory registers the definition for allocation and binary save/load per character.
                VariableToken token = chara ? variables.CreateUserDefCharaVariable(data) : variables.CreateUserDefVariable(data);
                Require((chara || token is UserDefinedVariableToken { IsStatic: true })
                        && token.IsConst == constant && token.IsCharacterData == chara && !token.IsPrivate && token.IsGlobal == globalSave && token.IsSavedata == save
                        && token.GetEraType() == (kind == "str" ? EraType.String : EraType.Integer) && token.Dimension == lengths.Length
                        && token.GetLength(0) == size && (Nil(second) || token.GetLength(1) == lengths[1]), "shared storage");
                ids.AddUseDefinedVariable(token);
                Require(ids.GetVariableToken(name, null, false) == token, "shared registration");
            }
        }

        internal bool LoadN01(LabelDictionary dictionary)
        {
            string stage = "digest";
            try
            {
                Require(N01Selected && Hex(PackHash) && !string.IsNullOrWhiteSpace(PackPath)
                        && Path.IsPathFullyQualified(PackPath) && Path.GetExtension(PackPath).ToLowerInvariant() == ".json", "digest/path");
                using var file = new FileStream(PackPath, FileMode.Open, FileAccess.Read, FileShare.Read);
                Require(file.Length is > 0 and <= 134217728, "packet size");
                var bytes = new byte[(int)file.Length];
                file.ReadExactly(bytes);
                Require(file.ReadByte() == -1 && SHA256.HashData(bytes).AsSpan().SequenceEqual(Convert.FromHexString(PackHash)), "digest");
                stage = "packet";
                using var document = JsonDocument.Parse(bytes);
                J root = document.RootElement;
                Fields(root, "format", "compiler", "ir", "sources", "units", "shared");
                Require(Text(root.GetProperty("format")) == "n01-native-1" && Text(root.GetProperty("compiler")) == "n01.77"
                        && root.GetProperty("ir").GetInt32() == 66, "version");
                J[] sources = Items(root.GetProperty("sources"), 100000, 1);
                var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                string mode = null;
                var executable = new HashSet<int>();
                for (int i = 0; i < sources.Length; ++i)
                {
                    J src = sources[i];
                    Fields(src, "path", "digest", "encoding");
                    string path = Text(src.GetProperty("path"));
                    Require(names.Add(path) && !path.Contains('\\') && !path.Contains(':') && !path.Any(char.IsControl)
                        && path.Split('/').All(p => p is not ("" or "." or "..") && p.TrimEnd(' ', '.') == p)
                        && Hex(Text(src.GetProperty("digest"))) && Text(src.GetProperty("encoding")) is "utf-8" or "utf-8-sig", "manifest");
                    string ext = Path.GetExtension(path).ToLowerInvariant();
                    if (ext is ".csv" or ".erh") continue;
                    Require(ext is ".erb" or ".story" && (mode ??= ext) == ext, "mixed sources");
                    executable.Add(i);
                }
                stage = "declarations";
                Require(!dictionary.Initialized && dictionary.Count == 0 && !Program.AnalysisMode, "session");
                labelDic = dictionary;
                var units = nativeUnits = Items(root.GetProperty("units"), 100000, 1);
                var labels = nativeLabels = new FunctionLabelLine[units.Length];
                var builtins = new HashSet<string>(GlobalStatic.IdentifierDictionary.GetLegacyFunctionNames(), StringComparer.OrdinalIgnoreCase)
                    { "GETCOLOR", "GETSTYLE", "CSVCSTR" }; // Reserved even if hidden by the selected dialect.
                builtins.UnionWith(PureBuiltins);
                names.Clear();
                int previous = -1, lastOffset = -1, cells = 0;
                DeclareShared(root.GetProperty("shared"), sources, builtins, ref cells);
                packageMethods = new Dictionary<string, FunctionLabelLine>(StringComparer.Ordinal);
                var headers = new HashSet<(int, int)>();
                var cellBanks = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                for (int i = 0; i < units.Length; ++i)
                {
                    J u = units[i];
                    Fields(u, "source", "name", "header", "params", "private", "method", "returns", "origins", "placeholders", "localSize", "localsSize", "ops");
                    int src = Number(u.GetProperty("source"), sources.Length - 1);
                    J header = u.GetProperty("header");
                    var pos = Position(src, header);
                    Require(executable.Contains(src) && src >= previous && (src != previous || header[1].GetInt32() > lastOffset), "source order");
                    if (src != previous) labelDic.AddFilename(pos.Filename);
                    previous = src;
                    lastOffset = header[1].GetInt32();
                    J method = u.GetProperty("method"), returns = u.GetProperty("returns");
                    string name = LabelId(u.GetProperty("name"), !Nil(method));
                    Require(!sharedNames.Contains(name) && names.Add(name), "duplicate label");
                    string key = Config.ICFunction ? name.ToUpper() : name;
                    var label = labels[i] = new FunctionLabelLine(pos, key, null) { Depth = 0 };
                    label.IsEvent = IdentifierDictionary.IsEventLabelName(key);
                    label.IsSystem = label.IsEvent || IdentifierDictionary.IsSystemLabelName(key);
                    Require(!label.IsSystem || !name.Contains('＆'), "system label");
                    if (Nil(method)) Require(Nil(returns), "procedure return type");
                    else
                    {
                        Position(src, method);
                        // A null-argument lookup checks reference methods only; these take precedence in CALLFORMF.
                        // Only a pure instruction spelling may coexist with a method. Check the
                        // unfiltered method registry too, even when a dialect hides that handler.
                        bool instructionOnly = InstructionMethods.Contains(name) && returns.ValueEquals("int")
                            && u.GetProperty("origins").GetArrayLength() == 0
                            && !MinorShift.Emuera.GameData.Function.FunctionMethodCreator.GetLegacyHandlerMethodList().ContainsKey(name);
                        // SnakeFallenStateMethod explicitly defers to a package #FUNCTION.
                        // Respect the host's override policy when the default is visible.
                        bool fallen = name is "陥落状態" or "陷落状态";
                        bool visible = builtins.Contains(key);
                        if (fallen)
                            Require(returns.ValueEquals("int") && u.GetProperty("origins").GetArrayLength() == 0
                                    && (!visible || Config.AllowFunctionOverloading), "fallen method policy");
                        Require(!label.IsSystem && (!visible || fallen)
                                && (GlobalStatic.IdentifierDictionary.GetFunctionIdentifier(key) == null || instructionOnly || (fallen && visible))
                                && GlobalStatic.IdentifierDictionary.GetFunctionMethod(null, key, null, true) == null, "method conflict");
                        label.IsMethod = true;
                        packageMethods.Add(name, label);
                        label.MethodType = Text(returns) switch {
                            "int" => EraType.Integer, "str" => EraType.String, _ => throw Reject("method type")
                        };
                    }
                    CheckOrigins(u, label, executable, headers);
                    label.ParentLabelLine = label;
                    parentProcess.scaningLine = label;
                    Declare(u, label, src, ref cells, cellBanks);
                    if (label.IsMethod && name is ("陥落状態" or "陷落状态"))
                        Require(label.Arg.Length == 0 || (label.Arg.Length == 1 && label.Arg[0].IsInteger
                                && !ReferenceMethod(label) && label.Def[0] != null), "fallen method signature");
                    labelDic.AddLabel(label);
                }
                // A later method must not shadow any bank in a fixed-cell signature.
                Require(!cellBanks.Overlaps(packageMethods.Keys) && !cellBanks.Overlaps(builtins), "parameter conflict");
                Require(names.Contains("SYSTEM_TITLE"), "missing title");
                labelDic.SortLabels();
                Require(labelDic.GetNonEventLabel("SYSTEM_TITLE") != null, "title spelling");
                stage = "instructions";
                // Check conflicts across the whole package, including later declarations.
                nativeBuiltins = new HashSet<string>(PureBuiltins.Where(name => !names.Contains(name)), StringComparer.Ordinal);
                if (!names.Contains("RAND")) nativeBuiltins.Add("RAND"); // Only through the effectful RandomRange operand.
                // Seal both roles before binding any caller, independent of source order.
                referenceExtents = new Dictionary<FunctionLabelLine, int>();
                writerExtents = new Dictionary<FunctionLabelLine, int[]>();
                foreach (int arity in new[] { 3, 2 })
                    for (int i = 0; i < labels.Length; ++i)
                    {
                        var candidate = labels[i];
                        if (arity == 2 && !candidate.IsMethod && ReferenceMethod(candidate))
                            writerExtents.Add(candidate, WriterExtent(units[i], candidate));
                        if (candidate.IsMethod && candidate.MethodType == EraType.Integer && candidate.Arg.Length == arity && ReferenceMethod(candidate))
                            referenceExtents.Add(candidate, CheckMixedBody(units[i], arity == 3));
                    }
                for (int i = 0; i < units.Length; ++i)
                {
                    var label = labels[i];
                    Require(label.IsEvent ? labelDic.GetEventLabels(label.LabelName)?.Any(group => group.Contains(label)) == true
                                         : labelDic.GetNonEventLabel(label.LabelName) == label, "label conflict");
                    Assemble(units[i], label);
                }
                stage = "link";
                bool hasDynamicCall = false;
                foreach (var label in labels)
                {
                    nestCheck(label);
                    // CALLF.SetJumpTo requires a complete dictionary. Do not publish it on failed validation.
                    labelDic.Initialized = true;
                    try { setJumpTo(label); }
                    finally { labelDic.Initialized = false; }
                    for (LogicalLine line = label.NextLine; line is not NullLine; line = line.NextLine)
                    {
                        if (line is GotoLabelLine) continue;
                        if (line is not InstructionLine op) throw Reject("invalid native line");
                        Require(!line.IsError && op.Argument != null, "native link");
                        if (op.FunctionCode is FunctionCode.PRINTDATA or FunctionCode.PRINTDATAL or FunctionCode.PRINTDATAW
                                or FunctionCode.PRINTDATAD or FunctionCode.PRINTDATADL or FunctionCode.PRINTDATADW)
                            Require(op.Argument is PrintDataArgument && op.JumpTo is InstructionLine { FunctionCode: FunctionCode.ENDDATA } end
                                    && end.ParentLabelLine == label && op.dataList is { Count: > 0 }
                                    && op.dataList.All(group => group.Count > 0 && group.All(row => row.ParentLabelLine == label
                                        && row.FunctionCode is FunctionCode.DATA or FunctionCode.DATAFORM
                                        && row.Argument is ExpressionArgument { Term.IsString: true })), "print data link");
                        if (op.FunctionCode == FunctionCode.GOTO)
                            Require(op.Argument.IsConst && op.JumpTo is GotoLabelLine anchor && anchor.ParentLabelLine == label
                                    && anchor.LabelName == op.Argument.ConstStr && anchor.NextLine is InstructionLine, "forward link");
                        if (op.FunctionCode is FunctionCode.CALLFORM or FunctionCode.TRYCALLFORM
                            or FunctionCode.TRYCCALLFORM or FunctionCode.TRYCJUMPFORM)
                        {
                            bool required = op.FunctionCode == FunctionCode.CALLFORM;
                            // Only the host resolves the name; nestCheck links both boundaries of a TRYC.
                            bool jumping = op.FunctionCode == FunctionCode.TRYCJUMPFORM;
                            Require(op.Function.IsJump() == jumping && op.Function.IsTry() == !required, "dynamic transfer");
                            if (jumping || op.FunctionCode == FunctionCode.TRYCCALLFORM)
                                Require(op.JumpToEndCatch is InstructionLine { FunctionCode: FunctionCode.CATCH } handler
                                        && handler.ParentLabelLine == label && handler.JumpToEndCatch is InstructionLine
                                            { FunctionCode: FunctionCode.ENDCATCH } finish && finish.ParentLabelLine == label, "catch link");
                            Require(op.Argument is SpCallArgment form && !form.IsConst && form.SubNames.Length == 0
                                    && (!jumping || form.RowArgs.Length <= 1)
                                    && form.FuncnameTerm is PackageProcedureName procedure && procedure.Required == required
                                    && form.CallFunc == null && form.UDFArgument == null && op.JumpTo == null, "dynamic call");
                            hasDynamicCall = true;
                        }
                        else if (op.FunctionCode == FunctionCode.CALLFORMF)
                        {
                            Require(op.Argument is SpCallFArgment { IsConst: false, FuncnameTerm: PackageMethodName,
                                    FuncTerm: null, SubNames.Length: 0 } && op.JumpTo == null, "dynamic method link");
                            hasDynamicCall = true;
                        }
                        else if (op.FunctionCode == FunctionCode.CALLF)
                            Require(op.Argument is SpCallFArgment { IsConst: true } callf
                                    && callf.FuncTerm is MinorShift.Emuera.GameData.Function.UserDefinedMethodTerm bound
                                    && bound.Call.TopLabel == labelDic.GetNonEventLabel(callf.ConstStr), "method target mismatch");
                        else if (op.Argument is SpCallArgment call)
                            Require(call.IsConst && call.CallFunc != null && call.UDFArgument != null && op.JumpTo == call.CallFunc.TopLabel
                                    && call.CallFunc.TopLabel.LabelName == call.ConstStr, "target mismatch");
                    }
                }
                Require(useCallForm == hasDynamicCall, "unexpected dynamic link");
                Require(noError && !ParserMediator.HasWarning, "native validation");
                labelDic.Initialized = true;
                Console.WriteLine("N01: verified native package");
                return true;
            }
            catch (Exception e)
            {
                // A selected package is a process boundary. No interactive legacy error menu or retry.
                Console.Error.WriteLine($"N01 {stage} rejected: {(e is InvalidDataException ? e.Message : e.GetType().Name)}");
                // The loader can run on the native worker. Only the scene owner may stop it.
                Godot.Callable.From(NextWorkbench.RejectN01).CallDeferred();
                return false;
            }
            finally
            {
                parentProcess.scaningLine = null;
                nativeUnits = null; nativeLabels = null; nativeBuiltins = null; packageMethods = null;
                sharedNames = null; privateNames = null; referenceExtents = null; writerExtents = null;
            }
        }

        private void Declare(J unit, FunctionLabelLine label, int source, ref int cells, HashSet<string> cellBanks)
        {
            int LocalSize(string field, string bank)
            {
                J value = unit.GetProperty(field);
                if (Nil(value)) return 0; // Let the host choose its normal default.
                Require(!label.IsEvent && !GlobalStatic.IdentifierDictionary.getLocalIsForbid(bank), "local declaration");
                return Number(value, 65536, 1);
            }
            // Local tokens are created on first lookup, so set lengths before binding any slots.
            label.LocalLength = LocalSize("localSize", "LOCAL");
            label.LocalsLength = LocalSize("localsSize", "LOCALS");
            Require((cells += label.LocalLength + label.LocalsLength) <= 8000000, "local limits");
            var locals = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var parameters = Items(unit.GetProperty("params"), 256);
            var vectors = new Dictionary<string, int>(StringComparer.Ordinal);
            privateNames = new HashSet<string>(StringComparer.Ordinal);
            var textScalar = new HashSet<string>(StringComparer.Ordinal);
            var references = new HashSet<string>(StringComparer.Ordinal);
            foreach (var d in Items(unit.GetProperty("private"), 1024))
            {
                Position(source, d.GetProperty("at"));
                var name = Id(d.GetProperty("name"));
                Require(!sharedNames.Contains(name) && locals.Add(name), "private limits");
                string error = "";
                int severity = 0;
                GlobalStatic.IdentifierDictionary.CheckUserPrivateVarName(ref error, ref severity, name.ToUpper());
                Require(!Banks.Contains(name.ToUpperInvariant()) && severity == 0, "private declaration");
                if (d.GetProperty("type").ValueEquals("PrivateRef"))
                {
                    Typed(d, "PrivateRef", "name", "text", "at");
                    // A private REF borrows the caller's array on entry. The declaration
                    // has rank one but no allocated cells or default element.
                    Require((label.IsMethod || (!label.IsSystem && !label.IsEvent))
                            && label.AddPrivateVariable(new UserDefinedVariableData {
                        Name = Config.ICVariable ? name.ToUpper() : name, TypeIsStr = d.GetProperty("text").GetBoolean(),
                        Private = true, Static = false, Reference = true, Dimension = 1, Lengths = new int[1]
                    }), "reference declaration");
                    references.Add(name);
                    continue;
                }
                bool text = d.GetProperty("type").ValueEquals("PrivateText");
                bool matrix = d.GetProperty("type").ValueEquals("PrivateMatrix");
                if (matrix) Typed(d, "PrivateMatrix", "name", "size", "dynamic", "at", "second", "initial");
                else Typed(d, text ? "PrivateText" : "Private", "name", "size", "dynamic", "at", "initial", "const");
                int size = Number(d.GetProperty("size"), text ? 65536 : 1_000_000, 1);
                // Bound the second axis before multiplying so neither the product nor the budget can wrap.
                int second = matrix ? Number(d.GetProperty("second"), 1_000_000 / size, 1) : 1;
                Require((cells += size * second) <= 8_000_000, "private limits");
                bool isStatic = !d.GetProperty("dynamic").GetBoolean();
                bool constant = !matrix && d.GetProperty("const").GetBoolean();
                Require(!constant || isStatic, "dynamic constant");
                Require(!matrix || isStatic, "dynamic private matrix");
                // PrivateInt1DVariableToken.In copies DefaultInt into each new frame.
                var initial = Items(d.GetProperty("initial"), !matrix && (isStatic || !text) ? size : 0, constant ? size : 0);
                if (!text && !matrix && isStatic && !constant && initial.Length == 0)
                {
                    if (size == 1) privateNames.Add(name);
                    else vectors.Add(name, size);
                }
                if (text && !constant && size == 1 && initial.Length == 0) textScalar.Add(name);
                Require(label.AddPrivateVariable(new UserDefinedVariableData {
                    Name = Config.ICVariable ? name.ToUpper() : name, Private = true, Static = isStatic,
                    Dimension = matrix ? 2 : 1, Lengths = matrix ? new[] { size, second } : new[] { size },
                    TypeIsStr = text, Const = constant,
                    DefaultStr = text && initial.Length > 0 ? initial.Select(Text).ToArray() : null,
                    DefaultInt = !text && initial.Length > 0 ? initial.Select(n => n.GetInt64()).ToArray() : null
                }), "private declaration");
                if (constant) Require(label.GetPrivateVariable(Config.ICVariable ? name.ToUpper() : name)
                    is { IsStatic: true, IsConst: true, IsArray1D: true } token
                    && (text ? token.IsString : token.IsInteger), "private constant");
            }
            if (vectors.Count != 0 && parameters.Any(p => vectors.ContainsKey(Id(p.GetProperty("dest").GetProperty("bank")))))
            {
                Require(references.Count == 0 && parameters.Length is >= 2 and <= 17, "fixed cell arity");
                // Before adding text scalars, privateNames contains only eligible integer scalars.
                foreach (J p in parameters)
                {
                    string bank = Id(p.GetProperty("dest").GetProperty("bank"));
                    Require(privateNames.Contains(bank) || vectors.ContainsKey(bank), "fixed cell declaration");
                    privateNames.Add(bank);
                    cellBanks.Add(bank);
                }
            }
            privateNames.UnionWith(textScalar);
            bool writer = references.Count != 0 && !label.IsMethod;
            bool mixed = references.Count != 0 && label.IsMethod && label.MethodType == EraType.Integer;
            bool textPair = writer && references.Count == 2;
            if (writer)
                Require((textPair ? parameters.Length == 2 : references.Count == 1 && parameters.Length is 1 or 2)
                        && label.LocalLength == 0 && label.LocalsLength == 0
                        && locals.Count == (parameters.Length == 2 && !parameters[1].GetProperty("dest").GetProperty("bank").ValueEquals("ARG") ? 2 : 1),
                        "reference writer signature");
            else if (mixed)
                Require(parameters.Length is 2 or 3 && references.Count == parameters.Length - 1, "mixed reference arity");
            else
                Require(references.Count == 0 || references.Count == parameters.Length && parameters.Length <= 17, "reference arity");
            Require(parameters.Length == 0 || (!label.IsEvent && label.LabelName is not ("SYSTEM_TITLE" or "SYSTEM_LOADEND")), "system arity");
            label.Arg = new VariableTerm[parameters.Length];
            label.Def = new SingleTerm[parameters.Length];
            var seen = new HashSet<(string, int)>();
            for (int i = 0; i < parameters.Length; ++i)
            {
                J p = parameters[i];
                Typed(p, "Parameter", "dest", "default");
                J dest = p.GetProperty("dest"), value = p.GetProperty("default");
                string bank = Id(dest.GetProperty("bank"));
                int idx = Number(Items(dest.GetProperty("indices"), 1, 1)[0], 65535);
                Require(seen.Add((bank, idx)), "duplicate parameter");
                // Mixed signatures: (str[] REF, int) and (str[] REF, int, int[] REF).
                if (writer && !textPair && i == 1)
                    Require(idx == 0 && value.GetInt64() == 0 && (bank == "ARG" || privateNames.Contains(bank) && !textScalar.Contains(bank)),
                            "reference writer scalar");
                if (references.Count != 0 && (writer ? textPair || i == 0 : !mixed || i != 1))
                {
                    Typed(dest, "Slot", "bank", "indices");
                    Require(references.Contains(bank) && idx == 0 && Nil(value), "reference parameter");
                    var token = label.GetPrivateVariable(Config.ICVariable ? bank.ToUpper() : bank);
                    Require(token is ReferenceToken { IsPrivate: true, Dimension: 1, IsOut: false }
                            && (!textPair || token.IsString && (i == 0 || token != label.Arg[0].Identifier))
                            && (!mixed || (i == 0 ? token.IsString : token.IsInteger)), "reference identity");
                    label.Arg[i] = new VariableTerm(token, new IOperandTerm[] { new SingleTerm(0) });
                    // Def[i] stays null. ConvertArg must receive an actual array for every REF.
                    continue;
                }
                if (bank is "TARGET" or "PLAYER")
                {
                    // Unlike ARG this global cell is not restored on return. Def stays null.
                    bool playerProcedure = bank == "PLAYER" && !label.IsMethod && !label.IsSystem && !label.IsEvent;
                    Require(parameters.Length == 1 && idx == 0 && Nil(value) && locals.Count == 0
                            && (playerProcedure || label.IsMethod && label.MethodType == EraType.Integer)
                            && label.LocalLength == 0 && label.LocalsLength == 0,
                            "global role parameter");
                    var cell = Slot(dest, write: true);
                    Require(cell.Identifier.Code == (bank == "TARGET" ? VariableCode.TARGET : VariableCode.PLAYER)
                            && !cell.Identifier.IsPrivate, "global role identity");
                    label.Arg[i] = cell;
                    continue;
                }
                bool text = bank == "ARGS" || textScalar.Contains(bank);
                if (mixed) Require(!text && value.ValueKind == JsonValueKind.Number && idx == 0
                        && privateNames.Contains(bank), "mixed value parameter");
                label.Def[i] = text ? Literal(value) : new SingleTerm(value.GetInt64());
                if (bank == "ARG") label.ArgLength = Math.Max(label.ArgLength, idx + 1);
                else if (bank == "ARGS") label.ArgsLength = Math.Max(label.ArgsLength, idx + 1);
                else Require(!label.IsSystem && parameters.Length <= 17 && privateNames.Contains(bank)
                             && (vectors.TryGetValue(bank, out int size) ? idx < size : idx == 0), "private parameter");
                // Bind to the actual private token, not a snapshot. The host calls In before
                // assigning parameters and Out on return, including recursive dynamic strings.
                var arg = label.Arg[i] = Slot(dest, !text, parameter: true);
                Require(arg.GetEraType() == label.Def[i].GetEraType() && !arg.Identifier.IsConst && !arg.Identifier.IsCalc,
                        "parameter type");
                if (bank is not ("ARG" or "ARGS"))
                    Require(arg.Identifier == label.GetPrivateVariable(Config.ICVariable ? bank.ToUpper() : bank), "parameter identity");
            }
        }
    }
}
