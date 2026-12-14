#nullable enable
using System;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private enum WorldPage { Reading, Atlas, People }
    private WorldPage _worldPage;
    private sealed record ExplorationReturn(WorldPage Page, Guid Session, long Request, string? Decision,
        bool ReviewConversation = false, Button? ReturnFocus = null);
    private ExplorationReturn? _explorationReturn;
    private sealed record AtlasBrowseReturn(NextRegionMap Atlas, Guid Session, string Decision, Vector2I Window,
        int Scroll, Button? ReturnFocus);
    private AtlasBrowseReturn? _atlasBrowseReturn;
    private long _worldNavigationVersion;
    private bool Exploring => _worldPage != WorldPage.Reading;

    // A title function can also initialize or call into other gameplay.
    // Label only its own observed input before any characters are admitted.
    private static bool IsNativeOpening(NativeFrame? frame) =>
        frame is { Ended: false, RequestId: >= 0, FunctionName: "SYSTEM_TITLE", World.CharacterCount: 0 };

    private bool OpeningWait => IsNativeOpening(_shown) || IsNativeOpening(NextBridge.Latest);

    private void RefreshExploreEntry()
    {
        bool opening = OpeningWait;
        _worldOpen.Disabled = opening || NativeSurfaceActive || Exploring;
        _worldOpen.TooltipText = opening ? "先使用原生开场选项；尚未进入地图。" : "";
    }
    private HBoxContainer _explorationTabs = null!, _explorationActions = null!;
    private Control _worldModal = null!;
    private TextureRect _worldModalBackdrop = null!;
    private PanelContainer _worldShell = null!;
    private StyleBoxFlat _worldPeopleMatte = null!, _worldAtlasMatte = null!;
    private Button _worldOpen = null!, _worldBack = null!, _worldPeople = null!, _worldOriginalMenu = null!;
    private PanelContainer _worldFallback = null!;
    private Button _worldFallbackNative = null!;
    private Label _worldFallbackTitle = null!, _worldFallbackDetail = null!;
    private Label _worldStatus = null!, _worldHeading = null!;
    private ScrollContainer _worldScroll = null!;
    private NextRegionMap? _worldAtlas;
    private NextPeoplePanel? _worldRoster;
    private bool _originalWorld;
    private Guid _worldSession;

    private static readonly SeenPerson[] OriginalPeople =
    [
        new("keeper", "青岚", "守渡人", "守在河边，等雾散去。"),
        new("traveller", "白芷", "行旅", null)
    ];

    private void BuildWorldNavigation(Control host, bool original)
    {
        _originalWorld = original;
        _worldModal = new Control
        {
            Name = "WorldModal", Visible = false, ClipContents = true, MouseFilter = MouseFilterEnum.Stop
        };
        host.AddChild(_worldModal);
        _worldModal.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _worldModalBackdrop = new TextureRect
        {
            Name = "WorldModalBackdrop",
            Texture = _regularFallback,
            MouseFilter = MouseFilterEnum.Ignore,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
        };
        _worldModal.AddChild(_worldModalBackdrop);
        _worldModalBackdrop.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var tint = new ColorRect
        {
            Name = "WorldModalTint", Color = new Color(.04f, .07f, .08f, .30f),
            MouseFilter = MouseFilterEnum.Ignore,
        };
        _worldModal.AddChild(tint);
        tint.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _worldShell = new PanelContainer { Name = "WorldWorkspace", Theme = _readingTheme, Visible = false };
        _worldModal.AddChild(_worldShell);
        _worldShell.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var panel = _worldPeopleMatte = NextRegionMap.Surface(WorkbenchSurface.World, new Color("#947c59"), 14);
        var clear = WorkbenchSurface.World;
        clear.A = 0;
        _worldAtlasMatte = NextRegionMap.Surface(clear, Colors.Transparent, 14);
        panel.SetCornerRadiusAll(12);
        panel.ShadowColor = new Color(.02f, .035f, .035f, .65f);
        panel.ShadowSize = 14;
        panel.ShadowOffset = new Vector2(0, 5);
        _worldShell.AddThemeStyleboxOverride("panel", panel);
        _worldModal.Resized += FitWorldModal;
        FitWorldModal();
        var content = new VBoxContainer();
        content.AddThemeConstantOverride("separation", 10);
        _worldShell.AddChild(content);
        // A narrow, opaque chrome strip keeps the actual interaction controls
        // readable over any scene. The map and dossier are separate surfaces.
        var chrome = new PanelContainer { Name = "WorldChrome" };
        chrome.AddThemeStyleboxOverride("panel", NextRegionMap.Surface(WorkbenchSurface.World,
            WorkbenchSurface.WorldBorder, 4));
        content.AddChild(chrome);
        var chromeContent = new VBoxContainer();
        chromeContent.AddThemeConstantOverride("separation", 4);
        chrome.AddChild(chromeContent);
        var tabs = _explorationTabs = new HBoxContainer();
        tabs.AddThemeConstantOverride("separation", 10);
        chromeContent.AddChild(tabs);
        _worldBack = new Button { Name = "WorldBack", Text = "关闭地图" };
        _worldBack.Pressed += BackFromWorld;
        tabs.AddChild(_worldBack);
        _worldPeople = new Button { Name = "WorldPeople", Text = "同场人物" };
        _worldPeople.Pressed += () => GoToWorld(WorldPage.People, true);
        tabs.AddChild(_worldPeople);
        _worldHeading = new Label { Name = "WorldHeading", SizeFlagsHorizontal = SizeFlags.ExpandFill,
            FocusMode = FocusModeEnum.All };
        _worldHeading.AddThemeColorOverride("font_color", new Color("#e6b87c"));
        tabs.AddChild(_worldHeading);
        var originalMenu = _worldOriginalMenu = new Button { Name = "WorldOriginal", Text = "原生菜单" };
        originalMenu.Pressed += () => OpenOriginalFromExploration(originalMenu);
        tabs.AddChild(originalMenu);
        _worldStatus = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _worldStatus.AddThemeColorOverride("font_color", new Color("#cddbd7"));
        chromeContent.AddChild(_worldStatus);
        BuildMovementControls(chromeContent);
        _worldScroll = new ScrollContainer { HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
            SizeFlagsVertical = SizeFlags.ExpandFill, FollowFocus = true };
        content.AddChild(_worldScroll);
        BuildWorldFallback(content);
        ApplyWorldChrome();
    }

    private void FitWorldModal()
    {
        // Inset a game control, not an OS window. Even narrow layouts keep
        // an edge of the scene while all existing scroll paths still work.
        bool roomy = _worldModal.Size.X >= 1040 && _worldModal.Size.Y >= 600;
        float side = roomy ? Mathf.Clamp(_worldModal.Size.X * .06f, 48, 104) : 12;
        float vertical = roomy ? 26 : 8;
        _worldShell.OffsetLeft = side;
        _worldShell.OffsetRight = -side;
        _worldShell.OffsetTop = vertical;
        _worldShell.OffsetBottom = -vertical;
    }

    private void BuildWorldFallback(VBoxContainer content)
    {
        _worldFallback = new PanelContainer { Visible = false, MouseFilter = MouseFilterEnum.Ignore };
        _worldFallback.AddThemeStyleboxOverride("panel", NextRegionMap.Surface(WorkbenchSurface.World,
            WorkbenchSurface.WorldBorder, 20));
        content.AddChild(_worldFallback);
        var body = new VBoxContainer();
        body.AddThemeConstantOverride("separation", 10);
        _worldFallback.AddChild(body);
        _worldFallbackTitle = new Label { Name = "WorldFallbackTitle", AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _worldFallbackTitle.AddThemeFontSizeOverride("font_size", 22);
        body.AddChild(_worldFallbackTitle);
        _worldFallbackDetail = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        body.AddChild(_worldFallbackDetail);
        _worldFallbackNative = new Button { Name = "WorldFallbackNative", Text = "打开原生菜单",
            SizeFlagsHorizontal = SizeFlags.ShrinkBegin,
            TooltipText = "仅切换界面，不发送游戏选择。" };
        _worldFallbackNative.Pressed += () =>
        {
            if (_worldFallback.IsVisibleInTree() && _shown is { } current &&
                NextBridge.Latest is { } live && live.SessionId == current.SessionId &&
                live.RequestId == current.RequestId && live.Revision == current.Revision)
                OpenOriginalFromExploration(_worldFallbackNative);
        };
        body.AddChild(_worldFallbackNative);
    }

    private void RefreshWorldFallback()
    {
        bool missing = !_originalWorld && Exploring && !NativeSurfaceActive &&
            _shown is { Ended: false, RequestId: >= 0 } shown &&
            shown.Region is not { Status: "observed", Current: not null };
        if (!missing && _worldFallbackNative.HasFocus() && Exploring && !NativeSurfaceActive)
            _worldHeading.GrabFocus();
        _worldFallback.Visible = missing;
        _worldScroll.Visible = !missing;
        _worldStatus.Visible = !missing;
        _worldOriginalMenu.Visible = !missing;
        if (!missing) return;
        bool people = _worldPage == WorldPage.People;
        _worldFallbackTitle.Text = people ? "尚未取得人物资料" : "尚未取得地图和出口资料";
        _worldFallbackDetail.Text = people ? "这不代表这里没有人。你仍可在原生菜单继续。"
            : "这不代表此地没有出口。你仍可在原生菜单继续。";
    }

    private void PrepareOriginalWorld(Guid session)
    {
        if (_worldAtlas is not null && _worldSession == session) return;
        _worldSession = session;
        if (_worldAtlas is not null)
        {
            WorldPages.RemoveChild(_worldAtlas);
            _worldAtlas.QueueFree();
        }
        _worldAtlas = new NextRegionMap { Name = "WorldAtlas", SizeFlagsHorizontal = SizeFlags.ExpandFill,
            SizeFlagsVertical = SizeFlags.ExpandFill, Visible = false };
        // Separate scroll child slots as ScrollContainer manages one content child.
        WorldPages.AddChild(_worldAtlas);
        _worldAtlas.SetAccent(ChosenAccent);
        _worldAtlas.Build(new("青雾河谷", "闻雨渡", "暮前 · 16:20", "同场：两人",
        [
            new(new MapPlace("river", 7), "望潮桥", new(.59f, .37f), ExitAccess.Available, "原创示例，当前只查看。", "river_7"),
            new(new MapPlace("river", 7), "望潮桥 · 岸边小路", new(.59f, .37f), ExitAccess.Unknown, "岸边小路通行未确认。", "river_bank"),
            new(new MapPlace("ridge", 4), "听松栈道", new(.79f, .7f), ExitAccess.Unknown, "无原生通行观测。", "ridge_4"),
            new(new MapPlace("ridge", 4), "听松栈道 · 身份未明", new(.79f, .7f), ExitAccess.Unknown, "没有可核实的绑定。", null)
        ]));
        if (_worldRoster is null)
        {
            _worldRoster = new NextPeoplePanel { Name = "WorldPeopleView", SizeFlagsHorizontal = SizeFlags.ExpandFill,
                SizeFlagsVertical = SizeFlags.ExpandFill, Visible = false };
            WorldPages.AddChild(_worldRoster);
            _worldRoster.Build();
            _worldRoster.SetAccent(ChosenAccent);
            _worldRoster.SetReducedMotion(ReduceMotion);
        }
        _worldRoster.Present(session, OriginalPeople, null, "keeper");
        ShareExplorationBackdrop(_localBackdrop.Texture);
    }

    private void ShareExplorationBackdrop(Texture2D? observed)
    {
        // Use the same already-decoded, observation-checked object. A
        // page, focus change, or selected exit cannot choose a backdrop.
        if (_worldModalBackdrop is not null)
        {
            _worldModalBackdrop.Texture = observed ?? _regularFallback;
            _worldModalBackdrop.SelfModulate = new Color(1, 1, 1, observed is null ? 1 : _backdropOpacity);
        }
        _worldAtlas?.SetObservedBackdrop(observed, _backdropOpacity);
        _worldRoster?.SetObservedBackdrop(observed, _backdropOpacity);
    }

    private VBoxContainer WorldPages
    {
        get
        {
            if (_worldScroll.GetChildCount() == 0)
                _worldScroll.AddChild(new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill,
                    SizeFlagsVertical = SizeFlags.ExpandFill });
            return (VBoxContainer)_worldScroll.GetChild(0);
        }
    }

    private void OpenOriginalFromExploration(Button? returnFocus)
    {
        if (!Exploring || _shown is not { Ended: false } frame || _transitioning || _closing ||
            ReadingHistory || EditingPalette) return;
        _explorationReturn = new(_worldPage, frame.SessionId, frame.RequestId, frame.DecisionId,
            ReturnFocus: returnFocus);
        SetSurfaceMode(SurfaceMode.InlineNative, focusNative: true);
    }

    private bool CanReturnToExploration(ExplorationReturn origin)
    {
        // Receipt progress is not a game phase. Wait for the current native
        // request to be projected; never cover a forced or timed native wait.
        return _shown is { Ended: false, RequiresLegacy: false, TimeoutMs: <= 0, RequestId: >= 0 } shown &&
            NextBridge.Latest is { Ended: false, RequiresLegacy: false, TimeoutMs: <= 0 } latest &&
            latest.SessionId == origin.Session && shown.SessionId == origin.Session &&
            shown.RequestId == latest.RequestId && shown.DecisionId == latest.DecisionId;
    }

    private void UpdateExplorationReturn()
    {
        if (_explorationReturn is { } saved &&
            (_shown is null || _shown.Ended || _shown.SessionId != saved.Session))
            _explorationReturn = null;
        var origin = _surfaceMode == SurfaceMode.InlineNative ? _explorationReturn : null;
        _inlineToggle.Text = _surfaceMode != SurfaceMode.InlineNative ? "局部原生" : origin?.Page switch
        {
            WorldPage.Atlas => "返回地图",
            WorldPage.People => "返回人物",
            _ => "返回阅读"
        };
        _inlineToggle.Disabled = _surfaceMode == SurfaceMode.InlineNative && (origin is null
            ? MustKeepNativeVisible() : !CanReturnToExploration(origin));
        _inlineToggle.TooltipText = _inlineToggle.Disabled ? "完成当前原生等待后可退出此视图。" : "";
        _viewToggle.Text = _surfaceMode != SurfaceMode.FullNative ? "原生全视图" :
            MustKeepNativeVisible() ? "返回局部原生" : "返回阅读";
    }

    private void ToggleInlineNative()
    {
        if (_surfaceMode != SurfaceMode.InlineNative)
        {
            SetSurfaceMode(SurfaceMode.InlineNative, focusNative: true);
            return;
        }
        if (_explorationReturn is not { } origin)
        {
            SetSurfaceMode(SurfaceMode.Reading);
            return;
        }
        if (_transitioning || _closing || ReadingHistory || EditingPalette || !CanReturnToExploration(origin)) return;
        bool sameWait = _shown!.RequestId == origin.Request && _shown.DecisionId == origin.Decision;
        if (!sameWait)
        {
            _worldSession = Guid.Empty;
            _worldRoster?.ResetInspection();
        }
        SetSurfaceMode(SurfaceMode.Reading);
        GoToWorld(origin.Page, true);
        // Never restore an entry from a previous decision or a node removed
        // by a projection refresh. Native handoffs still own their focus.
        if (sameWait && _worldPage == origin.Page && !NativeSurfaceActive &&
            _shown is { } shown && NextBridge.Latest is { Ended: false } live &&
            live.SessionId == origin.Session && live.RequestId == origin.Request &&
            live.DecisionId == origin.Decision && live.Revision == shown.Revision &&
            origin.ReturnFocus is { } entry && GodotObject.IsInstanceValid(entry) &&
            entry.IsInsideTree() && entry.IsVisibleInTree() && !entry.Disabled &&
            entry.FocusMode != FocusModeEnum.None)
            entry.GrabFocus();
        FocusReturnedConversation(origin);
    }

    private void BackFromWorld() => GoToWorld(_worldPage == WorldPage.People ? WorldPage.Atlas : WorldPage.Reading, true);

    private void OpenAtlasPerson(NextRegionMap atlas, string id, Button entry)
    {
        if (_worldPage != WorldPage.Atlas || _originalWorld || !ReferenceEquals(atlas, _worldAtlas) ||
            !entry.IsVisibleInTree() || OpeningWait || NativeSurfaceActive || ReadingHistory || EditingPalette ||
            _transitioning || _closing ||
            _shown is not { Ended: false, RequestId: >= 0,
                Region: { Status: "observed", Current: not null } } shown ||
            NextBridge.Latest is not { Ended: false, RequiresLegacy: false, TimeoutMs: <= 0,
                Region: { Status: "observed", Current: not null } region } live ||
            live.SessionId != shown.SessionId || live.RequestId != shown.RequestId ||
            live.DecisionId != shown.DecisionId || live.Revision != shown.Revision ||
            region.People.Count(person => person.Id == id) != 1 ||
            _worldRoster?.ObservedDisplayName(id) is null)
            return;

        GoToWorld(WorldPage.People, focus: false, atlasReturnFocus: entry);
        if (_worldPage != WorldPage.People || _worldRoster?.Inspect(id, focus: true) != true)
        {
            GoToWorld(WorldPage.Atlas, focus: true);
        }
    }

    private AtlasBrowseReturn? RememberAtlasScroll(Button? returnFocus)
    {
        if (_originalWorld || (_worldScroll.ScrollVertical <= 0 && returnFocus is null) || _worldAtlas is not { } atlas ||
            !atlas.IsVisibleInTree() || _shown is not { Ended: false, RequestId: >= 0, DecisionId: { } decision } shown ||
            NextBridge.Latest is not { Ended: false } live || live.SessionId != shown.SessionId ||
            live.DecisionId != decision)
            return null;
        return new(atlas, shown.SessionId, decision, GetWindow().Size, _worldScroll.ScrollVertical, returnFocus);
    }

    private async Task RestoreAtlasScrollAsync(AtlasBrowseReturn saved, long navigation)
    {
        // The shared scroll container must first size its newly visible atlas.
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        if (_closing || _transitioning || NativeSurfaceActive || ReadingHistory || EditingPalette ||
            _worldNavigationVersion != navigation || _worldPage != WorldPage.Atlas ||
            !ReferenceEquals(_worldAtlas, saved.Atlas) || !saved.Atlas.IsVisibleInTree() ||
            GetWindow().Size != saved.Window || _worldScroll.ScrollVertical != 0 ||
            NextBridge.Latest is not { Ended: false } live || live.SessionId != saved.Session ||
            live.DecisionId != saved.Decision)
            return;
        _worldScroll.ScrollVertical = saved.Scroll;
    }

    private void GoToWorld(WorldPage page, bool focus, Button? atlasReturnFocus = null)
    {
        if (page != WorldPage.Reading && (OpeningWait || NativeSurfaceActive || ReadingHistory || EditingPalette ||
            _transitioning || _closing || _shown is not { Ended: false })) return;
        var previous = _worldPage;
        var browse = previous == WorldPage.People && page == WorldPage.Atlas ? _atlasBrowseReturn : null;
        if (previous != page)
        {
            _worldNavigationVersion++;
            _atlasBrowseReturn = previous == WorldPage.Atlas && page == WorldPage.People
                ? RememberAtlasScroll(atlasReturnFocus) : null;
        }
        if (previous == WorldPage.Atlas && page != WorldPage.Atlas && _exitIntent is not null)
            ClearExitInspection();
        _worldPage = page;
        if (previous != page)
            _worldShell.AddThemeStyleboxOverride("panel", page == WorldPage.Atlas ? _worldAtlasMatte : _worldPeopleMatte);
        if (Exploring)
        {
            if (_originalWorld) PrepareOriginalWorld(_shown!.SessionId);
            else PresentObservedWorld(_shown!);
            _worldHeading.Text = page == WorldPage.Atlas ? "区域图志" : "人物手记";
            _worldBack.Text = page == WorldPage.People ? "返回地图" : "关闭地图";
            _worldPeople.Visible = page == WorldPage.Atlas;
            _worldStatus.Text = _originalWorld ? "原创联验样例 · 仅查看；不代表游戏当前地点或人物。"
                : TargetSelectionNotice() ?? ObservedWorldStatus(_shown?.Region, page);
            if (previous != page) _worldScroll.ScrollVertical = 0;
        }
        if (_worldAtlas is not null) _worldAtlas.Visible = page == WorldPage.Atlas;
        if (_worldRoster is not null) _worldRoster.Visible = page == WorldPage.People;
        UpdateDepartureControl();
        UpdateTargetAction();
        Array.Clear(_pressedChoices);
        ApplyNativeSurface();
        RefreshWorldFallback();
        RenderChoices();
        RenderInput();
        if (browse is not null) _ = RestoreAtlasScrollAsync(browse, _worldNavigationVersion);
        if (!focus) return;
        if (page == WorldPage.Reading) _worldOpen.GrabFocus();
        else if (previous == WorldPage.People && page == WorldPage.Atlas)
        {
            if (browse is { ReturnFocus: { } entry } && ReferenceEquals(_worldAtlas, browse.Atlas) &&
                NextBridge.Latest is { Ended: false } live && live.SessionId == browse.Session &&
                live.DecisionId == browse.Decision && GodotObject.IsInstanceValid(entry) &&
                entry.IsVisibleInTree() && !entry.Disabled)
                entry.GrabFocus();
            else _worldPeople.GrabFocus();
        }
        else if (_worldFallback.IsVisibleInTree()) _worldFallbackNative.GrabFocus();
        else _worldHeading.GrabFocus();
    }
}
