#nullable enable
using System;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private const string ReadingStageLabel = "阅读场景";
    private const string ReadingStageContext = "正文与行动";
    private const int CompactWidth = 920;
    private const int ShortReadingHeight = 440;
    private const int WideReadingRoomyHeight = 420;
    private const int WideReadingMaxTrim = 52;
    private const int NormalType = 18;
    private const int LargeType = 23;
    private BoxContainer _sceneLayout = null!;
    private Control _artFirstPlane = null!;
    private bool ArtFirstReading => _fixedCanvasPreview && _surfaceMode == SurfaceMode.Reading;
    private PanelContainer _sceneStage = null!, _readingRail = null!;
    private ColorRect _sceneAccent = null!;
    private Label _stageEyebrow = null!, _timedInputNotice = null!, _readingInputKind = null!;
    private VBoxContainer _readingColumn = null!;
    private Button _liveRoleToggle = null!;
    private bool LiveRolesAvailable => _shown is { Ended: false, Kojo.Status: "observed" };
    private Label _stageTitle = null!, _storyHeading = null!, _actionHeading = null!, _inlineNativeNotice = null!;
    private Label _authoredShopNote = null!;
    private (Guid Session, string File)? _authoredShopSource;
    private VBoxContainer _diagnostics = null!;
    private HBoxContainer _sceneToolbar = null!;
    private Button _viewToggle = null!, _inlineToggle = null!;
    private HBoxContainer _pager = null!;
    private Button _previousChoices = null!, _nextChoices = null!;
    private ScrollContainer _choiceScroll = null!;
    private readonly Label[] _choiceLabels = new Label[ChoicePageSize];
    private readonly ChoiceIntent?[] _visibleChoices = new ChoiceIntent?[ChoicePageSize];
    private readonly ChoiceIntent?[] _pressedChoices = new ChoiceIntent?[ChoicePageSize];
    private int _readingType = NormalType;
    private bool ShortModernReading => _sceneLayout.Vertical &&
        _surfaceMode == SurfaceMode.Reading && _modern.Size.Y < ShortReadingHeight;
    private bool StoryPriorityLayout => ShortModernReading && _readingType >= 2 * NormalType;

    // A shared pixel budget for padding and choices, released one pixel at a time.
    // A binary short/tall switch would steal space back from the passage as the window grows.
    private int WideReadingTrim => !_sceneLayout.Vertical && _surfaceMode == SurfaceMode.Reading
        ? Math.Clamp(Mathf.CeilToInt(WideReadingRoomyHeight - _modern.Size.Y), 0, WideReadingMaxTrim) : 0;
    private static int WideRailInsetTrim(int totalTrim) => totalTrim / 4;

    private sealed record ChoiceIntent(NativeFrame Frame, string Value);

    private static bool SameVisibleDecision(NativeFrame? old, NativeFrame next) =>
        old is not null && old.SessionId == next.SessionId &&
        (old.DecisionId is not null && next.DecisionId is not null
            ? old.DecisionId == next.DecisionId : old.RequestId == next.RequestId);

    private static StyleBoxFlat Surface(Color background, int horizontal = 0, int vertical = 0)
    {
        var box = new StyleBoxFlat { BgColor = background };
        box.ContentMarginLeft = box.ContentMarginRight = horizontal;
        box.ContentMarginTop = box.ContentMarginBottom = vertical;
        return box;
    }

    private void BuildSceneToolbar(VBoxContainer layout)
    {
        _readingTheme = CreateReadingTheme();
        ConfigureReadingFonts();
        SetThemeRoles(_readingTheme, CurrentPalette);
        layout.AddThemeConstantOverride("separation", 0);
        _toolbarShell = new PanelContainer { Theme = _readingTheme };
        layout.AddChild(_toolbarShell);
        var toolbar = _sceneToolbar = new HBoxContainer();
        toolbar.AddThemeConstantOverride("separation", 10);
        _toolbarShell.AddChild(toolbar);
        // Reuse the previous leading wordmark slot: a second fixed-width
        // item would push the uninterrupted tools beyond the 640px window.
        _worldOpen = new Button { Name = "WorldOpen", Text = "探索", Flat = true,
            SizeFlagsHorizontal = SizeFlags.ExpandFill, Alignment = HorizontalAlignment.Left };
        _worldOpen.Pressed += () => GoToWorld(WorldPage.Atlas, true);
        toolbar.AddChild(_worldOpen);
        _timedInputNotice = new Label
        {
            Name = "TimedInputNotice", Text = "限时输入", Visible = false, MouseFilter = MouseFilterEnum.Ignore
        };
        _timedInputNotice.AddThemeFontSizeOverride("font_size", 14);
        _frameTextLabels.Add(_timedInputNotice);
        toolbar.AddChild(_timedInputNotice);
        var readingTools = new HBoxContainer { Name = "ReadingTools" };
        readingTools.AddThemeConstantOverride("separation", 6);
        toolbar.AddChild(readingTools);
        var type = new Button { Name = "ReadingSize", Text = "大字", ToggleMode = true };
        type.Toggled += enlarged => SetReadingType(enlarged ? LargeType : NormalType);
        readingTools.AddChild(type);
        _readingSize = new Button { Text = "排版" };
        _readingSize.Pressed += OpenReadingSize;
        readingTools.AddChild(_readingSize);
        _historyOpen = new Button { Name = "HistoryOpen", Text = "历史" };
        _historyOpen.Pressed += ShowHistory;
        readingTools.AddChild(_historyOpen);
        BuildPaletteDrawer(layout, readingTools);
        if (MediaEnabled) BuildMediaPanel(readingTools);

        toolbar.AddChild(new VSeparator { MouseFilter = MouseFilterEnum.Ignore });
        var compatibility = new HBoxContainer { Name = "CompatibilityTools" };
        compatibility.AddThemeConstantOverride("separation", 6);
        toolbar.AddChild(compatibility);
        _inlineToggle = new Button { Name = "InlineNativeToggle", Text = "局部原生", Flat = true };
        _inlineToggle.Pressed += ToggleInlineNative;
        compatibility.AddChild(_inlineToggle);
        _viewToggle = new Button { Text = "原生全视图", Flat = true };
        _viewToggle.Pressed += () =>
        {
            if (_surfaceMode == SurfaceMode.FullNative)
                SetSurfaceMode(SurfaceMode.Reading);
            else
                SetSurfaceMode(SurfaceMode.FullNative, focusNative: true);
        };
        compatibility.AddChild(_viewToggle);
        var details = new Button { Text = "诊断", Flat = true };
        details.Pressed += () => _diagnostics.Visible = !_diagnostics.Visible;
        compatibility.AddChild(details);

        _diagnostics = new VBoxContainer { Visible = false, Name = "Diagnostics", Theme = _readingTheme };
        layout.AddChild(_diagnostics);
        var row = new HBoxContainer();
        _diagnostics.AddChild(row);
        _state = new Label { Text = "正在载入…", SizeFlagsHorizontal = SizeFlags.ExpandFill,
            AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _frameTextLabels.Add(_state);
        row.AddChild(_state);
        _stop = new Button { Text = "停止", Disabled = true };
        _restart = new Button { Text = "重新开始", Disabled = true };
        _stop.Pressed += () => _ = StopAsync();
        _restart.Pressed += () => _ = RestartAsync();
        row.AddChild(_stop);
        row.AddChild(_restart);
        _source = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _frameTextLabels.Add(_source);
        _diagnostics.AddChild(_source);
    }

    private void BuildReadingScene(Control area)
    {
        _modern = new PanelContainer { Theme = _readingTheme };
        _modern.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        area.AddChild(_modern);
        _sceneLayout = new BoxContainer { Name = "ReadingLayout" };
        _sceneLayout.AddThemeConstantOverride("separation", 0);
        _modern.AddChild(_sceneLayout);
        _artFirstPlane = new Control { Name = "ArtFirstReadingPlane",
            Visible = false, MouseFilter = MouseFilterEnum.Ignore };
        _modern.AddChild(_artFirstPlane);

        _sceneStage = new PanelContainer
        {
            Name = "SceneStage", SizeFlagsHorizontal = SizeFlags.ExpandFill,
            MouseFilter = MouseFilterEnum.Ignore, ClipContents = true
        };
        _sceneLayout.AddChild(_sceneStage);
        var canvas = new Control { MouseFilter = MouseFilterEnum.Ignore };
        _sceneStage.AddChild(canvas);
        _regularFallback = GD.Load<Texture2D>("res://Next/reading-scene.svg");
        _panoramicFallback = GD.Load<Texture2D>("res://Next/reading-scene-strip.svg");
        _fallbackBackdrop = new TextureRect
        {
            Texture = _regularFallback,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
            MouseFilter = MouseFilterEnum.Ignore
        };
        canvas.AddChild(_fallbackBackdrop);
        _fallbackBackdrop.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _localBackdrop = new TextureRect
        {
            Name = "SceneBackgroundImage",
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
            MouseFilter = MouseFilterEnum.Ignore
        };
        canvas.AddChild(_localBackdrop);
        _localBackdrop.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        BuildArtFirstSpeaker(canvas);
        _stageCaption = new PanelContainer { MouseFilter = MouseFilterEnum.Ignore,
            Position = new Vector2(18, 12) };
        canvas.AddChild(_stageCaption);
        var masthead = new VBoxContainer { MouseFilter = MouseFilterEnum.Ignore };
        masthead.AddThemeConstantOverride("separation", 4);
        _stageCaption.AddChild(masthead);
        _stageEyebrow = new Label { Text = ReadingStageContext, MouseFilter = MouseFilterEnum.Ignore };
        _stageEyebrow.AddThemeFontSizeOverride("font_size", 13);
        _frameTextLabels.Add(_stageEyebrow);
        masthead.AddChild(_stageEyebrow);
        _stageTitle = new Label { Name = "ReadingPlace", Text = ReadingStageLabel,
            ClipText = true, TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis,
            MouseFilter = MouseFilterEnum.Ignore };
        _frameTextLabels.Add(_stageTitle);
        _stageTitle.AddThemeFontOverride("font", new SystemFont
        {
            FontNames = ["Noto Serif CJK SC", "Songti SC", "SimSun", "serif"],
            AllowSystemFallback = true
        });
        masthead.AddChild(_stageTitle);
        _stageStatus = new PanelContainer
        {
            Name = "SceneStatusPill", Visible = false, MouseFilter = MouseFilterEnum.Pass
        };
        canvas.AddChild(_stageStatus);
        _backdropNotice = new Label
        {
            Visible = false, Name = "SceneBackgroundNotice", MouseFilter = MouseFilterEnum.Ignore,
            ClipText = true, TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis
        };
        _frameTextLabels.Add(_backdropNotice);
        _backdropNotice.AddThemeFontSizeOverride("font_size", 13);
        _stageStatus.AddChild(_backdropNotice);
        _sceneStage.Resized += () =>
        {
            FitStageCaption();
            ComposeBackdrop();
        };
        _sceneAccent = new ColorRect { Color = CurrentPalette.FrameAccent, CustomMinimumSize = new Vector2(46, 2),
            SizeFlagsHorizontal = SizeFlags.ShrinkBegin, MouseFilter = MouseFilterEnum.Ignore };
        masthead.AddChild(_sceneAccent);

        _readingRail = new PanelContainer { Name = "ReadingRail", SizeFlagsVertical = SizeFlags.ExpandFill,
            SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _sceneLayout.AddChild(_readingRail);
        var column = _readingColumn = new VBoxContainer();
        column.AddThemeConstantOverride("separation", 8);
        _readingRail.AddChild(column);
        BuildInlinePlaceStrip(column);
        var title = _storyHeading = new Label { Name = "StoryHeading", Text = "叙事记录" };
        title.AddThemeFontSizeOverride("font_size", 14);
        _railAccentLabels.Add(title);
        var heading = new HBoxContainer();
        title.SizeFlagsHorizontal = SizeFlags.ExpandFill;
        title.AutowrapMode = TextServer.AutowrapMode.WordSmart;
        heading.AddChild(title);
        _liveRoleToggle = new Button
        {
            Name = "LiveRoleToggle", Text = "演出预览", ToggleMode = true, Visible = false,
            AccessibilityName = "切换现场演出预览",
            TooltipText = "关闭回到原文。这只改变正文显示，不推进原生剧情。"
        };
        _liveRoleToggle.AddThemeFontSizeOverride("font_size", 14);
        _liveRoleToggle.Toggled += enabled =>
        {
            if (!LiveRolesAvailable) return;
            _showLiveRoles = enabled;
            RenderScreen();
        };
        heading.AddChild(_liveRoleToggle);
        column.AddChild(heading);
        _authoredShopNote = new Label
        {
            Name = "AuthoredShopNote", Visible = false, MouseFilter = MouseFilterEnum.Ignore,
            AutowrapMode = TextServer.AutowrapMode.WordSmart,
            Text = "浏览原生说明；选项和结果由原生处理。"
        };
        _authoredShopNote.AddThemeFontSizeOverride("font_size", 15);
        _railAccentLabels.Add(_authoredShopNote);
        column.AddChild(_authoredShopNote);
        column.AddChild(new HSeparator());
        _transcript = new RichTextLabel
        {
            Name = "Passage", BbcodeEnabled = false, Threaded = true, ScrollFollowing = true,
            SelectionEnabled = true, SizeFlagsVertical = SizeFlags.ExpandFill,
            AutowrapMode = TextServer.AutowrapMode.WordSmart
        };
        BuildDialoguePaper(column);
        BuildOfflineReview(heading, column);
        _transcript.AccessibilityName = "叙事记录";
        _transcript.FocusEntered += UpdateStoryKeyCue;
        _transcript.FocusExited += () => SetStoryKeyCue(false);
        _transcript.GetVScrollBar().Changed += UpdateStoryKeyCue;

        _inlineNativeNotice = new Label
        {
            Name = "InlineNativeNotice", Visible = false, AutowrapMode = TextServer.AutowrapMode.WordSmart,
            Text = "原生交互 · 请在场景区操作。右侧保留正文，行动按钮暂不接收输入。"
        };
        _railAccentLabels.Add(_inlineNativeNotice);
        column.AddChild(_inlineNativeNotice);

        _actionHeading = new Label { Text = "当前行动", FocusMode = FocusModeEnum.All };
        _railAccentLabels.Add(_actionHeading);
        _actionHeading.AddThemeFontSizeOverride("font_size", 14);
        column.AddChild(_actionHeading);
        _choiceScroll = new ScrollContainer
        {
            Name = "CurrentChoices", HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
            FollowFocus = true
        };
        column.AddChild(_choiceScroll);
        _choiceScroll.Resized += UpdateChoiceReadHint;
        _choices = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _choices.AddThemeConstantOverride("separation", 4);
        _choiceScroll.AddChild(_choices);
        for (int i = 0; i < _choiceButtons.Length; i++)
        {
            int slot = i;
            var button = new Button { Visible = false, ClipContents = true };
            _choiceButtons[i] = button;
            _choices.AddChild(button);
            var caption = new Label { MouseFilter = MouseFilterEnum.Ignore,
                AutowrapMode = TextServer.AutowrapMode.WordSmart, VerticalAlignment = VerticalAlignment.Center };
            _choiceLabels[i] = caption;
            button.AddChild(caption);
            caption.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
            caption.OffsetLeft = 14; caption.OffsetRight = -14;
            button.Resized += () => { MeasureChoice(slot); UpdateChoiceReadHint(); };
            button.FocusEntered += UpdateChoiceReadHint;
            button.FocusExited += () => Callable.From(UpdateChoiceReadHint).CallDeferred();
            button.GuiInput += input => ScrollFocusedChoice(button, input);
            button.ButtonDown += () => _pressedChoices[slot] = _visibleChoices[slot];
            button.Pressed += () => ActivateChoice(slot);
        }
        _pager = new HBoxContainer();
        column.AddChild(_pager);
        _previousChoices = new Button { Text = "上一页", AccessibilityName = "上一页行动" };
        _nextChoices = new Button { Text = "下一页", AccessibilityName = "下一页行动" };
        _page = new Label();
        _pager.AddChild(_previousChoices); _pager.AddChild(_page); _pager.AddChild(_nextChoices);
        _previousChoices.Pressed += () => PageChoices(backwards: true);
        _nextChoices.Pressed += () => PageChoices(backwards: false);
        var entry = new HBoxContainer();
        column.AddChild(entry);
        _readingInputKind = new Label
        {
            Name = "ReadingInputKind", Visible = false, SizeFlagsVertical = SizeFlags.ShrinkCenter
        };
        _readingInputKind.AddThemeFontSizeOverride("font_size", 14);
        _railAccentLabels.Add(_readingInputKind);
        entry.AddChild(_readingInputKind);
        _input = new LineEdit { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _send = new Button { Text = "提交", Disabled = true };
        _send.Pressed += SendText;
        _input.TextSubmitted += _ => SendText();
        entry.AddChild(_input); entry.AddChild(_send);
        BuildArtFirstTrim();
        SetReadingType(NormalType);
        _modern.Resized += ReflowReadingScene;
        _readingRail.Resized += PaintReadingRail;
        ReflowReadingScene();
        ApplyPalette();
        RenderChoices();
        RenderInput();
    }

    private void SyncLiveRoleToggle()
    {
        bool available = LiveRolesAvailable;
        if (!available && _liveRoleToggle.HasFocus())
        {
            if (_native.IsVisibleInTree() && !_native.InputSuspended) _native.GrabFocus();
            else _transcript.GrabFocus();
        }
        _liveRoleToggle.Visible = available;
        _liveRoleToggle.SetPressedNoSignal(available && _showLiveRoles);
    }

    // Open context only from a menu sourced to the author's own function.
    // Its immediately following prose WAIT can retain that same context.
    // Console state alone never identifies the built-in shop lifecycle.
    private bool ObserveAuthoredShopWait(NativeFrame? frame)
    {
        if (frame is { Ended: false, RequestId: >= 0, FunctionName: "SHOW_SHOP", SourceFile: { Length: > 0 } file })
        {
            var source = (frame.SessionId, file);
            if (frame.Choices.Any(choice => choice.Source is { Function: "SHOW_SHOP" } origin &&
                origin.File == file && !string.IsNullOrWhiteSpace(choice.Label)))
            {
                _authoredShopSource = source;
                return true;
            }
            if (frame is { InputType: "EnterKey", Choices.Length: 0 } && _authoredShopSource == source)
                return true;
        }
        _authoredShopSource = null;
        return false;
    }

    private void PresentReadingPlace(NativeFrame? frame)
    {
        // The current observation is independent of the selected route and
        // transport receipts. Neither can name the scene before native arrival.
        bool opening = IsNativeOpening(frame);
        bool authoredShop = ObserveAuthoredShopWait(frame);
        _authoredShopNote.Visible = authoredShop;
        var region = !opening && frame is { Ended: false, Region.Status: "observed" } ? frame.Region : null;
        string? actual = region?.Current?.Name?.Trim();
        bool named = !string.IsNullOrEmpty(actual) && !actual.Any(char.IsControl);
        string title = opening ? "游戏开场" : named ? actual! : authoredShop ? "店铺" : ReadingStageLabel;
        string context = opening ? "由原生选项开始" : authoredShop ? "原生商店" :
            region?.Movement?.Progress == "in-progress" ? "途中 · 尚未确认到达" :
            named ? "当前位置" : ReadingStageContext;
        if (_stageTitle.Text == title && _stageEyebrow.Text == context) return;
        _stageTitle.Text = title;
        _stageTitle.AccessibilityName = named || context != ReadingStageContext ? context + " · " + title : title;
        _stageEyebrow.Text = context;
        _stageEyebrow.Visible = !ShortModernReading;
        FitStageCaption();
        LayoutBackdropNotice();
    }

    private void FitStageCaption()
    {
        const float outerGap = 8; // The caption's panel deliberately has no wrapping impact on the stage.
        var style = _stageCaption.GetThemeStylebox("panel");
        float available = Math.Max(0, _sceneStage.Size.X - _stageCaption.Position.X - style.GetMinimumSize().X - outerGap);
        float intrinsic = _stageTitle.GetThemeFont("font").GetStringSize(_stageTitle.Text,
            HorizontalAlignment.Left, -1, _stageTitle.GetThemeFontSize("font_size")).X;
        var minimum = new Vector2(Mathf.Ceil(Math.Min(intrinsic, available)), 0);
        if (_stageTitle.CustomMinimumSize != minimum) _stageTitle.CustomMinimumSize = minimum;
        _stageCaption.ResetSize();
    }

    private void PlaceReadingSurfaces()
    {
        if (ArtFirstReading == _artFirstPlane.Visible) return;
        var target = ArtFirstReading ? _artFirstPlane : (Control)_sceneLayout;
        _sceneStage.Reparent(target, keepGlobalTransform: false);
        _readingRail.Reparent(target, keepGlobalTransform: false);
        _artFirstPlane.Visible = ArtFirstReading;
        _sceneLayout.Visible = !ArtFirstReading;
        if (!ArtFirstReading) return; // The BoxContainer owns geometry in original/forced modes.

        _sceneStage.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _readingRail.SetAnchorsAndOffsetsPreset(LayoutPreset.CenterBottom);
        _readingRail.OffsetLeft = -600;
        _readingRail.OffsetRight = 600;
        _readingRail.OffsetTop = -400;
        _readingRail.OffsetBottom = -32;
        _artFirstPlane.MoveChild(_artFirstName, -1);
        _artFirstPlane.MoveChild(_artFirstMotif, -1);
    }

    private void ReflowReadingScene()
    {
        PlaceReadingSurfaces();
        bool narrow = _modern.Size.X < CompactWidth;
        _sceneLayout.Vertical = narrow;
        SyncInlinePlaceStrip();
        bool shortReading = ShortModernReading;
        bool storyPriority = StoryPriorityLayout;
        _sceneStage.CustomMinimumSize = narrow
            ? new Vector2(0, _surfaceMode == SurfaceMode.InlineNative
                ? Mathf.Clamp(_modern.Size.Y * .48f, 184, 320) : storyPriority ? 44 : shortReading ? 62 : 118)
            : ArtFirstReading ? Vector2.Zero : new Vector2(310, 0);
        _sceneStage.SizeFlagsVertical = narrow ? SizeFlags.ShrinkBegin : SizeFlags.ExpandFill;
        _sceneStage.SizeFlagsStretchRatio = 1;
        _readingRail.SizeFlagsStretchRatio = .95f;
        _readingRail.CustomMinimumSize = narrow || ArtFirstReading ? Vector2.Zero : new Vector2(475, 0);
        PaintReadingRail();
        _stageEyebrow.Visible = !shortReading;
        _stageTitle.AddThemeFontSizeOverride("font_size", shortReading ? 20 : narrow ? 25 : 36);
        _readingColumn.AddThemeConstantOverride("separation", storyPriority ? 4 : shortReading ? 6 : 8);
        int wideTrim = WideReadingTrim;
        int wideChoiceHeight = 152 - (wideTrim - 2 * WideRailInsetTrim(wideTrim));
        _choiceScroll.CustomMinimumSize = new Vector2(0, shortReading ? 82 : narrow ? 112 : wideChoiceHeight);
        PaintStageCaption();
    }

    private void RenderTimedInputNotice()
    {
        // Use only the in-process flag from the matching currently presented
        // request. TimeoutMs is the configured duration, not a clock.
        var live = NextBridge.Latest;
        bool visible = !NativeSurfaceActive && !_transitioning && !_closing &&
            _presentationFailure is null &&
            live is { Ended: false, RequestId: >= 0, AuthorShowsTimer: true } &&
            live.InputType is not ("Void" or "PrimitiveMouseKey") &&
            _shown?.SessionId == live.SessionId && _shown.RequestId == live.RequestId;
        if (_timedInputNotice.Visible != visible) _timedInputNotice.Visible = visible;
    }

    private void PageChoices(bool backwards)
    {
        var source = backwards ? _previousChoices : _nextChoices;
        if (!_pager.IsVisibleInTree() || source.Disabled) return;
        _choiceOffset += backwards ? -ChoicePageSize : ChoicePageSize;
        // A physical press can outlive a page. Recycled buttons must never
        // dispatch the choice recorded for the same slot on the previous page.
        Array.Clear(_pressedChoices);
        RenderChoices();
        _choiceScroll.ScrollVertical = 0;
        if (_choiceButtons[0].Visible && !_choiceButtons[0].Disabled)
            _choiceButtons[0].GrabFocus();
    }

    private void SetReadingType(int size)
    {
        if (_transcript is null) return;
        bool oldPriority = StoryPriorityLayout;
        _readingType = size;
        int passageType = _fixedCanvasPreview ? Mathf.RoundToInt(size * 1.5f) : size;
        _transcript.AddThemeFontSizeOverride("normal_font_size", passageType);
        _fontSample.AddThemeFontSizeOverride("font_size", size);
        _previewChoice.AddThemeFontSizeOverride("font_size", size);
        _input.AddThemeFontSizeOverride("font_size", size);
        for (int i = 0; i < _choiceLabels.Length; i++)
        {
            _choiceLabels[i].AddThemeFontSizeOverride("font_size", size);
            MeasureChoice(i);
        }
        if (oldPriority != StoryPriorityLayout) ReflowReadingScene();
        else
        {
            PaintReadingRail();
            SyncInlinePlaceStrip();
        }
    }

    private void UpdateStoryKeyCue()
    {
        if (_transcript is null || _storyHeading is null) return;
        var scroll = _transcript.GetVScrollBar();
        SetStoryKeyCue(_surfaceMode == SurfaceMode.Reading && !EditingPalette && !ReadingHistory &&
            _transcript.IsVisibleInTree() && _transcript.HasFocus() &&
            scroll.MaxValue - scroll.MinValue > scroll.Page + 1);
    }

    private void SetStoryKeyCue(bool visible)
    {
        const string title = "叙事记录", keys = "Page Up / Page Down 翻读正文";
        var text = visible ? title + " · " + keys : title;
        if (_storyHeading.Text == text) return;
        _storyHeading.Text = text;
        _transcript.AccessibilityDescription = visible ? keys : "";
    }

    private bool IsTallFocusedChoice(Button button) =>
        _surfaceMode == SurfaceMode.Reading && !EditingPalette && !ReadingHistory &&
        button.HasFocus() && button.IsVisibleInTree() && !button.Disabled &&
        _choiceScroll.Size.Y > 1 && button.Size.Y > _choiceScroll.Size.Y + 1;

    private void UpdateChoiceReadHint()
    {
        if (_choiceScroll is null || _actionHeading is null || !IsInsideTree()) return;
        var focused = GetViewport().GuiGetFocusOwner();
        bool showKeys = focused is Button button && Array.IndexOf(_choiceButtons, button) >= 0 &&
            IsTallFocusedChoice(button);
        const string title = "当前行动";
        var text = showKeys ? title + " · Page Up / Page Down 阅读长选项" : title;
        if (_actionHeading.Text != text) _actionHeading.Text = text;
    }

    private void ScrollFocusedChoice(Button button, InputEvent input)
    {
        if (input is not InputEventKey { Pressed: true } key ||
            key.Keycode is not (Key.Pageup or Key.Pagedown) ||
            key.ShiftPressed || key.CtrlPressed || key.AltPressed || key.MetaPressed ||
            !IsTallFocusedChoice(button))
            return;

        // Keep a small overlap between pages. Never jump into the
        // adjacent choice or change focus, even at either boundary.
        var view = _choiceScroll.GetGlobalRect();
        var choice = button.GetGlobalRect();
        int current = _choiceScroll.ScrollVertical;
        int top = Mathf.RoundToInt(current + choice.Position.Y - view.Position.Y);
        int bottom = Mathf.CeilToInt(current + choice.End.Y - view.End.Y);
        int overlap = Math.Min(Mathf.RoundToInt(view.Size.Y / 2), _readingType + 4);
        int step = Math.Max(1, Mathf.RoundToInt(view.Size.Y) - overlap);
        int direction = key.Keycode == Key.Pagedown ? 1 : -1;
        _choiceScroll.ScrollVertical = Math.Clamp(current + direction * step, top, bottom);
        GetViewport().SetInputAsHandled();
    }

    private void MeasureChoice(int slot)
    {
        var button = _choiceButtons[slot];
        var label = _choiceLabels[slot];
        var font = label.GetThemeFont("font");
        if (font is null) return;
        float height = font.GetMultilineStringSize(label.Text, HorizontalAlignment.Left,
            Math.Max(1, button.Size.X - 28), _readingType, -1,
            TextServer.LineBreakFlag.Mandatory | TextServer.LineBreakFlag.WordBound |
            TextServer.LineBreakFlag.Adaptive).Y;
        // The shaped label can require more room than a stand-alone font
        // measurement, for example when punctuation and fallback glyphs mix.
        float shapedHeight = label.GetCombinedMinimumSize().Y;
        var minimum = new Vector2(0, Math.Max(40, Mathf.Ceil(Math.Max(height + 14, shapedHeight))));
        if (button.CustomMinimumSize != minimum) button.CustomMinimumSize = minimum;
    }

    private void ActivateChoice(int slot)
    {
        var intent = _pressedChoices[slot];
        _pressedChoices[slot] = null;
        if (intent is null || MediaPanelOpen || EditingPalette || ReadingHistory || NativeSurfaceActive || Exploring || _transitioning || _closing || _presentationFailure is not null) return;
        var frame = intent.Frame;
        if (frame.DecisionId is not null && frame.InputType is ("IntValue" or "StrValue"))
        {
            var active = _shown;
            if (active is not null && active.SessionId == frame.SessionId && _submittedRevision != active.Revision &&
                NextBridge.Choose(frame.DecisionId, intent.Value))
            {
                _submittedRevision = active.Revision;
                RenderChoices();
                RenderInput();
            }
            return;
        }
        Submit(frame, intent.Value);
    }
}
