#nullable enable
using System;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed record TargetIntent(Guid Session, string Decision, string PersonId, RegionCandidate Choice);
    private sealed record TargetSelection(TargetIntent Intent, long Request, long Revision, long? ResultWait = null);
    private TargetIntent? _submittedTarget, _shownTargetIntent;
    private TargetSelection? _recentTargetSelection;
    private Button _confirmTarget = null!;

    private static TargetIntent? BindObservedTarget(NativeFrame? frame, string? personId)
    {
        if (personId is null || frame is not { Ended: false, RequestId: >= 0, DecisionId: { } decision,
            Region: { Status: "observed" } region }) return null;
        var person = region.People.FirstOrDefault(p => p.Id == personId);
        if (person is null || person.IsTarget) return null;
        var candidates = region.Candidates.Where(c => c.Kind == "target" && c.Character == person.Index)
            .Take(2).ToArray();
        return candidates is [{ Unambiguous: true, Availability: "advertised" } choice]
            ? new(frame.SessionId, decision, personId, choice) : null;
    }

    private void BuildTargetAction(HBoxContainer bar)
    {
        _confirmTarget = new Button { Name = "ConfirmWorldTarget", Text = "设为交互目标",
            Visible = false, Disabled = true };
        _confirmTarget.Pressed += ConfirmWorldTarget;
        bar.AddChild(_confirmTarget);
        BuildConversationAction(bar);
    }

    private void UpdateTargetAction()
    {
        if (_submittedTarget is { } submitted &&
            (_shown?.SessionId != submitted.Session || _shown?.DecisionId != submitted.Decision))
            _submittedTarget = null;
        _shownTargetIntent = !_originalWorld && _worldPage == WorldPage.People
            ? BindObservedTarget(_shown, _worldRoster?.InspectedId) : null;
        bool lostTargetFocus = _shownTargetIntent is null && _confirmTarget.HasFocus();
        _confirmTarget.Visible = _shownTargetIntent is not null;
        if (lostTargetFocus && _worldPage == WorldPage.People && _worldHeading.IsVisibleInTree() &&
            !ReadingHistory && !EditingPalette && !NativeSurfaceActive)
            _worldHeading.GrabFocus();
        _confirmTarget.Disabled = _shownTargetIntent is null || _shownTargetIntent.Decision == _submittedTarget?.Decision;
        _confirmTarget.AccessibilityDescription = _shownTargetIntent is null ? "" :
            $"将 {_worldRoster?.InspectedName} 设为交互目标，不执行互动命令。";
        UpdateConversationAction();
        if (_worldPage == WorldPage.People && _worldRoster?.InspectedId is not null)
        {
            _departureStatus.Text = $"正在查看：{_worldRoster.InspectedName} · {_worldRoster.TargetText}";
            _departureStatus.Visible = true;
        }
    }

    private static bool MatchesTargetReceipt(NativeInputReceipt? receipt, TargetSelection selection) =>
        receipt is { Origin: "external", IntentId: not null } &&
        receipt.SessionId == selection.Intent.Session && receipt.RequestId == selection.Request &&
        receipt.Revision == selection.Revision && receipt.DecisionId == selection.Intent.Decision &&
        receipt.Value == selection.Intent.Choice.Value;

    private static bool TargetChoiceWasNotConsumed(NativeFrame frame, TargetSelection selection) =>
        frame.Receipt is { Outcome: "stale-before-consumption", Progress: "rejected-or-failed" } receipt &&
        MatchesTargetReceipt(receipt, selection);

    private static RegionPerson? ConfirmedTargetFrom(NativeFrame frame, TargetSelection selection)
    {
        if (frame.Region is not { Status: "observed" } region ||
            frame.Receipt is not { Outcome: "handled" } receipt || !MatchesTargetReceipt(receipt, selection))
            return null;
        // A handled input alone doesn't show what the author did with it.
        return region.People.Where(person => person.IsTarget).Take(2).ToArray()
            is [var confirmed] && confirmed.Id == selection.Intent.PersonId ? confirmed : null;
    }

    private void ObserveTargetSelection(NativeFrame frame)
    {
        if (_recentTargetSelection is not { } sent) return;
        if (frame.Ended || frame.SessionId != sent.Intent.Session ||
            sent.ResultWait is { } wait && frame.RequestId != wait)
        {
            _recentTargetSelection = null;
            return;
        }
        if (frame.RequestId < 0) return;
        // The real VM can refuse before consumption while it is still
        // waiting on the originally displayed target choice.
        if (TargetChoiceWasNotConsumed(frame, sent))
        {
            _recentTargetSelection = sent with { ResultWait = frame.RequestId };
            return;
        }
        if (frame.RequestId == sent.Request) return;
        _recentTargetSelection = ConfirmedTargetFrom(frame, sent) is not null
            ? sent with { ResultWait = frame.RequestId } : null;
    }

    private string? TargetSelectionNotice()
    {
        if (_originalWorld || _worldPage != WorldPage.People ||
            _recentTargetSelection is not { ResultWait: { } wait } sent ||
            _shown is not { Ended: false } shown || shown.SessionId != sent.Intent.Session ||
            shown.RequestId != wait ||
            NextBridge.Latest is not { Ended: false } live || live.SessionId != shown.SessionId ||
            live.RequestId != shown.RequestId || live.Revision != shown.Revision)
            return null;
        if (TargetChoiceWasNotConsumed(shown, sent))
            return "原生未执行目标选择。请查看当前人物，需要时重新确认。";
        if (ConfirmedTargetFrom(shown, sent) is not { } confirmed) return null;
        var name = (_worldRoster?.ObservedDisplayName(confirmed.Id) ?? confirmed.Name)?.Trim();
        return name is { Length: > 0 and <= 64 } && !name.Any(char.IsControl)
            ? $"原生已确认交互目标：{name}。" : "原生已确认交互目标。";
    }

    private void ConfirmWorldTarget()
    {
        if (_worldPage != WorldPage.People || _shownTargetIntent is not { } intent ||
            _submittedTarget?.Decision == intent.Decision || NativeSurfaceActive || ReadingHistory || EditingPalette ||
            _closing || _transitioning) return;

        // A view row uses the observed person ID; it is never a transport
        // credential. A fresh, unique native choice with the same decision is.
        var latest = NextBridge.Latest;
        if (latest is null || BindObservedTarget(latest, _worldRoster?.InspectedId) != intent ||
            !NextBridge.Choose(intent.Decision, intent.Choice.Value))
        {
            _shownTargetIntent = null;
            _confirmTarget.Disabled = true;
            _worldStatus.Text = "目标未提交；请重新查看当前人物或使用原生菜单。";
            _worldHeading.GrabFocus();
            return;
        }

        _submittedTarget = intent;
        _recentTargetSelection = new(intent, latest.RequestId, latest.Revision);
        _confirmTarget.Disabled = true;
        _worldStatus.Text = "已提交目标选择，等待原生确认。";
        _worldHeading.GrabFocus();
    }
}
