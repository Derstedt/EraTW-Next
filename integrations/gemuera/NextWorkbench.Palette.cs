#nullable enable
using System;
using System.Collections.Generic;
using Godot;

public partial class NextWorkbench
{
    private sealed record ReadingPalette(string Name, Color Frame, Color FrameText, Color FrameAccent,
        Color Rail, Color Text, Color Accent, Color Button, Color Hover, Color Pressed, Color Disabled, Color Muted);

    private static readonly ReadingPalette WarmPaper = new("暖纸",
        new("#202623"), new("#F3EDE0"), new("#D28E6C"),
        new("#F3EDE0"), new("#252521"), new("#874833"), new("#E8DECA"),
        new("#DCCCB0"), new("#D3B999"), new("#E2D9C9"), new("#625343"));
    private static readonly ReadingPalette BlueHour = new("夜蓝",
        new("#131C24"), new("#E5EDF5"), new("#A8D2EA"),
        new("#222F3D"), new("#E7EFF5"), new("#B6E2F7"), new("#303F4F"),
        new("#3C4D5E"), new("#486174"), new("#293746"), new("#A3B4C2"));
    private ReadingPalette _appliedPalette = WarmPaper;
    private ReadingPalette? _previewPalette;
    private ReadingPalette CurrentPalette => _previewPalette ?? _appliedPalette;
    private Theme _readingTheme = null!;
    private PanelContainer _toolbarShell = null!, _stageCaption = null!, _themeDrawer = null!;
    private Button _themeOpen = null!, _themePaper = null!, _themeNight = null!, _motionToggle = null!;
    private bool _appliedReducedMotion, _draftReducedMotion;
    private bool ReduceMotion => EditingPalette ? _draftReducedMotion : _appliedReducedMotion;
    private Control[] _paletteTabOrder = [];
    private PanelContainer _compactPreview = null!, _previewChoiceTile = null!;
    private HBoxContainer _appearanceBody = null!;
    private VBoxContainer _appearanceEditors = null!, _compactPreviewColumn = null!;
    private Label _previewHeading = null!, _previewChoice = null!;
    private Label _themeStatus = null!;
    private Color? _legacySceneColor;
    private readonly List<Label> _frameTextLabels = new(), _railAccentLabels = new();
    private bool EditingPalette => _themeDrawer is not null && _themeDrawer.Visible;

    private Theme CreateReadingTheme()
    {
        return new Theme
        {
            DefaultFont = new SystemFont
            {
                FontNames = ["Noto Sans CJK SC", "Microsoft YaHei UI", "PingFang SC", "sans-serif"],
                AllowSystemFallback = true
            },
            DefaultFontSize = NormalType
        };
    }

    private void SetThemeRoles(Theme theme, ReadingPalette palette)
    {
        theme.SetColor("font_color", "Label", palette.Text);
        theme.SetColor("default_color", "RichTextLabel", palette.Text);
        theme.SetConstant("line_separation", "RichTextLabel", 8);
        foreach (string state in new[] {"font_color", "font_hover_color", "font_focus_color",
            "font_pressed_color", "font_hover_pressed_color"})
            theme.SetColor(state, "Button", palette.Text);
        theme.SetColor("font_disabled_color", "Button", palette.Muted);
        theme.SetColor("font_color", "LineEdit", palette.Text);
        theme.SetColor("caret_color", "LineEdit", palette.Text);
        theme.SetColor("font_placeholder_color", "LineEdit", RailAccent(palette));
        theme.SetStylebox("normal", "LineEdit", Surface(palette.Button, 10, 6));
        theme.SetStylebox("normal", "Button", Surface(palette.Button, 10, 5));
        theme.SetStylebox("hover", "Button", Surface(palette.Hover, 10, 5));
        theme.SetStylebox("pressed", "Button", Surface(palette.Pressed, 10, 5));
        theme.SetStylebox("hover_pressed", "Button", Surface(palette.Pressed, 10, 5));
        theme.SetStylebox("disabled", "Button", Surface(palette.Disabled, 10, 5));
        var focus = Surface(Colors.Transparent);
        focus.BorderColor = FocusAccent(palette);
        focus.SetBorderWidthAll(3);
        theme.SetStylebox("focus", "Button", focus);
        theme.SetStylebox("focus", "LineEdit", focus);
    }

    private void BuildPaletteDrawer(VBoxContainer layout, HBoxContainer toolbar)
    {
        _themeOpen = new Button { Name = "PaletteOpen", Text = "外观" };
        _themeOpen.Pressed += () =>
        {
            if (EditingPalette) ClosePalette(false);
            else
            {
                _previewPalette = _appliedPalette;
                _draftAccent = _appliedAccent;
                _draftTypeface = _appliedTypeface;
                _draftReducedMotion = _appliedReducedMotion;
                BeginGameAudioPreview();
                ResetAccentField();
                _themeDrawer.Show();
                Array.Clear(_pressedChoices);
                ApplyPalette();
                RefreshPaletteInput();
                (_previewPalette == BlueHour ? _themeNight : _themePaper).GrabFocus();
            }
        };
        toolbar.AddChild(_themeOpen);
        _themeDrawer = new PanelContainer { Name = "PaletteDrawer", Visible = false, Theme = _readingTheme };
        layout.AddChild(_themeDrawer);
        var column = new VBoxContainer();
        _themeDrawer.AddChild(column);
        _themeStatus = new Label { AutowrapMode = TextServer.AutowrapMode.WordSmart };
        column.AddChild(_themeStatus);
        var body = _appearanceBody = new HBoxContainer();
        body.AddThemeConstantOverride("separation", 14);
        column.AddChild(body);
        var editors = _appearanceEditors = new VBoxContainer { SizeFlagsHorizontal = SizeFlags.ExpandFill };
        body.AddChild(editors);
        var row = new HBoxContainer();
        editors.AddChild(row);
        _themePaper = new Button { Name = "PalettePaper", Text = WarmPaper.Name, ToggleMode = true };
        _themeNight = new Button { Name = "PaletteNight", Text = BlueHour.Name, ToggleMode = true };
        _themePaper.Pressed += () => PreviewPalette(WarmPaper);
        _themeNight.Pressed += () => PreviewPalette(BlueHour);
        row.AddChild(_themePaper);
        row.AddChild(_themeNight);
        _motionToggle = new Button { Name = "PaletteReduceMotion", Text = "减少动态", ToggleMode = true,
            TooltipText = "定格工作台立绘并关闭换景淡入；不改变原生游戏的演出或等待。" };
        _motionToggle.Toggled += reduced =>
        {
            if (!EditingPalette) return;
            _draftReducedMotion = reduced;
            if (reduced) FinishBackdropReveal();
            _worldRoster?.SetReducedMotion(reduced);
            _inlineSpeakingPortrait?.SetReducedMotion(reduced);
        };
        row.AddChild(_motionToggle);
        BuildGameAudioControl(row);
        BuildAccentEditor(editors);
        BuildReadingFontEditor(editors);
        BuildCompactPreview(body);
        GetWindow().SizeChanged += ReflowAppearancePreview;
        var actions = new HBoxContainer();
        column.AddChild(actions);
        _paletteApply = new Button { Name = "PaletteApply", Text = "应用本次" };
        _paletteSave = new Button { Name = "PaletteSave", Text = "设为默认", Disabled = _appearancePath is null,
            TooltipText = "保存配色、阅读字体和动态偏好，下次打开时使用" };
        var cancel = new Button { Name = "PaletteCancel", Text = "取消" };
        _paletteApply.Pressed += () => ClosePalette(true);
        _paletteSave.Pressed += SaveDefaultAppearance;
        cancel.Pressed += () => ClosePalette(false);
        actions.AddChild(_paletteApply);
        actions.AddChild(_paletteSave);
        actions.AddChild(cancel);
        _paletteTabOrder = [_themePaper, _themeNight, _motionToggle, _gameMute, _accentInput, _accentReset,
            _fontSans, _fontSerif, _paletteApply, _paletteSave, cancel];
    }

    private void BuildCompactPreview(HBoxContainer body)
    {
        _compactPreview = new PanelContainer
        {
            Name = "PaletteReadingPreview", Visible = false, CustomMinimumSize = new Vector2(228, 0),
            SizeFlagsVertical = SizeFlags.ShrinkCenter, MouseFilter = MouseFilterEnum.Ignore
        };
        body.AddChild(_compactPreview);
        _compactPreviewColumn = new VBoxContainer { MouseFilter = MouseFilterEnum.Ignore };
        _compactPreviewColumn.AddThemeConstantOverride("separation", 8);
        _compactPreview.AddChild(_compactPreviewColumn);
        _previewHeading = new Label { Text = "阅读预览", MouseFilter = MouseFilterEnum.Ignore };
        _previewHeading.AddThemeFontSizeOverride("font_size", 14);
        _compactPreviewColumn.AddChild(_previewHeading);
        _previewChoiceTile = new PanelContainer { MouseFilter = MouseFilterEnum.Ignore };
        _compactPreviewColumn.AddChild(_previewChoiceTile);
        _previewChoice = new Label
        {
            Name = "PaletteChoiceSample", Text = "沿河走走",
            AutowrapMode = TextServer.AutowrapMode.WordSmart, MouseFilter = MouseFilterEnum.Ignore
        };
        _previewChoiceTile.AddChild(_previewChoice);
    }

    private void ReflowAppearancePreview()
    {
        var size = GetViewportRect().Size;
        // Decide from actual editor and preview widths in the active theme,
        // rather than dropping the choice sample at an arbitrary pixel width.
        float requiredWidth = _appearanceEditors.GetCombinedMinimumSize().X +
            _compactPreview.GetCombinedMinimumSize().X +
            _appearanceBody.GetThemeConstant("separation") +
            _themeDrawer.GetThemeStylebox("panel").GetMinimumSize().X;
        bool showCard = EditingPalette && size.Y < 480 && size.X >= Mathf.Ceil(requiredWidth);
        if (showCard == _compactPreview.Visible) return;
        _fontSample.Reparent(showCard ? _compactPreviewColumn : _fontEditorRow, keepGlobalTransform: false);
        if (showCard) _compactPreviewColumn.MoveChild(_fontSample, 1);
        _compactPreview.Visible = showCard;
    }

    private void PreviewPalette(ReadingPalette palette)
    {
        if (!EditingPalette) return;
        _previewPalette = palette;
        ApplyPalette();
    }

    private void ClosePalette(bool apply)
    {
        if (!EditingPalette || (apply && !_accentValid)) return;
        FinishGameAudioPreview(apply);
        if (apply && _previewPalette is { } palette)
        {
            _appliedPalette = palette;
            _appliedAccent = _draftAccent;
            _appliedTypeface = _draftTypeface;
            _appliedReducedMotion = _draftReducedMotion;
        }
        _draftAccent = null;
        _accentValid = true;
        _previewPalette = null;
        _themeDrawer.Hide();
        ApplyPalette();
        RefreshPaletteInput();
        _themeOpen.GrabFocus();
    }

    private void RefreshPaletteInput()
    {
        ApplyNativeInputOwner();
        RenderChoices();
        RenderInput();
    }

    private void ApplyPalette()
    {
        var p = CurrentPalette;
        SetThemeRoles(_readingTheme, p);
        var storyFocus = Surface(Colors.Transparent);
        storyFocus.BorderColor = FocusAccent(p);
        storyFocus.SetBorderWidthAll(3);
        storyFocus.SetExpandMarginAll(3);
        _transcript.AddThemeStyleboxOverride("focus", storyFocus);
        _toolbarShell.AddThemeStyleboxOverride("panel", Surface(p.Frame, 14, 7));
        _modern.AddThemeStyleboxOverride("panel", Surface(p.Frame));
        _sceneStage.AddThemeStyleboxOverride("panel", Surface(p.Frame));
        PaintStageCaption();
        _themeDrawer.AddThemeStyleboxOverride("panel", Surface(p.Rail, 14, 8));
        _compactPreview.AddThemeStyleboxOverride("panel", Surface(p.Rail, 12, 10));
        var previewFrame = (StyleBoxFlat)_compactPreview.GetThemeStylebox("panel");
        previewFrame.BorderColor = FocusAccent(p);
        previewFrame.BorderWidthLeft = 3;
        _previewHeading.AddThemeColorOverride("font_color", RailAccent(p));
        _previewChoiceTile.AddThemeStyleboxOverride("panel", Surface(p.Button, 10, 5));
        ReflowAppearancePreview();
        ApplyWorkbenchChrome(p);
        foreach (var label in _frameTextLabels) label.AddThemeColorOverride("font_color", p.FrameText);
        foreach (var label in _railAccentLabels) label.AddThemeColorOverride("font_color", RailAccent(p));
        RefreshPaletteStatus();
        ApplyReadingTypeface();
        RefreshAccentFeedback();
        _themePaper.SetPressedNoSignal(p == WarmPaper);
        _themeNight.SetPressedNoSignal(p == BlueHour);
        _motionToggle.SetPressedNoSignal(ReduceMotion);
        _worldRoster?.SetReducedMotion(ReduceMotion);
        if (ReduceMotion) FinishBackdropReveal();
        SyncInlinePlaceStrip();
        _themeOpen.Text = EditingPalette ? "收起外观" : "外观";
        PaintReadingRail();
        PaintStageAccent();
    }

    private static readonly string CjkMeasureSample = new('景', 40);

    private void PaintReadingRail()
    {
        PaintDialoguePaper();
        bool narrow = _sceneLayout.Vertical;
        int side = narrow ? 22 : 34;
        int vertical = StoryPriorityLayout ? 6 : ShortModernReading ? 8 : narrow ? 14 :
            26 - WideRailInsetTrim(WideReadingTrim);
        if (!narrow && _surfaceMode == SurfaceMode.Reading && _modern.Size.X >= 1600 && !ArtFirstReading)
        {
            var font = _transcript.GetThemeFont("normal_font");
            if (font is not null)
            {
                // Use the current font and scale, not an assumed count for
                // glyphs of other widths. Keep the scene and rail unchanged.
                float textWidth = font.GetStringSize(CjkMeasureSample, HorizontalAlignment.Left,
                    -1, _readingType).X;
                float innerWidth = Math.Max(Mathf.Ceil(textWidth), _readingColumn.GetCombinedMinimumSize().X);
                side = Math.Max(side, Mathf.FloorToInt((_readingRail.Size.X - innerWidth) / 2));
            }
        }

        var color = CurrentPalette.Rail;
        if (ArtFirstReading)
        {
            // A translucent jacket around the contrast-safe dialogue paper,
            // not a second full-height pane competing with the landscape.
            side = 22;
            vertical = 14;
            color.A = .96f;
        }
        if (_readingRail.GetThemeStylebox("panel") is StyleBoxFlat current &&
            current.BgColor == color && current.ContentMarginLeft == side && current.ContentMarginTop == vertical)
            return;
        var style = Surface(color, side, vertical);
        if (ArtFirstReading)
        {
            style.SetCornerRadiusAll(12);
            style.SetBorderWidthAll(1);
            style.BorderColor = color.Lerp(ChosenAccent ?? CurrentPalette.FrameAccent, .32f);
        }
        _readingRail.AddThemeStyleboxOverride("panel", style);
    }

    private void PaintStageCaption()
    {
        bool shortReading = ShortModernReading;
        _stageCaption.Position = shortReading ? new Vector2(12, StoryPriorityLayout ? 2 : 4) : new Vector2(18, 12);
        _stageCaption.AddThemeStyleboxOverride("panel",
            Surface(CurrentPalette.Frame, shortReading ? 10 : 14, StoryPriorityLayout ? 2 : shortReading ? 3 : 8));
        // A container can remember its larger size after its minimum falls.
        FitStageCaption();
        _stageStatus.AddThemeStyleboxOverride("panel", Surface(CurrentPalette.Frame, 9, 3));
        LayoutBackdropNotice();
    }

    private void PaintStageAccent()
    {
        var accent = ChosenAccent ?? CurrentPalette.FrameAccent;
        _sceneAccent.Color = _legacySceneColor?.Lerp(accent, .75f) ?? accent;
    }

    private static bool IsReadingPanelCancel(InputEvent input)
    {
        if (input is InputEventKey { Pressed: true })
            return input.IsActionPressed("ui_cancel", true, true);
        if (input is not InputEventJoypadButton { Pressed: true } button) return false;
        if (button.IsActionPressed("ui_cancel", true, true)) return true;
        if (button.ButtonIndex != JoyButton.B) return false;
        // Prefer the project's mapping. Only frontend overlays provide this
        // local B fallback; do not modify the upstream VM's action map.
        foreach (var binding in InputMap.ActionGetEvents("ui_cancel"))
            if (binding is InputEventJoypadButton) return false;
        return true;
    }

    public override void _Input(InputEvent @event)
    {
        if (MediaPanelOpen) return;
        if (ReadingHistory) { RouteHistoryInput(@event); return; }
        if (_scroll?.RouteBetaInput(@event) == true)
        {
            GetViewport().SetInputAsHandled();
            return;
        }
        if (!EditingPalette)
        {
            if (Exploring && IsReadingPanelCancel(@event))
            {
                if (!@event.IsEcho() && !DismissOtherNativeOptions() && !CancelObservedExit()) BackFromWorld();
                GetViewport().SetInputAsHandled();
            }
            return;
        }
        var viewport = GetViewport();
        var focused = viewport.GuiGetFocusOwner();
        bool composing = focused == _accentInput && _accentInput.HasImeText();
        // Keep both the engine's text controls and the VM out of this focus
        // traversal. An active text composition gets Escape before the drawer.
        if (IsReadingPanelCancel(@event))
        {
            if (!@event.IsEcho())
            {
                if (composing) _accentInput.CancelIme();
                else ClosePalette(false);
            }
            viewport.SetInputAsHandled();
            return;
        }

        if (@event is not InputEventKey { Pressed: true } key) return;
        bool backwards = key.IsActionPressed("ui_focus_prev", true, true);
        if (!backwards && !key.IsActionPressed("ui_focus_next", true, true)) return;
        if (composing) return;
        int count = _paletteTabOrder.Length;
        int index = Array.IndexOf(_paletteTabOrder, focused);
        if (backwards && index < 0) index = 0;
        for (int i = 0; i < count; i++)
        {
            index = (index + count + (backwards ? -1 : 1)) % count;
            var candidate = _paletteTabOrder[index];
            if (!candidate.IsVisibleInTree() || candidate.FocusMode != FocusModeEnum.All ||
                candidate is BaseButton { Disabled: true }) continue;
            candidate.GrabFocus();
            break;
        }
        viewport.SetInputAsHandled();
    }
}
