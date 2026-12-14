#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task<NativeFrame> TestTimedCueAsync(NativeFrame frame)
    {
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        var ordinary = FindChild("TimedInputNotice", true, false) as Label;
        AssertNative(ordinary is null || !ordinary.IsVisibleInTree(), "Untimed input already showed a time limit.");
        var visible = await Act(frame, "86", "NEXT_CUE_VISIBLE");
        await WaitForPresentationAsync(visible);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var cue = FindChild("TimedInputNotice", true, false) as Label;
        AssertNative(visible.TimeoutMs == 4000 && cue is not null && cue.IsVisibleInTree() &&
            cue.Text == "限时输入" && GetWindow().GetVisibleRect().Grow(1).Encloses(cue.GetGlobalRect()),
            "Visible native TINPUT had no readable, on-screen non-countdown cue.");
        AssertNative(visible.AuthorShowsTimer &&
            !System.Text.Json.JsonSerializer.Serialize(visible).Contains(nameof(NativeFrame.AuthorShowsTimer),
                StringComparison.Ordinal), "Author visibility leaked into the native API frame.");
        AssertNative(visible.SessionId == frame.SessionId && visible.RequestId == NextBridge.Latest?.RequestId &&
            NextBridge.Latest?.Receipt == visible.Receipt && !cue!.HasFocus(),
            "Timed indicator focused itself or changed the native request.");
        SetLegacy(true);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(!cue!.IsVisibleInTree(), "Cue duplicated the native full view.");
        SetLegacy(false);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(cue!.IsVisibleInTree() && NextBridge.Latest?.RequestId == visible.RequestId,
            "Returning to reading lost the cue or restarted the timer request.");
        var hidden = await Act(visible, "181", "NEXT_CUE_HIDDEN");
        await WaitForPresentationAsync(hidden);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(hidden.TimeoutMs == 4000 && !hidden.AuthorShowsTimer && !cue.IsVisibleInTree() &&
            Transcript(hidden).Contains("NEXT_CUE_VISIBLE_RESULT:181", StringComparison.Ordinal),
            "Hidden author timer was disclosed or the visible result changed.");
        var result = await Act(hidden, "182", "NEXT_CUE_HIDDEN_RESULT:182");
        await WaitForPresentationAsync(result);
        AssertNative(result.SessionId == frame.SessionId && result.TimeoutMs <= 0 && !cue.IsVisibleInTree(),
            "Cue leaked past the timer or the native choice did not finish.");
        result = await TestNativeTimedPassageScrollAsync(result);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_TIMED_CUE:PASS visible=true hidden=true sameVM=true nativeFallback=true");
        return result;
    }

    private async Task<NativeFrame> TestNativeTimedPassageScrollAsync(NativeFrame menu)
    {
        var original = await Act(menu, "86", "NEXT_CUE_VISIBLE");
        await WaitForPresentationAsync(original);
        var bar = _transcript.GetVScrollBar();
        async Task SettlePassage()
        {
            for (int i = 0; i < 8; i++)
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }

        await SettlePassage();
        bar.Value = bar.MaxValue;
        _transcript.GrabFocus();
        using var upPress = new InputEventKey { Keycode = Key.Pageup, Pressed = true };
        using var upRelease = new InputEventKey { Keycode = Key.Pageup, Pressed = false };
        GetWindow().PushInput(upPress, true);
        GetWindow().PushInput(upRelease, true);
        double before = bar.Value;
        AssertNative(before > 1 && before < bar.MaxValue - bar.Page - 1 &&
            NextBridge.Latest?.RequestId == original.RequestId,
            "The original passage did not start with a keyboard position above the latest text.");

        // The VM publishes more prose strictly from the author's own timer.
        var renewed = await WaitFor(f => f.SessionId == original.SessionId && f.RequestId != original.RequestId &&
            f.TimeoutMs == 4000 && Transcript(f).Contains("NEXT_CUE_VISIBLE_RESULT:193", StringComparison.Ordinal));
        await WaitForPresentationAsync(renewed);
        await SettlePassage();
        AssertNative(_transcript.Text.Contains("NEXT_CUE_VISIBLE_RESULT:193", StringComparison.Ordinal) &&
            Math.Abs(bar.Value - before) < 2,
            $"TIMED_READING_SCROLL_LOST: original append moved Page Up from {before:0} to {bar.Value:0}.");
        bar.Value = bar.MaxValue;
        var done = await Act(renewed, "182", "NEXT_CUE_HIDDEN_RESULT:182");
        await WaitForPresentationAsync(done);
        await SettlePassage();
        AssertNative(bar.Value >= bar.MaxValue - bar.Page - 1 &&
            done.Receipt?.RequestId == renewed.RequestId,
            "Reading at the bottom no longer follows new original prose.");
        GD.Print("ERATW_NATIVE_TIMED_PASSAGE:PASS earlierHeld=true latestFollows=true sameVM=true");
        return done;
    }
}
