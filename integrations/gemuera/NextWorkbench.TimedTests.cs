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
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_TIMED_CUE:PASS visible=true hidden=true sameVM=true nativeFallback=true");
        return result;
    }
}
