#nullable enable
using System;
using System.Collections.Immutable;
using System.Linq;
using System.Threading;
using MinorShift.Emuera.GameView;

namespace EraTW.Next.GEmuera;

/// <summary>
/// Immutable projection only. The interpreter remains the single world-state owner.
/// All captures happen on the native worker at a quiescent boundary; the Godot
/// thread never enumerates mutable interpreter structures.
/// </summary>
internal sealed record NativeChoice(string Label, string Value);
internal sealed record NativeFrame(
    Guid SessionId, long Revision, long RequestId, string InputType, long TimeoutMs,
    string EngineState, ImmutableArray<string> Lines, ImmutableArray<NativeChoice> Choices,
    bool RequiresLegacy, string SourceFile, int SourceLine, string FunctionName,
    bool Ended = false, string? Error = null);

internal static class NextBridge
{
    public static bool Enabled { get; set; }
    private static NativeFrame? _latest;
    private static Guid _session;
    private static long _revision;
    private static long _lastRequest = long.MinValue;
    private static string _lastState = "";
    public static NativeFrame? Latest => Volatile.Read(ref _latest);
    public static Guid SessionId => Latest?.SessionId ?? Guid.Empty;

    // Called once on the engine owner thread before starting the game.
    public static void Begin()
    {
        if (!Enabled) return;
        _session = Guid.NewGuid();
        _revision = 0;
        _lastRequest = long.MinValue;
        _lastState = "";
        Volatile.Write(ref _latest, null);
    }

    public static void Publish(EmueraConsole? console, bool force = false)
    {
        if (!Enabled || console is null) return;
        var identity = console.NextIdentity();
        if (!force && identity.RequestId == _lastRequest && identity.State == _lastState) return;
        var frame = console.NextCapture(_session, ++_revision);
        _lastRequest = identity.RequestId;
        _lastState = identity.State;
        Volatile.Write(ref _latest, frame);
    }

    // Neither method invents success or rewrites world state.
    public static bool Submit(Guid session, long request, string value)
    {
        var frame = Latest;
        if (frame is null || frame.Ended || session != frame.SessionId ||
            request != frame.RequestId || frame.InputType == "Void" ||
            frame.InputType == "PrimitiveMouseKey") return false;
        return global::EmueraThread.instance.TrySubmitNext(session, request, value);
    }

    public static void End(Exception? error = null)
    {
        if (!Enabled) return;
        var previous = Latest;
        if (previous is not null)
            Volatile.Write(ref _latest, previous with
            {
                Revision = ++_revision, Ended = true, Error = error?.ToString()
            });
        else
            Volatile.Write(ref _latest, new NativeFrame(_session, ++_revision, -1, "Void", -1,
                "Ended", [], [], false, "", 0, "", true, error?.ToString()));
    }
}
