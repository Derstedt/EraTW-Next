#nullable enable
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using MinorShift.Emuera;
using MinorShift.Emuera.GameProc;
using MinorShift.Emuera.GameData.Expression;

namespace EraTW.Next.GEmuera;

internal static partial class NativeRegion
{
    private sealed record Profile(string Adapter, string Id, Dictionary<string, string> Files,
        KojoProfile? Kojo = null, FieldBinding[]? Observations = null);
    // Reviewed private mappings, never expressions or inferred TW indices. Files
    // supplies the required byte revision; functions/phases constrain visibility.
    private sealed record FieldBinding(string Key, string Variable, long[] Indices, string Unit,
        string File, string[] Functions, string[] Phases);
    private sealed record BoundFile(string Relative, string Full, string Revision);
    internal sealed class Call(string name, RegionSource source, long[] args, string[] strings)
    {
        internal readonly string Name = name;
        internal readonly RegionSource Source = source;
        internal readonly long[] Args = args;
        internal readonly string[] Strings = strings;
        internal readonly List<string> Printed = [];
        internal RegionAction? Action;
        internal readonly Guid Session = _session;
        internal readonly long Generation = _generation;
        internal bool CanSettle;
    }

    private static readonly HashSet<string> Observed = new(StringComparer.Ordinal) {
        "SYSTEM_TITLE", "EVENTFIRST", "EVENTLOAD", "SHOW_STATUS", "SHOW_USERCOM",
        "DRAW_MAP", "DRAW_COLOREDMAP", "GETMAP", "CAN_MOVE", "MAP_CAN_MOVE", "SKIP_MOVE",
        "TARGET_CHANGE", "INFO_TARGET_BUTTON", "INFO_TARGET_SITUATION", "INFO_BASE",
        "SHOW_EQUIP_2", "LOOK_AT", "INFO_GPS"
    };
    private static readonly Dictionary<string, BoundFile> Files = new(StringComparer.OrdinalIgnoreCase);
    private static readonly List<RegionTile> Tiles = [];
    private static readonly Dictionary<(long, long, long, long?, string), RegionGate> Gates = [];
    private static readonly Dictionary<long, (long?, RegionSource)> Commands = [];
    private static readonly Dictionary<long, ImmutableArray<RegionField>> Vitals = [];
    private static readonly Dictionary<long, ImmutableArray<RegionField>> Relations = [];
    private static readonly Dictionary<(string, long?), RegionPresentation> Presentations = [];
    private static ImmutableArray<string> _layout = [];
    private static RegionAction? _movement, _action, _trainReturned;
    private static RegionSource? _trainMenuSource;
    private static FieldBinding[] _bindings = [];
    private static long _generation;
    private static string? _profile, _error;
    private static bool _enabled;
    private static string? _profilePath, _gameRoot;
    private const string N01Profile = "n01-tw-a-4910";
    private static (HashSet<string> Sources, string Revision)? _nativePack;
    private static long? _mapArea, _mapFrom;
    private static string? _mapMode;
    private static Guid _session;

    public static void Configure(string? path, string gameRoot)
    {
        _profilePath = path;
        _gameRoot = Path.GetFullPath(gameRoot);
    }

    public static void Begin(Guid session)
    {
        _session = session; _generation = 0; _bindings = [];
        NativeKojo.Begin(null);
        Clear();
        Files.Clear(); _nativePack = null; _profile = null; _error = null; _enabled = false;
        if (_profilePath is null || ErbLoader.N01Selected) return;
        try
        {
            var profile = JsonSerializer.Deserialize<Profile>(File.ReadAllBytes(_profilePath))
                ?? throw new InvalidDataException("Region profile must be an object.");
            if (profile.Adapter != "tw-a-4910" || string.IsNullOrWhiteSpace(profile.Id) ||
                profile.Files is not { Count: > 0 })
                throw new InvalidDataException("Unsupported or incomplete region profile.");
            var erb = NativePaths.Resolve(Path.Combine(_gameRoot!, "ERB"), true);
            var counts = Directory.EnumerateFiles(erb, "*", SearchOption.AllDirectories)
                .GroupBy(Path.GetFileName, StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g => g.Key!, g => g.Count(), StringComparer.OrdinalIgnoreCase);
            foreach (var (relative, revision) in profile.Files)
            {
                if (!relative.StartsWith("ERB/", StringComparison.OrdinalIgnoreCase) ||
                    relative.Contains('\\') || Path.IsPathRooted(relative) ||
                    relative.Split('/').Any(p => p is "" or "." or "..") ||
                    revision is null || revision.Length != 64 || !revision.All(Uri.IsHexDigit))
                    throw new InvalidDataException("Region sources require relative ERB paths and SHA256.");
                string full = NativePaths.Resolve(Path.Combine(_gameRoot!, relative));
                string basename = Path.GetFileName(full);
                using var stream = File.OpenRead(full);
                if (!counts.TryGetValue(basename, out int count) || count != 1 ||
                    !Convert.ToHexString(SHA256.HashData(stream)).Equals(revision, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("Region source is changed or ambiguous: " + relative);
                Files.Add(basename, new(relative, full, revision.ToUpperInvariant()));
            }
            ValidateBindings(profile.Observations ?? []);
            _bindings = profile.Observations ?? [];
            _profile = profile.Id; _enabled = true;
            NativeKojo.Begin(profile.Kojo);
        }
        catch (Exception error) when (error is IOException or InvalidDataException or UnauthorizedAccessException or
            JsonException or ArgumentException)
        {
            // Optional projection cannot prevent the original game from running.
            Files.Clear(); _bindings = []; _enabled = false; _error = error.Message;
        }
    }

    internal static void BindVerifiedN01(IEnumerable<string> executableSources, string revision)
    {
        if (!NextBridge.IsOwnerThread || _profilePath != N01Profile) return;
        // Source IDs come from the linked packet; none is an on-disk script path.
        _nativePack = (new(executableSources, StringComparer.Ordinal), revision);
        _profile = N01Profile;
        _enabled = true;
        NativeKojo.Begin(new());
    }

    private static void ValidateBindings(FieldBinding[] bindings)
    {
        if (bindings.Length > 32)
            throw new InvalidDataException("At most 32 explicit region observations are supported.");
        var keys = new HashSet<string>(StringComparer.Ordinal);
        foreach (var item in bindings)
        {
            if (item is null || !Identifier(item.Key) || !keys.Add(item.Key) ||
                !Identifier(item.Variable) || item.Variable != item.Variable.ToUpperInvariant() ||
                item.Indices is null || item.Indices.Length > 3 || item.Indices.Any(i => i < 0) ||
                string.IsNullOrWhiteSpace(item.Unit) || item.Unit.Length > 64 || item.Unit.Any(char.IsControl) ||
                item.File is null || !Files.Values.Any(f => f.Relative == item.File) ||
                item.Functions is not { Length: > 0 and <= 16 } ||
                item.Functions.Any(f => !Identifier(f) || f != f.ToUpperInvariant()) ||
                item.Phases is not { Length: > 0 and <= 4 } ||
                item.Phases.Any(p => p is not ("before" or "after" or "waiting" or "following-train-wait")))
                throw new InvalidDataException("Invalid, duplicate or unbound region observation mapping.");
        }
    }

    private static bool Identifier(string? value) => value is { Length: > 0 and <= 64 } &&
        (char.IsLetter(value[0]) || value[0] == '_') && value.All(c => char.IsLetterOrDigit(c) || c == '_');

    internal static void ResetAfterLoad() => Clear();

    private static void Clear()
    {
        ++_generation;
        _trainReturned = null; _trainMenuSource = null;
        Tiles.Clear(); Gates.Clear(); Commands.Clear(); Vitals.Clear(); Relations.Clear();
        Presentations.Clear(); _layout = []; _movement = null; _action = null;
        _mapArea = null; _mapFrom = null; _mapMode = null;
    }

    internal static RegionAction? CurrentAction => _action;

    private static bool IsCommand(string name) => name.StartsWith("COM", StringComparison.Ordinal) &&
        long.TryParse(name.AsSpan(3), NumberStyles.None, CultureInfo.InvariantCulture, out _);
    private static bool IsGate(string name) => name.StartsWith("COM_ABLE", StringComparison.Ordinal) &&
        long.TryParse(name.AsSpan(8), NumberStyles.None, CultureInfo.InvariantCulture, out _);

    internal static RegionSource? Resolve(NativeSource? source)
    {
        if (!_enabled || source is null) return null;
        if (_nativePack is { } pack)
            return pack.Sources.Contains(source.File)
                ? new(source.File, source.Line, source.Function, pack.Revision) : null;
        string normalized = source.File.Replace('\\', '/');
        if (!Files.TryGetValue(Path.GetFileName(normalized), out var file)) return null;
        if (!normalized.Equals(Path.GetFileName(file.Full), StringComparison.OrdinalIgnoreCase) &&
            !normalized.Equals(file.Relative, StringComparison.OrdinalIgnoreCase) &&
            !normalized.Equals(file.Relative[4..], StringComparison.OrdinalIgnoreCase) &&
            !normalized.Equals(file.Full.Replace('\\', '/'), StringComparison.OrdinalIgnoreCase))
            return null;
        return new(file.Relative, source.Line, source.Function, file.Revision);
    }

    internal static NativeSource? OutputOrigin()
    {
        if (!_enabled || !NextBridge.IsOwnerThread) return null;
        var line = GlobalStatic.Process?.State?.CurrentLine;
        return line is null ? null : new(line.Position?.Filename ?? "", line.Position?.LineNo ?? 0,
            line.ParentLabelLine?.LabelName ?? "");
    }

    internal static void Enter(CalledFunction call, UserDefinedFunctionArgument? args)
    {
        if (!_enabled || !NextBridge.IsOwnerThread) return;
        call.NextRegionCall = null;
        string name = call.FunctionName.ToUpperInvariant();
        // Invalidation does not depend on trusting the newly loaded source.
        // A suspended old call may still return; its generation must not revive it.
        if (name is "SYSTEM_TITLE" or "EVENTFIRST" or "EVENTLOAD") { Clear(); return; }
        if (name is "SHOW_STATUS" or "SHOW_USERCOM") _trainMenuSource = null;
        if (!Observed.Contains(name) && !IsGate(name) && !IsCommand(name)) return;
        var label = call.CurrentLabel;
        var source = Resolve(new(label.Position.Filename, label.Position.LineNo, name));
        if (source is null) return;
        var trace = new Call(name, source, args?.TransporterInt.ToArray() ?? [],
            args?.TransporterStr.ToArray() ?? []);
        call.NextRegionCall = trace;
        if (name == "SHOW_STATUS")
        {
            Vitals.Clear(); Relations.Clear(); Presentations.Clear(); Commands.Clear();
            Tiles.Clear(); Gates.Clear(); _layout = []; _mapArea = null; _mapFrom = null; _mapMode = null;
        }
        if (name == "SHOW_USERCOM") Commands.Clear();
        if (name is "DRAW_MAP" or "DRAW_COLOREDMAP")
        {
            Tiles.Clear(); Gates.Clear(); _layout = [];
            _mapArea = Number("MAIN_MAP", 0); _mapFrom = Location();
            _mapMode = trace.Strings.FirstOrDefault(s => !string.IsNullOrEmpty(s)) ?? "LOCAL";
        }
        if (name == "SKIP_MOVE" || IsCommand(name))
        {
            trace.Action = new(name, NextBridge.Latest?.RequestId ?? -1,
                name == "SKIP_MOVE" && trace.Args.Length > 1 ? trace.Args[1] : null,
                Sample("before", source), null, null, "in-progress", source);
            trace.CanSettle = IsCommand(name) && call.ReturnAddress is null && !label.IsMethod &&
                GlobalStatic.Process.State.SystemState == SystemStateCode.Train_CallComXX;
            if (name == "SKIP_MOVE") _movement = trace.Action;
            else { _action = trace.Action; _trainReturned = null; }
        }
    }

    internal static void Returned(CalledFunction call, long? returned)
    {
        var trace = call.NextRegionCall;
        if (!_enabled || trace is null || !NextBridge.IsOwnerThread) return;
        call.NextRegionCall = null;
        if (trace.Session != _session || trace.Generation != _generation) return;
        if (trace.Name == "SHOW_USERCOM") _trainMenuSource = trace.Source;
        if (trace.Name is "DRAW_MAP" or "DRAW_COLOREDMAP")
            _layout = PrivateStrings(call, trace.Name == "DRAW_MAP" ? "AA" : "MAP");
        else if (trace.Name == "GETMAP") CaptureTile(call, trace);
        else if (trace.Name is "CAN_MOVE" or "MAP_CAN_MOVE") CaptureGate(call, trace, returned);
        else if (IsGate(trace.Name))
            Commands[long.Parse(trace.Name.AsSpan(8), CultureInfo.InvariantCulture)] = (returned, trace.Source);
        else if (trace.Name == "INFO_BASE" && trace.Args.Length > 0 && trace.Printed.Count > 0)
            Vitals[trace.Args[0]] = [
                Field("BASE", [trace.Args[0], 0], "native-base-unit", trace.Source),
                Field("BASE", [trace.Args[0], 1], "native-base-unit", trace.Source)
            ];
        else if (trace.Name == "INFO_TARGET_SITUATION" && trace.Printed.Count > 0)
        {
            long target = GlobalStatic.VEvaluator.TARGET;
            Relations[target] = [Field("CFLAG", [target, 2], "native-affection-unit", trace.Source),
                Field("CFLAG", [target, 4], "native-trust-unit", trace.Source)];
        }
        if (trace.Name is "SHOW_EQUIP_2" or "LOOK_AT" or "INFO_GPS" && trace.Printed.Count > 0)
        {
            long? person = trace.Name == "INFO_GPS" ? null : GlobalStatic.VEvaluator.TARGET;
            Presentations[(trace.Name, person)] = new(trace.Name, person is null ? null : PersonId(person.Value),
                trace.Printed.ToImmutableArray(), trace.Source);
        }
        if (trace.Action is { } action)
        {
            var after = Sample("after", trace.Source);
            string progress = trace.Name != "SKIP_MOVE" ? "function-returned" :
                after.Position.Room == action.Destination ? "arrived" : "interrupted-or-diverted";
            action = action with { After = after, ReturnValue = returned, Progress = progress };
            if (trace.Name == "SKIP_MOVE") _movement = action;
            else { _action = action; _trainReturned = trace.CanSettle ? action : null; }
        }
    }

    internal static void Printed(string text)
    {
        if (!_enabled || !NextBridge.IsOwnerThread) return;
        foreach (var call in GlobalStatic.Process.State.NextRegionCalls)
        {
            var trace = call.NextRegionCall;
            if (trace is not null && trace.Session == _session && trace.Generation == _generation && trace.Name is "INFO_BASE" or "INFO_TARGET_SITUATION" or
                "SHOW_EQUIP_2" or "LOOK_AT" or "INFO_GPS") trace.Printed.Add(text);
        }
    }

    private static void CaptureGate(CalledFunction call, Call trace, long? returned)
    {
        long? area = Number("MAIN_MAP", 0), from = Location();
        if (area is null || from is null || trace.Args.Length == 0) return;
        if (trace.Name == "CAN_MOVE" && trace.Args.Length < 2) return;
        long source = trace.Name == "CAN_MOVE" ? trace.Args[0] : from.Value;
        long dest = trace.Name == "CAN_MOVE" ? trace.Args[1] : trace.Args[0];
        long? actor = trace.Name == "MAP_CAN_MOVE" ? PrivateNumber(call, "CHARA") : null;
        var gate = new RegionGate(area.Value, source, dest, actor, trace.Name, returned, trace.Source);
        Gates[(area.Value, source, dest, actor, trace.Name)] = gate;
    }

    private static void CaptureTile(CalledFunction call, Call trace)
    {
        // P_ID is an already computed active private variable. Never recompute
        // ODEKAKE/global-map transformations or call NAME_FROM_PLACE.
        long? room = PrivateNumber(call, "P_ID"), area = Number("MAIN_MAP", 0);
        var draw = GlobalStatic.Process.State.NextRegionCalls.LastOrDefault(c =>
            c.NextRegionCall is { } active && active.Session == _session &&
            active.Generation == _generation && active.Name is "DRAW_MAP" or "DRAW_COLOREDMAP");
        if (room is null || area is null || draw is null || trace.Args.Length == 0) return;
        bool colored = draw.FunctionName == "DRAW_COLOREDMAP";
        long? row = PrivateNumber(draw, colored ? "ROW" : "LINENUM");
        long? column = PrivateNumber(draw, colored ? "COLUMN" : "X_POINT");
        if (row is null || column is null) return;
        Tiles.Add(new(area.Value, room.Value, Text("STR", 8000 + room.Value), row.Value,
            colored ? column.Value - 1 : column.Value, trace.Args[0].ToString(CultureInfo.InvariantCulture), trace.Source));
    }
}
