using System;
using System.Diagnostics;
using System.Threading;
using EraTW.Next.Runtime;
using MinorShift.Emuera;
using MinorShift.Emuera.GameView;

namespace EraTW.Next.GEmuera;

/// <summary>Only this integration knows legacy globals. Game state stays in Emuera.</summary>
internal static class LegacyBridge
{
    public static bool Enabled { get; set; }
    private static RuntimeSession _current;
    private static long _nextStreamingTimestamp;
    public static RuntimeSession Current => Volatile.Read(ref _current);
    public static string LastSubmitResult { get; private set; } = "";

    public static void Begin()
    {
        if (!Enabled) return;
        Volatile.Write(ref _current, new RuntimeSession());
        _nextStreamingTimestamp = 0;
    }

    public static void Stop() => Current?.RequestStop();
    public static void Finish(string error = null) => Current?.Finish(error);

    public static bool SubmitLegacy(string value, bool fromButton, bool skip, int mouseButton)
    {
        if (!Enabled) return false;
        var session = Current;
        var prompt = session?.CurrentPrompt;
        if (prompt is null) { LastSubmitResult = "Stale"; return true; }
        Submit(session.CreateCommand(prompt.Ticket, value, fromButton, skip, mouseButton));
        return true;
    }

    public static SubmitResult Submit(InputCommand command)
    {
        var session = Current;
        var result = session is null ? SubmitResult.Stopped : session.Submit(command);
        LastSubmitResult = result.ToString();
        if (result == SubmitResult.Queued) global::EmueraThread.instance.WakeForTimerSchedule();
        return result;
    }

    public static void Capture(string inputOutcome = null)
    {
        var session = Current;
        var console = GlobalStatic.Console;
        if (session is null || console is null || session.IsStopping) return;
        if (!console.NextSnapshotChanged() && inputOutcome is null) return;
        // Every callsite is a worker safe point, outside renderer locks.
        session.PublishAsync(console.NextRows(), console.NextPrompt(session.Id),
            console.NextSource(), inputOutcome).AsTask().GetAwaiter().GetResult();
    }

    // Called between legacy instructions, not from displayLineList.Add (which holds a lock).
    public static bool Checkpoint(EmueraConsole console)
    {
        var session = Current;
        if (session is null) return false;
        if (session.IsStopping) { console.Quit(); return true; }
        long now = Stopwatch.GetTimestamp();
        if (now >= _nextStreamingTimestamp && console.NextCanCapture)
        {
            _nextStreamingTimestamp = now + Stopwatch.Frequency / 20;
            Capture();
        }
        return false;
    }
}
