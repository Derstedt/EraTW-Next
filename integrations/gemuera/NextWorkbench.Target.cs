#nullable enable
using System;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed record TargetIntent(Guid Session, string Decision, string PersonId, RegionCandidate Choice);
    private TargetIntent? _submittedTarget, _shownTargetIntent;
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
            (_shown?.SessionId != submitted.Session || _shown?.DecisionId != submitted.Decision ||
             _shown.Receipt is { } receipt && receipt.DecisionId == submitted.Decision &&
             receipt.Value == submitted.Choice.Value && receipt.Origin == "modern-ui" && receipt.Outcome != "handled"))
            _submittedTarget = null;
        _shownTargetIntent = !_originalWorld && _worldPage == WorldPage.People
            ? BindObservedTarget(_shown, _worldRoster?.InspectedId) : null;
        _confirmTarget.Visible = _shownTargetIntent is not null;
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

    private void ConfirmWorldTarget()
    {
        if (_worldPage != WorldPage.People || _shownTargetIntent is not { } intent ||
            _submittedTarget?.Decision == intent.Decision || NativeSurfaceActive || ReadingHistory || EditingPalette ||
            _closing || _transitioning) return;

        // A view row uses the observed person ID; it is never a transport
        // credential. A fresh, unique native choice with the same decision is.
        if (BindObservedTarget(NextBridge.Latest, _worldRoster?.InspectedId) != intent ||
            !NextBridge.Choose(intent.Decision, intent.Choice.Value))
        {
            _shownTargetIntent = null;
            _confirmTarget.Disabled = true;
            _worldStatus.Text = "目标未提交；请重新查看当前人物或使用原生菜单。";
            _worldHeading.GrabFocus();
            return;
        }

        _submittedTarget = intent;
        _confirmTarget.Disabled = true;
        _worldStatus.Text = "已提交目标选择，等待原生确认。";
        _worldHeading.GrabFocus();
    }
}
