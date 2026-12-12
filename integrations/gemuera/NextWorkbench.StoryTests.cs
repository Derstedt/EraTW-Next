#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestStoryKeyboardAsync(NativeFrame menu)
    {
        async Task Settle()
        {
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }

        async Task Press(Key code, bool shift = false)
        {
            using var down = new InputEventKey { Keycode = code, Pressed = true, ShiftPressed = shift };
            using var up = new InputEventKey { Keycode = code, Pressed = false, ShiftPressed = shift };
            GetWindow().PushInput(down, true);
            GetWindow().PushInput(up, true);
            await Settle();
        }

        _actionHeading.GrabFocus();
        var scroll = _transcript.GetVScrollBar();
        AssertNative(_transcript.IsFinished() && scroll.MaxValue > scroll.Page + 1,
            "The neutral fixture did not expose overflowing narrative.");
        scroll.Value = scroll.MaxValue;
        await Settle();
        double latest = scroll.Value;
        await Press(Key.Tab, shift: true);
        AssertNative(_transcript.HasFocus(), "Shift+Tab from the current actions skipped the overflowing passage.");
        var heading = (Label)FindChild("StoryHeading", true, false)!;
        AssertNative(heading is not null && heading.IsVisibleInTree() &&
            heading.Text.Contains("Page Up", StringComparison.Ordinal) &&
            heading.Text.Contains("Page Down", StringComparison.Ordinal) &&
            _transcript.AccessibilityDescription.Contains("Page Down", StringComparison.Ordinal) &&
            _hostArea.GetGlobalRect().Grow(1).Encloses(heading.GetGlobalRect()) &&
            _transcript.GetThemeStylebox("focus") is StyleBoxFlat focus && focus.BorderColor == FocusAccent(CurrentPalette),
            "The story had no visible cue that the native page keys read it.");
        await Press(Key.Pageup);
        AssertNative(scroll.Value < latest && _transcript.HasFocus(),
            "Page Up did not reveal earlier narrative while retaining focus.");
        await Press(Key.Pagedown);
        AssertNative(scroll.Value >= latest - 1, "Page Down did not restore the latest visible narrative.");
        await Press(Key.Tab);
        AssertNative(_actionHeading.HasFocus() && heading!.Text == "叙事记录" && _transcript.AccessibilityDescription.Length == 0 &&
            NextBridge.Latest?.SessionId == menu.SessionId &&
            NextBridge.Latest?.RequestId == menu.RequestId && NextBridge.Latest?.Receipt == menu.Receipt,
            "Leaving the passage lost the action heading or sent a decision to the original VM.");
        GD.Print($"ERATW_STORY_KEYS:PASS px={_readingType} tab=true scroll=true sameVM=true");
    }
}
