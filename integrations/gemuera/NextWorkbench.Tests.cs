#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Text.Json;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task<NativeFrame> WaitFor(Func<NativeFrame, bool> condition)
    {
        var timeout = System.Diagnostics.Stopwatch.StartNew();
        while (true)
        {
            var frame = NextBridge.Latest;
            if (frame?.Error is not null) throw new InvalidOperationException(frame.Error);
            if (frame is not null && condition(frame)) return frame;
            if (timeout.Elapsed.TotalSeconds > 30)
                throw new TimeoutException("Native boundary timed out. Last=" + JsonSerializer.Serialize(frame));
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
    }

    private static string Transcript(NativeFrame frame) => string.Join("\n", frame.Lines);
    private static void AssertNative(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private async Task<NativeFrame> Act(NativeFrame frame, string value, string expected)
    {
        AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, frame.Revision, value), "Native command not queued.");
        return await WaitFor(f => f.SessionId == frame.SessionId &&
            f.RequestId != frame.RequestId && Transcript(f).Contains(expected));
    }

    private async Task WaitForPresentationAsync(NativeFrame target)
    {
        var clock = System.Diagnostics.Stopwatch.StartNew();
        while (_shown?.SessionId != target.SessionId || _shown.Revision < target.Revision)
        {
            if (_presentationFailure is not null) throw new InvalidOperationException("UI event consumer failed.", _presentationFailure);
            if (clock.Elapsed.TotalSeconds > 10) throw new TimeoutException("UI did not consume native events.");
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
    }

    private static List<NativeEvent> ReadEvents(PresentationJournal journal, long first = 0)
    {
        var events = new List<NativeEvent>();
        while (first < journal.Count)
        {
            var page = journal.ReadPage(first, 37);
            AssertNative(page.Count > 0, "Journal stopped before its advertised count.");
            events.AddRange(page);
            first += page.Count;
        }
        return events;
    }

    private async Task<NativeFrame> TestJournalAndRestartAsync(NativeFrame frame, string welcome)
    {
        await EmueraThread.AssertNextStopDoesNotHoldLifecycleGateAsync();
        var beforeRevocation = frame;
        Guid revokedIntent = EmueraThread.instance.AssertNextQueuedRevocation(frame);
        frame = await WaitFor(f => f.Receipt?.IntentId == revokedIntent);
        AssertNative(frame.Receipt is { Outcome: "stale-before-consumption", Progress: "rejected-or-failed" } &&
            frame.RequestId == beforeRevocation.RequestId &&
            JsonSerializer.Serialize(frame.World) == JsonSerializer.Serialize(beforeRevocation.World),
            "Queued revoked intent reached game rules or lost its rejection receipt.");
        var archive = NextBridge.Journal ?? throw new InvalidOperationException("No native journal.");
        long from = archive.Count;
        var submitted = frame;
        EmueraThread.instance.Input("60", true);
        frame = await WaitFor(f => f.RequestId != submitted.RequestId && f.Lines.Any(l => l.Contains("NEXT_TRANSIENT_DONE")));
        AssertNative(frame.Receipt is { Origin: "native-ui", IntentId: not null, Progress: "next-wait" } &&
            frame.Receipt.RequestId == submitted.RequestId && frame.Receipt.Revision == submitted.Revision &&
            frame.Receipt.FollowingRequestId == frame.RequestId,
            "Native UI input lost its original identity or authoritative following wait.");
        var waiting = frame;
        EmueraContent.instance.TestNextNativeButton("60", waiting.ButtonGeneration - 1);
        for (int i = 0; i < 3; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(NextBridge.Latest?.RequestId == waiting.RequestId && NextBridge.Latest?.Receipt == waiting.Receipt,
            "A stale native button advanced the following WAIT.");
        // A CURRENT native button can still advance WAIT; no blanket ban on
        // button input or special waits is used to fix the old-generation case.
        EmueraContent.instance.TestNextNativeButton("", waiting.ButtonGeneration);
        frame = await WaitFor(f => f.RequestId != waiting.RequestId && Transcript(f).Contains("NEXT_TRANSIENT_CONTINUED"));
        AssertNative(!Transcript(frame).Contains("NEXT_TRANSIENT_A") &&
            !Transcript(frame).Contains("NEXT_TRANSIENT_B"), "CLEARLINE did not execute natively.");
        var transient = ReadEvents(archive, from);
        int a = transient.FindIndex(e => e.Kind == "append" && e.Text.Contains("NEXT_TRANSIENT_A"));
        int b = transient.FindIndex(e => e.Kind == "append" && e.Text.Contains("NEXT_TRANSIENT_B"));
        int remove = transient.FindIndex(e => e.Kind == "remove" && e.Count == 2);
        AssertNative(a >= 0 && b > a && remove > b, "Intermediate native output was lost/reordered.");
        AssertNative(transient[a].Source?.File.Contains("MAIN.ERB", StringComparison.OrdinalIgnoreCase) == true,
            "Native source location is missing.");
        _historySessions.Select(_historyPaths.IndexOf(archive.Path));
        _historyOffset = transient[a].Sequence - 1;
        await RenderHistoryAsync();
        AssertNative(_historyText.Text.Contains("NEXT_TRANSIENT_A"), "History UI discarded intermediate output.");

        from = archive.Count;
        frame = await Act(frame, "70", "NEXT_BURST_DONE");
        var burst = ReadEvents(archive, from).Where(e => e.Kind == "append" &&
            e.Text.StartsWith("NEXT_BURST_", StringComparison.Ordinal) && e.Text != "NEXT_BURST_DONE").ToArray();
        AssertNative(burst.Length == 1024, $"Slow reader lost burst records: {burst.Length}");
        for (int i = 0; i < burst.Length; i++)
            AssertNative(burst[i].Text == $"NEXT_BURST_{i}", "Burst output order changed.");

        frame = await Act(frame, "10", "NEXT_STATE:10:");
        await WaitForPresentationAsync(frame);
        AssertNative(_screen.SequenceEqual(frame.Lines),
            "The actual projected screen does not match the native screen after burst/clear.");
        var old = frame;
        AssertNative(await StopAsync(), "Actual native stop failed.");
        AssertNative(!EmueraThread.instance.IsSessionActive, "Stopped worker still alive.");
        AssertNative(!NextBridge.Submit(old.SessionId, old.RequestId, old.Revision, "10"), "Stopped input accepted.");
        AssertNative(await RestartAsync(), "Actual native restart failed.");
        frame = await WaitFor(f => f.SessionId != old.SessionId && f.InputType == "IntValue" &&
            Transcript(f).Contains(welcome));
        AssertNative(Transcript(frame).Contains("NEXT_STATE:0:初始称呼"), "World state leaked across restart.");
        AssertNative(!NextBridge.Submit(old.SessionId, old.RequestId, old.Revision, "10"), "Prior-generation input accepted.");
        AssertNative(ReadEvents(archive).Any(e => e.Text.Contains("NEXT_TRANSIENT_A")),
            "Previous session history became unreadable after restart.");

        old = frame;
        AssertNative(await RestartAsync(), "Restart while waiting for input failed.");
        frame = await WaitFor(f => f.SessionId != old.SessionId && f.InputType == "IntValue" &&
            Transcript(f).Contains(welcome));
        AssertNative(Transcript(frame).Contains("NEXT_STATE:0:初始称呼"), "Repeated restart changed initial state.");
        GD.Print("ERATW_NATIVE_JOURNAL:PASS " + JsonSerializer.Serialize(new
        {
            intermediate = 2, burst = burst.Length, nativeRestarts = 2,
            archiveEvents = archive.Count, archiveIndexEntries = archive.IndexEntries,
            scope = "real display mutations, history UI, real native stop/restart and stale inputs; not complete AVG graphics"
        }));
        return frame;
    }

    private async Task SelfTestAsync()
    {
        try
        {
            const string prefix = "--expected-welcome=";
            string welcome = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(prefix))?[prefix.Length..]
                ?? "NEXT_READY";
            var frame = await WaitFor(f => f.InputType == "IntValue" && Transcript(f).Contains(welcome));
            while (!ReferenceEquals(_stream, NextBridge.Journal))
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            frame = await TestJournalAndRestartAsync(frame, welcome);
            AssertNative(Transcript(frame).Contains("NEXT_LEGACY_SEMANTICS_OK"), "Legacy semantics fixture did not execute.");
            AssertNative(Transcript(frame).Contains("NEXT_RESOURCE_SEMANTICS_OK"), "Resource fixture did not execute.");
            AssertNative(MinorShift.Emuera.Content.AppContents.GetSprite("NEXT_ANIMATION") is
                MinorShift.Emuera.Content.SpriteAnime { totaltime: 40 },
                "Duplicate animation frames polluted the retained first resource.");
            AssertNative(frame.World is not null && frame.World.Values.Any(v => v.Key == "master" && v.Available),
                "Native world observation missing at safe point.");
            frame = await Act(frame, "80", "NEXT_REFRESH");
            var redisplay = frame;
            await ToSignal(GetTree().CreateTimer(.4), SceneTreeTimer.SignalName.Timeout);
            frame = await WaitFor(f => f.RequestId != redisplay.RequestId && f.FunctionName == "NEXT_REFRESH_MENU");
            AssertNative(frame.DecisionId == redisplay.DecisionId, "Display-only refresh changed choice meaning.");
            AssertNative(!NextBridge.Submit(redisplay.SessionId, redisplay.RequestId, redisplay.Revision, "81"),
                "An expired raw request was accepted.");
            AssertNative(NextBridge.Choose(redisplay.DecisionId!, "81"), "Guarded current choice was not queued.");
            frame = await WaitFor(f => f.FunctionName == "NEXT_MENU" && Transcript(f).Contains("NEXT_REFRESH_DONE"));
            AssertNative(!NextBridge.Choose(redisplay.DecisionId!, "81"), "Consumed choice context was reused.");
            var initial = frame;
            frame = await Act(frame, "10", "NEXT_STATE:10:");
            AssertNative(!NextBridge.Submit(initial.SessionId, initial.RequestId, initial.Revision, "10"),
                "Stale request accepted after the interpreter advanced.");
            var beforeInvalid = frame;
            var revision = frame.Revision;
            AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, frame.Revision, "not-integer"), "Not queued.");
            frame = await WaitFor(f => f.Revision > revision);
            AssertNative(frame.RequestId == beforeInvalid.RequestId && frame.InputType == "IntValue", "Invalid input advanced.");
            AssertNative(!NextBridge.Submit(beforeInvalid.SessionId, beforeInvalid.RequestId, beforeInvalid.Revision, "10"),
                "Stale revision of the same request was accepted.");
            AssertNative(frame.Receipt is { Outcome: "handled" } && frame.Receipt.Revision == beforeInvalid.Revision,
                "Native consumption receipt is missing.");
            frame = await Act(frame, "20", "NEXT_NAME");
            AssertNative(frame.InputType == "StrValue", "INPUTS is not a string wait.");
            frame = await Act(frame, "访客🙂", "NEXT_NAMED:访客🙂");
            frame = await Act(frame, "30", "NEXT_SAVED:");
            frame = await Act(frame, "10", "NEXT_STATE:20:");
            frame = await Act(frame, "40", "NEXT_LOADED:10:访客🙂");
            AssertNative(Transcript(frame).Contains("NEXT_STATE:10:访客🙂"), "Native saved world was not restored.");
            frame = await Act(frame, "50", "NEXT_TIMEOUT");
            frame = await WaitFor(f => Transcript(f).Contains("NEXT_TIMED:99") && f.InputType == "IntValue");
            SetLegacy(true);
            AssertNative(_native.Visible && !_modern.Visible, "Native fallback did not retain its surface.");
            SetLegacy(false);
            AssertNative(_modern.Visible && !_native.Visible, "Return to modern projection failed.");
            AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, frame.Revision, "90"), "Final command not queued.");
            var finished = await WaitFor(f => Transcript(f).Contains("NEXT_FINISHED:10:访客🙂"));
            await WaitForPresentationAsync(finished);
            var timings = _projectionSamples.OrderBy(x => x).ToArray();
            AssertNative(timings.Length > 0, "No actual UI consumption was measured.");
            GD.Print("ERATW_NATIVE_SMOKE:PASS " + JsonSerializer.Serialize(new
            {
                elapsedMs = _elapsed.Elapsed.TotalMilliseconds, renderedFrames = _renderedFrames,
                maximumProjectionMs = _maximumProjectionMs,
                maximumWorkerReadMs = Math.Max(_maximumReadMs, _reader?.MaximumReadMs ?? 0),
                maximumApplyMs = _maximumApplyMs, maximumRenderMs = _maximumRenderMs,
                projectionSampleCount = timings.Length,
                projectionP50Ms = timings[timings.Length / 2],
                projectionP95Ms = timings[(int)Math.Ceiling(timings.Length * .95) - 1],
                projectionP99Ms = timings[(int)Math.Ceiling(timings.Length * .99) - 1],
                expectedWelcome = welcome,
                scope = "real pinned gEmuera, native save/load/timers, ordered journal, history and native restart"
            }));
            await CloseAsync(0);
        }
        catch (Exception error)
        {
            GD.PushError("ERATW_NATIVE_SMOKE:FAIL " + error);
            await CloseAsync(1);
        }
    }
}
