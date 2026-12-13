#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestWideStoryMeasureAsync(NativeFrame menu)
    {
        SetReadingType(NormalType);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        var ordinary = _transcript.Size.X;
        await ResizeReadingFixtureAsync(new Vector2I(2560, 720));
        float last = 0;
        foreach (int size in new[] { NormalType, LargeType })
        {
            SetReadingType(size);
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var font = _transcript.GetThemeFont("normal_font");
            float measure = font.GetStringSize(new string('景', 40), HorizontalAlignment.Left, -1, size).X;
            var column = _readingColumn.GetGlobalRect();
            var rail = _readingRail.GetGlobalRect().Grow(1);
            AssertNative(measure > ordinary && column.Size.X <= Math.Ceiling(measure) + 12 &&
                column.Size.X >= Math.Floor(measure) - 12 && column.Size.X > last &&
                rail.Encloses(column) && Math.Abs(rail.GetCenter().X - column.GetCenter().X) <= 3,
                $"Reading column exceeded the wide CJK measure: {column.Size.X:0} vs {measure:0} at {size} px.");
            AssertNative(column.Grow(1).Encloses(_input.GetGlobalRect()) &&
                column.Grow(1).Encloses(_send.GetGlobalRect()) &&
                column.Grow(1).Encloses(_choiceScroll.GetGlobalRect()),
                "The wide reading measure clipped the action or entry controls.");
            last = column.Size.X;
        }
        SetReadingType(NormalType);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        AssertNative(Math.Abs(_transcript.Size.X - ordinary) <= 1 &&
            NextBridge.Latest?.SessionId == menu.SessionId && NextBridge.Latest?.RequestId == menu.RequestId &&
            NextBridge.Latest?.Receipt == menu.Receipt,
            "Wide reading did not restore the ordinary measure or altered the original decision.");
        GD.Print("ERATW_WIDE_MEASURE:PASS normal=true large=true restore=true sameVM=true");
    }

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
