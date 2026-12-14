#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task<NativeFrame> TestInputContextAsync(NativeFrame frame)
    {
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        var next = await Act(frame, "87", "NEXT_CONTEXT_CONTINUE");
        await WaitForPresentationAsync(next);
        AssertNative(next.InputType == "EnterKey" && !_input.Visible && _send.Visible && !_send.Disabled &&
            _send.Text == "继续", $"Continue wait showed an ambiguous action: {_send.Text}.");
        _send.GrabFocus();
        PushEnter();
        var text = await WaitFor(f => f.SessionId == next.SessionId && f.RequestId != next.RequestId &&
            f.InputType == "StrValue" && Transcript(f).Contains("NEXT_CONTEXT_TEXT", StringComparison.Ordinal));
        await WaitForPresentationAsync(text);
        AssertNative(text.Receipt is { Outcome: "handled" } && text.Receipt.RequestId == next.RequestId,
            "Continue did not consume the current native wait.");
        var label = FindChild("ReadingInputKind", true, false) as Label;
        AssertNative(label is not null && label.IsVisibleInTree() && label.Text == "文字" &&
            _input.AccessibilityName == "输入文字" && _send.Text == "提交" &&
            GetWindow().GetVisibleRect().Grow(1).Encloses(label.GetGlobalRect()),
            "Text wait did not expose a persistent on-screen input label.");
        _input.Text = "灯下等候";
        _input.GrabFocus();
        AssertNative(label!.Visible, "Input instructions disappeared when the field contained text.");
        _historyOpen.GrabFocus();
        PushEnter();
        AssertNative(ReadingHistory && !_input.Editable, "The history overlay did not suspend the draft field.");
        CloseHistory();
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        AssertNative(_input.Editable && _input.Text == "灯下等候" &&
            NextBridge.Latest?.RequestId == text.RequestId && NextBridge.Latest?.Receipt == text.Receipt,
            "Reading history or resizing discarded the same-wait draft or consumed native input.");
        _input.GrabFocus();
        PushEnter();
        var ended = await WaitFor(f => f.SessionId == text.SessionId && f.RequestId != text.RequestId &&
            f.InputType == "IntValue" && Transcript(f).Contains("NEXT_CONTEXT_RECEIVED:灯下等候", StringComparison.Ordinal));
        await WaitForPresentationAsync(ended);
        AssertNative(label.Text == "编号" && _input.AccessibilityName == "输入编号" &&
            ended.Receipt is { Outcome: "handled" } && ended.Receipt.RequestId == text.RequestId,
            "Text submission changed behavior or failed to restore the number context.");
        AssertNative(_input.Text.Length == 0,
            "MODERN_STALE_INPUT_DRAFT: the next native number prompt still contains the text from the previous prompt.");
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_INPUT_DRAFT:PASS freshPromptEmpty=true sameWaitDraft=true");
        GD.Print("ERATW_INPUT_CONTEXT:PASS continue=true text=true number=true sameVM=true");
        return ended;
    }
}
