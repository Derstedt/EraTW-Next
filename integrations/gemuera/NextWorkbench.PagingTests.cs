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
        const string fullLabel = "沿石阶走到河边，在灯下站一会儿，等薄雾从水面漫起来，再看看对岸的灯。沿木桥慢慢走过去，不要惊动芦苇间的鸟；等到水面平静，再把看见的灯火和水纹记下来。继续沿岸走，直到最后一盏灯在雾里只剩一团小小的光。";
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
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        SetReadingType(LargeType);
        for (int i = 0; i < 3; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_choiceLabels[0].Text == fullLabel && _choiceLabels[0].GetLineCount() > 2 &&
            _choiceButtons[1].Visible && _choiceButtons[2].Visible && !_choiceButtons[3].Visible,
            "The modern list lost part of the label or displayed a phantom action.");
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
