#nullable enable
using System;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestLatestHistoryPageAsync(PresentationJournal archive, NativeFrame working)
    {
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        long count = archive.Count;
        long latest = (count - 1) / HistoryPageSize * HistoryPageSize;
        AssertNative(latest >= 1024, "Long-history fixture did not create enough records.");
        async Task Press(Button control)
        {
            control.GrabFocus();
            PushEnter();
            await ToSignal(GetTree().CreateTimer(.08), SceneTreeTimer.SignalName.Timeout);
            var timeout = System.Diagnostics.Stopwatch.StartNew();
            while (_historyText.Text == "正在读取记录…" && timeout.ElapsedMilliseconds < 3000)
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        await Press(_historyOpen);
        AssertNative(_historyWindow.Visible && _historyOffset == latest &&
            _historyLocation.Text.Contains($"/ 共 {count} 条", StringComparison.Ordinal),
            $"Opening a long history did not land on its recent page: expected={latest} actual={_historyOffset}.");
        var previous = FindChild("HistoryPrevious", true, false) as Button;
        var next = FindChild("HistoryNext", true, false) as Button;
        var recent = FindChild("HistoryLatest", true, false) as Button;
        AssertNative(previous is not null && next is not null && recent is not null &&
            !previous.Disabled && next.Disabled && !recent.Disabled,
            "Latest boundary did not separate next page and refresh.");
        await Press(_historyTechnical);
        await Press(previous!);
        AssertNative(_historyOffset == latest - HistoryPageSize && !next!.Disabled &&
            _historyTechnical.ButtonPressed && previous!.HasFocus(), "Older page lost location, mode or focus.");
        await ToSignal(GetTree().CreateTimer(.08), SceneTreeTimer.SignalName.Timeout);
        AssertNative(_historyOffset == latest - HistoryPageSize, "Reading earlier history snapped back to latest.");
        await Press(next!);
        AssertNative(_historyOffset == latest && next!.Disabled && _historyText.HasFocus(),
            "Reaching the last page left focus on a disabled button.");
        await Press(previous!);
        await Press(recent!);
        AssertNative(_historyOffset == latest && recent!.HasFocus() && _historyTechnical.ButtonPressed &&
            archive.Count == count && NextBridge.Latest?.SessionId == working.SessionId &&
            NextBridge.Latest?.RequestId == working.RequestId && NextBridge.Latest?.Receipt == working.Receipt,
            "Explicit latest changed the mode, record log or VM request.");
        CloseHistory();
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_HISTORY_LATEST:PASS recent=true previous=true stable=true sameVM=true");
    }

    private async Task TestHistoryViewsAsync(PresentationJournal archive, long offset, NativeFrame working)
    {
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        _historyOpen.GrabFocus();
        PushEnter();
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        _historySessions.Select(_historyPaths.IndexOf(archive.Path));
        _historyOffset = offset;
        await RenderHistoryAsync();
        var page = archive.ReadPage(offset, HistoryPageSize);
        string narrative = string.Join("\n", page.Where(e => e.Kind == "append").Select(e => e.Text));
        AssertNative(narrative.Contains("NEXT_TRANSIENT_A", StringComparison.Ordinal) &&
            narrative.Contains("NEXT_TRANSIENT_B", StringComparison.Ordinal) &&
            _historyText.Text == narrative, "History default includes technical details or omits recorded narrative.");
        var toggle = FindChild("HistoryTechnical", true, false) as Button;
        AssertNative(toggle is not null && !toggle.ButtonPressed &&
            GetWindow().GetVisibleRect().Grow(1).Encloses(toggle.GetGlobalRect()), "History mode toggle is not accessible.");
        long request = _historyRequest;
        string location = _historyLocation.Text;
        toggle!.GrabFocus();
        PushEnter();
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var removal = page.First(e => e.Kind == "remove");
        AssertNative(toggle.ButtonPressed && _historyText.Text.Contains($"#{removal.Sequence} remove", StringComparison.Ordinal) &&
            _historyText.Text.Contains("MAIN.ERB", StringComparison.OrdinalIgnoreCase) &&
            _historyText.Text.Contains("NEXT_TRANSIENT_A", StringComparison.Ordinal) &&
            _historyRequest == request && _historyOffset == offset && _historyLocation.Text == location,
            "Technical mode lost an event or moved/reread the page.");
        PushEnter();
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(!toggle.ButtonPressed && _historyText.Text == narrative && _historyRequest == request &&
            toggle.HasFocus() && NextBridge.Latest?.SessionId == working.SessionId &&
            NextBridge.Latest?.RequestId == working.RequestId &&
            NextBridge.Latest?.Receipt == working.Receipt, "Returning to narrative changed focus, data or the game.");
        _historyOffset = 0;
        await RenderHistoryAsync();
        AssertNative(_historyLocation.Text.Contains("记录", StringComparison.Ordinal),
            "History range should be labelled in record coordinates rather than story lines.");
        CloseHistory();
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_HISTORY_VIEWS:PASS narrative=true fullTrace=true samePage=true sameVM=true");
    }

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
        AssertNative(_historyTechnical.HasFocus(), "Reverse history Tab escaped the dialog.");
        await KeyInHistory(Key.Tab, shift: true);
        AssertNative(_historySessions.HasFocus(), "Reverse history Tab skipped the session selector.");
        await KeyInHistory(Key.Tab, shift: true);
        AssertNative(back!.HasFocus(), "Reverse history Tab did not wrap to Return.");
        await KeyInHistory(Key.Tab);
        AssertNative(_historySessions.HasFocus(), "Forward history Tab did not wrap to sessions.");
        await KeyInHistory(Key.Tab);
        AssertNative(_historyTechnical.HasFocus(), "History Tab skipped the view switch.");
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
