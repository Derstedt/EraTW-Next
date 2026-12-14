#nullable enable
using System;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed record ConversationIntent(Guid Session, string Decision, string Target, RegionCandidate Choice);
    private sealed record ConversationSubmission(ConversationIntent Intent, long Request, long Revision);
    private ConversationIntent? _shownConversation, _submittedConversation;
    private ConversationSubmission? _recentConversationSubmission;
    private Button _confirmConversation = null!;

    private static ConversationIntent? BindObservedConversation(NativeFrame? frame, string? inspected)
    {
        if (inspected is null || frame is not { Ended: false, RequiresLegacy: false,
            RequestId: >= 0, DecisionId: { } decision, Region: { Status: "observed" } region }) return null;
        if (region.People.Count(p => p.IsTarget) != 1 || !region.People.Any(p => p.IsTarget && p.Id == inspected))
            return null;

        // W1 supports only the original COM300 from the reviewed H04
        // adapter. The VM supplies the label, permission and outcome.
        var candidates = region.Candidates.Where(c => c.Kind == "command" && c.Value == "300" &&
            c.Source.Function == "SHOW_USERCOM").Take(2).ToArray();
        return candidates is [{ Unambiguous: true, Availability: "advertised" } choice]
            ? new(frame.SessionId, decision, inspected, choice) : null;
    }

    private void BuildConversationAction(HBoxContainer bar)
    {
        _confirmConversation = new Button { Name = "ConfirmObservedConversation", Text = "执行原生对话",
            Visible = false, Disabled = true, TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis,
            CustomMinimumSize = new Vector2(140, 0) };
        _confirmConversation.Pressed += ConfirmObservedConversation;
        bar.AddChild(_confirmConversation);
        BuildConversationHistoryAction(bar);
    }

    private void UpdateConversationAction()
    {
        if (_submittedConversation is { } submitted &&
            (_shown?.SessionId != submitted.Session || _shown?.DecisionId != submitted.Decision))
            _submittedConversation = null;
        _shownConversation = !_originalWorld && _worldPage == WorldPage.People
            ? BindObservedConversation(_shown, _worldRoster?.InspectedId) : null;
        bool lostConversationFocus = _shownConversation is null && _confirmConversation.HasFocus();
        _confirmConversation.Visible = _shownConversation is not null;
        if (lostConversationFocus && _worldPage == WorldPage.People && _worldHeading.IsVisibleInTree() &&
            !ReadingHistory && !EditingPalette && !NativeSurfaceActive)
            _worldHeading.GrabFocus();
        _confirmConversation.Disabled = _shownConversation is null ||
            _shownConversation.Decision == _submittedConversation?.Decision ||
            _shownConversation.Decision == _submittedTarget?.Decision;
        if (_shownConversation is { } intent)
        {
            _confirmConversation.Text = $"执行：{intent.Choice.Label}";
            _confirmConversation.AccessibilityName = $"执行原生命令 {intent.Choice.Label}";
            _confirmConversation.TooltipText = "只提交本次原生命令，消耗及结果由原生决定。";
        }
        UpdateConversationHistoryAction();
        PresentOtherNativeOptions();
    }

    private bool IsObservedConversationExpired(NativeFrame frame) =>
        _recentConversationSubmission is { } sent && !frame.Ended && frame.SessionId == sent.Intent.Session &&
        frame.RequestId >= 0 && frame.Receipt is {
            Origin: "external", Outcome: "stale-before-consumption", Progress: "rejected-or-failed", IntentId: not null
        } receipt && receipt.SessionId == sent.Intent.Session && receipt.RequestId == sent.Request &&
        receipt.Revision == sent.Revision && receipt.DecisionId == sent.Intent.Decision &&
        receipt.Value == sent.Intent.Choice.Value && receipt.FollowingRequestId == frame.RequestId;

    private void ConfirmObservedConversation()
    {
        if (_worldPage != WorldPage.People || _shownConversation is not { } intent ||
            _submittedConversation?.Decision == intent.Decision || _submittedTarget?.Decision == intent.Decision ||
            NativeSurfaceActive || ReadingHistory || EditingPalette || _closing || _transitioning) return;

        var latest = NextBridge.Latest;
        var journal = NextBridge.Journal;
        long offset = journal?.Count ?? 0;
        if (latest is null || BindObservedConversation(latest, _worldRoster?.InspectedId) != intent ||
            !NextBridge.Choose(intent.Decision, intent.Choice.Value))
        {
            _shownConversation = null;
            _confirmConversation.Disabled = true;
            _worldStatus.Text = "对话未提交；请重新查看当前人物或使用原生菜单。";
            _worldHeading.GrabFocus();
            return;
        }

        _submittedConversation = intent;
        _recentConversationSubmission = new(intent, latest.RequestId, latest.Revision);
        _conversationBookmark = journal is null ? null : new(intent.Session, intent.Decision, journal, offset);
        _confirmConversation.Disabled = true;
        _explorationReturn = new(WorldPage.People, latest.SessionId, latest.RequestId, latest.DecisionId,
            ReviewConversation: true);
        SetSurfaceMode(SurfaceMode.InlineNative, focusNative: true);
        _inlineNativeNotice.Text = "已提交互动 · 等待原生确认";
    }
}
