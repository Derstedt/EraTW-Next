#nullable enable
using System;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed record ConversationBookmark(Guid Session, string Decision,
        PresentationJournal Journal, long Offset, long? Request = null, bool Ready = false, long? ObservationWait = null);
    private ConversationBookmark? _conversationBookmark;
    private Button _conversationHistory = null!;
    private Label _conversationObservation = null!;

    private void BuildConversationHistoryAction(HBoxContainer bar)
    {
        _conversationHistory = new Button { Name = "RecentConversationHistory", Text = "回看刚才的原生记录",
            Visible = false, FocusMode = FocusModeEnum.All };
        _conversationHistory.Pressed += JumpToConversationHistory;
        bar.AddChild(_conversationHistory);
    }

    private void BuildConversationObservation(VBoxContainer host)
    {
        _conversationObservation = new Label
        {
            Name = "RecentConversationObservation", Visible = false,
            AutowrapMode = TextServer.AutowrapMode.WordSmart, MouseFilter = MouseFilterEnum.Ignore
        };
        WorkbenchSurface.Label(_conversationObservation, WorkbenchSurface.WorldInk, WorkbenchSurface.World);
        host.AddChild(_conversationObservation);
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
            action.RequestId == request)
            mark = mark with { Ready = true, ObservationWait = mark.ObservationWait ??
                (frame.RequestId >= 0 ? frame.RequestId : (long?)null) };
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

        var observation = _conversationHistory.Visible ? DescribeConversationObservation() : "";
        _conversationObservation.Text = observation;
        _conversationObservation.Visible = observation.Length != 0;
    }

    private string DescribeConversationObservation()
    {
        var live = NextBridge.Latest;
        if (_conversationBookmark is not { Request: { } request, ObservationWait: { } wait } ||
            _shown is not { Ended: false, Region: { Status: "observed",
                Action: { Function: "COM300", Progress: "function-returned", After: { } after } action } } shown ||
            action.RequestId != request || shown.RequestId != wait || live?.SessionId != shown.SessionId ||
            live.RequestId != shown.RequestId || live.Revision != shown.Revision)
            return "";

        // Values at two native observation points, not a cost, an actor's
        // identity, or any promise about later authored settlement.
        static string Change(string label, long? before, long? after) =>
            before is { } earlier && after is { } returned && earlier != returned
                ? $"{label}：调用前 {NativeNumber(earlier)}，返回时 {NativeNumber(returned)}" : "";
        string energy = Change("玩家体力", action.Before.Energy, after.Energy);
        string spirit = Change("玩家精神", action.Before.Spirit, after.Spirit);
        if (energy.Length == 0 && spirit.Length == 0) return "";
        return "原生返回时 · " + (energy.Length == 0 ? spirit : spirit.Length == 0 ? energy : $"{energy}；{spirit}");
    }

    private void FocusReturnedConversation(ExplorationReturn origin)
    {
        // This focuses only a read-only shortcut after the player returns.
        // Opening the original menu manually or reviewing a later wait must
        // not pick up an old conversation merely because it is still visible.
        if (!origin.ReviewConversation || _worldPage != WorldPage.People || NativeSurfaceActive ||
            !_conversationHistory.IsVisibleInTree() ||
            _conversationBookmark is not { Ready: true, Request: { } request, ObservationWait: { } wait } mark ||
            mark.Session != origin.Session || request != origin.Request || mark.Decision != origin.Decision ||
            !ReferenceEquals(mark.Journal, NextBridge.Journal) ||
            _shown is not { Ended: false, Region: { Status: "observed", Action: {
                Function: "COM300", Progress: "function-returned" } action } } shown ||
            shown.SessionId != origin.Session || shown.RequestId != wait || action.RequestId != request ||
            NextBridge.Latest is not { Ended: false } live || live.SessionId != shown.SessionId ||
            live.RequestId != shown.RequestId || live.Revision != shown.Revision)
            return;
        _conversationHistory.GrabFocus();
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
