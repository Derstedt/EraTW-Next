#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private Button? _otherNativeOptions, _openObservedNativeOptions;
    private PanelContainer _nativeOptionsCard = null!;
    private VBoxContainer _nativeOptionsList = null!;
    private Label _nativeOptionDetail = null!, _nativeOptionMore = null!;
    private readonly List<(RegionCandidate Choice, Button Row)> _nativeOptionRows = new();
    private (Guid Session, string Decision)? _nativeOptionsContext;
    private RegionCandidate? _nativeOptionPreview;

    private void BuildOtherNativeOptions(NextPeoplePanel roster)
    {
        var section = new VBoxContainer { Visible = false };
        roster.AddChild(section);
        // Keep the disclosure above the roster/stage without putting the
        // expanded list over a portrait or replacing the people page.
        roster.MoveChild(section, 1);
        _nativeOptionsContext = null;
        _nativeOptionPreview = null;
        _nativeOptionRows.Clear();
        _otherNativeOptions = new Button
        {
            Name = "OtherNativeOptions", Text = "查看其他原生选项", ToggleMode = true,
            SizeFlagsHorizontal = SizeFlags.ShrinkBegin, Visible = false,
            TooltipText = "只查看当前原生菜单；按 Esc 收起。"
        };
        section.AddChild(_otherNativeOptions);
        _nativeOptionsCard = new PanelContainer { Name = "OtherNativeOptionsCard", Visible = false };
        _nativeOptionsCard.AddThemeStyleboxOverride("panel", NextRegionMap.Surface(WorkbenchSurface.World,
            WorkbenchSurface.WorldBorder, 12));
        roster.AddChild(_nativeOptionsCard);
        var contents = new VBoxContainer();
        contents.AddThemeConstantOverride("separation", 8);
        _nativeOptionsCard.AddChild(contents);
        var scope = OptionNote("当前原生菜单 · 仅查看\n查看人物不会切换互动目标。");
        scope.Name = "OtherNativeOptionScope";
        contents.AddChild(scope);
        _nativeOptionsList = new VBoxContainer { Name = "OtherNativeOptionsList" };
        _nativeOptionsList.AddThemeConstantOverride("separation", 3);
        contents.AddChild(_nativeOptionsList);
        _nativeOptionMore = OptionNote("其余选项请在原生菜单查看。");
        _nativeOptionMore.Hide();
        contents.AddChild(_nativeOptionMore);
        _nativeOptionDetail = OptionNote("选择一项可查看原生状态，不会执行。");
        _nativeOptionDetail.Name = "OtherNativeOptionDetail";
        contents.AddChild(_nativeOptionDetail);
        _openObservedNativeOptions = new Button { Name = "OpenObservedNativeOptions",
            Text = "前往原生菜单", SizeFlagsHorizontal = SizeFlags.ShrinkBegin,
            TooltipText = "只打开原生菜单，不提交任何选项。" };
        contents.AddChild(_openObservedNativeOptions);
        // In a stacked layout the action handoff belongs beside its disclosure.
        // Move existing controls rather than recreating rows or changing their authority.
        var actionCard = _nativeOptionsCard;
        var openAction = _openObservedNativeOptions;
        void ReflowActionCard()
        {
            bool compact = roster.IsStacked;
            int cardIndex = compact ? section.GetIndex() + 1 : roster.GetChildCount() - 1;
            if (actionCard.GetIndex() != cardIndex) roster.MoveChild(actionCard, cardIndex);
            int openIndex = compact ? 1 : contents.GetChildCount() - 1;
            if (openAction.GetIndex() != openIndex) contents.MoveChild(openAction, openIndex);
            roster.SetNativeActionsForeground(compact && actionCard.Visible);
        }
        roster.Resized += ReflowActionCard;
        actionCard.VisibilityChanged += ReflowActionCard;
        ReflowActionCard();
        _otherNativeOptions.Toggled += expanded =>
        {
            _nativeOptionsCard.Visible = expanded;
            // The disclosure remains focused on compact open; Tab enters the
            // card in its new order without a focus-driven scroll jump.
            if (expanded && !roster.IsStacked)
                (_nativeOptionRows.FirstOrDefault(e => e.Choice == _nativeOptionPreview).Row ??
                    _nativeOptionRows.FirstOrDefault().Row)?.GrabFocus();
            else if (!expanded)
            {
                _nativeOptionPreview = null;
                RenderNativeOptionPreview();
            }
        };
        _openObservedNativeOptions.Pressed += () =>
        {
            // The detail tray closes on handoff. Its disclosure is the
            // visible return point, not the hidden button inside it.
            if (LiveNativeOptions() is not null)
                OpenOriginalFromExploration(_otherNativeOptions);
        };
        PaintOtherNativeOptions();
    }

    private bool DismissOtherNativeOptions()
    {
        if (_worldPage != WorldPage.People || NativeSurfaceActive ||
            !GodotObject.IsInstanceValid(_otherNativeOptions) ||
            _otherNativeOptions is not { ButtonPressed: true } toggle || !toggle.IsVisibleInTree() ||
            !GodotObject.IsInstanceValid(_nativeOptionsCard) || !_nativeOptionsCard.IsVisibleInTree())
            return false;
        toggle.ButtonPressed = false;
        toggle.GrabFocus();
        return true;
    }

    private static Label OptionNote(string text)
    {
        var note = new Label { Text = text, AutowrapMode = TextServer.AutowrapMode.WordSmart };
        WorkbenchSurface.Label(note, WorkbenchSurface.WorldInk, WorkbenchSurface.World);
        return note;
    }

    private NativeFrame? LiveNativeOptions()
    {
        var live = NextBridge.Latest;
        return _worldPage == WorldPage.People && !NativeSurfaceActive && !ReadingHistory && !EditingPalette &&
            !_transitioning && !_closing && _nativeOptionsCard.IsVisibleInTree() &&
            live is { Ended: false, RequestId: >= 0, DecisionId: { } decision, Region.Status: "observed" } &&
            _shown?.SessionId == live.SessionId && _shown.RequestId == live.RequestId && _shown.Revision == live.Revision &&
            _nativeOptionsContext == (live.SessionId, decision) ? live : null;
    }

    private void PaintOtherNativeOptions()
    {
        if (!GodotObject.IsInstanceValid(_otherNativeOptions) || !GodotObject.IsInstanceValid(_openObservedNativeOptions))
            return;
        var buttons = new WorkbenchSurface.ButtonSkin(WorkbenchSurface.World, WorkbenchSurface.WorldInk,
            WorkbenchSurface.WorldMuted, ChosenAccent ?? CurrentPalette.FrameAccent, WorkbenchSurface.WorldBorder);
        buttons.Apply(_otherNativeOptions!);
        buttons.Apply(_openObservedNativeOptions!);
        foreach (var (choice, row) in _nativeOptionRows)
            buttons.Apply(row, choice == _nativeOptionPreview);
    }

    private void RenderNativeOptionPreview()
    {
        foreach (var (choice, row) in _nativeOptionRows)
            row.SetPressedNoSignal(choice == _nativeOptionPreview);
        _nativeOptionDetail.Text = _nativeOptionPreview is { } preview
            ? $"{preview.Label}\n{NativeOptionDetail(preview)}"
            : "选择一项可查看原生状态，不会执行。";
        PaintOtherNativeOptions();
    }

    private void RefreshNativeOptionRows(RegionCandidate[] observed)
    {
        if (_nativeOptionRows.Select(e => e.Choice).SequenceEqual(observed)) return;
        var focused = _nativeOptionRows.FirstOrDefault(e => e.Row.HasFocus()).Choice;
        foreach (var (_, old) in _nativeOptionRows)
        {
            _nativeOptionsList.RemoveChild(old);
            old.QueueFree();
        }
        _nativeOptionRows.Clear();
        if (_nativeOptionPreview is not null && !observed.Contains(_nativeOptionPreview))
            _nativeOptionPreview = null;
        foreach (var choice in observed)
        {
            string summary = $"{choice.Label}  ·  {NativeOptionStatus(choice)}";
            var row = new Button
            {
                Name = $"OtherNativeOption_{_nativeOptionRows.Count}",
                Text = summary, AccessibilityName = $"当前原生菜单，只读查看：{summary}",
                TooltipText = "查看原生状态，不执行。", Alignment = HorizontalAlignment.Left,
                ClipText = true, TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis,
                ToggleMode = true,
            };
            row.Pressed += () =>
            {
                // This preview has no path to native input. Check the latest
                // frame anyway so a stale row cannot misdescribe the new wait.
                if (LiveNativeOptions()?.Region?.Candidates.Contains(choice) == true)
                    _nativeOptionPreview = choice;
                RenderNativeOptionPreview();
            };
            _nativeOptionsList.AddChild(row);
            _nativeOptionRows.Add((choice, row));
        }
        if (focused is not null && _nativeOptionsCard.IsVisibleInTree())
            (_nativeOptionRows.FirstOrDefault(e => e.Choice == focused).Row ?? _otherNativeOptions)?.GrabFocus();
        RenderNativeOptionPreview();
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
            var focused = GetViewport().GuiGetFocusOwner();
            if (Exploring && ((focused is not null && _nativeOptionsCard.IsAncestorOf(focused)) ||
                (key is null && toggle.HasFocus())))
                _worldHeading.GrabFocus();
            toggle.SetPressedNoSignal(false);
            _nativeOptionsCard.Hide();
            _nativeOptionsContext = key;
            if (_nativeOptionPreview is not null)
            {
                _nativeOptionPreview = null;
                RenderNativeOptionPreview();
            }
        }
        toggle.Visible = key is not null;
        if (toggle.GetParent() is Control disclosure) disclosure.Visible = key is not null;
        _nativeOptionMore.Visible = observed.Length > shownLimit;
        RefreshNativeOptionRows(observed.Take(shownLimit).ToArray());
    }

    private static string NativeOptionStatus(RegionCandidate choice) => !choice.Unambiguous ? "同值选项，请用原生菜单" :
        choice.Availability switch
        {
            "gate-denied" => "菜单采样：门禁未通过",
            "advertised" => "菜单采样：门禁通过",
            _ => "由原生确认"
        };

    private static string NativeOptionDetail(RegionCandidate choice) => !choice.Unambiguous
        ? "多个原生选项使用同一输入值，请到原生菜单区分。"
        : choice.Availability switch
        {
            "gate-denied" => "原生菜单采样时门禁未通过。查看不会重新执行门禁。",
            "advertised" => "原生菜单采样时门禁通过，不表示此选项适用于正在查看的人物。执行与结果以原生为准。",
            _ => "只观察到了原生选项。执行条件和结果尚未确认。"
        };
}
