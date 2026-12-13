#nullable enable
using System;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private Button? _otherNativeOptions, _openObservedNativeOptions;
    private PanelContainer _nativeOptionsCard = null!;
    private Label _nativeOptionsList = null!;
    private (Guid Session, string Decision)? _nativeOptionsContext;

    private void BuildOtherNativeOptions(NextPeoplePanel roster)
    {
        var section = new VBoxContainer();
        roster.AddChild(section);
        _nativeOptionsContext = null;
        _otherNativeOptions = new Button
        {
            Name = "OtherNativeOptions", Text = "查看其他原生选项", ToggleMode = true,
            SizeFlagsHorizontal = SizeFlags.ShrinkBegin, Visible = false
        };
        section.AddChild(_otherNativeOptions);
        _nativeOptionsCard = new PanelContainer { Name = "OtherNativeOptionsCard", Visible = false };
        _nativeOptionsCard.AddThemeStyleboxOverride("panel", NextRegionMap.Surface(WorkbenchSurface.World,
            WorkbenchSurface.WorldBorder, 12));
        section.AddChild(_nativeOptionsCard);
        var contents = new VBoxContainer();
        _nativeOptionsCard.AddChild(contents);
        _nativeOptionsList = new Label { Name = "OtherNativeOptionsList",
            AutowrapMode = TextServer.AutowrapMode.WordSmart };
        WorkbenchSurface.Label(_nativeOptionsList, WorkbenchSurface.WorldInk, WorkbenchSurface.World);
        contents.AddChild(_nativeOptionsList);
        _openObservedNativeOptions = new Button { Name = "OpenObservedNativeOptions",
            Text = "前往原生菜单", SizeFlagsHorizontal = SizeFlags.ShrinkBegin,
            TooltipText = "只打开原生菜单，不提交任何选项。" };
        contents.AddChild(_openObservedNativeOptions);
        _otherNativeOptions.Toggled += expanded => _nativeOptionsCard.Visible = expanded;
        _openObservedNativeOptions.Pressed += () =>
        {
            if (_worldPage == WorldPage.People && _nativeOptionsCard.IsVisibleInTree() &&
                NextBridge.Latest is { Ended: false, RequestId: >= 0, DecisionId: { } decision } live &&
                _shown?.RequestId == live.RequestId && _nativeOptionsContext == (live.SessionId, decision))
                OpenOriginalFromExploration();
        };
        PaintOtherNativeOptions();
    }

    private void PaintOtherNativeOptions()
    {
        if (!GodotObject.IsInstanceValid(_otherNativeOptions) || !GodotObject.IsInstanceValid(_openObservedNativeOptions))
            return;
        var buttons = new WorkbenchSurface.ButtonSkin(WorkbenchSurface.World, WorkbenchSurface.WorldInk,
            WorkbenchSurface.WorldMuted, ChosenAccent ?? CurrentPalette.FrameAccent, WorkbenchSurface.WorldBorder);
        buttons.Apply(_otherNativeOptions!);
        buttons.Apply(_openObservedNativeOptions!);
    }

    private void PresentOtherNativeOptions()
    {
        if (!GodotObject.IsInstanceValid(_otherNativeOptions)) return;
        const int shownLimit = 8;
        var live = !_originalWorld && _worldPage == WorldPage.People && !NativeSurfaceActive &&
            _shown is { Ended: false, RequestId: >= 0, DecisionId: not null, Region.Status: "observed" } ? _shown : null;
        var observed = live?.Region?.Candidates.Where(c => c.Kind == "command" &&
            c.Source.Function == "SHOW_USERCOM" && !string.IsNullOrEmpty(c.Source.Revision) &&
            !string.IsNullOrWhiteSpace(c.Label) && _shownConversation?.Choice != c)
            .OrderBy(c => c.ChoiceIndex).Take(shownLimit + 1).ToArray() ?? [];
        (Guid Session, string Decision)? key = observed.Length == 0 || live?.DecisionId is not { } decision
            ? null : (live.SessionId, decision);
        var toggle = _otherNativeOptions!;
        if (_nativeOptionsContext != key || key is null)
        {
            if (Exploring && (_openObservedNativeOptions!.HasFocus() || (key is null && toggle.HasFocus())))
                _worldHeading.GrabFocus();
            toggle.SetPressedNoSignal(false);
            _nativeOptionsCard.Hide();
            _nativeOptionsContext = key;
        }
        toggle.Visible = key is not null;
        _nativeOptionsList.Text = key is null ? "" : string.Join("\n",
            observed.Take(shownLimit).Select(c => $"{c.Label}  ·  {NativeOptionStatus(c)}")) +
            (observed.Length > shownLimit ? "\n其余选项请在原生菜单查看。" : "");
    }

    private static string NativeOptionStatus(RegionCandidate choice) => !choice.Unambiguous ? "同值选项，请用原生菜单" :
        choice.Availability switch
        {
            "gate-denied" => "原生门禁未通过",
            "advertised" => "已通过原生门禁",
            _ => "由原生确认"
        };
}
