#nullable enable
using System;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task<NativeFrame> TestWrappedActionAsync(NativeFrame frame)
    {
        const string fullLabel = "沿石阶走到河边，在「Moon Gate」的灯下站一会儿。遠處還亮著一盞燈；在紙上寫下 River Log 01 和𠮷字，再畫個🙂。沿木橋慢慢走過去，不要驚動蘆葦間的鳥；等到水面平靜，再把看見的燈火和水紋記下來。繼續沿岸走，直到最後一盞燈在霧裡只剩一團小小的光。";
        var menu = await Act(frame, "85", "NEXT_WRAPPED_ACTIONS_BEGIN");
        await WaitForPresentationAsync(menu);
        AssertNative(menu.FunctionName == "NEXT_WRAPPED_ACTIONS" && menu.Choices.Length == 3 &&
            menu.Choices[0].Value == "131" && menu.Choices[0].Label == fullLabel &&
            menu.Choices[1].Value == "132" && menu.Choices[1].Label == "东边的小门" &&
            menu.Choices[2].Value == "132" && menu.Choices[2].Label == "西边的小门",
            $"Native line continuations or independent equal-value actions were lost: " +
            $"{string.Join(" | ", menu.Choices.Select(c => c.Value + ":" + c.Label))}.");
        AssertNative(menu.Lines.Count(line => line.Length > 0 && fullLabel.Contains(line, StringComparison.Ordinal)) > 1,
            "Fixture did not exercise a real native line split.");
        await TestWideStoryMeasureAsync(menu);
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        SetReadingType(LargeType);
        for (int i = 0; i < 3; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_choiceLabels[0].Text == fullLabel && _choiceButtons[0].AccessibilityName == fullLabel &&
            _choiceLabels[0].GetLineCount() > 2 &&
            _choiceButtons[1].Visible && _choiceButtons[2].Visible && !_choiceButtons[3].Visible,
            "The modern list lost part of the label or displayed a phantom action.");
        await TestTallChoiceKeysAsync(menu);
        await TestStoryKeyboardAsync(menu);
        await ProbeDoubleSizeReadingAsync(menu, fullLabel);
        _choiceButtons[0].GrabFocus();
        PushEnter();
        var result = await WaitFor(f => f.SessionId == menu.SessionId && f.RequestId != menu.RequestId &&
            Transcript(f).Contains("NEXT_WRAPPED_ACTION_CHOSEN:131", StringComparison.Ordinal));
        AssertNative(!NextBridge.Choose(menu.DecisionId!, "131"), "Consumed long native choice was accepted twice.");
        SetReadingType(NormalType);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_ACTION_CONTINUATION:PASS fullLabel=true sameValues=true nativeLines=true selected=131");
        return result;
    }

    private async Task TestTallChoiceKeysAsync(NativeFrame menu)
    {
        var selected = _choiceButtons[0];
        selected.GrabFocus();
        async Task Settle()
        {
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }

        async Task Page(Key code)
        {
            using var down = new InputEventKey { Keycode = code, Pressed = true };
            using var up = new InputEventKey { Keycode = code, Pressed = false };
            GetWindow().PushInput(down, true);
            GetWindow().PushInput(up, true);
            await Settle();
        }

        await Settle();
        _choiceScroll.ScrollVertical = 0;
        await Settle();
        int before = _choiceScroll.ScrollVertical;
        await Page(Key.Pagedown);
        AssertNative(_choiceScroll.ScrollVertical > before && selected.HasFocus(),
            "Page Down did not scroll inside the tall focused choice.");
        AssertNative(_actionHeading.Text.Contains("Page Up", StringComparison.Ordinal) &&
            _actionHeading.Text.Contains("Page Down", StringComparison.Ordinal),
            "Tall choice keyboard scrolling was not announced in the action heading.");
        for (int i = 0; i < 10; i++) await Page(Key.Pagedown);
        var viewport = _choiceScroll.GetGlobalRect().Grow(1);
        AssertNative(_choiceLabels[0].GetGlobalRect().End.Y <= viewport.End.Y &&
            _choiceLabels[0].GetGlobalRect().End.Y >= viewport.End.Y - 2,
            $"Repeated keyboard scrolling passed or failed to reach the end of the tall choice at {_readingType}: " +
            $"label={_choiceLabels[0].GetGlobalRect()} selected={selected.GetGlobalRect()} view={viewport} " +
            $"scroll={_choiceScroll.ScrollVertical} visible={_choiceLabels[0].GetVisibleLineCount()} " +
            $"lines={_choiceLabels[0].GetLineCount()}.");
        for (int i = 0; i < 10; i++) await Page(Key.Pageup);
        AssertNative(_choiceScroll.ScrollVertical == 0 && selected.HasFocus() &&
            NextBridge.Latest?.SessionId == menu.SessionId && NextBridge.Latest?.RequestId == menu.RequestId &&
            NextBridge.Latest?.Receipt == menu.Receipt,
            "Keyboard scroll could not return to the opening line without sending a native decision.");
        _choiceButtons[1].GrabFocus();
        await Settle();
        AssertNative(_actionHeading.Text == "当前行动", "The keyboard cue remained on a short choice.");
        selected.GrabFocus();
        await Settle();
        GD.Print($"ERATW_TALL_CHOICE_KEYS:PASS px={_readingType} scroll=true focus=true sameVM=true");
    }

    private async Task ProbeDoubleSizeReadingAsync(NativeFrame menu, string fullLabel)
    {
        const int doubleSize = 2 * NormalType;
        SetReadingType(doubleSize);
        async Task Settle()
        {
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }

        await Settle();
        _choiceButtons[0].GrabFocus();
        await Settle();
        var host = _hostArea.GetGlobalRect().Grow(1);
        AssertNative(_transcript.Size.Y >= 96,
            $"At double size the short window leaves too little story height: {_transcript.Size.Y:0} < 96.");
        var stage = _sceneStage.GetGlobalRect().Grow(1);
        AssertNative(stage.Encloses(_stageCaption.GetGlobalRect()) && _stageTitle.IsVisibleInTree() &&
            (!_stageStatus.IsVisibleInTree() || (stage.Encloses(_stageStatus.GetGlobalRect()) &&
                !_stageCaption.GetGlobalRect().Intersects(_stageStatus.GetGlobalRect()))),
            "Large-type reflow lost or overlapped the scene caption/status.");
        var scroll = _choiceScroll.GetGlobalRect().Grow(1);
        var action = _choiceButtons[0].GetGlobalRect();
        var label = _choiceLabels[0].GetGlobalRect();
        AssertNative(GetWindow().Size == new Vector2I(720, 420) &&
            host.Encloses(_transcript.GetGlobalRect()) && _transcript.Size.Y > 0 &&
            host.Encloses(scroll) && host.Encloses(_input.GetGlobalRect()) &&
            host.Encloses(_send.GetGlobalRect()) && host.Encloses(_stageCaption.GetGlobalRect()) &&
            _transcript.GetThemeFontSize("normal_font_size") == doubleSize &&
            _choiceLabels[0].GetThemeFontSize("font_size") == doubleSize &&
            _input.GetThemeFontSize("font_size") == doubleSize &&
            _choiceLabels[0].Text == fullLabel && !_choiceScroll.GetHScrollBar().Visible &&
            _choiceLabels[0].GetVisibleLineCount() == _choiceLabels[0].GetLineCount() &&
            action.Grow(1).Encloses(label) &&
            label.Position.X >= scroll.Position.X && label.End.X <= scroll.End.X,
            $"Double-size controls failed to fit: host={host} story={_transcript.GetGlobalRect()} " +
            $"choices={scroll} choice={action} label={label} input={_input.GetGlobalRect()}.");

        // Set scroll position explicitly. This establishes geometric reachability,
        // not keyboard-only scrolling support or a physical-display reading test.
        _choiceScroll.ScrollVertical = 0;
        await Settle();
        AssertNative(_choiceLabels[0].GetGlobalRect().Position.Y >= scroll.Position.Y,
            "The opening of the long choice was not reachable.");
        int needed = Mathf.CeilToInt(Math.Max(0, _choiceLabels[0].GetGlobalRect().End.Y - scroll.End.Y + 1));
        _choiceScroll.ScrollVertical = needed;
        await Settle();
        AssertNative(_choiceLabels[0].GetGlobalRect().End.Y <= scroll.End.Y &&
            _choiceButtons[0].HasFocus() && NextBridge.Latest?.SessionId == menu.SessionId &&
            NextBridge.Latest?.RequestId == menu.RequestId && NextBridge.Latest?.Receipt == menu.Receipt,
            "The end of the long choice was not reachable without losing focus or changing the native wait.");
        GD.Print($"ERATW_DOUBLE_TYPE_PROBE:PASS px={doubleSize} story={_transcript.Size.Y:0} " +
            $"viewport={_choiceScroll.Size.Y:0} choice={action.Size.Y:0} " +
            $"lines={_choiceLabels[0].GetLineCount()} scroll={_choiceScroll.ScrollVertical}");
        await TestTallChoiceKeysAsync(menu);
        await TestStoryKeyboardAsync(menu);
        SetReadingType(LargeType);
        _choiceScroll.ScrollVertical = 0;
        await Settle();
        AssertNative(Math.Abs(_sceneStage.Size.Y - 62) <= 1 && _choiceScroll.Size.Y >= 82,
            "Returning to 23 px did not restore the regular short layout.");
    }

    private async Task<NativeFrame> TestActionPagingAsync(NativeFrame frame)
    {
        var menu = await Act(frame, "84", "NEXT_PAGED_ACTIONS_BEGIN");
        await WaitForPresentationAsync(menu);
        AssertNative(menu.FunctionName == "NEXT_PAGED_ACTIONS" && menu.Choices.Length == 24 &&
            menu.Choices[16].Value == "117", $"Original native fixture did not expose both pages: code={menu.FunctionName} " +
            $"choices={string.Join(",", menu.Choices.Select(c => c.Value))}.");
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        SetReadingType(LargeType);
        var pager = _pager.GetChildren().OfType<Button>().ToArray();
        var previous = pager[0];
        var next = pager[1];
        async Task Press(Button button)
        {
            button.GrabFocus();
            PushEnter();
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        void SameWait()
        {
            AssertNative(NextBridge.Latest?.SessionId == menu.SessionId &&
                NextBridge.Latest?.RequestId == menu.RequestId &&
                NextBridge.Latest?.Receipt == menu.Receipt, "Paging changed the native waiting request.");
        }
        _choiceScroll.ScrollVertical = 300;
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_choiceScroll.ScrollVertical > 0 && _pager.Visible, "Long options did not exercise scrolling.");
        _choiceButtons[0].EmitSignal(BaseButton.SignalName.ButtonDown);
        await Press(next);
        _choiceButtons[0].EmitSignal(BaseButton.SignalName.Pressed);
        await ToSignal(GetTree().CreateTimer(.08), SceneTreeTimer.SignalName.Timeout);
        SameWait();
        AssertNative(_page.Text == "17–24 / 24" && _choiceScroll.ScrollVertical == 0 && _choiceButtons[0].HasFocus(),
            $"Paging left the new choices scrolled offscreen or unfocused: page={_page.Text} " +
            $"scroll={_choiceScroll.ScrollVertical} focus={GetWindow().GuiGetFocusOwner()?.Name}.");
        AssertNative(next.Disabled && !previous.Disabled && _choiceLabels[0].GetLineCount() > 1,
            "Page end did not disable forward navigation or wrap the long first action.");
        await Press(previous);
        SameWait();
        AssertNative(_page.Text == "1–16 / 24" && _choiceScroll.ScrollVertical == 0 &&
            _choiceButtons[0].HasFocus() && previous.Disabled && !next.Disabled, "Previous page did not restore the first visible action.");
        await Press(next);
        SameWait();
        PushEnter();
        var result = await WaitFor(f => f.SessionId == menu.SessionId && f.RequestId != menu.RequestId &&
            Transcript(f).Contains("NEXT_PAGED_ACTION_CHOSEN:117", StringComparison.Ordinal));
        AssertNative(!NextBridge.Choose(menu.DecisionId!, "117"), "Consumed native choice was accepted a second time.");
        await WaitForPresentationAsync(result);
        AssertNative(!_pager.Visible, "Pager leaked into the next short menu.");
        SetReadingType(NormalType);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_ACTION_PAGING:PASS scroll=true focus=true sameWait=true selected=117");
        return result;
    }
}
