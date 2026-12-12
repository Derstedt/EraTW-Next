#nullable enable
using System;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestCompactHistoryAsync(NativeFrame waiting)
    {
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        SetReadingType(LargeType);
        var opener = FindChild("HistoryOpen", true, false) as Button ??
            FindChildren("*", "Button", true, false).OfType<Button>().Single(b => b.Text == "历史");
        opener.GrabFocus();
        PushEnter();
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_historyWindow.Visible && _historyPanel.Size.X <= GetWindow().Size.X - 16 &&
            _historyPanel.Size.Y <= GetWindow().Size.Y - 24 && _historyText.Size.Y >= 150 &&
            GetWindow().GetVisibleRect().Grow(1).Encloses(_historyText.GetGlobalRect()),
            $"History clipped on a short root: root={GetWindow().Size} dialog={_historyPanel.Size} text={_historyText.GetGlobalRect()}.");
        var back = _historyWindow.FindChild("HistoryReturn", true, false) as Button;
        AssertNative(back is not null && GetWindow().GetVisibleRect().Grow(1).Encloses(back.GetGlobalRect()) &&
            _historyText.HasFocus() && !_input.Editable && _choiceButtons.Where(x => x.Visible).All(x => x.Disabled),
            "History did not offer visible keyboard Return or suspend background controls.");
        AssertNative(_historyText.GetThemeFontSize("normal_font_size") == LargeType &&
            ReferenceEquals(_historyText.GetThemeFont("normal_font"), _transcript.GetThemeFont("normal_font")),
            "History did not use the current reading typography.");
        AssertNative(!Submit(waiting, "10"), "History allowed the background input path to submit.");
        async Task KeyInHistory(Key code, bool shift = false)
        {
            using var press = new InputEventKey { Keycode = code, Pressed = true, ShiftPressed = shift };
            using var release = new InputEventKey { Keycode = code, Pressed = false, ShiftPressed = shift };
            GetWindow().PushInput(press, true);
            GetWindow().PushInput(release, true);
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        await KeyInHistory(Key.Tab, shift: true);
        AssertNative(_historySessions.HasFocus(), "Reverse history Tab escaped the dialog.");
        await KeyInHistory(Key.Tab, shift: true);
        AssertNative(back!.HasFocus(), "Reverse history Tab did not wrap to Return.");
        await KeyInHistory(Key.Tab);
        AssertNative(_historySessions.HasFocus(), "Forward history Tab did not wrap to sessions.");
        await KeyInHistory(Key.Tab);
        AssertNative(_historyText.HasFocus(), "History Tab did not reach the reading area.");
        await KeyInHistory(Key.Escape);
        AssertNative(!_historyWindow.Visible && opener.HasFocus() && _input.Editable,
            "Escape from focused history text did not restore the opener and game controls.");
        PushEnter();
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        back!.GrabFocus();
        await KeyInHistory(Key.Enter);
        AssertNative(!_historyWindow.Visible && opener.HasFocus() &&
            NextBridge.Latest?.SessionId == waiting.SessionId && NextBridge.Latest?.RequestId == waiting.RequestId &&
            NextBridge.Latest?.Receipt == waiting.Receipt,
            "Keyboard Return from history lost focus or consumed a native action.");
        SetReadingType(NormalType);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_COMPACT_HISTORY:PASS fits=true escape=true return=true sameVM=true");
    }
}
