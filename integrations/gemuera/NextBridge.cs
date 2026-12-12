#nullable enable
using System;
using System.Collections.Immutable;
using System.IO;
using System.Threading;
using MinorShift.Emuera.GameView;

namespace EraTW.Next.GEmuera;

/// <summary>
/// The native worker owns game state and input timing. Latest is only an input
/// snapshot. Presentation is an ordered, replayable journal, never a latest slot.
/// </summary>
internal static class NextBridge
{
    public static bool Enabled { get; set; }
    public static string HistoryDirectory { get; set; } = "";
    private static NativeFrame? _latest;
    private static NativeInputReceipt? _lastInput;
    public static NativeInputReceipt? LastInput => Volatile.Read(ref _lastInput);
    private static PresentationJournal? _journal;
    private static Guid _session;
    private static long _revision, _lastRequest = long.MinValue;
    private static string _lastState = "";
    private static int _stopping, _recording, _ownerThread;
    public static NativeFrame? Latest => Volatile.Read(ref _latest);
    public static PresentationJournal? Journal => Volatile.Read(ref _journal);
    public static Guid SessionId => Latest?.SessionId ?? Guid.Empty;
    public static bool IsRecording => Enabled && Volatile.Read(ref _recording) != 0;
    public static bool IsOwnerThread => Environment.CurrentManagedThreadId == Volatile.Read(ref _ownerThread);

    public static void Begin()
    {
        if (!Enabled) return;
        Directory.CreateDirectory(HistoryDirectory);
        _session = Guid.NewGuid();
        Volatile.Write(ref _ownerThread, Environment.CurrentManagedThreadId);
        var journal = new PresentationJournal(
            Path.Combine(HistoryDirectory, _session.ToString("N") + ".etnlog"), _session);
        Journal?.Dispose();
        _revision = 0;
        _lastRequest = long.MinValue;
        _lastState = "";
        Volatile.Write(ref _latest, null);
        Volatile.Write(ref _lastInput, null);
        Volatile.Write(ref _journal, journal);
        Volatile.Write(ref _stopping, 0);
        Volatile.Write(ref _recording, 1);
        journal.Append("begin");
    }

    public static void Record(string kind, string text = "", int count = 0, NativeSource? source = null, NativeFrame? state = null)
    {
        if (IsRecording)
            Journal!.Append(kind, text, count, source, state);
    }

    public static void Publish(EmueraConsole? console, bool force = false)
    {
        if (!Enabled || console is null || Volatile.Read(ref _recording) == 0) return;
        var identity = console.NextIdentity();
        if (!force && identity.RequestId == _lastRequest && identity.State == _lastState) return;
        var frame = console.NextCapture(_session, ++_revision) with { Receipt = LastInput };
        frame = frame with { DecisionId = NativeDecision.Fingerprint(frame) };
        _lastRequest = identity.RequestId;
        _lastState = identity.State;
        // Screen mutations already have their own events; do not serialize the
        // entire accumulated screen again at every input boundary.
        Record("state", state: frame with { Lines = ImmutableArray<string>.Empty });
        Volatile.Write(ref _latest, frame);
    }

    public static void SuspendInput() => Volatile.Write(ref _stopping, 1);

    public static bool Submit(Guid session, long request, long revision, string value)
    {
        var frame = Latest;
        if (!Enabled || Volatile.Read(ref _stopping) != 0 || frame is null || frame.Ended ||
            frame.RequestId < 0 || session != frame.SessionId || request != frame.RequestId || revision != frame.Revision || frame.InputType == "Void" ||
            frame.InputType == "PrimitiveMouseKey") return false;
        return global::EmueraThread.instance.TrySubmitNext(session, request, revision, value);
    }

    public static bool Choose(string context, string value)
    {
        var current = Latest;
        // No retries and no acceptance of an old raw request: rebind exactly once
        // to the CURRENT request only after the observed choice guard still matches.
        return NativeDecision.Allows(current, context, value) &&
            Submit(current!.SessionId, current.RequestId, current.Revision, value);
    }

    public static bool Matches(Guid session, long request, long revision) =>
        Enabled && Volatile.Read(ref _stopping) == 0 && Latest is { Ended: false } frame &&
        frame.RequestId >= 0 && frame.SessionId == session && frame.RequestId == request && frame.Revision == revision;

    internal static void InputCompleted(Guid session, long request, long revision, string outcome, string origin = "external")
    {
        var receipt = new NativeInputReceipt(session, request, revision, outcome, _revision + 1, origin);
        Volatile.Write(ref _lastInput, receipt);
    }

    public static void End(Exception? error = null)
    {
        if (!Enabled) return;
        SuspendInput();
        var previous = Latest;
        var terminal = previous is null
            ? new NativeFrame(_session, ++_revision, -1, "Void", -1, "Ended", [], [],
                false, "", 0, "", true, error?.ToString())
            : previous with { Revision = ++_revision, Ended = true, Error = error?.ToString() ?? previous.Error };
        try { Record("state", state: terminal with { Lines = ImmutableArray<string>.Empty }); }
        catch (Exception recordingError)
        {
            terminal = terminal with { Error = (error is null ? recordingError :
                new AggregateException(error, recordingError)).ToString() };
        }
        finally
        {
            Volatile.Write(ref _recording, 0);
            try { Journal?.Dispose(); }
            catch (Exception closeError) { terminal = terminal with { Error = terminal.Error + "\n" + closeError }; }
            // Terminal failure remains observable even when the disk itself failed.
            Volatile.Write(ref _latest, terminal);
        }
    }
}
