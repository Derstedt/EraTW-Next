#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Text.Json;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task<NativeFrame> WaitFor(Func<NativeFrame, bool> condition)
    {
        var timeout = System.Diagnostics.Stopwatch.StartNew();
        while (true)
        {
            var frame = NextBridge.Latest;
            if (frame?.Error is not null) throw new InvalidOperationException(frame.Error);
            if (frame is not null && condition(frame)) return frame;
            if (timeout.Elapsed.TotalSeconds > 30)
                throw new TimeoutException("Native boundary timed out. Last=" + JsonSerializer.Serialize(frame));
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
    }

    private static string Transcript(NativeFrame frame) => string.Join("\n", frame.Lines);
    private static void AssertNative(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private async Task<NativeFrame> Act(NativeFrame frame, string value, string expected)
    {
        AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, frame.Revision, value), "Native command not queued.");
        return await WaitFor(f => f.SessionId == frame.SessionId &&
            f.RequestId != frame.RequestId && Transcript(f).Contains(expected));
    }

    private async Task WaitForPresentationAsync(NativeFrame target)
    {
        var clock = System.Diagnostics.Stopwatch.StartNew();
        while (_shown?.SessionId != target.SessionId || _shown.Revision < target.Revision)
        {
            if (_presentationFailure is not null) throw new InvalidOperationException("UI event consumer failed.", _presentationFailure);
            if (clock.Elapsed.TotalSeconds > 10) throw new TimeoutException("UI did not consume native events.");
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
    }

    private static List<NativeEvent> ReadEvents(PresentationJournal journal, long first = 0)
    {
        var events = new List<NativeEvent>();
        while (first < journal.Count)
        {
            var page = journal.ReadPage(first, 37);
            AssertNative(page.Count > 0, "Journal stopped before its advertised count.");
            events.AddRange(page);
            first += page.Count;
        }
        return events;
    }

    private async Task<NativeFrame> TestJournalAndRestartAsync(NativeFrame frame, string welcome)
    {
        await EmueraThread.AssertNextStopDoesNotHoldLifecycleGateAsync();
        var archive = NextBridge.Journal ?? throw new InvalidOperationException("No native journal.");
        long from = archive.Count;
        frame = await Act(frame, "60", "NEXT_TRANSIENT_DONE");
        AssertNative(!Transcript(frame).Contains("NEXT_TRANSIENT_A") &&
            !Transcript(frame).Contains("NEXT_TRANSIENT_B"), "CLEARLINE did not execute natively.");
        var transient = ReadEvents(archive, from);
        int a = transient.FindIndex(e => e.Kind == "append" && e.Text.Contains("NEXT_TRANSIENT_A"));
        int b = transient.FindIndex(e => e.Kind == "append" && e.Text.Contains("NEXT_TRANSIENT_B"));
        int remove = transient.FindIndex(e => e.Kind == "remove" && e.Count == 2);
        AssertNative(a >= 0 && b > a && remove > b, "Intermediate native output was lost/reordered.");
        AssertNative(transient[a].Source?.File.Contains("MAIN.ERB", StringComparison.OrdinalIgnoreCase) == true,
            "Native source location is missing.");
        _historySessions.Select(_historyPaths.IndexOf(archive.Path));
        _historyOffset = transient[a].Sequence - 1;
        await RenderHistoryAsync();
        AssertNative(_historyText.Text.Contains("NEXT_TRANSIENT_A"), "History UI discarded intermediate output.");

        from = archive.Count;
        frame = await Act(frame, "70", "NEXT_BURST_DONE");
        var burst = ReadEvents(archive, from).Where(e => e.Kind == "append" &&
            e.Text.StartsWith("NEXT_BURST_", StringComparison.Ordinal) && e.Text != "NEXT_BURST_DONE").ToArray();
        AssertNative(burst.Length == 1024, $"Slow reader lost burst records: {burst.Length}");
        for (int i = 0; i < burst.Length; i++)
            AssertNative(burst[i].Text == $"NEXT_BURST_{i}", "Burst output order changed.");

        frame = await Act(frame, "10", "NEXT_STATE:10:");
        await WaitForPresentationAsync(frame);
        AssertNative(_screen.SequenceEqual(frame.Lines),
            "The actual projected screen does not match the native screen after burst/clear.");
        var old = frame;
        AssertNative(await StopAsync(), "Actual native stop failed.");
        AssertNative(!EmueraThread.instance.IsSessionActive, "Stopped worker still alive.");
        AssertNative(!NextBridge.Submit(old.SessionId, old.RequestId, old.Revision, "10"), "Stopped input accepted.");
        AssertNative(await RestartAsync(), "Actual native restart failed.");
        frame = await WaitFor(f => f.SessionId != old.SessionId && f.InputType == "IntValue" &&
            Transcript(f).Contains(welcome));
        AssertNative(Transcript(frame).Contains("NEXT_STATE:0:初始称呼"), "World state leaked across restart.");
        AssertNative(!NextBridge.Submit(old.SessionId, old.RequestId, old.Revision, "10"), "Prior-generation input accepted.");
        AssertNative(ReadEvents(archive).Any(e => e.Text.Contains("NEXT_TRANSIENT_A")),
            "Previous session history became unreadable after restart.");

        old = frame;
        AssertNative(await RestartAsync(), "Restart while waiting for input failed.");
        frame = await WaitFor(f => f.SessionId != old.SessionId && f.InputType == "IntValue" &&
            Transcript(f).Contains(welcome));
        AssertNative(Transcript(frame).Contains("NEXT_STATE:0:初始称呼"), "Repeated restart changed initial state.");
        GD.Print("ERATW_NATIVE_JOURNAL:PASS " + JsonSerializer.Serialize(new
        {
            intermediate = 2, burst = burst.Length, nativeRestarts = 2,
            archiveEvents = archive.Count, archiveIndexEntries = archive.IndexEntries,
            scope = "real display mutations, history UI, real native stop/restart and stale inputs; not complete AVG graphics"
        }));
        return frame;
    }

    private async Task ResizeReadingFixtureAsync(Vector2I size)
    {
        GetWindow().Size = size;
        for (int i = 0; i < 4; i++)
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(Math.Abs(_modern.Size.X - size.X) <= 1,
            $"Reading surface width {_modern.Size.X} did not follow actual window width {size.X}.");
    }

    private void PushEnter()
    {
        using var down = new InputEventKey { Keycode = Key.Enter, Pressed = true };
        using var up = new InputEventKey { Keycode = Key.Enter, Pressed = false };
        GetWindow().PushInput(down, true);
        GetWindow().PushInput(up, true);
    }

    private async Task<NativeFrame> TestInlineNativeAsync(NativeFrame frame)
    {
        AssertNative(FindChild("InlineNativeToggle", true, false) is Button,
            "Reading shell lacks inline native interaction.");
        var toggle = (Button)FindChild("InlineNativeToggle", true, false)!;
        var sizeControl = (Button)FindChild("ReadingSize", true, false)!;
        frame = await Act(frame, "82", "NEXT_INLINE_WAIT");
        AssertNative(frame.InputType == "EnterKey", "Fixture did not enter native keyboard wait.");
        await WaitForPresentationAsync(frame);
        toggle.GrabFocus();
        PushEnter();
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_native.Visible && _modern.Visible && _readingRail.IsVisibleInTree() &&
            !_viewport.GuiDisableInput && _send.Disabled, "Inline native did not isolate modern game controls.");
        AssertNative(NextBridge.Latest?.RequestId == frame.RequestId && NextBridge.Latest?.Receipt == frame.Receipt,
            "Opening the inline surface leaked Enter to the VM.");
        sizeControl.GrabFocus();
        PushEnter();
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        AssertNative(sizeControl.HasFocus() && NextBridge.Latest?.Receipt == frame.Receipt,
            "Modern toolbar Enter leaked to the embedded surface.");
        AssertNative(_native.GetGlobalRect().IsEqualApprox(_sceneStage.GetGlobalRect()),
            $"Native surface did not follow the resized stage: {_native.GetGlobalRect()} / {_sceneStage.GetGlobalRect()}");
        AssertNative(_native.GetChildCount() == 1 && ReferenceEquals(_viewport.GetChild(0), _nativeMain),
            "Inline mode replaced the native view or host.");
        _native.GrabFocus();
        PushEnter();
        var advanced = await WaitFor(f => Transcript(f).Contains("NEXT_INLINE_DONE") && f.InputType == "IntValue");
        AssertNative(advanced.SessionId == frame.SessionId &&
            advanced.Receipt is { RequestId: var usedRequest, Outcome: "handled" } &&
            usedRequest == frame.RequestId, "Native keyboard did not consume exactly the displayed wait.");
        await WaitForPresentationAsync(advanced);
        toggle.GrabFocus();
        PushEnter();
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(toggle.HasFocus() && _modern.Visible && !_native.Visible &&
            NextBridge.Latest?.SessionId == frame.SessionId && NextBridge.Latest?.Receipt == advanced.Receipt,
            "Returning to reading lost focus or sent an extra game action.");
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_INLINE_NATIVE:PASS sameVM=true inputOwner=exclusive resized=true focusReturned=true");
        return advanced;
    }

    private async Task<NativeFrame> TestAutomaticNativeAsync(NativeFrame frame)
    {
        AssertNative(FindChild("InlineNativeNotice", true, false) is Label,
            "Inline native is missing a visible input-ownership cue.");
        var notice = (Label)FindChild("InlineNativeNotice", true, false)!;
        AssertNative(!notice.IsVisibleInTree(), "Native cue appeared in reading mode.");
        var blocked = await Act(frame, "83", "NEXT_PRIMITIVE_WAIT");
        await WaitForPresentationAsync(blocked);
        AssertNative(blocked.InputType == "PrimitiveMouseKey" && blocked.RequiresLegacy &&
            _modern.IsVisibleInTree() && _native.IsVisibleInTree() && notice.IsVisibleInTree() &&
            Math.Abs(_native.Size.X - _sceneStage.Size.X) <= 1,
            "A native-only request did not open the embedded surface with a current ownership cue.");
        _historyWindow.Show();
        AssertNative(_viewport.GuiDisableInput, "Opening history did not suspend the native input surface.");
        _historyWindow.Hide();
        AssertNative(!_viewport.GuiDisableInput, "Closing history did not restore input eligibility.");
        var resumed = await WaitFor(f => f.SessionId == frame.SessionId &&
            f.InputType == "IntValue" && Transcript(f).Contains("NEXT_PRIMITIVE_DONE"));
        await WaitForPresentationAsync(resumed);
        var toggle = (Button)FindChild("InlineNativeToggle", true, false)!;
        toggle.GrabFocus();
        PushEnter();
        AssertNative(!notice.IsVisibleInTree() && _modern.IsVisibleInTree() && !_native.IsVisibleInTree(),
            "Native ownership cue did not clear on return to reading.");
        GD.Print("ERATW_INLINE_AUTO:PASS primitiveRequest=true historySuspends=true sameVM=true");
        return resumed;
    }

    private void PushClick(Vector2 point)
    {
        GetWindow().NotifyMouseEntered();
        using var motion = new InputEventMouseMotion { Position = point, GlobalPosition = point };
        using var down = new InputEventMouseButton
        {
            Position = point, GlobalPosition = point, ButtonIndex = MouseButton.Left,
            ButtonMask = MouseButtonMask.Left, Pressed = true
        };
        using var up = new InputEventMouseButton
        {
            Position = point, GlobalPosition = point, ButtonIndex = MouseButton.Left, Pressed = false
        };
        GetWindow().PushInput(motion, true);
        GetWindow().PushInput(down, true);
        GetWindow().PushInput(up, true);
    }

    private async Task<NativeFrame> TestNativePointerAsync(NativeFrame frame)
    {
        var toggle = (Button)FindChild("InlineNativeToggle", true, false)!;
        var type = (Button)FindChild("ReadingSize", true, false)!;
        await WaitForPresentationAsync(frame);
        PushClick(toggle.GetGlobalRect().GetCenter());
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        AssertNative(_native.IsVisibleInTree() && _modern.IsVisibleInTree(),
            "A routed click did not open inline native mode.");
        bool sizeBefore = type.ButtonPressed;
        PushClick(type.GetGlobalRect().GetCenter());
        AssertNative(type.ButtonPressed != sizeBefore && NextBridge.Latest?.Receipt == frame.Receipt,
            "A toolbar mouse click reached the VM or missed its own target.");
        // Ask the existing native renderer for the hit geometry. This works for
        // both its canvas-backed buttons and the optional control backend.
        // Only the ensuing root mouse event is allowed to submit the choice.
        Vector2? point = null;
        string backend = "";
        for (int attempt = 0; attempt < 16 && point is null; attempt++)
        {
            var layout = EmueraContent.instance.CaptureLegacyDisplayObservation("");
            var generation = MinorShift.Emuera.GlobalStatic.Console.LastButtonGeneration;
            var hit = layout.Hits.LastOrDefault(h => h.Matched && h.Value == "10" &&
                h.Generation == generation && h.Probe.Point.X >= 0 && h.Probe.Point.Y >= 0 &&
                h.Probe.Point.X < _native.Size.X && h.Probe.Point.Y < _native.Size.Y);
            if (hit is not null)
            {
                point = new Vector2(hit.Probe.Point.X, hit.Probe.Point.Y) + _native.GlobalPosition;
                backend = layout.EffectiveBackend;
            }
            else await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }
        AssertNative(point.HasValue, "The native Walk action did not produce a visible hit rectangle.");
        PushClick(point!.Value);
        var walked = await WaitFor(f => f.RequestId != frame.RequestId && f.InputType == "IntValue" &&
            f.Lines.LastOrDefault(line => line.StartsWith("NEXT_STATE:", StringComparison.Ordinal)) == "NEXT_STATE:20:访客🙂");
        AssertNative(walked.SessionId == frame.SessionId &&
            walked.Receipt is { RequestId: var usedRequest, Outcome: "handled" } &&
            usedRequest == frame.RequestId, "Native click did not consume the displayed choice in the existing VM.");
        PushClick(toggle.GetGlobalRect().GetCenter());
        AssertNative(toggle.HasFocus() && !_native.IsVisibleInTree() && _modern.IsVisibleInTree(),
            "Returning from the mouse-operated native surface lost modern focus.");
        var restored = await Act(walked, "40", "NEXT_LOADED:10:访客🙂");
        GD.Print($"ERATW_INLINE_POINTER:PASS route=godot_scene_tree backend={backend} embeddedWidth=720 receipt=one");
        return restored;
    }

    private async Task AssertBackdropAsync(NativeFrame frame, Color? expected)
    {
        if (!OS.GetCmdlineUserArgs().Any(a => a.StartsWith("--next-background-map="))) return;
        AssertNative(FindChild("SceneBackgroundImage", true, false) is TextureRect,
            "Configured background has no stage texture target.");
        var image = (TextureRect)FindChild("SceneBackgroundImage", true, false)!;
        await WaitForPresentationAsync(frame);
        var timeout = System.Diagnostics.Stopwatch.StartNew();
        do
        {
            if (expected is null && image.Texture is null) return;
            if (expected is not null && image.Texture is { } texture && !texture.GetSize().IsEqualApprox(Vector2.Zero))
            {
                using var pixels = texture.GetImage();
                if (pixels is not null && pixels.GetPixel(0, 0).IsEqualApprox(expected.Value)) return;
            }
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        } while (timeout.Elapsed.TotalSeconds < 4);
        throw new InvalidOperationException("Stage background did not match the current native observation.");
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
        await TabTo("PaletteAccentInput");
        await Keypress(Key.Numbersign, unicode: '#');
        AssertNative(edit.Text == "#" && save.Disabled && apply.Disabled,
            "Incomplete hex was not entered through the actual field or left an action enabled.");
        await TabTo("PaletteAccentReset");
        await TabTo("PaletteFontSans");
        await TabTo("PaletteFontSerif");
        await TabTo("PaletteCancel");
        await TabTo("PaletteFontSerif", backwards: true);
        await TabTo("PaletteCancel");
        await TabTo("PalettePaper");
        await TabTo("PaletteNight");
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
                await Press(opener); await Press(night); EnterAccent("#222F3D"); await Press(serif); await Press(cancel);
                AssertNative(Before() is null, "Cancel wrote a preference.");
                await Press(opener); await Press(night); EnterAccent("#222F3D"); await Press(serif); await Press(apply);
                AssertNative(Before() is null && Rail() == new Color("#222F3D"),
                    "Session Apply wrote a durable preference or did not apply night.");
                await Press(opener);
                EnterAccent("#222");
                AssertNative(save!.Disabled && Before() is null, "Invalid draft became a durable preference.");
                EnterAccent("#222F3D");
                AssertNative(!save.Disabled, "Valid accent and requested serif cannot be saved together.");
                await Press(save);
                AssertNative(Before()?.Contains("#222F3D", StringComparison.Ordinal) == true &&
                    opener.HasFocus(), "Explicit save did not publish the complete default and return focus.");
                break;
            case "read":
                AssertNative(prior?.Contains("blue-hour", StringComparison.Ordinal) == true &&
                    Rail() == new Color("#222F3D"), "Fresh process did not restore the saved default.");
                AssertNative(ReferenceEquals(_serifTypeface.Font, _transcript.GetThemeFont("normal_font")) &&
                    swatch.Color.IsEqualApprox(new Color("#222F3D")) &&
                    _actionHeading.GetThemeColor("font_color") == BlueHour.Accent &&
                    ((StyleBoxFlat)opener.GetThemeStylebox("focus")).BorderColor == BlueHour.Accent,
                    "Restart lost custom appearance or let a low-contrast color reach text/focus.");
                await Press(opener);
                AssertNative(serif.ButtonPressed && edit.Text == "#222F3D" &&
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
                AssertNative(sans.ButtonPressed && edit.Text == "" && Before() == prior,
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
        AssertNative(swatch.Color.IsEqualApprox(new Color("#F3EDE0")) && ResolvedText() == baseText &&
            ResolvedFocus() == baseFocus && hint.Text.Contains("对比不足", StringComparison.Ordinal) &&
            !apply.Disabled && save.Disabled == (_appearancePath is null), "Low contrast was hidden or reached the text/focus role.");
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

    private async Task SelfTestAsync()
    {
        try
        {
            const string prefix = "--expected-welcome=";
            string welcome = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(prefix))?[prefix.Length..]
                ?? "NEXT_READY";
            var frame = await WaitFor(f => f.InputType == "IntValue" && Transcript(f).Contains(welcome));
            await AssertBackdropAsync(frame, new Color("#c0382c"));
            await WaitForPresentationAsync(frame);
            await TestAppearancePersistenceAsync(frame);
            await TestThemePreviewAsync(frame);
            await TestAppearanceKeyboardAsync(frame);
            await TestAccentPreviewAsync(frame);
            await TestReadingFontAsync(frame);
            await TestShortReadingViewportAsync(frame);
            while (!ReferenceEquals(_stream, NextBridge.Journal))
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            frame = await TestJournalAndRestartAsync(frame, welcome);
            AssertNative(Transcript(frame).Contains("NEXT_LEGACY_SEMANTICS_OK"), "Legacy semantics fixture did not execute.");
            AssertNative(Transcript(frame).Contains("NEXT_RESOURCE_SEMANTICS_OK"), "Resource fixture did not execute.");
            AssertNative(MinorShift.Emuera.Content.AppContents.GetSprite("NEXT_ANIMATION") is
                MinorShift.Emuera.Content.SpriteAnime { totaltime: 40 },
                "Duplicate animation frames polluted the retained first resource.");
            AssertNative(frame.World is not null && frame.World.Values.Any(v => v.Key == "master" && v.Available),
                "Native world observation missing at safe point.");
            frame = await Act(frame, "80", "NEXT_REFRESH");
            AssertNative(_modern.FindChild("SceneStage", true, false) is Control,
                "Reading-first scene stage missing.");
            AssertNative(_modern.FindChild("ReadingRail", true, false) is Control,
                "Reading-first rail missing.");
            await WaitForPresentationAsync(frame);
            var choiceButton = _choiceButtons[0];
            AssertNative(choiceButton.Visible && !choiceButton.Disabled, "Current action is not available.");
            choiceButton.GrabFocus();
            var wide = new Vector2I(1280, 720);
            var narrow = new Vector2I(720, 600);
            await ResizeReadingFixtureAsync(wide);
            AssertNative(!_sceneLayout.Vertical && _readingRail.Position.X > _sceneStage.Position.X,
                "Wide scene did not place the reading rail beside the stage.");
            await ResizeReadingFixtureAsync(narrow);
            SetReadingType(LargeType);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(_sceneLayout.Vertical && _readingRail.Position.Y >= _sceneStage.Size.Y - 1 &&
                _readingRail.Size.X <= 721, "Narrow scene was scaled instead of laid out under the stage.");
            AssertNative(_transcript.GetThemeFontSize("normal_font_size") == LargeType &&
                _choiceLabels[0].Text.EndsWith("再看看对岸的灯。", StringComparison.Ordinal) &&
                _choiceLabels[0].GetLineCount() > 1 && choiceButton.Size.Y >= 60, "Large Chinese choice was not kept at full length and given room to wrap.");
            AssertNative(choiceButton.HasFocus() && NextBridge.Latest?.SessionId == frame.SessionId,
                "Reflow or type change lost focus or restarted the VM.");
            SetReadingType(NormalType);
            await ResizeReadingFixtureAsync(wide);
            AssertNative(choiceButton.HasFocus(), "Returning to wide layout lost the choice focus.");

            var redisplay = NextBridge.Latest!;
            choiceButton.EmitSignal(BaseButton.SignalName.ButtonDown);
            await ToSignal(GetTree().CreateTimer(.4), SceneTreeTimer.SignalName.Timeout);
            var recentRequest = NextBridge.Latest!.RequestId;
            frame = await WaitFor(f => f.RequestId != recentRequest && f.FunctionName == "NEXT_REFRESH_MENU");
            AssertNative(frame.DecisionId == redisplay.DecisionId, "Display-only refresh changed choice meaning.");
            AssertNative(!NextBridge.Submit(redisplay.SessionId, redisplay.RequestId, redisplay.Revision, "81"),
                "An expired raw request was accepted.");
            // Dispatch on the actual on-screen button, without a retry or a raw fallback.
            choiceButton.EmitSignal(BaseButton.SignalName.Pressed);
            frame = await WaitFor(f => f.FunctionName == "NEXT_MENU" && Transcript(f).Contains("NEXT_REFRESH_DONE"));
            AssertNative(!NextBridge.Choose(redisplay.DecisionId!, "81"), "Consumed choice context was reused.");
            await WaitForPresentationAsync(frame);
            choiceButton.EmitSignal(BaseButton.SignalName.ButtonDown);
            var nextMenu = await Act(frame, "10", "NEXT_STATE:10:");
            await WaitForPresentationAsync(nextMenu);
            choiceButton.EmitSignal(BaseButton.SignalName.Pressed);
            await ToSignal(GetTree().CreateTimer(.12), SceneTreeTimer.SignalName.Timeout);
            AssertNative(NextBridge.Latest?.DecisionId == nextMenu.DecisionId,
                "A released press was retargeted to a different, newer decision.");
            GD.Print("ERATW_READING_SCENE:PASS wide=1280 narrow=720 largeType=23 sameVM=true stableFocus=true guardedChoice=true");
            // Reload the fixture so the existing checks retain their independent initial state.
            AssertNative(await RestartAsync(), "Reading-scene fixture restart failed.");
            frame = await WaitFor(f => f.InputType == "IntValue" && Transcript(f).Contains(welcome) &&
                f.SessionId != nextMenu.SessionId);
            var initial = frame;
            await AssertBackdropAsync(frame, new Color("#c0382c"));
            var lateA = _backdropProfile is { } profile
                ? ReadBackdrop(new BackdropJob(_backdropGeneration, System.IO.Path.Combine(profile.Folder, "a.png")))
                : null;
            frame = await Act(frame, "10", "NEXT_STATE:10:");
            await AssertBackdropAsync(frame, new Color("#245ca0"));
            if (lateA is not null)
            {
                AssertNative(lateA.Bytes is not null, "Stale result test has no actual A pixels.");
                var current = _localBackdrop.Texture;
                ApplyBackdropResult(lateA);
                AssertNative(ReferenceEquals(current, _localBackdrop.Texture), "Late A replaced current B.");
            }
            AssertNative(!NextBridge.Submit(initial.SessionId, initial.RequestId, initial.Revision, "10"),
                "Stale request accepted after the interpreter advanced.");
            var beforeInvalid = frame;
            var revision = frame.Revision;
            AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, frame.Revision, "not-integer"), "Not queued.");
            frame = await WaitFor(f => f.Revision > revision);
            AssertNative(frame.RequestId == beforeInvalid.RequestId && frame.InputType == "IntValue", "Invalid input advanced.");
            AssertNative(!NextBridge.Submit(beforeInvalid.SessionId, beforeInvalid.RequestId, beforeInvalid.Revision, "10"),
                "Stale revision of the same request was accepted.");
            AssertNative(frame.Receipt is { Outcome: "handled" } && frame.Receipt.Revision == beforeInvalid.Revision,
                "Native consumption receipt is missing.");
            frame = await Act(frame, "20", "NEXT_NAME");
            AssertNative(frame.InputType == "StrValue", "INPUTS is not a string wait.");
            frame = await Act(frame, "访客🙂", "NEXT_NAMED:访客🙂");
            frame = await Act(frame, "30", "NEXT_SAVED:");
            frame = await Act(frame, "10", "NEXT_STATE:20:");
            await AssertBackdropAsync(frame, null);
            if (lateA is not null)
            {
                ApplyBackdropResult(lateA);
                AssertNative(_localBackdrop.Texture is null && _backdropNotice.Text.Contains("未配置", StringComparison.Ordinal),
                    "A stale read replaced the unmapped fallback.");
                frame = await Act(frame, "10", "NEXT_STATE:30:");
                await AssertBackdropAsync(frame, null);
                var timeout = System.Diagnostics.Stopwatch.StartNew();
                while (!_backdropNotice.Text.Contains("缺失", StringComparison.Ordinal) && timeout.Elapsed.TotalSeconds < 4)
                    await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(_backdropNotice.Text.Contains("缺失", StringComparison.Ordinal) &&
                    _localBackdrop.Texture is null && frame.SessionId == initial.SessionId,
                    "Missing file did not leave usable same-session fallback.");
                GD.Print("ERATW_LOCAL_BACKDROP:PASS twoImages=true staleIgnored=true unmappedFallback=true missingFallback=true");
            }
            frame = await Act(frame, "40", "NEXT_LOADED:10:访客🙂");
            AssertNative(Transcript(frame).Contains("NEXT_STATE:10:访客🙂"), "Native saved world was not restored.");
            frame = await Act(frame, "50", "NEXT_TIMEOUT");
            frame = await WaitFor(f => Transcript(f).Contains("NEXT_TIMED:99") && f.InputType == "IntValue");
            frame = await TestInlineNativeAsync(frame);
            frame = await TestAutomaticNativeAsync(frame);
            frame = await TestNativePointerAsync(frame);
            SetLegacy(true);
            AssertNative(_native.Visible && !_modern.Visible, "Native fallback did not retain its surface.");
            SetLegacy(false);
            AssertNative(_modern.Visible && !_native.Visible, "Return to modern projection failed.");
            AssertNative(NextBridge.Submit(frame.SessionId, frame.RequestId, frame.Revision, "90"), "Final command not queued.");
            var finished = await WaitFor(f => Transcript(f).Contains("NEXT_FINISHED:10:访客🙂"));
            await WaitForPresentationAsync(finished);
            var timings = _projectionSamples.OrderBy(x => x).ToArray();
            AssertNative(timings.Length > 0, "No actual UI consumption was measured.");
            GD.Print("ERATW_NATIVE_SMOKE:PASS " + JsonSerializer.Serialize(new
            {
                elapsedMs = _elapsed.Elapsed.TotalMilliseconds, renderedFrames = _renderedFrames,
                maximumProjectionMs = _maximumProjectionMs,
                maximumWorkerReadMs = Math.Max(_maximumReadMs, _reader?.MaximumReadMs ?? 0),
                maximumApplyMs = _maximumApplyMs, maximumRenderMs = _maximumRenderMs,
                projectionSampleCount = timings.Length,
                projectionP50Ms = timings[timings.Length / 2],
                projectionP95Ms = timings[(int)Math.Ceiling(timings.Length * .95) - 1],
                projectionP99Ms = timings[(int)Math.Ceiling(timings.Length * .99) - 1],
                expectedWelcome = welcome,
                scope = "real pinned gEmuera, native save/load/timers, ordered journal, history and native restart"
            }));
            await CloseAsync(0);
        }
        catch (Exception error)
        {
            GD.PushError("ERATW_NATIVE_SMOKE:FAIL " + error);
            await CloseAsync(1);
        }
    }
}
