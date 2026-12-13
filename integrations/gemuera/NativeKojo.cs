#nullable enable
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Globalization;
using System.Linq;
using System.Text.RegularExpressions;
using MinorShift.Emuera;
using MinorShift.Emuera.GameProc;
using MinorShift.Emuera.GameData.Expression;

namespace EraTW.Next.GEmuera;

/// <summary>Observes the existing VM stack and writes into its existing journal.</summary>
internal static class NativeKojo
{
    internal sealed class Call(long id, long root, Call? parent, KojoSource source,
        long epoch, long? commandRequest, string? eventName, long? eventNumber)
    {
        internal readonly long Id = id, Root = root, Epoch = epoch;
        internal readonly Call? Parent = parent;
        internal readonly KojoSource Source = source;
        internal readonly long? CommandRequest = commandRequest, EventNumber = eventNumber;
        internal readonly string? Event = eventName;
        internal KojoAuthor? Author;
        internal string Route = "unknown";
    }

    private static readonly Regex Resolver = new(@"^M_KOJO_K\d+(?:_\d+)?$", RegexOptions.CultureInvariant);
    private static readonly Regex AuthorRoute = new(@"^M_KOJO.*_MESSAGE_(?:S?COM|ENCOUNTER|EVENT)_K\d+(?:_|$)",
        RegexOptions.CultureInvariant);
    private static readonly HashSet<string> Dispositions = new(StringComparer.Ordinal) {
        "unknown", "original", "intentional-silence", "explicit-refusal", "supplementable"
    };
    private static readonly Dictionary<(string, string, int), KojoAnnotation> Annotations = [];
    private static bool _enabled, _configured;
    private static long _epoch, _callId, _fragmentId;
    private static string? _error;
    private static Call? _last;
    private static long? _settledRequest;

    internal static long ContentEpoch => _epoch;
    internal static bool Enabled => _enabled && NextBridge.IsOwnerThread;
    internal static Call? Current => !Enabled ? null : GlobalStatic.Process?.State?.NextRegionCalls
        .LastOrDefault(c => c.NextKojoCall?.Epoch == _epoch)?.NextKojoCall;

    internal static void Begin(KojoProfile? profile)
    {
        _enabled = false; _configured = profile is not null; _epoch = 1;
        _callId = 0; _fragmentId = 0; _last = null; _settledRequest = null; _error = null;
        Annotations.Clear();
        if (profile is null) return;
        foreach (var item in profile.Annotations ?? [])
        {
            if (item is null || string.IsNullOrWhiteSpace(item.File) || item.Line < 1 || string.IsNullOrWhiteSpace(item.Function) ||
                !Dispositions.Contains(item.Disposition) || item.Voice is not ("unknown" or "narrator" or "character") ||
                (item.Voice == "character" ? item.CharacterNumber is null or < 0 : item.CharacterNumber is not null) ||
                NativeRegion.Resolve(new(item.File, item.Line, item.Function)) is null ||
                !Annotations.TryAdd((item.File.ToUpperInvariant(), item.Function.ToUpperInvariant(), item.Line), item))
            {
                _error = "Invalid, duplicate or unbound kojo annotation; original output remains authoritative.";
                Annotations.Clear();
                return;
            }
        }
        _enabled = true;
    }

    private static KojoSource Source(LogicalLine? line, string? function = null)
    {
        var label = line as FunctionLabelLine ?? line?.ParentLabelLine;
        string name = function ?? label?.LabelName ?? "";
        var raw = new NativeSource(line?.Position?.Filename ?? "", line?.Position?.LineNo ?? 0, name);
        var bound = NativeRegion.Resolve(raw);
        return new(bound?.File ?? raw.File.Replace('\\', '/'), raw.Line, name,
            label?.Position?.LineNo ?? 0, bound?.Revision);
    }

    private static KojoAnnotation? Annotation(KojoSource source) =>
        source.Revision is not null && Annotations.TryGetValue(
            (source.File.ToUpperInvariant(), source.Function.ToUpperInvariant(), source.Line), out var item) ? item : null;

    private static long? Target => GlobalStatic.VEvaluator is null ? null : GlobalStatic.VEvaluator.TARGET;

    private static KojoTrace Trace(Call call, string phase, KojoSource source,
        string? instruction = null, KojoSource? selected = null, long? result = null, string? boundary = null)
    {
        var annotation = Annotation(source);
        return new(phase, call.Epoch, call.Root, call.Id, call.Parent?.Id, call.CommandRequest,
            source, Target, call.Event, call.EventNumber, call.Author,
            call.Route, annotation?.Disposition ?? "unknown",
            instruction, selected, result, boundary);
    }

    private static void Emit(KojoTrace trace) =>
        NextBridge.Record("kojo", source: new(trace.Source.File, trace.Source.Line, trace.Source.Function), kojo: trace);

    internal static void Enter(CalledFunction called, UserDefinedFunctionArgument? args)
    {
        if (!NextBridge.IsOwnerThread) return;
        string label = called.CurrentLabel.LabelName;
        // Lifecycle identity remains observable without enabling detailed kojo tracing.
        // LOAD can keep the same VM SessionId; resource readers must discard that old epoch.
        if (label.Equals("SYSTEM_TITLE", StringComparison.OrdinalIgnoreCase) ||
            label.Equals("EVENTFIRST", StringComparison.OrdinalIgnoreCase) ||
            label.Equals("EVENTLOAD", StringComparison.OrdinalIgnoreCase))
        {
            if (_enabled && _last is { } previous)
                Emit(Trace(previous, "reset", Source(called.CurrentLabel), boundary: label.ToUpperInvariant()));
            _epoch++; _last = null; _settledRequest = null;
            return;
        }
        if (!_enabled) return;
        string name = label.ToUpperInvariant();
        var parent = GlobalStatic.Process.State.NextRegionCalls
            .LastOrDefault(c => !ReferenceEquals(c, called) && c.NextKojoCall?.Epoch == _epoch)?.NextKojoCall;
        // A fixed adapter scope, not a general hook language. Helpers use the real stack.
        if (parent is null && name is not ("COM300" or "KOJO_MESSAGE_SEND")) return;
        var source = Source(called.CurrentLabel);
        long id = ++_callId;
        var action = NativeRegion.CurrentAction;
        long? command = parent?.CommandRequest ??
            (action is { FollowingRequestId: null } ? action.RequestId : null);
        var call = new Call(id, parent?.Root ?? id, parent, source, _epoch, command,
            name == "KOJO_MESSAGE_SEND" ? args?.TransporterStr.FirstOrDefault() : parent?.Event,
            name == "KOJO_MESSAGE_SEND" && args?.TransporterInt.Length > 1 ? args.TransporterInt[1] : parent?.EventNumber);
        call.Author = name == "KOJO_MESSAGE_SEND" ? null : parent?.Author;
        call.Route = name == "KOJO_MESSAGE_SEND" ? "unknown" : parent?.Route ?? "unknown";
        if (source.Revision is not null)
        {
            if (AuthorRoute.IsMatch(name)) call.Route = name.EndsWith("_00", StringComparison.Ordinal) ? "author-generic" : "author-specific";
            else if (name == "TRAIN_MESSAGE") call.Route = "native-generic";
        }
        called.NextKojoCall = call;
        _last = call;
        Emit(Trace(call, "enter", source, selected: called.ReturnAddress is null ? null : Source(called.ReturnAddress)));
    }

    internal static void Returned(CalledFunction called, long? result)
    {
        if (!Enabled || called.NextKojoCall is not { } call || call.Epoch != _epoch) return;
        if (call.Source.Revision is not null && Resolver.IsMatch(call.Source.Function.ToUpperInvariant()))
        {
            // These are already assigned original values. No expression evaluation / call / RNG.
            var selection = new KojoAuthor(call.Id, call.Source, result,
                NativeRegion.ReadValue("RESULTS", 0) as string, NativeRegion.ReadValue("RESULTS", 1) as string);
            call.Author = selection;
            // A resolver changes this dispatch, not an unrelated previous or outer dispatch.
            for (var parent = call.Parent; parent is not null; parent = parent.Parent)
                if (parent.Source.Function.Equals("KOJO_MESSAGE_SEND", StringComparison.OrdinalIgnoreCase))
                { parent.Author = selection; break; }
        }
        var line = GlobalStatic.Process.State.CurrentLine;
        bool explicitReturn = line is InstructionLine instruction &&
            instruction.Function.Name is "RETURN" or "RETURNF" &&
            ReferenceEquals(line.ParentLabelLine, called.CurrentLabel);
        Emit(Trace(call, "return", explicitReturn ? Source(line) : call.Source,
            result: result, boundary: explicitReturn ? "function-return-not-settlement" : "implicit-return-not-settlement"));
        _last = call.Parent ?? call;
        called.NextKojoCall = null;
    }

    internal static Call? BeforeInstruction(InstructionLine instruction)
    {
        if (!Enabled) return null;
        string name = instruction.Function.Name;
        return name is "IF" or "SIF" or "SELECTCASE" ||
            name.Contains("GOTO", StringComparison.Ordinal) || name.Contains("JUMP", StringComparison.Ordinal) ||
            name.StartsWith("TRYC", StringComparison.Ordinal) ? Current : null;
    }

    internal static void AfterInstruction(Call? call, InstructionLine instruction, LogicalLine? selected)
    {
        if (!Enabled || call is null || call.Epoch != _epoch) return;
        // Read the VM's chosen destination, never evaluate the condition a second time.
        Emit(Trace(call, "control", Source(instruction), instruction.Function.Name, Source(selected),
            boundary: "observed-control-destination"));
    }

    internal static KojoContext? OutputContext()
    {
        var call = Current;
        if (call is null) return null;
        var source = Source(GlobalStatic.Process.State.CurrentLine);
        var annotation = Annotation(source);
        var voice = annotation is { Voice: not "unknown" }
            ? new KojoVoice(annotation.Voice, annotation.CharacterNumber, "reviewed-exact-source-statement")
            : new KojoVoice("unknown", null, "no-explicit-speaker-evidence; target-is-not-speaker");
        string route = source.Revision is null ? "unknown" : call.Route;
        string disposition = annotation?.Disposition ?? "unknown";
        if (source.Revision is null) { voice = new("unknown", null, "unbound-source"); }
        return new(_epoch, call.Root, call.Id, ++_fragmentId, call.CommandRequest, source, Target,
            call.Author, route, disposition, voice);
    }

    internal static KojoTrace? Mutation(string kind) => Current is { } call
        ? Trace(call, "display", Source(GlobalStatic.Process.State.CurrentLine), boundary: kind) : null;

    internal static KojoState? Snapshot() => !_configured ? null :
        new(_enabled ? "observed" : "unavailable", _epoch, _last?.Root, _error);

    internal static KojoTrace? Boundary(NativeFrame frame)
    {
        if (!Enabled) return null;
        var call = Current ?? _last;
        if (call is null || call.Epoch != _epoch) return null;
        var action = frame.Region?.Action;
        var source = Source(GlobalStatic.Process.State.CurrentLine);
        if (call.CommandRequest is not null && call.CommandRequest == action?.RequestId &&
            action.FollowingRequestId is { } request && _settledRequest != request)
        {
            _settledRequest = request;
            return Trace(call, "settlement", source, boundary: "H04-following-native-train-wait");
        }
        return Current is not null && frame.RequestId >= 0
            ? Trace(call, "wait", source, boundary: frame.InputType) : null;
    }

    internal static ImmutableArray<KojoSpan> Slice(ImmutableArray<KojoSpan> spans, int start, int length)
    {
        var result = ImmutableArray.CreateBuilder<KojoSpan>();
        foreach (var span in spans)
        {
            int a = Math.Max(start, span.Start), b = Math.Min(start + length, span.Start + span.Length);
            if (b > a) result.Add(span with { Start = a - start, Length = b - a,
                OriginOffset = span.OriginOffset + a - span.Start });
        }
        return result.ToImmutable();
    }
}
