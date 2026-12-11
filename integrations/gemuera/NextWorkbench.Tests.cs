#nullable enable
using System;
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
        AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, value), "Native command not queued.");
        return await WaitFor(f => f.RequestId != frame.RequestId && Transcript(f).Contains(expected));
    }

    private async Task SelfTestAsync()
    {
        try
        {
            const string prefix = "--expected-welcome=";
            string welcome = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(prefix))?[prefix.Length..]
                ?? "NEXT_READY";
            var frame = await WaitFor(f => f.InputType == "IntValue" && Transcript(f).Contains(welcome));
            var initial = frame;
            frame = await Act(frame, "10", "NEXT_STATE:10:");
            AssertNative(!NextBridge.Submit(initial.SessionId, initial.RequestId, "10"),
                "Stale request accepted after the interpreter advanced.");
            var revision = frame.Revision;
            AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, "not-integer"), "Not queued.");
            frame = await WaitFor(f => f.Revision > revision);
            AssertNative(frame.RequestId >= 0 && frame.InputType == "IntValue", "Invalid input advanced.");
            frame = await Act(frame, "20", "NEXT_NAME");
            AssertNative(frame.InputType == "StrValue", "INPUTS is not a string wait.");
            frame = await Act(frame, "访客🙂", "NEXT_NAMED:访客🙂");
            frame = await Act(frame, "30", "NEXT_SAVED:");
            frame = await Act(frame, "10", "NEXT_STATE:20:");
            frame = await Act(frame, "40", "NEXT_LOADED:10:访客🙂");
            AssertNative(Transcript(frame).Contains("NEXT_STATE:10:访客🙂"), "Native saved world was not restored.");
            frame = await Act(frame, "50", "NEXT_TIMEOUT");
            // The native engine owns the timer. No synthetic timeout input is sent.
            frame = await WaitFor(f => Transcript(f).Contains("NEXT_TIMED:99") && f.InputType == "IntValue");
            SetLegacy(true);
            AssertNative(_native.Visible && !_modern.Visible, "Native fallback did not retain its surface.");
            SetLegacy(false);
            AssertNative(_modern.Visible && !_native.Visible, "Return to modern projection failed.");
            AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, "90"), "Final command not queued.");
            await WaitFor(f => Transcript(f).Contains("NEXT_FINISHED:10:访客🙂"));
            GD.Print("ERATW_NATIVE_SMOKE:PASS " + JsonSerializer.Serialize(new
            {
                elapsedMs = _elapsed.Elapsed.TotalMilliseconds, renderedFrames = _renderedFrames,
                maximumProjectionMs = _maximumProjectionMs, expectedWelcome = welcome,
                scope = "real pinned gEmuera parser/VM, dynamic call, INPUT/INPUTS/TINPUT/TWAIT, native SAVEDATA/LOADDATA, Godot view switching"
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
