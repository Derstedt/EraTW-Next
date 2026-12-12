#nullable enable
using System;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private static readonly Color SceneInk = new("#252521");
    private static readonly Color ScenePaper = new("#F3EDE0");
    private static readonly Color SceneCopper = new("#D28E6C");
    private static readonly Color ReadCopper = new("#874833");
    private static readonly Color FrameInk = new("#202623");
    private const int CompactWidth = 920;
    private const int NormalType = 18;
    private const int LargeType = 23;
    private BoxContainer _sceneLayout = null!;
    private PanelContainer _sceneStage = null!, _readingRail = null!;
    private ColorRect _sceneAccent = null!;
    private Label _stageTitle = null!, _actionHeading = null!, _inlineNativeNotice = null!;
    private VBoxContainer _diagnostics = null!;
    private Button _viewToggle = null!, _inlineToggle = null!;
    private HBoxContainer _pager = null!;
    private ScrollContainer _choiceScroll = null!;
    private readonly Label[] _choiceLabels = new Label[ChoicePageSize];
    private readonly ChoiceIntent?[] _visibleChoices = new ChoiceIntent?[ChoicePageSize];
    private readonly ChoiceIntent?[] _pressedChoices = new ChoiceIntent?[ChoicePageSize];
    private int _readingType = NormalType;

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

    private static Theme ReadingTheme()
    {
        var theme = new Theme
        {
            DefaultFont = new SystemFont
            {
                FontNames = ["Noto Sans CJK SC", "Microsoft YaHei UI", "PingFang SC", "sans-serif"],
                AllowSystemFallback = true
            },
            DefaultFontSize = NormalType
        };
        theme.SetColor("font_color", "Label", SceneInk);
        theme.SetColor("default_color", "RichTextLabel", SceneInk);
        theme.SetConstant("line_separation", "RichTextLabel", 8);
        theme.SetColor("font_color", "Button", SceneInk);
        theme.SetColor("font_hover_color", "Button", SceneInk);
        theme.SetColor("font_focus_color", "Button", SceneInk);
        theme.SetColor("font_pressed_color", "Button", SceneInk);
        theme.SetColor("font_color", "LineEdit", SceneInk);
        theme.SetColor("caret_color", "LineEdit", SceneInk);
        theme.SetColor("font_placeholder_color", "LineEdit", ReadCopper);
        theme.SetStylebox("normal", "LineEdit", Surface(new Color("#E8DECA"), 10, 6));
        theme.SetStylebox("normal", "Button", Surface(new Color("#E8DECA"), 10, 5));
        theme.SetStylebox("hover", "Button", Surface(new Color("#DCCCB0"), 10, 5));
        theme.SetStylebox("pressed", "Button", Surface(new Color("#D3B999"), 10, 5));
        theme.SetStylebox("disabled", "Button", Surface(new Color("#E2D9C9"), 10, 5));
        var focus = Surface(Colors.Transparent);
        focus.BorderColor = ReadCopper;
        focus.SetBorderWidthAll(3);
        theme.SetStylebox("focus", "Button", focus);
        theme.SetStylebox("focus", "LineEdit", focus);
        return theme;
    }

    private void BuildSceneToolbar(VBoxContainer layout)
    {
        var theme = ReadingTheme();
        layout.AddThemeConstantOverride("separation", 0);
        var toolbarShell = new PanelContainer { Theme = theme };
        toolbarShell.AddThemeStyleboxOverride("panel", Surface(FrameInk, 14, 7));
        layout.AddChild(toolbarShell);
        var toolbar = new HBoxContainer();
        toolbar.AddThemeConstantOverride("separation", 10);
        toolbarShell.AddChild(toolbar);
        var wordmark = new Label { Text = "ERA  /  TW", SizeFlagsHorizontal = SizeFlags.ExpandFill };
        wordmark.AddThemeColorOverride("font_color", SceneCopper);
        wordmark.AddThemeFontSizeOverride("font_size", 16);
        toolbar.AddChild(wordmark);
        var type = new Button { Name = "ReadingSize", Text = "大字", ToggleMode = true };
        type.Toggled += enlarged => SetReadingType(enlarged ? LargeType : NormalType);
        toolbar.AddChild(type);
        var history = new Button { Text = "历史" };
        history.Pressed += ShowHistory;
        toolbar.AddChild(history);
        _inlineToggle = new Button { Name = "InlineNativeToggle", Text = "局部原生" };
        _inlineToggle.Pressed += () =>
        {
            if (_surfaceMode == SurfaceMode.InlineNative)
                SetSurfaceMode(SurfaceMode.Reading);
            else
                SetSurfaceMode(SurfaceMode.InlineNative, focusNative: true);
        };
        toolbar.AddChild(_inlineToggle);
        _viewToggle = new Button { Text = "原生全视图" };
        _viewToggle.Pressed += () =>
        {
            if (_surfaceMode == SurfaceMode.FullNative)
                SetSurfaceMode(SurfaceMode.Reading);
            else
                SetSurfaceMode(SurfaceMode.FullNative, focusNative: true);
        };
        toolbar.AddChild(_viewToggle);
        var details = new Button { Text = "诊断" };
        details.Pressed += () => _diagnostics.Visible = !_diagnostics.Visible;
        toolbar.AddChild(details);

        _diagnostics = new VBoxContainer { Visible = false, Name = "Diagnostics", Theme = theme };
        layout.AddChild(_diagnostics);
        var row = new HBoxContainer();
        _diagnostics.AddChild(row);
        _state = new Label { Text = "正在载入…", SizeFlagsHorizontal = SizeFlags.ExpandFill,
            AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _state.AddThemeColorOverride("font_color", ScenePaper);
        row.AddChild(_state);
        _stop = new Button { Text = "停止", Disabled = true };
        _restart = new Button { Text = "重新开始", Disabled = true };
        _stop.Pressed += () => _ = StopAsync();
        _restart.Pressed += () => _ = RestartAsync();
        row.AddChild(_stop);
        row.AddChild(_restart);
        _source = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _source.AddThemeColorOverride("font_color", ScenePaper);
        _diagnostics.AddChild(_source);
    }

    private void BuildReadingScene(Control area)
    {
        _modern = new PanelContainer { Theme = ReadingTheme() };
        _modern.AddThemeStyleboxOverride("panel", Surface(FrameInk));
        _modern.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        area.AddChild(_modern);
        _sceneLayout = new BoxContainer { Name = "ReadingLayout" };
        _sceneLayout.AddThemeConstantOverride("separation", 0);
        _modern.AddChild(_sceneLayout);

        _sceneStage = new PanelContainer
        {
            Name = "SceneStage", SizeFlagsHorizontal = SizeFlags.ExpandFill,
            MouseFilter = MouseFilterEnum.Ignore, ClipContents = true
        };
        _sceneStage.AddThemeStyleboxOverride("panel", Surface(new Color("#2A3834")));
        _sceneLayout.AddChild(_sceneStage);
        var canvas = new Control { MouseFilter = MouseFilterEnum.Ignore };
        _sceneStage.AddChild(canvas);
        var art = new TextureRect
        {
            Texture = GD.Load<Texture2D>("res://Next/reading-scene.svg"),
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
            MouseFilter = MouseFilterEnum.Ignore
        };
        canvas.AddChild(art);
        art.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        _localBackdrop = new TextureRect
        {
            Name = "SceneBackgroundImage",
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
            MouseFilter = MouseFilterEnum.Ignore
        };
        canvas.AddChild(_localBackdrop);
        _localBackdrop.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var captionPanel = new PanelContainer { MouseFilter = MouseFilterEnum.Ignore,
            Position = new Vector2(18, 12) };
        captionPanel.AddThemeStyleboxOverride("panel", Surface(FrameInk, 14, 8));
        canvas.AddChild(captionPanel);
        var masthead = new VBoxContainer { MouseFilter = MouseFilterEnum.Ignore };
        masthead.AddThemeConstantOverride("separation", 4);
        captionPanel.AddChild(masthead);
        var eyebrow = new Label { Text = "阅  读  场  景", MouseFilter = MouseFilterEnum.Ignore };
        eyebrow.AddThemeFontSizeOverride("font_size", 13);
        eyebrow.AddThemeColorOverride("font_color", ScenePaper);
        masthead.AddChild(eyebrow);
        _stageTitle = new Label { Text = "暮色试场", MouseFilter = MouseFilterEnum.Ignore };
        _stageTitle.AddThemeColorOverride("font_color", ScenePaper);
        _stageTitle.AddThemeFontOverride("font", new SystemFont
        {
            FontNames = ["Noto Serif CJK SC", "Songti SC", "SimSun", "serif"],
            AllowSystemFallback = true
        });
        masthead.AddChild(_stageTitle);
        _backdropNotice = new Label { Visible = false, Name = "SceneBackgroundNotice",
            MouseFilter = MouseFilterEnum.Ignore };
        _backdropNotice.AddThemeColorOverride("font_color", ScenePaper);
        _backdropNotice.AddThemeFontSizeOverride("font_size", 13);
        masthead.AddChild(_backdropNotice);
        _sceneAccent = new ColorRect { Color = SceneCopper, CustomMinimumSize = new Vector2(46, 2),
            SizeFlagsHorizontal = SizeFlags.ShrinkBegin, MouseFilter = MouseFilterEnum.Ignore };
        masthead.AddChild(_sceneAccent);

        _readingRail = new PanelContainer { Name = "ReadingRail", SizeFlagsVertical = SizeFlags.ExpandFill,
            SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _sceneLayout.AddChild(_readingRail);
        var column = new VBoxContainer();
        column.AddThemeConstantOverride("separation", 8);
        _readingRail.AddChild(column);
        var title = new Label { Text = "叙事记录" };
        title.AddThemeFontSizeOverride("font_size", 14);
        title.AddThemeColorOverride("font_color", ReadCopper);
        column.AddChild(title);
        column.AddChild(new HSeparator());
        _transcript = new RichTextLabel
        {
            Name = "Passage", BbcodeEnabled = false, Threaded = true, ScrollFollowing = true,
            SelectionEnabled = true, SizeFlagsVertical = SizeFlags.ExpandFill,
            AutowrapMode = TextServer.AutowrapMode.WordSmart
        };
        column.AddChild(_transcript);

        _inlineNativeNotice = new Label
        {
            Name = "InlineNativeNotice", Visible = false, AutowrapMode = TextServer.AutowrapMode.WordSmart,
            Text = "原生交互 · 请在场景区操作。右侧保留正文，行动按钮暂不接收输入。"
        };
        _inlineNativeNotice.AddThemeColorOverride("font_color", ReadCopper);
        column.AddChild(_inlineNativeNotice);

        _actionHeading = new Label { Text = "当前行动", FocusMode = FocusModeEnum.All };
        _actionHeading.AddThemeColorOverride("font_color", ReadCopper);
        _actionHeading.AddThemeFontSizeOverride("font_size", 14);
        column.AddChild(_actionHeading);
        _choiceScroll = new ScrollContainer
        {
            Name = "CurrentChoices", HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
            FollowFocus = true
        };
        column.AddChild(_choiceScroll);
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
            button.Resized += () => MeasureChoice(slot);
            button.ButtonDown += () => _pressedChoices[slot] = _visibleChoices[slot];
            button.Pressed += () => ActivateChoice(slot);
        }
        _pager = new HBoxContainer();
        column.AddChild(_pager);
        var previous = new Button { Text = "上一页" };
        var next = new Button { Text = "下一页" };
        _page = new Label();
        _pager.AddChild(previous); _pager.AddChild(_page); _pager.AddChild(next);
        previous.Pressed += () => { _choiceOffset = Math.Max(0, _choiceOffset - ChoicePageSize); RenderChoices(); };
        next.Pressed += () =>
        {
            if (_shown is { } current && _choiceOffset + ChoicePageSize < current.Choices.Length)
                _choiceOffset += ChoicePageSize;
            RenderChoices();
        };
        var entry = new HBoxContainer();
        column.AddChild(entry);
        _input = new LineEdit { PlaceholderText = "输入文本或编号", SizeFlagsHorizontal = SizeFlags.ExpandFill };
        _send = new Button { Text = "确认", Disabled = true };
        _send.Pressed += SendText;
        _input.TextSubmitted += _ => SendText();
        entry.AddChild(_input); entry.AddChild(_send);
        SetReadingType(NormalType);
        _modern.Resized += ReflowReadingScene;
        ReflowReadingScene();
        RenderChoices();
        RenderInput();
    }

    private void ReflowReadingScene()
    {
        bool narrow = _modern.Size.X < CompactWidth;
        _sceneLayout.Vertical = narrow;
        _sceneStage.CustomMinimumSize = narrow
            ? new Vector2(0, _surfaceMode == SurfaceMode.InlineNative
                ? Mathf.Clamp(_modern.Size.Y * .48f, 184, 320) : 118)
            : new Vector2(310, 0);
        _sceneStage.SizeFlagsVertical = narrow ? SizeFlags.ShrinkBegin : SizeFlags.ExpandFill;
        _sceneStage.SizeFlagsStretchRatio = 1;
        _readingRail.SizeFlagsStretchRatio = .95f;
        _readingRail.CustomMinimumSize = narrow ? Vector2.Zero : new Vector2(475, 0);
        _readingRail.AddThemeStyleboxOverride("panel", Surface(ScenePaper, narrow ? 22 : 34, narrow ? 14 : 26));
        _stageTitle.AddThemeFontSizeOverride("font_size", narrow ? 25 : 36);
        _choiceScroll.CustomMinimumSize = new Vector2(0, narrow ? 112 : 152);
    }

    private void SetReadingType(int size)
    {
        if (_transcript is null) return;
        _readingType = size;
        _transcript.AddThemeFontSizeOverride("normal_font_size", size);
        _input.AddThemeFontSizeOverride("font_size", size);
        for (int i = 0; i < _choiceLabels.Length; i++)
        {
            _choiceLabels[i].AddThemeFontSizeOverride("font_size", size);
            MeasureChoice(i);
        }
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
        var minimum = new Vector2(0, Math.Max(40, Mathf.Ceil(height + 14)));
        if (button.CustomMinimumSize != minimum) button.CustomMinimumSize = minimum;
    }

    private void ActivateChoice(int slot)
    {
        var intent = _pressedChoices[slot];
        _pressedChoices[slot] = null;
        if (intent is null || NativeSurfaceActive || _transitioning || _closing || _presentationFailure is not null) return;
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
