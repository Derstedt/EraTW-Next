#nullable enable
using System;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestShortAppearancePreviewAsync(NativeFrame waiting)
    {
        var opener = (Button)FindChild("PaletteOpen", true, false)!;
        var night = (Button)FindChild("PaletteNight", true, false)!;
        var serif = (Button)FindChild("PaletteFontSerif", true, false)!;
        var cancel = (Button)FindChild("PaletteCancel", true, false)!;
        var apply = (Button)FindChild("PaletteApply", true, false)!;
        var save = (Button)FindChild("PaletteSave", true, false)!;
        var sample = (Label)FindChild("PaletteFontSample", true, false)!;
        async Task Press(Button button)
        {
            button.GrabFocus();
            PushEnter();
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        SetReadingType(LargeType);
        var fontBefore = _transcript.GetThemeFont("normal_font");
        await Press(opener);
        await Press(night);
        await Press(serif);
        await ResizeReadingFixtureAsync(new Vector2I(640, 420));
        var preview = FindChild("PaletteReadingPreview", true, false) as PanelContainer;
        var option = FindChild("PaletteChoiceSample", true, false) as Label;
        var viewport = GetWindow().GetVisibleRect().Grow(1);
        AssertNative(preview is not null && option is not null && preview.IsVisibleInTree() &&
            viewport.Encloses(preview.GetGlobalRect()) && viewport.Encloses(_appearanceEditors.GetGlobalRect()) &&
            !_appearanceEditors.GetGlobalRect().Intersects(preview.GetGlobalRect()) && viewport.Encloses(cancel.GetGlobalRect()) &&
            viewport.Encloses(apply.GetGlobalRect()) && viewport.Encloses(save.GetGlobalRect()),
            $"Short appearance lacked a visible full reading sample and actions: " +
            $"drawer={_themeDrawer.GetGlobalRect()} transcript={_transcript.GetGlobalRect()} " +
            $"inlineSample={sample.GetGlobalRect()} cancel={cancel.GetGlobalRect()}.");
        var previewRect = preview!.GetGlobalRect().Grow(1);
        AssertNative(previewRect.Encloses(sample.GetGlobalRect()) && previewRect.Encloses(option!.GetGlobalRect()) &&
            sample.Text.Contains("Moon", StringComparison.Ordinal) && sample.Text.Contains("江月", StringComparison.Ordinal) &&
            ((StyleBoxFlat)preview.GetThemeStylebox("panel")).BgColor == BlueHour.Rail &&
            sample.GetThemeColor("font_color") == BlueHour.Text &&
            option.GetThemeColor("font_color") == BlueHour.Text &&
            ReferenceEquals(sample.GetThemeFont("font"), _transcript.GetThemeFont("normal_font")) &&
            ReferenceEquals(option.GetThemeFont("font"), _choiceLabels[0].GetThemeFont("font")) &&
            option.GetThemeFontSize("font_size") == LargeType && sample.GetThemeFontSize("font_size") == LargeType &&
            serif.HasFocus(), "Compact sample lost typography, focus or the actual night reading roles.");
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        AssertNative(preview.Visible && sample.IsVisibleInTree() && serif.HasFocus() &&
            GetWindow().GetVisibleRect().Grow(1).Encloses(preview.GetGlobalRect()),
            "Returning to 720 px lost the short appearance sample or its editor focus.");
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        AssertNative(!preview.Visible && sample.IsVisibleInTree() && serif.HasFocus(),
            "Restored height did not return to inline sample or preserve focus.");
        await Press(cancel);
        AssertNative(opener.HasFocus() && ReferenceEquals(fontBefore, _transcript.GetThemeFont("normal_font")) &&
            NextBridge.Latest?.SessionId == waiting.SessionId && NextBridge.Latest?.RequestId == waiting.RequestId &&
            NextBridge.Latest?.Receipt == waiting.Receipt, "Short preview altered the session or lost opener focus.");
        SetReadingType(NormalType);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_SHORT_APPEARANCE:PASS sample=true actions=true theme=true sameVM=true");
    }

    private async Task TestThemePreviewAsync(NativeFrame waiting)
    {
        var opener = FindChild("PaletteOpen", true, false) as Button;
        AssertNative(opener is not null, "Reading frontend lacks the appearance preview entry.");
        var paper = (Button)FindChild("PalettePaper", true, false)!;
        var night = (Button)FindChild("PaletteNight", true, false)!;
        var cancel = (Button)FindChild("PaletteCancel", true, false)!;
        var apply = (Button)FindChild("PaletteApply", true, false)!;
        Color Rail() => ((StyleBoxFlat)_readingRail.GetThemeStylebox("panel")).BgColor;
        async Task Press(Button button)
        {
            button.GrabFocus();
            PushEnter();
            // Godot propagates inherited theme cache invalidation deferred.
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        static double Luminance(Color c)
        {
            static double Linear(double v) => v <= .04045 ? v / 12.92 : Math.Pow((v + .055) / 1.055, 2.4);
            return .2126 * Linear(c.R) + .7152 * Linear(c.G) + .0722 * Linear(c.B);
        }
        static double Contrast(Color a, Color b)
        {
            double x = Luminance(a), y = Luminance(b);
            return (Math.Max(x, y) + .05) / (Math.Min(x, y) + .05);
        }
        void AssertPaletteContrast()
        {
            var body = _transcript.GetThemeColor("default_color");
            var focus = ((StyleBoxFlat)paper.GetThemeStylebox("focus")).BorderColor;
            var normal = ((StyleBoxFlat)paper.GetThemeStylebox("normal")).BgColor;
            var hover = ((StyleBoxFlat)paper.GetThemeStylebox("hover")).BgColor;
            var pressed = ((StyleBoxFlat)paper.GetThemeStylebox("pressed")).BgColor;
            AssertNative(Contrast(body, Rail()) >= 4.5 &&
                Contrast(paper.GetThemeColor("font_color"), normal) >= 4.5 &&
                Contrast(paper.GetThemeColor("font_hover_color"), hover) >= 4.5 &&
                Contrast(paper.GetThemeColor("font_pressed_color"), pressed) >= 4.5 &&
                Contrast(focus, normal) >= 3 && Contrast(focus, Rail()) >= 3,
                $"Palette contrast floor failed: body={Contrast(body, Rail()):F2} " +
                $"hover={Contrast(paper.GetThemeColor("font_hover_color"), hover):F2} " +
                $"press={Contrast(paper.GetThemeColor("font_pressed_color"), pressed):F2} " +
                $"focus={Contrast(focus, normal):F2}/{Contrast(focus, Rail()):F2}.");
        }

        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        var notice = (Label)FindChild("SceneBackgroundNotice", true, false)!;
        Color ToolbarText() => opener!.GetThemeColor("font_color");
        Color ToolbarFocus() => ((StyleBoxFlat)opener!.GetThemeStylebox("focus")).BorderColor;
        var initial = Rail();
        var initialToolbar = ToolbarText();
        var initialFocus = ToolbarFocus();
        var initialNotice = notice.GetThemeColor("font_color");
        AssertPaletteContrast();
        var font = _transcript.GetThemeFont("normal_font");
        var stageTexture = _localBackdrop.Texture;
        SetReadingType(23);
        await Press(opener!);
        AssertNative(_choiceButtons.Where(button => button.Visible).All(button => button.Disabled) &&
            !_input.Editable, "Appearance preview left modern game input enabled.");
        await Press(night);
        AssertPaletteContrast();
        var dark = Rail();
        var darkToolbar = ToolbarText();
        var darkFocus = ToolbarFocus();
        var darkNotice = notice.GetThemeColor("font_color");
        AssertNative(dark != initial && darkToolbar != initialToolbar && darkFocus != initialFocus &&
            darkNotice != initialNotice, "Preview did not reach both contrast surfaces and their focus/notice roles.");
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        AssertNative(_sceneLayout.Vertical && Rail() == dark && ToolbarText() == darkToolbar &&
            ToolbarFocus() == darkFocus && notice.GetThemeColor("font_color") == darkNotice,
            "Dark preview reverted or became inconsistent at the compact breakpoint.");
        AssertPaletteContrast();
        AssertNative(dark != initial && _transcript.GetThemeFontSize("normal_font_size") == 23 &&
            ReferenceEquals(font, _transcript.GetThemeFont("normal_font")) &&
            ReferenceEquals(stageTexture, _localBackdrop.Texture), "Palette preview changed typography or scene assets.");
        await Press(cancel);
        AssertNative(Rail() == initial && ToolbarText() == initialToolbar && ToolbarFocus() == initialFocus &&
            notice.GetThemeColor("font_color") == initialNotice && opener!.HasFocus(),
            "Compact cancel failed to restore all palette roles and opener focus.");
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        await Press(opener!); await Press(night);
        using (var escape = new InputEventKey { Keycode = Key.Escape, Pressed = true })
            GetWindow().PushInput(escape, true);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(Rail() == initial && opener!.HasFocus(), "Escape did not cancel the preview.");
        await Press(opener!); await Press(night); await Press(apply);
        AssertNative(Rail() == dark && opener!.HasFocus(), "Apply failed to commit the session palette.");
        await Press(opener!); await Press(paper); await Press(cancel);
        AssertNative(Rail() == dark, "Cancel reverted to default instead of the last applied palette.");
        await Press(opener!); await Press(paper); await Press(apply);
        AssertNative(Rail() == initial && NextBridge.Latest?.SessionId == waiting.SessionId &&
            NextBridge.Latest?.RequestId == waiting.RequestId && NextBridge.Latest?.Receipt == waiting.Receipt,
            "Theme changes advanced or replaced the game session.");
        SetReadingType(18);
        GD.Print("ERATW_THEME_PREVIEW:PASS contrastPresets=2 draftCancel=true fontsStable=true sameVM=true compactRoles=true");
    }

    private async Task TestShortReadingViewportAsync(NativeFrame waiting)
    {
        var choice = _choiceButtons.First(b => b.Visible && !b.Disabled);
        choice.GrabFocus();
        SetReadingType(LargeType);
        await TestShortWideReadingViewportAsync(waiting, choice);
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        var host = _hostArea.GetGlobalRect().Grow(1);
        var passage = _transcript.GetGlobalRect();
        var choiceArea = _choiceScroll.GetGlobalRect();
        var action = choice.GetGlobalRect();
        var entry = _input.GetGlobalRect();
        AssertNative(GetWindow().Size == new Vector2I(720, 420) && _sceneLayout.Vertical &&
            host.Encloses(passage) && passage.Size.Y >= 72 &&
            host.Encloses(choiceArea) && choiceArea.Grow(1).Encloses(action) &&
            host.Encloses(entry) && host.Encloses(_send.GetGlobalRect()),
            $"Short reading surface clipped or starved content: host={host} passage={passage} " +
            $"actions={choiceArea} first={action} entry={entry} stage={_sceneStage.Size}.");
        AssertNative(_sceneStage.GetGlobalRect().Grow(1).Encloses(_stageCaption.GetGlobalRect()) &&
            !_stageEyebrow.Visible && _stageTitle.IsVisibleInTree(),
            "The compact scenery strip did not preserve a readable scene caption.");
        AssertNative(_transcript.GetThemeFontSize("normal_font_size") == LargeType &&
            choice.HasFocus() && NextBridge.Latest?.SessionId == waiting.SessionId &&
            NextBridge.Latest?.RequestId == waiting.RequestId && NextBridge.Latest?.Receipt == waiting.Receipt,
            "Short reflow lost large type or focus, or advanced the native VM.");
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        AssertNative(Math.Abs(_sceneStage.Size.Y - 118) <= 1 && _stageEyebrow.Visible && choice.HasFocus(),
            "More height did not restore the normal stacked artwork or retain action focus.");
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        AssertNative(!_sceneLayout.Vertical && choice.HasFocus(), "Returning wide lost layout or focus.");
        SetReadingType(NormalType);
        GD.Print("ERATW_SHORT_READING:PASS passage=true action=true input=true reflow=true sameVM=true");
    }

    private async Task TestShortWideReadingViewportAsync(NativeFrame waiting, Button choice)
    {
        async Task<float> Check(int width, int height)
        {
            var size = new Vector2I(width, height);
            await ResizeReadingFixtureAsync(size);
            var host = _hostArea.GetGlobalRect().Grow(1);
            var passage = _transcript.GetGlobalRect();
            var choices = _choiceScroll.GetGlobalRect();
            AssertNative(GetWindow().Size == size && _sceneLayout.Vertical == (width < 920) &&
                host.Encloses(passage) && passage.Size.Y >= 72 &&
                host.Encloses(choices) && choices.Grow(1).Encloses(choice.GetGlobalRect()) &&
                host.Encloses(_input.GetGlobalRect()) && host.Encloses(_send.GetGlobalRect()),
                $"Reading space at {size} (surface {_modern.Size.Y}): passage={passage.Size.Y}, " +
                $"choices={choices.Size.Y}; expected at least 72 px of passage and visible controls.");
            AssertNative(_transcript.GetThemeFontSize("normal_font_size") == LargeType &&
                choice.HasFocus() && NextBridge.Latest?.SessionId == waiting.SessionId &&
                NextBridge.Latest?.RequestId == waiting.RequestId && NextBridge.Latest?.Receipt == waiting.Receipt,
                $"Resizing to {size} changed large type, focus or the native request.");
            return passage.Size.Y;
        }

        var narrow = await Check(919, 420);
        float previous = await Check(920, 420), shortest = previous;
        // Exercise each integer height so trimming cannot introduce a second hidden breakpoint.
        for (int height = 421; height <= 500; height++)
        {
            float current = await Check(920, height);
            AssertNative(current >= previous, $"Growing to 920×{height} shrank the passage: {previous} → {current}.");
            previous = current;
        }
        await Check(1024, 420);
        await Check(1280, 420);
        await Check(1280, 500);
        AssertNative(_choiceScroll.Size.Y == 152 &&
            _readingRail.GetThemeStylebox("panel").ContentMarginTop == 26,
            "Normal-height wide reading did not restore its usual spacing.");
        AssertNative(await Check(920, 420) == shortest && await Check(919, 420) == narrow,
            "Shrinking back did not restore the prior reading layout.");
        GD.Print($"ERATW_SHORT_WIDE_READING:PASS passage920x420={shortest} passage920x500={previous} " +
            "monotonic=true sameVM=true");
    }

    private async Task TestAppearanceKeyboardAsync(NativeFrame waiting)
    {
        var opener = (Button)FindChild("PaletteOpen", true, false)!;
        var edit = (LineEdit)FindChild("PaletteAccentInput", true, false)!;
        var save = (Button)FindChild("PaletteSave", true, false)!;
        var apply = (Button)FindChild("PaletteApply", true, false)!;
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        string Focused() => GetWindow().GuiGetFocusOwner()?.Name.ToString() ?? "<none>";
        async Task Keypress(Key key, bool shift = false, uint unicode = 0)
        {
            using var down = new InputEventKey { Keycode = key, Pressed = true, Unicode = unicode, ShiftPressed = shift };
            using var up = new InputEventKey { Keycode = key, Pressed = false, Unicode = unicode, ShiftPressed = shift };
            GetWindow().PushInput(down, true);
            GetWindow().PushInput(up, true);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        async Task TabTo(string expected, bool backwards = false)
        {
            await Keypress(Key.Tab, backwards);
            AssertNative(Focused() == expected, $"Appearance Tab expected {expected}, got {Focused()}.");
        }

        opener.GrabFocus();
        await Keypress(Key.Enter);
        AssertNative(EditingPalette && Focused() == "PalettePaper", "Appearance keyboard opening lost the selected preset.");
        await TabTo("PaletteCancel", backwards: true);
        await TabTo("PalettePaper");
        await TabTo("PaletteNight");
        await TabTo("PaletteReduceMotion");
        await TabTo("PaletteGameMute");
        await TabTo("PaletteAccentInput");
        await Keypress(Key.Numbersign, unicode: '#');
        AssertNative(edit.Text == "#" && save.Disabled && apply.Disabled,
            "Incomplete hex was not entered through the actual field or left an action enabled.");
        await TabTo("PaletteAccentReset");
        await TabTo("PaletteFontSans");
        await TabTo("PaletteFontSerif");
        await TabTo("PaletteReadingSize");
        await TabTo("PaletteCancel");
        await TabTo("PaletteReadingSize", backwards: true);
        await TabTo("PaletteFontSerif", backwards: true);
        await TabTo("PaletteReadingSize");
        await TabTo("PaletteCancel");
        await TabTo("PalettePaper");
        await TabTo("PaletteNight");
        await TabTo("PaletteReduceMotion");
        await TabTo("PaletteGameMute");
        await TabTo("PaletteAccentInput");
        await Keypress(Key.Escape);
        AssertNative(!EditingPalette && opener.HasFocus(), "Escape from the accent editor did not restore the opener.");
        await Keypress(Key.Enter);
        await TabTo("PaletteCancel", backwards: true);
        if (_appearancePath is not null) await TabTo("PaletteSave", backwards: true);
        await TabTo("PaletteApply", backwards: true);
        await Keypress(Key.Enter);
        AssertNative(!EditingPalette && opener.HasFocus() &&
            NextBridge.Latest?.SessionId == waiting.SessionId && NextBridge.Latest?.RequestId == waiting.RequestId &&
            NextBridge.Latest?.Receipt == waiting.Receipt,
            "Keyboard Apply left the drawer open, lost focus, or advanced the VM.");
        await Keypress(Key.Tab);
        AssertNative(GetWindow().GuiGetFocusOwner() is { } outside && !_themeDrawer.IsAncestorOf(outside) &&
            !opener.HasFocus(), "Keyboard focus remained trapped after closing appearance.");
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_APPEARANCE_KEYS:PASS compact=true forward=true reverse=true escape=true sameVM=true");
    }

    private async Task TestAppearancePersistenceAsync(NativeFrame waiting)
    {
        const string testFile = "--next-appearance-test-file=";
        const string testMode = "--next-appearance-test-mode=";
        string? file = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(testFile, StringComparison.Ordinal))?[testFile.Length..];
        if (file is null) return;
        string? mode = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(testMode, StringComparison.Ordinal))?[testMode.Length..];
        var save = FindChild("PaletteSave", true, false) as Button;
        AssertNative(save is not null, "Reading frontend lacks an explicit Save default action.");
        var opener = (Button)FindChild("PaletteOpen", true, false)!;
        var paper = (Button)FindChild("PalettePaper", true, false)!;
        var night = (Button)FindChild("PaletteNight", true, false)!;
        var cancel = (Button)FindChild("PaletteCancel", true, false)!;
        var apply = (Button)FindChild("PaletteApply", true, false)!;
        var motion = (Button)FindChild("PaletteReduceMotion", true, false)!;
        var serif = (Button)FindChild("PaletteFontSerif", true, false)!;
        var sans = (Button)FindChild("PaletteFontSans", true, false)!;
        var reset = (Button)FindChild("PaletteAccentReset", true, false)!;
        var edit = (LineEdit)FindChild("PaletteAccentInput", true, false)!;
        var swatch = (ColorRect)FindChild("PaletteAccentSwatch", true, false)!;
        var hint = (Label)FindChild("PaletteFontHint", true, false)!;
        void EnterAccent(string value)
        {
            edit.Text = value;
            edit.EmitSignal(LineEdit.SignalName.TextChanged, value);
        }
        Color Rail() => ((StyleBoxFlat)_readingRail.GetThemeStylebox("panel")).BgColor;
        async Task Press(Button button)
        {
            button.GrabFocus();
            PushEnter();
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        string? Before() => System.IO.File.Exists(file) ? System.IO.File.ReadAllText(file) : null;

        string? prior = Before();
        switch (mode)
        {
            case "write":
                AssertNative(prior is null && Rail() == new Color("#F3EDE0"), "Clean startup did not use warm paper.");
                await Press(opener); await Press(night); EnterAccent("#222F3D"); await Press(serif); await Press(motion); await Press(cancel);
                AssertNative(Before() is null, "Cancel wrote a preference.");
                await Press(opener); await Press(night); EnterAccent("#222F3D"); await Press(serif);
                AssertNative(!motion.ButtonPressed, "Cancel applied a reduced-motion preference.");
                await Press(motion); await Press(apply);
                AssertNative(Before() is null && Rail() == new Color("#222F3D"),
                    "Session Apply wrote a durable preference or did not apply night.");
                await Press(opener);
                EnterAccent("#222");
                AssertNative(save!.Disabled && Before() is null, "Invalid draft became a durable preference.");
                EnterAccent("#222F3D");
                AssertNative(!save.Disabled, "Valid accent and requested serif cannot be saved together.");
                await Press(save);
                AssertNative(Before()?.Contains("#222F3D", StringComparison.Ordinal) == true &&
                    Before()?.Contains("\"reducedMotion\":true", StringComparison.Ordinal) == true &&
                    opener.HasFocus(), "Explicit save did not publish the complete default and return focus.");
                break;
            case "read":
                AssertNative(prior?.Contains("blue-hour", StringComparison.Ordinal) == true &&
                    Rail() == new Color("#222F3D"), "Fresh process did not restore the saved default.");
                AssertNative(ReferenceEquals(_serifTypeface.Font, _transcript.GetThemeFont("normal_font")) &&
                    swatch.Color.IsEqualApprox(new Color("#222F3D")) &&
                    _actionHeading.GetThemeColor("font_color") == BlueHour.Accent &&
                    AccentContrast(((StyleBoxFlat)opener.GetThemeStylebox("focus")).BorderColor,
                        ((StyleBoxFlat)_toolbarShell.GetThemeStylebox("panel")).BgColor) >= 3 &&
                    AccentContrast(((StyleBoxFlat)opener.GetThemeStylebox("focus")).BorderColor,
                        ((StyleBoxFlat)opener.GetThemeStylebox("pressed")).BgColor) >= 3,
                    "Restart lost custom appearance or reduced contrast on the actual text/focus surfaces.");
                await Press(opener);
                AssertNative(serif.ButtonPressed && motion.ButtonPressed && edit.Text == "#222F3D" &&
                    (!_serifTypeface.UsesFallback || hint.Text.Contains("回退", StringComparison.Ordinal)),
                    "Restart lost requested font identity or did not expose fallback.");
                await Press(paper); await Press(sans); await Press(reset); await Press(cancel);
                AssertNative(Before() == prior && Rail() == new Color("#222F3D"),
                    "Cancelling a preview modified a previously saved default.");
                break;
            case "legacy":
                AssertNative(prior?.Contains("blue-hour", StringComparison.Ordinal) == true &&
                    Rail() == new Color("#222F3D"), "v1 did not load before an explicit migration.");
                await Press(opener);
                AssertNative(sans.ButtonPressed && !motion.ButtonPressed && edit.Text == "" && Before() == prior,
                    "v1 was rewritten on startup or received unexpected overrides.");
                await Press(serif); EnterAccent("#222F3D"); await Press(save!);
                AssertNative(Before() != prior && Before()?.Contains("#222F3D", StringComparison.Ordinal) == true,
                    "Explicit save did not migrate the old default.");
                break;
            case "unknown":
            case "malformed":
                AssertNative(prior is not null &&
                    Rail() == new Color("#F3EDE0"), "Unknown format was not preserved on startup.");
                await Press(opener); await Press(night); await Press(save!);
                AssertNative(Before() == prior && _themeDrawer.Visible,
                    "Unknown preference was overwritten or save failure was hidden.");
                await Press(cancel);
                break;
            default: throw new InvalidOperationException("Unexpected appearance fixture mode.");
        }
        string? saved = Before();
        await Press(opener); await Press(paper); await Press(sans); await Press(reset); await Press(apply);
        AssertNative(Rail() == new Color("#F3EDE0") && Before() == saved &&
            NextBridge.Latest?.SessionId == waiting.SessionId &&
            NextBridge.Latest?.RequestId == waiting.RequestId &&
            NextBridge.Latest?.Receipt == waiting.Receipt, "Appearance changed the wrong lifetime or advanced the VM.");
        GD.Print($"ERATW_APPEARANCE_DEFAULT:PASS mode={mode} sameVM=true");
    }

    private async Task TestAccentPreviewAsync(NativeFrame waiting)
    {
        var edit = FindChild("PaletteAccentInput", true, false) as LineEdit;
        AssertNative(edit is not null, "Reading frontend lacks an editable accent.");
        var opener = (Button)FindChild("PaletteOpen", true, false)!;
        var apply = (Button)FindChild("PaletteApply", true, false)!;
        var cancel = (Button)FindChild("PaletteCancel", true, false)!;
        var reset = (Button)FindChild("PaletteAccentReset", true, false)!;
        var save = (Button)FindChild("PaletteSave", true, false)!;
        var swatch = (ColorRect)FindChild("PaletteAccentSwatch", true, false)!;
        var hint = (Label)FindChild("PaletteAccentHint", true, false)!;
        Color ResolvedText() => _actionHeading.GetThemeColor("font_color");
        Color ResolvedFocus() => ((StyleBoxFlat)opener.GetThemeStylebox("focus")).BorderColor;
        async Task Press(Button button)
        {
            button.GrabFocus();
            PushEnter();
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        void Keypress(Key code, uint unicode = 0)
        {
            using var down = new InputEventKey { Keycode = code, Unicode = unicode, Pressed = true };
            using var up = new InputEventKey { Keycode = code, Unicode = unicode, Pressed = false };
            GetWindow().PushInput(down, true);
            GetWindow().PushInput(up, true);
        }
        async Task Type(string value)
        {
            edit!.GrabFocus();
            edit.SelectAll();
            Keypress(Key.Backspace);
            foreach (char c in value) Keypress((Key)char.ToUpperInvariant(c), c);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(edit.Text == value, "Accent hex keys did not reach the real field.");
        }

        var nativeFont = _transcript.GetThemeFont("normal_font");
        var baseText = ResolvedText();
        var baseFocus = ResolvedFocus();
        var chosen = new Color("#305A68");
        await Press(opener);
        await Type("#305A68");
        AssertNative(swatch.Color.IsEqualApprox(chosen) && ResolvedText().IsEqualApprox(chosen) &&
            !apply.Disabled && save.Disabled == (_appearancePath is null), "Safe custom accent did not reach the actual presentation role.");
        await Type("#30");
        AssertNative(apply.Disabled && save.Disabled && hint.Text.Contains("#RRGGBB", StringComparison.Ordinal),
            "An incomplete accent was eligible to apply.");
        await Type("#F3EDE0");
        var frameFill = ((StyleBoxFlat)_toolbarShell.GetThemeStylebox("panel")).BgColor;
        var framePressed = ((StyleBoxFlat)opener.GetThemeStylebox("pressed")).BgColor;
        AssertNative(swatch.Color.IsEqualApprox(new Color("#F3EDE0")) && ResolvedText() == baseText &&
            AccentContrast(ResolvedFocus(), frameFill) >= 3 && AccentContrast(ResolvedFocus(), framePressed) >= 3 &&
            hint.Text.Contains("对比不足", StringComparison.Ordinal) && !apply.Disabled &&
            save.Disabled == (_appearancePath is null), "Paper text fallback or dark toolbar focus contrast failed.");
        await Type("#305A68"); await Press(apply);
        await Press(opener); await Type("#F3EDE0"); await Press(cancel);
        AssertNative(ResolvedText().IsEqualApprox(chosen) && opener.HasFocus(),
            "Cancel discarded the already applied custom accent.");
        await Press(opener); await Press(reset); await Press(apply);
        AssertNative(ResolvedText() == baseText && ResolvedFocus() == baseFocus &&
            ReferenceEquals(nativeFont, _transcript.GetThemeFont("normal_font")) &&
            NextBridge.Latest?.SessionId == waiting.SessionId && NextBridge.Latest?.RequestId == waiting.RequestId &&
            NextBridge.Latest?.Receipt == waiting.Receipt, "Accent changes modified typography or advanced gameplay.");
        GD.Print("ERATW_ACCENT_PREVIEW:PASS routedHex=true contrastFallback=true cancel=true sameVM=true");
    }

    private async Task TestReadingFontAsync(NativeFrame waiting)
    {
        var serif = FindChild("PaletteFontSerif", true, false) as Button;
        AssertNative(serif is not null, "Reading frontend lacks the font selector.");
        var sans = (Button)FindChild("PaletteFontSans", true, false)!;
        var opener = (Button)FindChild("PaletteOpen", true, false)!;
        var apply = (Button)FindChild("PaletteApply", true, false)!;
        var save = (Button)FindChild("PaletteSave", true, false)!;
        var cancel = (Button)FindChild("PaletteCancel", true, false)!;
        var hint = (Label)FindChild("PaletteFontHint", true, false)!;
        var sample = (Label)FindChild("PaletteFontSample", true, false)!;
        var night = (Button)FindChild("PaletteNight", true, false)!;
        async Task Press(Button button)
        {
            button.GrabFocus();
            PushEnter();
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }

        var simulatedMissing = ResolveTypeface(Array.Empty<string>(), SerifFamilies, _sansTypeface.Font);
        AssertNative(simulatedMissing.UsesFallback && ReferenceEquals(simulatedMissing.Font, _sansTypeface.Font),
            "Missing local serif did not choose the same safe reading fallback.");
        Font Body() => _transcript.GetThemeFont("normal_font");
        var initial = Body();
        var chrome = opener.GetThemeFont("font");
        SetReadingType(23);
        await Press(opener); await Press(serif!);
        var selected = Body();
        AssertNative(serif!.ButtonPressed && !sans.ButtonPressed && save.Disabled == (_appearancePath is null) &&
            hint.Text.Contains("宋体", StringComparison.Ordinal) &&
            hint.Text.Contains(_serifTypeface.EffectiveName, StringComparison.Ordinal) &&
            (!_serifTypeface.UsesFallback || hint.Text.Contains("回退", StringComparison.Ordinal)) &&
            ReferenceEquals(selected, _choiceLabels[0].GetThemeFont("font")) &&
            ReferenceEquals(selected, sample.GetThemeFont("font")),
            "Selected typography did not reach the actual reading roles or explain its fallback.");
        await Press(night);
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        AssertNative(_transcript.GetThemeFontSize("normal_font_size") == 23 &&
            _choiceLabels[0].GetThemeFontSize("font_size") == 23 &&
            ReferenceEquals(selected, Body()) && ReferenceEquals(chrome, opener.GetThemeFont("font")),
            "Palette or narrow reflow replaced the reading font, size or chrome font.");
        await Press(cancel);
        AssertNative(ReferenceEquals(initial, Body()) && opener.HasFocus(),
            "Cancel did not restore the prior reading font and focus.");
        await Press(opener); await Press(serif!); await Press(apply);
        await Press(opener); await Press(sans); await Press(cancel);
        AssertNative(ReferenceEquals(selected, Body()), "Cancel reset an already applied body font.");
        await Press(opener); await Press(sans); await Press(apply);
        var actualSerif = _serifTypeface;
        try
        {
            _serifTypeface = simulatedMissing;
            await Press(opener); await Press(serif!);
            AssertNative(serif!.ButtonPressed && ReferenceEquals(initial, Body()) &&
                hint.Text.Contains("回退", StringComparison.Ordinal) &&
                hint.Text.Contains(simulatedMissing.EffectiveName, StringComparison.Ordinal),
                "Requested missing serif did not expose its effective fallback in the real drawer.");
            await Press(cancel);
        }
        finally { _serifTypeface = actualSerif; }
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        SetReadingType(18);
        AssertNative(ReferenceEquals(initial, Body()) && NextBridge.Latest?.SessionId == waiting.SessionId &&
            NextBridge.Latest?.RequestId == waiting.RequestId && NextBridge.Latest?.Receipt == waiting.Receipt,
            "Typography change advanced the VM or lost the prior font.");
        GD.Print("ERATW_READING_FONT:PASS typography=true compact=true cancel=true sameVM=true");
    }
}
