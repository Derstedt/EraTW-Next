#nullable enable
using System;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed record ConversationBookmark(Guid Session, string Decision,
        PresentationJournal Journal, long Offset, long? Request = null, bool Ready = false);
    private ConversationBookmark? _conversationBookmark;
    private Button _conversationHistory = null!;

    private void BuildConversationHistoryAction(HBoxContainer bar)
    {
        _conversationHistory = new Button { Name = "RecentConversationHistory", Text = "回看刚才的原生记录",
            Visible = false, FocusMode = FocusModeEnum.All };
        _conversationHistory.Pressed += JumpToConversationHistory;
        bar.AddChild(_conversationHistory);
    }

    private void AdvanceConversationHistory(NativeFrame frame)
    {
        if (_conversationBookmark is not { } mark) return;
        if (frame.Ended || mark.Session != frame.SessionId || !ReferenceEquals(NextBridge.Journal, mark.Journal))
        {
            _conversationBookmark = null;
            return;
        }

        if (mark.Request is null && frame.Receipt is { } receipt && receipt.SessionId == mark.Session &&
            receipt.Origin == "external" && receipt.DecisionId == mark.Decision && receipt.Value == "300")
        {
            if (receipt.Outcome != "handled")
            {
                _conversationBookmark = null;
                return;
            }
            mark = mark with { Request = receipt.RequestId };
        }

        // A receipt tells us which request was handled, not what any text
        // means. This merely bookmarks the already-ordered native journal.
        if (mark.Request is { } request && frame.Region?.Action is { Function: "COM300", After: not null } action &&
            action.RequestId == request) mark = mark with { Ready = true };
        else if (mark.Ready)
        {
            _conversationBookmark = null;
            return;
        }

        _conversationBookmark = mark;
    }

    private void UpdateConversationHistoryAction()
    {
        _conversationHistory.Visible = _worldPage == WorldPage.People &&
            _conversationBookmark is { Ready: true } mark &&
            mark.Session == _shown?.SessionId && ReferenceEquals(mark.Journal, NextBridge.Journal);
    }

    private void JumpToConversationHistory()
    {
        if (!_conversationHistory.Visible || ReadingHistory || EditingPalette || NativeSurfaceActive ||
            _conversationBookmark is not { Ready: true } mark || !ReferenceEquals(mark.Journal, NextBridge.Journal) ||
            mark.Session != _shown?.SessionId || mark.Session != NextBridge.Latest?.SessionId) return;
        int index = _historyPaths.IndexOf(mark.Journal.Path);
        if (index < 0) return;
        ShowHistoryPage(index, mark.Offset, _conversationHistory);
    }
}
