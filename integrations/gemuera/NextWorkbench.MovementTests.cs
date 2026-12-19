#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private Button W1Button(string name) => FindChild(name, true, false) as Button
        ?? throw new InvalidOperationException("Missing W1 workbench control: " + name);

    private void PressW1Button(Button button)
    {
        AssertNative(button.IsVisibleInTree() && !button.Disabled, button.Name + " is not available.");
        button.GrabFocus();
        foreach (var down in new[] { true, false })
            GetWindow().PushInput(new InputEventKey { Keycode = Key.Enter, Pressed = down }, true);
    }

    private static string? W1CaptureDirectory()
    {
        const string prefix = "--next-w1-capture-dir=";
        return OS.GetCmdlineUserArgs().FirstOrDefault(arg => arg.StartsWith(prefix, StringComparison.Ordinal))
            ?[prefix.Length..];
    }

    private async Task CaptureW1SurfaceAsync(string? directory, string scene, Control anchor,
        ScrollContainer? scrolling = null)
    {
        if (directory is null) return;

        // Cases use the original W1 runner, never an arbitrary live game.
        var savedSize = GetWindow().Size;
        int savedScroll = scrolling?.ScrollVertical ?? 0;
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            if (scrolling is not null)
            {
                scrolling.EnsureControlVisible(anchor);
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            }
            await ToSignal(RenderingServer.Singleton, RenderingServer.SignalName.FramePostDraw);
            var viewport = GetViewportRect();
            AssertNative(GetWindow().Size == size && viewport.Size == new Vector2(size.X, size.Y) &&
                anchor.IsVisibleInTree() && viewport.Grow(1).Encloses(anchor.GetGlobalRect()),
                $"Capture {scene}: runtime window, viewport, or expected visible control did not match {size}.");
            using var image = GetViewport().GetTexture()?.GetImage();
            if (image is null || image.IsEmpty() || image.GetSize() != size)
                throw new InvalidOperationException($"Capture {scene}: rendered viewport did not return raw pixels at {size}.");
            byte[] png = image.SavePngToBuffer();
            if (png.Length == 0) throw new IOException("Godot did not encode the rendered viewport.");
            string name = $"{scene}-{size.X}x{size.Y}.png";
            using var output = new FileStream(Path.Combine(directory, name), FileMode.CreateNew, System.IO.FileAccess.Write);
            output.Write(png);
            GD.Print($"ERATW_W1_CAPTURE:PASS file={name} root={GetWindow().Size} viewport={viewport.Size} driver={DisplayServer.GetName()}");
        }
        GetWindow().Size = savedSize;
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        if (scrolling is not null) scrolling.ScrollVertical = savedScroll;
    }

    private static bool W1ObservedBackdrop => OS.GetCmdlineUserArgs().Contains("--next-w1-observed-backdrops");

    private async Task<Texture2D?> RequireW1BackdropAsync(NativeFrame frame, int width)
    {
        if (!W1ObservedBackdrop) return null;
        var deadline = System.Diagnostics.Stopwatch.StartNew();
        while (_localBackdrop.Texture?.GetWidth() != width && deadline.Elapsed.TotalSeconds < 3)
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_localBackdrop.Texture?.GetWidth() == width && !_fallbackBackdrop.Visible &&
            _shown?.RequestId == frame.RequestId && NextBridge.Latest?.RequestId == frame.RequestId &&
            _shown.SessionId == frame.SessionId, "Actual W1 place did not load its original backdrop without consuming input.");
        return _localBackdrop.Texture;
    }

    private async Task TestW1ArrivalRevealAsync(NativeFrame frame, Texture2D? art)
    {
        if (art is null) return;
        var atlas = FindChild("AtlasSceneImage", true, false) as TextureRect;
        var people = FindChild("PeopleSceneImage", true, false) as TextureRect;
        float opacity = _localBackdrop.SelfModulate.A;
        AssertNative(opacity > 0 && opacity < 1 && !_fallbackBackdrop.Visible &&
            ReferenceEquals(_localBackdrop.Texture, art) && ReferenceEquals(atlas?.Texture, art) &&
            ReferenceEquals(people?.Texture, art) && Mathf.IsEqualApprox(atlas!.SelfModulate.A, opacity) &&
            Mathf.IsEqualApprox(people!.SelfModulate.A, opacity),
            $"The actual destination did not reveal one verified texture across three surfaces (alpha {opacity}).");
        var limit = System.Diagnostics.Stopwatch.StartNew();
        while (_localBackdrop.SelfModulate.A < 1 && limit.Elapsed.TotalSeconds < 2)
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_localBackdrop.SelfModulate.A == 1 && atlas!.SelfModulate.A == 1 &&
            people!.SelfModulate.A == 1 && NextBridge.Latest?.RequestId == frame.RequestId &&
            NextBridge.Latest?.Receipt == frame.Receipt && _stageTitle.Text == "Riverside",
            "The reveal did not settle, or delayed the native position or input.");
        GD.Print("ERATW_W1_BACKDROP_REVEAL:PASS sameTexture=true surfaces=3 sameInput=true");
    }

    private void RequireW1SharedBackdrop(string node, Texture2D? expected)
    {
        if (!W1ObservedBackdrop) return;
        var art = FindChild(node, true, false) as TextureRect;
        AssertNative(expected is not null && art is not null &&
            art.IsVisibleInTree() && ReferenceEquals(art.Texture, expected),
            node + " did not keep the same observed texture object as reading.");
    }

    private static bool W1OriginalPortrait => OS.GetCmdlineUserArgs().Contains("--next-w1-original-portrait");

    private void RequireW1Portrait(bool inspected, NativeFrame frame)
    {
        var stage = _worldRoster!.FindChild("PortraitStage", true, false) as NextPortraitStage;
        var context = _worldRoster.FindChild("PeopleInspectionContext", true, false) as Label;
        bool shown = inspected && W1OriginalPortrait;
        AssertNative(stage is not null && stage.IsVisibleInTree() == shown &&
            (!shown || (stage.CompositionBounds == new Rect2(0, -12, 296, 495) &&
                stage.MouseFilter == MouseFilterEnum.Ignore &&
                context?.Text.Contains("原创立绘样例", StringComparison.Ordinal) == true)) &&
            NextBridge.Latest?.SessionId == frame.SessionId && NextBridge.Latest.RequestId == frame.RequestId,
            "Original W1 portrait must belong only to the visibly inspected fixture person without consuming input.");
    }

    private async Task TestW1PortraitLayoutAsync(NativeFrame frame)
    {
        if (!W1OriginalPortrait) return;
        var stage = (Control)_worldRoster!.FindChild("PortraitStage", true, false)!;
        var art = (Control)_worldRoster.FindChild("PeopleSceneImage", true, false)!;
        var dossier = (Control)_worldRoster.FindChild("PeopleDossier", true, false)!;
        var before = GetWindow().Size;
        foreach (var (size, compact) in new[] { (new Vector2I(1280,720), false), (new Vector2I(720,600), true) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            int oldScroll = _worldScroll.ScrollVertical;
            _worldScroll.EnsureControlVisible(stage);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var scene = art.GetGlobalRect();
            var facts = dossier.GetGlobalRect();
            AssertNative(GetWindow().Size == size && scene.Grow(1).Encloses(stage.GetGlobalRect()) &&
                GetViewportRect().Grow(1).Encloses(stage.GetGlobalRect()) &&
                scene.Size.Y >= (compact ? 180 : 290) &&
                (compact ? scene.End.Y <= facts.Position.Y : scene.End.X <= facts.Position.X),
                $"Original portrait layout compromised the visible character stage at {size}.");
            RequireW1Portrait(true, frame);
            _worldScroll.ScrollVertical = oldScroll;
        }
        GetWindow().Size = before;
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
    }

    private static bool W1BufferedPersonOutput =>
        OS.GetCmdlineUserArgs().Contains("--next-w1-buffered-person-output");

    private void RequireW1UnattributedPersonOutput(NativeFrame frame)
    {
        string look = W1BufferedPersonOutput ? "Original visitor appearance evidence." :
            "The gardener wears a plain coat and carries a watering can.";
        string equipment = W1BufferedPersonOutput ? "Original visitor equipment evidence." : "Equipment: plain coat.";
        AssertNative(_transcript.Text.Contains(look, StringComparison.Ordinal) &&
            _transcript.Text.Contains(equipment, StringComparison.Ordinal),
            "Unbound person output did not remain available as native text.");
        AssertNative(FindChild("ObservedPersonAppearance", true, false) is not Control { Visible: true } &&
            FindChild("EquipmentObservationToggle", true, false) is not Control { Visible: true } &&
            NextBridge.Latest is { } live && live.SessionId == frame.SessionId && live.RequestId == frame.RequestId &&
            live.Receipt == frame.Receipt,
            "Unverified native lines were assigned to a modern person card or the original wait changed.");
    }

    private async Task TestW1NativeMenuScopeAsync(NativeFrame frame, string inspectedId)
    {
        var original = W1Button("WorldOriginal");
        PressW1Button(original);
        AssertNative(_native.HasFocus(), "The original menu no longer takes native focus.");
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(original.HasFocus() && _worldRoster?.InspectedId == inspectedId &&
            NextBridge.Latest?.RequestId == frame.RequestId && NextBridge.Latest?.Receipt == frame.Receipt,
            "The original menu lost the same-wait people toolbar entry.");
        var old = GetWindow().Size;
        GetWindow().Size = new Vector2I(720, 600);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var toggle = W1Button("OtherNativeOptions");
        PressW1Button(toggle);
        var scope = FindChild("OtherNativeOptionScope", true, false) as Label;
        AssertNative(scope?.IsVisibleInTree() == true && scope.Text.Contains("当前原生菜单", StringComparison.Ordinal) &&
            scope.Text.Contains("查看人物不会切换互动目标", StringComparison.Ordinal) &&
            _worldRoster?.InspectedId == inspectedId &&
            NextBridge.Latest is { } live && live.SessionId == frame.SessionId && live.RequestId == frame.RequestId &&
            live.Receipt == frame.Receipt && live.Region?.People.Single(p => p.IsTarget).Name == "Gardener",
            "At 720x600 the menu must name its scope while Visitor is inspected and Gardener remains the target.");
        PressW1Button(toggle);
        GetWindow().Size = old;
        GD.Print("ERATW_W1_NATIVE_OPTION_SCOPE:PASS viewedNotTarget=true narrow=true noCommit=true");
    }

    private async Task TestW1OtherNativeOptionsAsync(NativeFrame frame, string? capture)
    {
        var toggle = W1Button("OtherNativeOptions");
        var list = FindChild("OtherNativeOptionsList", true, false) as VBoxContainer;
        AssertNative(list is not null && !list.IsVisibleInTree(), "Original actions need a closed, keyboard-browsable tray.");
        var entrySize = GetWindow().Size;
        GetWindow().Size = new Vector2I(720, 600);
        _worldScroll.ScrollVertical = 0;
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_worldScroll.GetGlobalRect().Grow(1).Encloses(toggle.GetGlobalRect()),
            "The original menu preview entry was below the visible narrow people view.");
        PressW1Button(toggle);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var firstOption = list!.GetChildren().OfType<Button>().First();
        var visible = _worldScroll.GetGlobalRect().Grow(1);
        var art = (Control)_worldRoster!.FindChild("PeopleSceneImage", true, false)!;
        var open = W1Button("OpenObservedNativeOptions");
        float firstY = firstOption.GetGlobalRect().Position.Y, firstBottom = firstOption.GetGlobalRect().End.Y;
        AssertNative(_worldScroll.ScrollVertical == 0 && visible.Encloses(firstOption.GetGlobalRect()) &&
            visible.Encloses(open.GetGlobalRect()) && toggle.HasFocus() && !art.IsVisibleInTree() &&
            _departureStatus.IsVisibleInTree() && GetViewportRect().Encloses(_departureStatus.GetGlobalRect()) &&
            _departureStatus.Text.Contains("正在查看：", StringComparison.Ordinal) &&
            _departureStatus.Text.Contains("当前互动目标：", StringComparison.Ordinal) &&
            NextBridge.Latest?.SessionId == frame.SessionId && NextBridge.Latest?.RequestId == frame.RequestId &&
            NextBridge.Latest?.DecisionId == frame.DecisionId && NextBridge.Latest?.Receipt == frame.Receipt,
            $"W1_COMPACT_ACTION_FIRST_VIEW: first option {firstOption.GetGlobalRect()}, viewport {visible}, scroll {_worldScroll.ScrollVertical}.");
        foreach (var down in new[] { true, false })
            GetWindow().PushInput(new InputEventKey { Keycode = Key.Tab, Pressed = down }, true);
        AssertNative(open.HasFocus(), "Tab from the compact disclosure must reach the original-menu action.");
        foreach (var down in new[] { true, false })
            GetWindow().PushInput(new InputEventKey { Keycode = Key.Escape, Pressed = down }, true);
        AssertNative(toggle.HasFocus() && art.IsVisibleInTree() && !list.IsVisibleInTree() &&
            NextBridge.Latest?.DecisionId == frame.DecisionId && NextBridge.Latest?.Receipt == frame.Receipt,
            "Closing the compact actions must restore the art and focus without input.");
        GD.Print($"ERATW_W1_COMPACT_ACTION_FIRST_VIEW:PASS unscrolled=true firstAction=true identity=true focus=true artRestored=true sameWait=true firstTop={firstY} firstBottom={firstBottom}");
        GetWindow().Size = entrySize;
        var inspected = _worldRoster?.InspectedId;
        PressW1Button(toggle);
        var rows = list!.GetChildren().OfType<Button>().ToArray();
        var save = rows.SingleOrDefault(row => row.Text.StartsWith("Save  ·  ", StringComparison.Ordinal));
        var load = rows.SingleOrDefault(row => row.Text.StartsWith("Load  ·  ", StringComparison.Ordinal));
        AssertNative(list.IsVisibleInTree() && save is not null && load is not null &&
            !rows.Any(row => row.Text.StartsWith("Talk  ·  ", StringComparison.Ordinal)) &&
            NextBridge.Latest?.RequestId == frame.RequestId && NextBridge.Latest?.Receipt == frame.Receipt,
            "The action tray did not retain the exact observed options and same native wait.");
        PressW1Button(save!);
        var detail = FindChild("OtherNativeOptionDetail", true, false) as Label;
        AssertNative(save!.ButtonPressed && !load!.ButtonPressed && detail is not null &&
            detail.Text.Contains("Save", StringComparison.Ordinal) &&
            detail.Text.Contains("尚未确认", StringComparison.Ordinal),
            "Original Save preview did not show its actual unconfirmed state.");
        PressW1Button(load!);
        PresentOtherNativeOptions(); // Repaint the same real VM wait without submitting.
        AssertNative(!save.ButtonPressed && load!.ButtonPressed && load.HasFocus() &&
            detail!.Text.Contains("Load", StringComparison.Ordinal) &&
            NextBridge.Latest?.RequestId == frame.RequestId && NextBridge.Latest?.Receipt == frame.Receipt,
            "Repainting the same wait lost focus or inspecting Load submitted native input.");
        var originalSize = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(load!.HasFocus() && load.ButtonPressed && load.Size.X <= _worldShell.Size.X &&
                NextBridge.Latest?.RequestId == frame.RequestId,
                "Resizing the action tray lost selection, focus, or the native wait.");
        }
        GetWindow().Size = originalSize;
        using var escapeDown = new InputEventKey { Keycode = Key.Escape, Pressed = true };
        using var escapeUp = new InputEventKey { Keycode = Key.Escape, Pressed = false };
        GetWindow().PushInput(escapeDown, true);
        GetWindow().PushInput(escapeUp, true);
        AssertNative(_worldPage == WorldPage.People && _worldRoster?.InspectedId == inspected &&
            !list.IsVisibleInTree() && !toggle.ButtonPressed && toggle.HasFocus() &&
            !load!.ButtonPressed && NextBridge.Latest?.RequestId == frame.RequestId &&
            NextBridge.Latest?.Receipt == frame.Receipt,
            "Escape from the original menu preview did not close only the tray and restore the disclosure focus.");
        PressW1Button(toggle);
        PressW1Button(load);
        await CaptureW1SurfaceAsync(capture, "options", load, _worldScroll);
        PressW1Button(W1Button("OpenObservedNativeOptions"));
        AssertNative(_native.IsVisibleInTree() && _native.HasFocus() &&
            NextBridge.Latest?.SessionId == frame.SessionId && NextBridge.Latest?.RequestId == frame.RequestId &&
            NextBridge.Latest?.Receipt == frame.Receipt,
            "Opening the original choices must not send a command.");
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(_worldPage == WorldPage.People && toggle.HasFocus() &&
            _confirmConversation.IsVisibleInTree() && !list.IsVisibleInTree() &&
            NextBridge.Latest?.RequestId == frame.RequestId &&
            NextBridge.Latest?.DecisionId == frame.DecisionId && NextBridge.Latest?.Receipt == frame.Receipt,
            "Native options did not return to the same inspected person without an input.");
        PressW1Button(toggle);
        AssertNative(!list!.GetChildren().OfType<Button>().Any(r => r.ButtonPressed),
            "An inspected action reappeared after handing control to the original menu.");
        PressW1Button(toggle);
        GD.Print("ERATW_W1_NATIVE_OPTIONS:PASS explicitLabels=true previewRows=true focusStable=true sameWait=true focusReturned=true noCommit=true entryInView=true escapeScoped=true");
    }

    private static bool W1DenseAtlas => OS.GetCmdlineUserArgs().Contains("--next-w1-dense-atlas");

    private async Task TestW1CrowdedAtlasAsync(NativeFrame map, Button river)
    {
        var reed = W1Button("Map_0_23");
        var zoom = W1Button("AtlasFocus");
        GetWindow().Size = new Vector2I(720, 600);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(river.GetGlobalRect().Intersects(reed.GetGlobalRect()) &&
            !river.IsVisibleInTree() && !reed.IsVisibleInTree() &&
            river.FocusMode == Control.FocusModeEnum.None && reed.FocusMode == Control.FocusModeEnum.None,
            "Different native exits became overlapping hit targets in the overview.");
        var reedChoice = map.Region!.Candidates.Single(c => c.Kind == "exit" && c.Value == "23");
        var reedRow = W1Button($"List_native_{reedChoice.ChoiceIndex}");
        reedRow.GrabFocus();
        AssertNative(reedRow.HasFocus() && !reedRow.Disabled,
            "Crowded atlas exits became inaccessible through the actual candidate list.");
        PressW1Button(zoom);
        for (int i = 0; i < 2; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(river.IsVisibleInTree() && reed.IsVisibleInTree() &&
            !river.GetGlobalRect().Intersects(reed.GetGlobalRect()),
            "The actual cell centers did not recover separate hit targets in the nearby view.");
        PressW1Button(zoom);
        AssertNative(!river.IsVisibleInTree() && !reed.IsVisibleInTree() && reedRow.IsVisibleInTree() &&
            NextBridge.Latest?.DecisionId == map.DecisionId && NextBridge.Latest?.Receipt == map.Receipt &&
            !_depart.IsVisibleInTree(), "A crowded zoom round trip selected or submitted an exit.");
        GD.Print("ERATW_W1_ATLAS_CROWD:PASS nativeAdjacent=true listFocus=true zoomRestores=true noCommit=true");
    }

    private async Task TestW1SelectedLandmarkAsync(NativeFrame frame, Control chart, Control current, Button marker)
    {
        var label = FindChild("SelectedAtlasLandmark", true, false) as Label;
        AssertNative(label is not null, "No selected landmark annotation on original map.");
        var bubble = (Control)label!.GetParent();
        var originalSize = GetWindow().Size;
        bool dense = W1DenseAtlas;
        var zoom = W1Button("AtlasFocus");
        if (dense)
        {
            AssertNative(!bubble.IsVisibleInTree() && !marker.IsVisibleInTree() && _depart.IsVisibleInTree(),
                "A crowded landmark annotation covered the original chart.");
            PressW1Button(zoom);
        }
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var box = bubble.GetGlobalRect();
            AssertNative(bubble.IsVisibleInTree() && label.Text == "Riverside" &&
                chart.GetGlobalRect().Encloses(box) && !marker.GetGlobalRect().Intersects(box) &&
                !current.GetGlobalRect().Intersects(box) && bubble.MouseFilter == MouseFilterEnum.Ignore &&
                AccentContrast(label.GetThemeColor("font_color"),
                    ((StyleBoxFlat)bubble.GetThemeStylebox("panel")).BgColor) >= 4.5 &&
                !chart.GetChildren().OfType<Button>().Any(button => button.IsVisibleInTree() &&
                    button.GetGlobalRect().Intersects(box)) &&
                NextBridge.Latest?.SessionId == frame.SessionId &&
                NextBridge.Latest?.DecisionId == frame.DecisionId && NextBridge.Latest?.Receipt == frame.Receipt &&
                _depart.IsVisibleInTree(),
                $"The selected observed place wasn't annotated safely at {size}.");
        }
        if (dense) PressW1Button(zoom);
        GetWindow().Size = originalSize;
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        GD.Print("ERATW_W1_ATLAS_LANDMARK:PASS observedName=true noOverlap=true twoSizes=true sameDecision=true");
    }

    private async Task TestW1AtlasFocusAsync(NativeFrame map, Control chart, Control current, Button exit)
    {
        var zoom = FindChild("AtlasFocus", true, false) as Button;
        AssertNative(zoom?.IsVisibleInTree() == true, "Observed map has no independent nearby view.");
        var far = W1Button("Map_0_99");
        bool cropped = false;
        var original = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var overview = current.GetGlobalRect();
            PressW1Button(zoom!);
            for (int i = 0; i < 2; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var live = NextBridge.Latest;
            var bounds = chart.GetGlobalRect();
            AssertNative(zoom!.ButtonPressed && !_depart.Disabled && _depart.IsVisibleInTree() &&
                live?.DecisionId == map.DecisionId && live.Region?.Current?.Room == 53 && live.Receipt == map.Receipt,
                "Atlas view changed the inspected route or submitted native input.");
            AssertNative(Math.Abs(current.GetGlobalRect().GetCenter().X - bounds.GetCenter().X) <= 2 &&
                current.GetGlobalRect().Position.DistanceTo(overview.Position) > 3 &&
                (!exit.IsVisibleInTree() || bounds.Encloses(exit.GetGlobalRect())),
                $"Nearby view did not center the real current cell or clipped a clickable exit at {size}.");
            cropped |= !far.IsVisibleInTree();
            AssertNative((exit.IsVisibleInTree() || exit.FocusMode == Control.FocusModeEnum.None) &&
                (far.IsVisibleInTree() || far.FocusMode == Control.FocusModeEnum.None),
                "A cropped map marker can steal keyboard focus from the usable list.");
            PressW1Button(zoom);
            for (int i = 0; i < 2; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(!zoom.ButtonPressed && exit.IsVisibleInTree() && exit.FocusMode != Control.FocusModeEnum.None &&
                far.IsVisibleInTree() && far.FocusMode != Control.FocusModeEnum.None &&
                current.GetGlobalRect().IsEqualApprox(overview) && _depart.IsVisibleInTree(),
                "Returning to overview did not restore the route marker and selected exit.");
        }
        GetWindow().Size = original;
        AssertNative(cropped, "The real far marker never left the cropped map.");
        GD.Print("ERATW_W1_ATLAS_FOCUS:PASS authoredCells=true decisionUnchanged=true exitSelectionPreserved=true offscreenNotFocusable=true");
    }

    private async Task TestW1AtlasBrowseReturnAsync(NativeFrame original, Button exit)
    {
        var priorSize = GetWindow().Size;
        GetWindow().Size = new Vector2I(720, 520);
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        PressW1Button(exit);
        var scrollbar = _worldScroll.GetVScrollBar();
        int dwell = Math.Min(64, (int)(scrollbar.MaxValue - scrollbar.Page));
        AssertNative(dwell > 16, $"Original compact route view did not need scrolling: {scrollbar.MaxValue}/{scrollbar.Page}.");
        _worldScroll.ScrollVertical = dwell;
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_worldScroll.ScrollVertical == dwell && _depart.IsVisibleInTree(),
            "The original route was not inspected at a distinct scroll position.");

        PressW1Button(W1Button("WorldPeople"));
        for (int i = 0; i < 3; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        PressW1Button(W1Button("WorldBack"));
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_worldPage == WorldPage.Atlas && _worldScroll.ScrollVertical == dwell &&
            _worldPeople.HasFocus() && !_depart.IsVisibleInTree() && _exitIntent is null &&
            NextBridge.Latest?.SessionId == original.SessionId && NextBridge.Latest?.DecisionId == original.DecisionId &&
            NextBridge.Latest?.Receipt == original.Receipt,
            $"Read-only people visit lost atlas scroll {dwell}→{_worldScroll.ScrollVertical} or revived an old departure.");

        PressW1Button(W1Button("WorldBack"));
        PressW1Button(W1Button("WorldOpen"));
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_worldScroll.ScrollVertical == 0 && !_depart.IsVisibleInTree(),
            "A new map visit from reading reused a temporary atlas scroll bookmark.");
        _worldScroll.ScrollVertical = dwell;
        PressW1Button(W1Button("WorldPeople"));
        GetWindow().Size = new Vector2I(720, 580);
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        PressW1Button(W1Button("WorldBack"));
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_worldScroll.ScrollVertical == 0 && !_depart.IsVisibleInTree() &&
            NextBridge.Latest?.DecisionId == original.DecisionId && NextBridge.Latest?.Receipt == original.Receipt,
            "A map with changed viewport dimensions used an outdated scroll bookmark.");
        GetWindow().Size = priorSize;
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        GD.Print("ERATW_W1_ATLAS_BROWSE_RETURN:PASS scroll=true focus=true sameDecision=true noInput=true noOldConfirm=true newEntryTop=true resizedTop=true");
    }

    private async Task TestW1LiveSceneRailAsync(NativeFrame pause, Texture2D? riverArt)
    {
        var band = FindChild("InlinePlaceStrip", true, false) as Control;
        var artwork = FindChild("InlinePlaceArtwork", true, false) as TextureRect;
        var title = FindChild("InlinePlaceTitle", true, false) as Label;
        AssertNative(band is not null && artwork is not null && title is not null,
            "The actual native dialogue wait has no reading-rail scene strip.");
        var old = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600), new Vector2I(720, 420), new Vector2I(920, 420) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            bool compact = size == new Vector2I(720, 600);
            bool showArtwork = (size.X == 1280 || compact) && riverArt is not null;
            AssertNative(band!.IsVisibleInTree() == showArtwork && _native.IsVisibleInTree() &&
                _native.HasFocus() && NextBridge.Latest?.RequestId == pause.RequestId &&
                NextBridge.Latest?.Receipt == pause.Receipt,
                $"The dialogue strip changed compact space or original input at {size}.");
            if (!showArtwork) continue;
            var rail = _readingRail.GetGlobalRect();
            var bounds = band.GetGlobalRect();
            var native = _native.GetGlobalRect();
            AssertNative(ReferenceEquals(artwork!.Texture, riverArt) && title!.Text == "Riverside" &&
                WorkbenchSurface.Contrast(title.GetThemeColor("font_color"), new Color("#182828")) >= 4.5 &&
                rail.Grow(1).Encloses(bounds) && !bounds.Intersects(native) && _transcript.Size.Y >= 100 &&
                artwork.MouseFilter == MouseFilterEnum.Ignore &&
                (!compact || (band.Size.Y <= 44 && band.GetGlobalRect().Encloses(title.GetGlobalRect()))),
                $"Dialogue did not retain bounded current art and readable text at {size}.");
            if (compact)
            {
                SetReadingType(LargeType);
                for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(!band.IsVisibleInTree() && _native.GetGlobalRect().IsEqualApprox(native) &&
                    _native.HasFocus() && NextBridge.Latest?.RequestId == pause.RequestId,
                    "Compact art did not release its space for larger story text.");
                SetReadingType(NormalType);
                for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(band.IsVisibleInTree() && _transcript.Size.Y >= 100,
                    "Normal text did not restore the compact scene band.");
            }
            band.Hide();
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(_native.GetGlobalRect().IsEqualApprox(native) && _native.HasFocus(),
                "Showing artwork changed the original input hit area.");
            band.Show();
        }
        GetWindow().Size = old;
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        GD.Print($"ERATW_W1_LIVE_SCENE:PASS artwork={riverArt is not null} compactAt600=true shortAndLargeFallback=true sameInput=true");
    }

    private async Task<NativeFrame> TestW1SpeakerStageAsync(NativeFrame firstWait)
    {
        var portrait = FindChild("InlineSpeakingPortrait", true, false) as NextPortraitStage;
        var old = GetWindow().Size;
        GetWindow().Size = new Vector2I(1280, 720);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(portrait?.IsVisibleInTree() != true, "The selected NO1 portrait stood in for a different speaker.");
        var paper = FindChild("DialoguePaper", true, false) as PanelContainer;
        var speakerSeal = FindChild("DialogueSpeakerSeal", true, false) as Label;
        AssertNative(paper is not null && paper.IsAncestorOf(_transcript) &&
            paper.GetThemeStylebox("panel") is StyleBoxFlat { BorderWidthTop: > 0, CornerRadiusTopLeft: > 0 } &&
            speakerSeal is { Visible: false },
            "W1_DIALOGUE_PAPER: visible dialogue needs a framed paper surface but no unproven speaker seal.");
        var originalNativeRect = _native.GetGlobalRect();
        var location = (Label)FindChild("InlinePlaceTitle", true, false)!;
        var caption = (Control)location.GetParent();
        var band = (Control)FindChild("InlinePlaceStrip", true, false)!;
        AssertNative(firstWait.Region?.People.Any(person => person.Number == 2) != true &&
            !_transcript.Text.Contains("〔角色发言 · "),
            "An offstage authored speaker was mislabeled with the current target's name.");
        _native.GrabFocus();
        PushEnter();
        var second = await WaitFor(f => f.SessionId == firstWait.SessionId && f.RequestId >= 0 &&
            f.RequestId != firstWait.RequestId && f.FunctionName == "COM300" && f.InputType == "EnterKey");
        await WaitForPresentationAsync(second);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(portrait?.IsVisibleInTree() == true && _transcript.Text.Contains("keep the lantern lit") &&
            _transcript.Size.Y >= 100 && _native.HasFocus() && NextBridge.Latest?.RequestId == second.RequestId &&
            !portrait!.GetGlobalRect().Intersects(_native.GetGlobalRect()) &&
            portrait.MouseFilter == MouseFilterEnum.Ignore, "The verified original speaker did not receive a safe, unobstructed stage.");
        AssertNative(_worldRoster?.FindChild("PortraitStage", true, false) is NextPortraitStage dossier &&
            portrait!.SharesLoadedOriginalWith(dossier) && NextBridge.Latest?.RequestId == second.RequestId,
            "W1_PORTRAIT_DUPLICATE_PACKAGE: dossier and speaking stage did not reuse verified frames.");
        GD.Print("ERATW_W1_PORTRAIT_SHARED:PASS onePackage=true sameWait=true");
        AssertNative(portrait!.Size.Y >= 164 && portrait.Size.X >= 160 && _transcript.Size.Y >= 150 &&
            _native.GetGlobalRect().IsEqualApprox(originalNativeRect) &&
            band.GetGlobalRect().Grow(1).Encloses(portrait.GetGlobalRect()) &&
            !portrait.GetGlobalRect().Intersects(caption.GetGlobalRect()),
            $"Wide speaker composition must prioritize the portrait without using the native hit area or transcript budget: {portrait.Size}, {_transcript.Size}.");
        AssertNative(speakerSeal!.IsVisibleInTree() && speakerSeal.Text == "Gardener" &&
            speakerSeal.MouseFilter == MouseFilterEnum.Ignore &&
            band.GetGlobalRect().Encloses(speakerSeal.GetGlobalRect()) &&
            !speakerSeal.GetGlobalRect().Intersects(portrait.GetGlobalRect()) &&
            !speakerSeal.GetGlobalRect().Intersects(caption.GetGlobalRect()),
            "W1_DIALOGUE_PAPER: verified name must appear independently of portrait, place and native region.");
        float widePortraitHeight = portrait.Size.Y;
        GetWindow().Size = new Vector2I(1440, 900);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(portrait.Size.Y > widePortraitHeight && portrait.Size.Y <= 250 &&
            _transcript.Size.Y >= 150 && !portrait.GetGlobalRect().Intersects(_native.GetGlobalRect()) &&
            !portrait.GetGlobalRect().Intersects(caption.GetGlobalRect()) && _native.HasFocus() &&
            NextBridge.Latest?.RequestId == second.RequestId && NextBridge.Latest?.Receipt == second.Receipt,
            "The roomy speaker composition did not grow within its safe layout or altered original input.");
        GetWindow().Size = new Vector2I(1280, 720);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        SetReadingType(LargeType);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(portrait.IsVisibleInTree() && portrait.Size.Y < widePortraitHeight &&
            _transcript.Size.Y >= 150 && _native.GetGlobalRect().IsEqualApprox(originalNativeRect) && _native.HasFocus(),
            "Enlarging text did not release stage space without altering the native hit area.");
        SetReadingType(NormalType);
        const string namedLine = "〔角色发言 · Gardener〕\nI will keep the lantern lit by the river.";
        AssertNative(_transcript.Text.Contains(namedLine) &&
            _transcript.Text.Split("〔角色发言 · ", StringSplitOptions.None).Length == 2,
            "A previous line acquired the current speaker name or the latest speaker was not named.");
        var roles = W1Button("LiveRoleToggle");
        PressW1Button(roles);
        AssertNative(!portrait!.IsVisibleInTree() && !speakerSeal.IsVisibleInTree() && !_transcript.Text.Contains("〔角色发言 · ") && NextBridge.Latest?.RequestId == second.RequestId,
            "Raw view retained the authored-stage portrait or changed the native wait.");
        PressW1Button(roles);
        AssertNative(portrait.IsVisibleInTree(), "Restoring the role view did not restore the exact portrait.");
        GetWindow().Size = new Vector2I(720, 600);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(!portrait.IsVisibleInTree() && !speakerSeal.IsVisibleInTree() && _transcript.Text.Contains(namedLine), "Compact view did not keep the exact name without the portrait.");
        GetWindow().Size = old;
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        GD.Print("ERATW_W1_SPEAKER_STAGE:PASS unmatchedHidden=true exactSpeaker=true compactFallback=true sameWait=true portraitBudget=true largeTypeSpace=true");
        return second;
    }

    private void TestW1ReducedMotion(NativeFrame frame)
    {
        if (!W1OriginalPortrait) return;
        var stage = (NextPortraitStage)_worldRoster!.FindChild("PortraitStage", true, false)!;
        var motion = W1Button("PaletteReduceMotion");
        AssertNative(stage.IsVisibleInTree() && stage.IsProcessing(), "The default original portrait did not animate.");
        PressW1Button(W1Button("PaletteOpen"));
        AssertNative(motion.IsVisibleInTree() && !motion.ButtonPressed, "The original portrait should animate by default.");
        PressW1Button(motion);
        AssertNative(motion.ButtonPressed && stage.IsVisibleInTree() && !stage.IsProcessing(),
            "Reduced motion preview did not keep the portrait on a still, non-processing frame.");
        PressW1Button(W1Button("PaletteCancel"));
        AssertNative(stage.IsProcessing(), "Cancel did not restore the previous motion preference.");
        PressW1Button(W1Button("PaletteOpen"));
        PressW1Button(motion);
        PressW1Button(W1Button("PaletteApply"));
        AssertNative(stage.IsVisibleInTree() && !stage.IsProcessing(), "Session Apply did not retain the still portrait.");
        PressW1Button(W1Button("PaletteOpen"));
        AssertNative(motion.ButtonPressed, "Reopening appearance did not retain the session preference.");
        PressW1Button(motion);
        PressW1Button(W1Button("PaletteApply"));
        AssertNative(stage.IsProcessing() && _themeOpen.HasFocus() &&
            NextBridge.Latest?.SessionId == frame.SessionId && NextBridge.Latest?.RequestId == frame.RequestId &&
            NextBridge.Latest?.Receipt == frame.Receipt, "The motion switch changed original input or failed to resume animation.");
        GD.Print("ERATW_W1_REDUCED_MOTION:PASS preview=true cancel=true apply=true sameInput=true");
    }

    private void TestW1SessionGameAudio(NativeFrame frame)
    {
        int master = AudioServer.GetBusIndex("Master");
        AssertNative(master >= 0, "The Godot host did not expose its game mix.");
        bool initial = AudioServer.IsBusMute(master);
        float gain = AudioServer.GetBusVolumeDb(master);
        PressW1Button(W1Button("PaletteOpen"));
        var mute = FindChild("PaletteGameMute", true, false) as Button;
        AssertNative(mute?.IsVisibleInTree() == true && mute.ButtonPressed == initial,
            "The settings do not reflect the actual game audio bus.");
        PressW1Button(mute!);
        AssertNative(AudioServer.IsBusMute(master) != initial, "The audio preview did not change the real host bus.");
        PressW1Button(W1Button("PaletteCancel"));
        AssertNative(AudioServer.IsBusMute(master) == initial, "Cancel kept a preview mute.");
        PressW1Button(W1Button("PaletteOpen"));
        PressW1Button(mute!);
        PressW1Button(W1Button("PaletteApply"));
        AssertNative(AudioServer.IsBusMute(master) != initial, "Apply did not retain this session's mute state.");
        PressW1Button(W1Button("PaletteOpen"));
        AssertNative(mute!.ButtonPressed != initial, "Reopening settings lost the applied audio state.");
        PressW1Button(mute);
        PressW1Button(W1Button("PaletteApply"));
        AssertNative(AudioServer.IsBusMute(master) == initial && AudioServer.GetBusVolumeDb(master) == gain &&
            NextBridge.Latest is { } live && live.SessionId == frame.SessionId && live.RequestId == frame.RequestId &&
            live.Receipt == frame.Receipt, "Audio changed author gain or advanced the native game.");
        GD.Print("ERATW_W1_GAME_AUDIO:PASS godotBus=true previewCancel=true sessionApply=true gainUnchanged=true sameWait=true");
    }

    private async Task ExerciseW1AuthorTitleAsync()
    {
        if (!OS.GetCmdlineUserArgs().Contains("--next-w1-author-title")) return;
        var title = await WaitFor(f => f.FunctionName == "SYSTEM_TITLE" && f.RequestId >= 0);
        await WaitForPresentationAsync(title);
        AssertNative(_stageTitle.Text == "游戏开场" && _worldOpen.Disabled &&
            _transcript.Text.Contains("原创标题 · 河边初见", StringComparison.Ordinal) && !Exploring &&
            title.Choices.Any(c => c.Label == "开始旅程") && title.Choices.Any(c => c.Label == "留在标题"),
            "The author-owned title was not distinct from the ordinary world.");
        GoToWorld(WorldPage.Atlas, true);
        AssertNative(!Exploring && NextBridge.Latest?.RequestId == title.RequestId,
            "Exploration bypassed the author title before a native start decision.");

        Button AuthorChoice(string label)
        {
            int index = Array.FindIndex(_choiceLabels, control => control.Text == label);
            if (index < 0) throw new InvalidOperationException("Missing literal author title choice " + label);
            return _choiceButtons[index];
        }

        PressW1Button(AuthorChoice("留在标题"));
        var stayed = await WaitFor(f => f.SessionId == title.SessionId && f.RequestId != title.RequestId &&
            f.FunctionName == "SYSTEM_TITLE" && f.RequestId >= 0);
        await WaitForPresentationAsync(stayed);
        AssertNative(stayed.Receipt is { Value: "711", Outcome: "handled" } && _worldOpen.Disabled &&
            _stageTitle.Text == "游戏开场" && stayed.Region?.Current?.Room != 53,
            "Staying on the title was treated as starting a new game.");
        PressW1Button(AuthorChoice("开始旅程"));
        var started = await WaitFor(f => f.SessionId == title.SessionId && f.RequestId != stayed.RequestId &&
            f.FunctionName == "MENU" && f.Region?.Current?.Room == 53);
        await WaitForPresentationAsync(started);
        AssertNative(started.Receipt is { Value: "710", Outcome: "handled" } &&
            !_worldOpen.Disabled && _stageTitle.Text == "Lantern room",
            "The original start choice did not open the observed world in the same VM.");
        GD.Print("ERATW_W1_AUTHOR_TITLE:PASS literal=true stayNative=true explicitStart=true sameVM=true");
    }

    private static async Task VerifyMenuHistoryWireAsync(string endpointPath, NativeEvent marked, NativeEvent unmarked)
    {
        using var endpoint = System.Text.Json.JsonDocument.Parse(File.ReadAllText(endpointPath));
        var root = endpoint.RootElement;
        using var timeout = new System.Threading.CancellationTokenSource(TimeSpan.FromSeconds(5));
        foreach (var expected in new[] { marked, unmarked })
        {
            using var socket = new System.Net.Sockets.TcpClient();
            await socket.ConnectAsync(root.GetProperty("host").GetString()!,
                root.GetProperty("port").GetInt32(), timeout.Token);
            using var stream = socket.GetStream();
            using var output = new StreamWriter(stream, new System.Text.UTF8Encoding(false), leaveOpen: true)
                { AutoFlush = true, NewLine = "\n" };
            await output.WriteLineAsync(System.Text.Json.JsonSerializer.Serialize(new {
                operation = "history", token = root.GetProperty("token").GetString(),
                first = expected.Sequence - 1, limit = 1
            }).AsMemory(), timeout.Token);
            using var input = new StreamReader(stream);
            using var response = System.Text.Json.JsonDocument.Parse((await input.ReadLineAsync(timeout.Token))!);
            var record = response.RootElement.GetProperty("records")[0];
            AssertNative(!record.TryGetProperty("MenuBreaks", out _),
                "W1_MENU_WIRE_OFFSETS: the local history response includes disk-only menu offsets.");
            var baseline = System.Text.Json.JsonSerializer.SerializeToElement(expected with { MenuBreaks = null });
            AssertNative(record.GetRawText() == baseline.GetRawText(),
                "W1_MENU_WIRE_SHAPE: another history record field or raw text changed.");
        }
        GD.Print("ERATW_W1_MENU_WIRE:PASS diskOffsets=true wireOffsets=false rawAndFieldsPreserved=true");
    }

    private async Task TestMovementWorkbenchAsync()
    {
        try
        {
            var capture = W1CaptureDirectory();
            if (capture is not null)
            {
                AssertNative(!DisplayServer.GetName().Equals("headless", StringComparison.OrdinalIgnoreCase),
                    "W1 window capture requires a graphical Godot display; headless cannot produce evidence.");
                AssertNative(Path.IsPathFullyQualified(capture) && Directory.Exists(capture),
                    "W1 window capture requires an existing absolute output directory.");
            }
            await ExerciseW1AuthorTitleAsync();
            var first = await WaitFor(f => f.FunctionName == "MENU" && f.Region?.Current?.Room == 53 && f.RequestId >= 0);
            await WaitForPresentationAsync(first);
            var startSize = GetWindow().Size;
            GetWindow().Size = new Vector2I(1280, 720);
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(_choiceScroll.IsVisibleInTree() && !_native.IsVisibleInTree(),
                "W1_READING_MENU_FIXTURE: a modern action list must be present at the initial wait.");
            string originalText = _transcript.Text;
            PressW1Button(_inlineToggle);
            AssertNative(_native.IsVisibleInTree() && _native.HasFocus() && !_native.InputSuspended &&
                _transcript.IsVisibleInTree() && _transcript.Text == originalText &&
                !_choiceScroll.IsVisibleInTree() && !_actionHeading.IsVisibleInTree() && !_pager.IsVisibleInTree(),
                "W1_DUPLICATE_ACTION_RAIL: the native pane owns input but disabled modern actions occupy the reading rail.");
            PressW1Button(_inlineToggle);
            AssertNative(_choiceScroll.IsVisibleInTree() && _inlineToggle.HasFocus() &&
                NextBridge.Latest is { } unchanged && unchanged.SessionId == first.SessionId &&
                unchanged.DecisionId == first.DecisionId && unchanged.Receipt == first.Receipt,
                "Switching the native pane back did not restore the same modern actions and native wait.");
            GetWindow().Size = startSize;
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            GD.Print("ERATW_W1_ACTION_RAIL:PASS nativeOwnsInput=true sameWait=true focusRestored=true");
            var menuHistory = ReadEvents(NextBridge.Journal!);
            var markedMenu = menuHistory.First(e => e.Kind == "append" &&
                e.Text.Contains("MoveInspect peopleSaveLoad", StringComparison.Ordinal));
            AssertNative(markedMenu.MenuBreaks is { IsDefaultOrEmpty: false },
                "W1_MENU_DISK_OFFSETS: original journal must retain the private offsets.");
            const string control = "--next-control=";
            if (OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(control, StringComparison.Ordinal))
                is { } endpoint)
                await VerifyMenuHistoryWireAsync(endpoint[control.Length..], markedMenu,
                    menuHistory.First(e => e.MenuBreaks is null && e.Kind == "append"));
            AssertNative(_transcript.Text.Contains("Move · Inspect people · Save · Load", StringComparison.Ordinal)
                && !_transcript.Text.Contains("MoveInspect peopleSaveLoad", StringComparison.Ordinal)
                && NextBridge.Latest is { } sameMenu && sameMenu.RequestId == first.RequestId &&
                sameMenu.Receipt == first.Receipt && sameMenu.DecisionId == first.DecisionId,
                "W1_MENU_UNSEPARATED: modern reading must separate native button labels without a new decision.");
            GD.Print("ERATW_W1_MENU_READING:PASS separated=true rawPreserved=true sameWait=true");
            AssertNative(FindChild("OfflineReviewOpen", true, false) is null,
                "Default play must not create an offline review button.");
            if (first.Kojo is null)
                AssertNative(FindChild("LiveRoleToggle", true, false) is not Control { Visible: true },
                    "No H07 snapshot should leave the reading controls unchanged.");
            AssertNative(capture is null || first.Region?.ProfileId == "original-neutral-W1",
                "W1 window capture requires the original fixture profile.");
            AssertNative(GetWindow().Size == new Vector2I(720, 600) &&
                GetViewportRect().Size == new Vector2(720, 600),
                $"Native launch changed the requested size: root={GetWindow().Size}, viewport={GetViewportRect().Size}");
            AssertNative(_stageTitle.Text == "Lantern room" && _stageTitle.IsVisibleInTree(),
                $"The native opening location did not replace the reading sample title: {_stageTitle.Text}.");
            GD.Print($"ERATW_W1_WINDOW:PASS root={GetWindow().Size} viewport={GetViewportRect().Size}");
            var lanternArt = await RequireW1BackdropAsync(first, 192);
            TestW1SessionGameAudio(first);
            if (W1DenseAtlas) await TestW1AuthoredShopSceneAsync(first.SessionId, capture);
            await TestW1TravelRecoveryAsync(first);
            if (W1DenseAtlas)
            {
                await TestW1AtlasContextAsync(first.SessionId);
                await TestW1WithdrawnAtlasFocusAsync(first.SessionId);
                await TestW1ExpiredExitAsync(first.SessionId);
            }
            var handoffSize = GetWindow().Size;
            foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
            {
                await ResizeReadingFixtureAsync(size);
                EmueraThread.instance.Input("400", true);
                var mixed = await WaitFor(f => f.SessionId == first.SessionId &&
                    f.FunctionName == "COM400" && f.TimeoutMs > 0 &&
                    f.Region?.Candidates.Count(c => c.Kind == "exit" && !c.Unambiguous) == 2);
                await WaitForPresentationAsync(mixed);
                PressW1Button(W1Button("WorldOpen"));
                var handoff = FindChild("AtlasResolveOriginalMenu", true, false) as Button;
                var safe = mixed.Region!.Candidates.Single(c => c.Value == "22");
                AssertNative(handoff is { } && handoff.IsVisibleInTree() && !handoff.Disabled &&
                    W1Button($"List_native_{safe.ChoiceIndex}").IsVisibleInTree() && !_depart.IsVisibleInTree(),
                    "W1_AMBIGUOUS_EXIT_HANDOFF: unresolved original routes have no nearby native menu while the safe route remains available.");
                var before = NextBridge.Latest!;
                PressW1Button(handoff!);
                var after = NextBridge.Latest!;
                AssertNative(_native.IsVisibleInTree() && _native.HasFocus() && !_native.InputSuspended &&
                    _inlineToggle.Disabled && after.SessionId == before.SessionId &&
                    after.DecisionId == before.DecisionId && after.Receipt == before.Receipt &&
                    after.Region?.Current?.Room == before.Region?.Current?.Room,
                    "W1_AMBIGUOUS_EXIT_HANDOFF: handoff consumed the timed route or bypassed native ownership.");
                await WaitForFreshW1TimedMapAsync(mixed);
                EmueraThread.instance.Input("100", true); // Explicit original Back, never auto-selected.
                var back = await WaitFor(f => f.SessionId == mixed.SessionId && f.RequestId > mixed.RequestId &&
                    f.FunctionName == "MENU" && f.Receipt is { Value: "100", Outcome: "handled" });
                await WaitForPresentationAsync(back);
                PressW1Button(_inlineToggle);
                AssertNative(_worldPage == WorldPage.Atlas && _worldHeading.HasFocus() && !_depart.IsVisibleInTree() &&
                    NextBridge.Latest?.Receipt == back.Receipt && back.Region?.Current?.Room == before.Region?.Current?.Room,
                    "W1_AMBIGUOUS_EXIT_HANDOFF: explicit native Back did not restore a safe atlas without selecting a route.");
                PressW1Button(_worldBack);
            }
            await ResizeReadingFixtureAsync(handoffSize);
            GD.Print("ERATW_W1_AMBIGUOUS_EXIT_HANDOFF:PASS nativeOwner=true noAutomaticInput=true explicitBack=true twoSizes=true");
            EmueraThread.instance.Input("400", true);
            var map = await WaitFor(f => f.FunctionName == "COM400" && f.Region?.Candidates.Length > 0);
            await WaitForPresentationAsync(map);
            PressW1Button(W1Button("WorldOpen"));
            AssertNative(!_worldFallback.IsVisibleInTree() && _worldScroll.IsVisibleInTree() &&
                FindChild("AtlasOpenOriginalMenu", true, false) is not Control { Visible: true },
                "Observed native exits still showed the no-candidates or missing-projection experience.");
            var currentSpot = FindChild("NativeCurrentLocation", true, false) as Label;
            var riverside = W1Button("Map_0_22");
            var chart = FindChild("RouteChart", true, false) as Control;
            AssertNative(currentSpot is { Visible: true, MouseFilter: MouseFilterEnum.Ignore } && chart is not null,
                "Native atlas needs a non-action current location marker.");
            foreach (var size in new[] { new Vector2I(1280,720), new Vector2I(720,600) })
            {
                GetWindow().Size = size;
                for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(chart!.GetGlobalRect().Encloses(currentSpot!.GetGlobalRect()) &&
                    chart.GetGlobalRect().Encloses(riverside.GetGlobalRect()) &&
                    currentSpot.GetGlobalRect().End.X < riverside.GetGlobalRect().GetCenter().X &&
                    riverside.TooltipText.Contains(W1DenseAtlas ? "沿河绕行，经过芦苇浅滩" : "Riverside", StringComparison.Ordinal),
                    $"Observed location ordering or route label was lost at {size}.");
            }
            if (W1DenseAtlas) await TestW1CrowdedAtlasAsync(map, riverside);
            var current = NextBridge.Latest;
            AssertNative(current?.DecisionId == map.DecisionId && current?.Region?.Current?.Room == 53,
                "Opening the atlas consumed input or predicted movement.");
            var ambiguous = map.Region!.Candidates.Where(c => !c.Unambiguous).ToArray();
            AssertNative(ambiguous.Length == 2 && !W1Button("ConfirmWorldExit").IsVisibleInTree() &&
                ambiguous.All(c => FindChild($"List_native_{c.ChoiceIndex}", true, false) is null),
                "Same native value produced an unsafe selectable exit.");
            var exit = map.Region.Candidates.Single(c => c.Value == "22");
            PressW1Button(W1Button($"List_native_{exit.ChoiceIndex}"));
            AssertNative(NextBridge.Latest?.Region?.Current?.Room == 53 && NextBridge.Latest?.Receipt == map.Receipt,
                "Inspecting the exit consumed input.");
            AssertNative(AccentContrast(_departureStatus.GetThemeColor("font_color"),
                ((StyleBoxFlat)_worldShell.GetThemeStylebox("panel")).BgColor) >= 4.5,
                "Departure hint inherits unreadable text on a dark surface.");
            RequireW1SharedBackdrop("AtlasSceneImage", lanternArt);
            await TestW1SelectedLandmarkAsync(map, chart!, currentSpot!, riverside);
            if (!W1DenseAtlas) await TestW1AtlasFocusAsync(map, chart!, currentSpot!, riverside);
            if (capture is not null && W1DenseAtlas) PressW1Button(W1Button("AtlasFocus"));
            await CaptureW1SurfaceAsync(capture, "atlas", _depart);
            if (capture is not null && W1DenseAtlas) PressW1Button(W1Button("AtlasFocus"));
            var selectedRoute = W1Button($"List_native_{exit.ChoiceIndex}");
            await TestW1AtlasBrowseReturnAsync(map, selectedRoute);
            var preCancelSize = GetWindow().Size;
            foreach (var viewportSize in new[] { new Vector2I(720, 600), new Vector2I(1280, 720) })
            {
                GetWindow().Size = viewportSize;
                for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                PressW1Button(selectedRoute);
                _depart.GrabFocus();
                var observed = NextBridge.Latest!;
                using var escDown = new InputEventKey { Keycode = Key.Escape, Pressed = true };
                using var escUp = new InputEventKey { Keycode = Key.Escape, Pressed = false };
                GetWindow().PushInput(escDown, true);
                GetWindow().PushInput(escUp, true);
                AssertNative(_worldPage == WorldPage.Atlas && selectedRoute.HasFocus() &&
                    !_depart.IsVisibleInTree() && _exitIntent is null &&
                    NextBridge.Latest?.DecisionId == observed.DecisionId && NextBridge.Latest?.Receipt == observed.Receipt,
                    $"Escape did not clear just the pending original route or return its keyboard focus at {viewportSize}.");
            }
            GetWindow().Size = preCancelSize;
            PressW1Button(selectedRoute);
            PressW1Button(W1Button("CancelWorldExit"));
            AssertNative(!(FindChild("SelectedAtlasLandmark", true, false) is Control name && name.IsVisibleInTree()),
                "Cancelling a route left its annotation on the chart.");
            AssertNative(!W1Button("ConfirmWorldExit").IsVisibleInTree() && selectedRoute.HasFocus() &&
                NextBridge.Latest?.Region?.Current?.Room == 53, "Cancel advanced, lost focus, or retained a submit action.");
            GD.Print("ERATW_W1_CANCEL_ROUTE:PASS escape=true button=true focus=true bothSizes=true sameDecision=true noInput=true");
            PressW1Button(selectedRoute);
            // Submit once just after a new visible redraw, not by retrying.
            var confirm = W1Button("ConfirmWorldExit");
            await WaitForFreshW1TimedMapAsync(map);
            PressW1Button(confirm);
            var encounter = await WaitFor(f => f.Region?.Movement?.Progress == "in-progress");
            await WaitForPresentationAsync(encounter);
            AssertNative(encounter.Region?.Current?.Room == 53 && encounter.SessionId == first.SessionId &&
                _native.IsVisibleInTree() && !NextBridge.Choose(map.DecisionId!, "22"),
                "Queued travel skipped the native encounter or accepted a repeated decision.");
            AssertNative(_stageTitle.Text == "Lantern room" &&
                _stageEyebrow.Text.Contains("途中", StringComparison.Ordinal),
                "The scene header showed the destination before native arrival.");
            if (W1ObservedBackdrop)
                AssertNative(ReferenceEquals(_localBackdrop.Texture, lanternArt),
                    "A selected destination loaded while the original encounter still awaited input.");
            await TestW1EncounterRouteAsync(encounter);
            await CaptureW1SurfaceAsync(capture, "encounter", _inlineNativeNotice);
            EmueraThread.instance.Input("1", true);
            var arrived = await WaitFor(f => f.Region?.Movement?.Progress == "arrived" && f.Region.Current?.Room == 22);
            await WaitForPresentationAsync(arrived);
            AssertNative(!_inlineNativeNotice.Text.Contains("拟到：Riverside", StringComparison.Ordinal) &&
                !_inlineNativeNotice.Text.Contains("已选路线：", StringComparison.Ordinal),
                "A real arrival retained its earlier unconfirmed encounter route.");
            var riverArt = await RequireW1BackdropAsync(arrived, 256);
            await TestW1ArrivalRevealAsync(arrived, riverArt);
            PressW1Button(W1Button("InlineNativeToggle"));
            AssertNative(_worldAtlas is { Visible: true } && arrived.SessionId == first.SessionId &&
                NextBridge.Latest?.Region?.Current?.Room == 22, "Actual arrival did not return to the atlas.");
            RequireW1SharedBackdrop("AtlasSceneImage", riverArt);
            if (W1ObservedBackdrop)
            {
                arrived = await TestW1ArrivalContextAsync(arrived);
                riverArt = await RequireW1BackdropAsync(arrived, 256);
            }
            PressW1Button(W1Button("WorldBack"));
            foreach (var size in new[] { new Vector2I(1280,720), new Vector2I(720,600) })
            {
                GetWindow().Size = size;
                for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(_stageTitle.IsVisibleInTree() && _stageTitle.Text == "Riverside" &&
                    !_stageEyebrow.Text.Contains("途中", StringComparison.Ordinal) &&
                    _sceneStage.GetGlobalRect().Grow(1).Encloses(_stageCaption.GetGlobalRect()) &&
                    NextBridge.Latest?.RequestId == arrived.RequestId,
                    $"Returning to reading lost the arrived location, stage, or native wait at {size}.");
            }
            if (W1ObservedBackdrop)
                await CaptureW1SurfaceAsync(capture, "reading", _sceneStage);
            PressW1Button(W1Button("WorldOpen"));
            PressW1Button(W1Button("WorldPeople"));
            RequireW1SharedBackdrop("PeopleSceneImage", riverArt);
            if (W1ObservedBackdrop)
                GD.Print("ERATW_W1_BACKDROP:PASS actualArrival=true sameTexture=true noInput=true");
            PressW1Button(W1Button("WorldOriginal"));
            EmueraThread.instance.Input("500", true);
            var targetMenu = await WaitFor(f => f.FunctionName == "TARGET_CHANGE" && f.RequestId >= 0 &&
                f.Region?.Candidates.Any(c => c.Kind == "target" && c.Character == 1) == true);
            await WaitForPresentationAsync(targetMenu);
            PressW1Button(W1Button("InlineNativeToggle"));
            AssertNative(FindChild("OtherNativeOptions", true, false) is not Control { Visible: true },
                "The target-only native menu should not show unrelated commands.");
            var gardener = targetMenu.Region!.People.Single(p => p.Index == 1 && p.Name == "Gardener");
            var gardenerButton = _worldRoster!.Entry(gardener.Id);
            AssertNative(AccentContrast(gardenerButton.GetThemeColor("font_color"),
                ((StyleBoxFlat)gardenerButton.GetThemeStylebox("normal")).BgColor) >= 4.5,
                "Person row inherits unreadable text on a dark surface.");
            RequireW1Portrait(false, targetMenu);
            PressW1Button(gardenerButton);
            AssertNative(gardenerButton.Text.StartsWith("查看中 · Gardener", StringComparison.Ordinal) &&
                gardenerButton.AccessibilityDescription == "查看中" && gardenerButton.HasFocus() &&
                !gardenerButton.Text.Contains("互动目标", StringComparison.Ordinal),
                "The roster did not explicitly distinguish read-only inspection from a native target.");
            RequireW1Portrait(true, targetMenu);
            await TestW1PortraitLayoutAsync(targetMenu);
            TestW1ReducedMotion(targetMenu);
            var other = targetMenu.Region.People.Single(p => p.Name == "Visitor");
            var otherButton = _worldRoster.Entry(other.Id);
            CheckWorkbenchSurfaceStates(otherButton, gardenerButton,
                (Button)_sceneToolbar.FindChild("WorldOpen", true, false)!);
            AssertNative(_worldRoster.InspectedName == "Gardener" && !gardener.IsTarget &&
                NextBridge.Latest?.RequestId == targetMenu.RequestId, "Viewing a real projected actor advanced the VM.");
            var relation = FindChild("ObservedPersonRelationships", true, false) as Label;
            AssertNative(relation is not null && relation.IsVisibleInTree() &&
                relation.Text.Contains("好感：12", StringComparison.Ordinal) &&
                relation.Text.Contains("信任：未观察", StringComparison.Ordinal) &&
                NextBridge.Latest?.RequestId == targetMenu.RequestId,
                "Inspecting the original target menu should show observed affection without guessing trust.");
            AssertNative(FindChild("ConfirmObservedConversation", true, false) is not Button { Visible: true },
                "An inspected but unconfirmed actor exposed a conversation.");
            var targetConfirm = W1Button("ConfirmWorldTarget");
            // An ambiguous candidate must disappear without losing the keyboard.
            // Exercise only the view observation, not the live VM or its input guard.
            var shownTarget = _shown!;
            var liveTargetBefore = NextBridge.Latest!;
            var targetRegion = shownTarget.Region!;
            var targetChoice = _shownTargetIntent!.Choice;
            targetConfirm.GrabFocus();
            try
            {
                _shown = shownTarget with { Region = targetRegion with {
                    Candidates = targetRegion.Candidates.Replace(targetChoice, targetChoice with { Unambiguous = false })
                } };
                UpdateTargetAction();
                AssertNative(!targetConfirm.Visible && _worldHeading.HasFocus() &&
                    _worldOriginalMenu.IsVisibleInTree() && NextBridge.Latest is { } focusedWait &&
                    focusedWait.SessionId == liveTargetBefore.SessionId && focusedWait.RequestId == liveTargetBefore.RequestId &&
                    focusedWait.Receipt == liveTargetBefore.Receipt,
                    "W1_AMBIGUOUS_TARGET_FOCUS: lost target focus, native wait or the original menu.");
            }
            finally { _shown = shownTarget; UpdateTargetAction(); }
            var submittedFrom = NextBridge.Latest!;
            Guid forcedRefusal = EmueraThread.instance.AssertNextObservedChoiceStales(() => PressW1Button(targetConfirm));
            var failedTarget = await WaitFor(f => f.Receipt?.IntentId == forcedRefusal);
            await WaitForPresentationAsync(failedTarget);
            AssertNative(failedTarget.SessionId == submittedFrom.SessionId &&
                failedTarget.RequestId == submittedFrom.RequestId &&
                failedTarget.DecisionId != submittedFrom.DecisionId && failedTarget.FunctionName == "TARGET_CHANGE" &&
                failedTarget.Receipt is { Origin: "external", Outcome: "stale-before-consumption", Value: "1" } &&
                failedTarget.Region?.People.Any(p => p.Id == gardener.Id && p.IsTarget) == false &&
                targetConfirm.IsVisibleInTree() && !targetConfirm.Disabled,
                "Target refusal did not leave the original choice available for an explicit retry.");
            AssertNative(_worldStatus.Text.Contains("原生未执行目标选择", StringComparison.Ordinal),
                "An original target refusal did not explain why the native target stayed unchanged.");
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(NextBridge.Latest?.RequestId == failedTarget.RequestId &&
                NextBridge.Latest?.Receipt?.IntentId == forcedRefusal &&
                _worldStatus.Text.Contains("原生未执行目标选择", StringComparison.Ordinal),
                "The refusal was overwritten or submitted again without explicit input.");
            GD.Print("ERATW_W1_TARGET_REFUSAL:PASS nativeReceipt=true sameWait=true noRetry=true targetUnchanged=true");

            const string confirmedTarget = "原生已确认交互目标";
            AssertNative(!_worldStatus.Text.Contains(confirmedTarget, StringComparison.Ordinal),
                "A viewed person was described as the confirmed target before any input.");
            PressW1Button(W1Button("ConfirmWorldTarget"));
            AssertNative(!_worldStatus.Text.Contains(confirmedTarget, StringComparison.Ordinal),
                "A queued target choice was described as confirmed before an observed result.");
            var chosen = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId != targetMenu.RequestId &&
                f.FunctionName == "MENU" && f.Region?.People.Any(p => p.Id == gardener.Id && p.IsTarget) == true);
            await WaitForPresentationAsync(chosen);
            AssertNative(chosen.Receipt?.Value == "1" && !NextBridge.Choose(targetMenu.DecisionId!, "1") &&
                _worldRoster.TargetText.Contains("Gardener", StringComparison.Ordinal) &&
                _worldStatus.Text == confirmedTarget + "：Gardener。",
                "Target change was not an authoritative one-time native choice.");
            AssertNative(gardenerButton.Text.StartsWith("互动目标 · 查看中 · Gardener", StringComparison.Ordinal) &&
                gardenerButton.AccessibilityDescription == "互动目标、查看中",
                "The authoritative target and the inspection could not coexist on one visible row.");
            AssertNative(relation!.Text.Contains("信任：7", StringComparison.Ordinal),
                "Confirmed native target did not expose its observed trust on the same person's card.");
            RequireW1UnattributedPersonOutput(chosen);
            PressW1Button(otherButton);
            RequireW1Portrait(false, chosen);
            AssertNative(!relation.IsVisibleInTree() && NextBridge.Latest?.RequestId == chosen.RequestId &&
                _worldStatus.Text == confirmedTarget + "：Gardener。" &&
                _departureStatus.Text.Contains("正在查看：Visitor", StringComparison.Ordinal),
                "Inspecting another person reused the former relationship values or consumed input.");
            RequireW1UnattributedPersonOutput(chosen);
            var rosterSize = GetWindow().Size;
            foreach (var size in new[] { new Vector2I(720, 600), new Vector2I(1280, 720) })
            {
                GetWindow().Size = size;
                for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(gardenerButton.Text == "互动目标 · Gardener" &&
                    gardenerButton.AccessibilityDescription == "互动目标" &&
                    otherButton.Text == "查看中 · Visitor" && otherButton.AccessibilityDescription == "查看中" &&
                    otherButton.HasFocus() && gardenerButton.ClipText && otherButton.ClipText &&
                    otherButton.GetGlobalRect().Size.X <= _worldShell.Size.X &&
                    NextBridge.Latest?.RequestId == chosen.RequestId && NextBridge.Latest?.Receipt == chosen.Receipt,
                    $"The actual target and inspected rows were conflated or lost keyboard focus at {size}.");
            }
            GetWindow().Size = rosterSize;
            GD.Print("ERATW_W1_ROSTER_ROLES:PASS originalTarget=true inspectionSeparate=true keyboard=true sameWait=true twoSizes=true");
            await TestW1NativeMenuScopeAsync(chosen, other.Id);
            PressW1Button(gardenerButton);
            RequireW1UnattributedPersonOutput(chosen);
            GD.Print($"ERATW_W1_PERSON_OUTPUT:PASS buffered={W1BufferedPersonOutput} nativeText=true noAttribution=true");
            RequireW1Portrait(true, chosen);
            if (W1OriginalPortrait)
            {
                var stage = (Control)_worldRoster.FindChild("PortraitStage", true, false)!;
                await CaptureW1SurfaceAsync(capture, "portrait", stage, _worldScroll);
                GD.Print("ERATW_W1_PORTRAIT:PASS oneVisiblePerson=true sameVM=true layout=2");
            }
            await TestW1OtherNativeOptionsAsync(chosen, capture);
            await CaptureW1SurfaceAsync(capture, "people", _confirmConversation);
            var journal = NextBridge.Journal ?? throw new InvalidOperationException("Native journal not open.");
            long beforeTalk = journal.Count;
            AssertNative(NextBridge.Latest?.RequestId == chosen.RequestId, "Choosing the target also ran a command.");
            var summary = FindChild("RecentConversationObservation", true, false) as Label;
            AssertNative(summary is not null && !summary.Visible,
                "The native interaction observation did not start empty.");
            var talkBefore = NextBridge.Latest!;
            var talkButton = W1Button("ConfirmObservedConversation");
            // Exercise the presentation boundary without publishing a fake VM wait.
            var shownTalk = _shown!;
            var observedRegion = shownTalk.Region!;
            var observedTalkChoice = _shownConversation!.Choice;
            talkButton.GrabFocus();
            try
            {
                _shown = shownTalk with { Region = observedRegion with {
                    Candidates = observedRegion.Candidates.Remove(observedTalkChoice)
                } };
                UpdateConversationAction();
                AssertNative(!talkButton.Visible && _worldHeading.HasFocus() &&
                    NextBridge.Latest is { } still && still.SessionId == talkBefore.SessionId &&
                    still.RequestId == talkBefore.RequestId && still.Receipt == talkBefore.Receipt,
                    "W1_WITHDRAWN_CONVERSATION_FOCUS: a removed action must leave focus on the people page.");
            }
            finally { _shown = shownTalk; UpdateConversationAction(); }
            var refusedTalkId = EmueraThread.instance.AssertNextObservedChoiceStales(() => PressW1Button(talkButton));
            var refusedTalk = await WaitFor(f => f.Receipt?.IntentId == refusedTalkId);
            await WaitForPresentationAsync(refusedTalk);
            AssertNative(refusedTalk.SessionId == talkBefore.SessionId &&
                refusedTalk.RequestId == talkBefore.RequestId && refusedTalk.FunctionName == talkBefore.FunctionName &&
                refusedTalk.Receipt is { Origin: "external", Value: "300", Outcome: "stale-before-consumption" } &&
                refusedTalk.Region?.People.Any(person => person.Id == gardener.Id && person.IsTarget) == true &&
                _native.IsVisibleInTree() && _native.HasFocus() && !summary!.Visible &&
                FindChild("RecentConversationHistory", true, false) is not Button { Visible: true },
                "A rejected dialogue must remain in the unchanged native wait without a fabricated journal entry.");
            AssertNative(_inlineNativeNotice.Text.Contains("原生未执行对话", StringComparison.Ordinal),
                "The inline original surface did not explain the observed dialogue refusal.");
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(NextBridge.Latest?.RequestId == refusedTalk.RequestId &&
                NextBridge.Latest?.Receipt?.IntentId == refusedTalkId,
                "The displayed refusal submitted another native command automatically.");
            PressW1Button(W1Button("InlineNativeToggle"));
            AssertNative(_worldPage == WorldPage.People && !NativeSurfaceActive &&
                NextBridge.Latest?.Receipt?.IntentId == refusedTalkId,
                "Returning to the people page after a refusal consumed a choice.");
            PressW1Button(_worldRoster!.Entry(gardener.Id));
            AssertNative(talkButton.IsVisibleInTree() && !talkButton.Disabled,
                "The player could not explicitly reselect the still-advertised conversation.");
            beforeTalk = journal.Count;
            GD.Print("ERATW_W1_CONVERSATION_REFUSAL:PASS nativeReceipt=true sameWait=true noHistory=true noRetry=true explicitReturn=true");
            PressW1Button(W1Button("ConfirmObservedConversation"));
            bool livePreview = OS.GetCmdlineUserArgs().Contains("--next-h07-live-preview");
            long? liveRequest = null;
            if (livePreview)
            {
                var pause = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
                    f.RequestId != chosen.RequestId && f.FunctionName == "COM300" && f.InputType == "EnterKey");
                await WaitForPresentationAsync(pause);
                AssertNative(!summary!.Visible, "An authored WAIT was mistaken for an observed result.");
                if (OS.GetCmdlineUserArgs().Contains("--next-art-review-test"))
                {
                    await TestArtReviewAsync(pause);
                    GetTree().Quit(0);
                    return;
                }
                await TestW1LiveSceneRailAsync(pause, riverArt);
                AssertNative(_native.IsVisibleInTree() && _transcript.IsVisibleInTree() &&
                    _transcript.Text.Contains("〔角色发言〕\n[枝声🌿]\n〔旁白〕\n[薄雾]", StringComparison.Ordinal) &&
                    _transcript.Text.Contains("[known fragment][unknown fragment]", StringComparison.Ordinal) &&
                    NextBridge.Latest?.RequestId == pause.RequestId,
                    "The live reading rail must show only verified roles beside the original WAIT.");
                AssertNative(pause.Receipt is { Value: "300", Outcome: "handled" },
                    "The live pause must belong to the submitted original conversation.");
                var liveRoleToggle = W1Button("LiveRoleToggle");
                var displayed = _transcript.Text;
                AssertNative(liveRoleToggle.ButtonPressed, "Launch preference did not select the live role view.");
                PressW1Button(liveRoleToggle);
                AssertNative(!liveRoleToggle.ButtonPressed &&
                    _transcript.Text.Contains("[枝声🌿][薄雾]", StringComparison.Ordinal) &&
                    !_transcript.Text.Contains("〔角色发言〕", StringComparison.Ordinal) &&
                    NextBridge.Latest?.RequestId == pause.RequestId &&
                    NextBridge.Latest?.Receipt == pause.Receipt,
                    "Changing the visible passage to raw must not advance the native wait.");
                PressW1Button(liveRoleToggle);
                AssertNative(liveRoleToggle.ButtonPressed && _transcript.Text == displayed &&
                    NextBridge.Latest?.RequestId == pause.RequestId &&
                    NextBridge.Latest?.Receipt == pause.Receipt,
                    "Restoring reviewed roles must only change presentation.");
                if (OS.GetCmdlineUserArgs().Contains("--next-w1-speaker-portrait-test"))
                    pause = await TestW1SpeakerStageAsync(pause);
                await CaptureW1SurfaceAsync(capture, "live-passage", _transcript);
                if (OS.GetCmdlineUserArgs().Contains("--next-w1-speaker-portrait-test"))
                {
                    var previous = pause;
                    _native.GrabFocus();
                    PushEnter();
                    pause = await WaitFor(f => f.SessionId == previous.SessionId && f.RequestId >= 0 &&
                        f.RequestId != previous.RequestId && f.FunctionName == "COM300" && f.InputType == "EnterKey");
                    await WaitForPresentationAsync(pause);
                    var oldSize = GetWindow().Size;
                    GetWindow().Size = new Vector2I(1280, 720);
                    for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                    AssertNative(FindChild("InlineSpeakingPortrait", true, false) is not Control { Visible: true } &&
                        _transcript.Text.Contains("keep the lantern lit") && !_transcript.Text.Contains("〔角色发言 · "),
                        "A new native WAIT without an authored line replayed the old speaker.");
                    GetWindow().Size = oldSize;
                    GD.Print("ERATW_W1_SPEAKER_NO_REPLAY:PASS newWait=true oldTextOnly=true");
                }
                liveRequest = pause.RequestId;
                _native.GrabFocus();
                PushEnter();
            }
            var talked = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
                f.RequestId != chosen.RequestId && f.FunctionName == "MENU" &&
                f.Region?.Action is { Function: "COM300", Progress: "function-returned" });
            await WaitForPresentationAsync(talked);
            if (livePreview)
            {
                AssertNative(!_transcript.Text.Contains("[枝声🌿]", StringComparison.Ordinal) &&
                    talked.Receipt?.RequestId == liveRequest,
                    "Leaving the original WAIT did not clear the previous passage from the live rail.");
                AssertNative(FindChild("InlineSpeakingPortrait", true, false) is not Control { Visible: true },
                    "A past speaker kept the stage after leaving the native Wait.");
                GD.Print("ERATW_H07_LIVE_READING:PASS verifiedRoles=true unknownPlain=true nativeWait=true nativeClear=true liveToggle=true");
            }
            AssertNative((livePreview ? talked.Receipt?.RequestId == liveRequest : talked.Receipt?.Value == "300") &&
                !NextBridge.Choose(chosen.DecisionId!, "300") &&
                ReadEvents(journal, beforeTalk).Any(e => e.Kind == "append" &&
                e.Text.Contains("The gardener says the river is calm today.", StringComparison.Ordinal)),
                "Native dialogue did not reach the ordered journal before the menu cleared it.");
            var conversationReturn = W1Button("InlineNativeToggle");
            var jump = W1Button("RecentConversationHistory");
            string returnLabel = conversationReturn.Text;
            PressW1Button(conversationReturn);
            AssertNative(returnLabel == "返回人物" && _worldPage == WorldPage.People &&
                jump.HasFocus() && jump.IsVisibleInTree() && !NativeSurfaceActive &&
                NextBridge.Latest?.RequestId == talked.RequestId && NextBridge.Latest?.Receipt == talked.Receipt,
                "Returning after the actual original conversation did not identify the destination and focus its review.");
            AssertNative(FindChild("InlinePlaceStrip", true, false) is not Control { Visible: true },
                "A previous native scene still occupied the rail after returning to exploration.");
            AssertNative(!_worldStatus.Text.Contains(confirmedTarget, StringComparison.Ordinal),
                "A later real interaction carried an old target confirmation as a new result.");
            GD.Print("ERATW_W1_TARGET_CONFIRMATION:PASS queuedNotSuccess=true observedOnce=true inspectionIndependent=true laterCleared=true");
            var nativeAction = talked.Region!.Action!;
            AssertNative(nativeAction.Before.Spirit is { } beforeSpirit && nativeAction.After?.Spirit is { } afterSpirit &&
                beforeSpirit != afterSpirit && summary!.IsVisibleInTree() &&
                summary.Text.Contains("原生返回时", StringComparison.Ordinal) &&
                summary.Text.Contains($"玩家精神：调用前 {beforeSpirit}，返回时 {afterSpirit}", StringComparison.Ordinal) &&
                !summary.Text.Contains("结算", StringComparison.Ordinal) &&
                NextBridge.Latest?.RequestId == talked.RequestId && NextBridge.Latest?.Receipt == talked.Receipt,
                "The returned interaction did not show the actual observed player state without implying settlement.");
            GD.Print("ERATW_W1_CONVERSATION_OBSERVED:PASS masterValues=true nativeReturn=true sameWait=true");
            PushEnter(); // Enter on the returned focus, without moving it manually.
            var deadline = System.Diagnostics.Stopwatch.StartNew();
            while (_historyLoading && deadline.Elapsed.TotalSeconds < 4)
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(ReadingHistory && _historyOffset >= beforeTalk &&
                _historyText.Text.Contains("The gardener says the river is calm today.", StringComparison.Ordinal),
                "The history shortcut missed the original conversation records.");
            if (OS.GetCmdlineUserArgs().Contains("--next-h07-history-preview"))
            {
                const string original = "The gardener says the river is calm today.";
                const string narrator = "Evening mist hangs over the water.";
                const string dialoguePart = "[枝声🌿]", narratorPart = "[薄雾]";
                const string mixed = dialoguePart + narratorPart;
                const string partial = "[known fragment][unknown fragment]";
                const string unknown = "An unlabelled ripple goes by.";
                var preview = W1Button("HistoryPerformancePreview");
                string raw = _historyText.Text;
                AssertNative(raw.Contains(mixed, StringComparison.Ordinal) && raw.Contains(unknown, StringComparison.Ordinal) &&
                    raw.Contains(partial, StringComparison.Ordinal) &&
                    !raw.Contains("〔角色发言〕", StringComparison.Ordinal), "Raw history should remain the default.");
                PressW1Button(preview);
                AssertNative(preview.ButtonPressed &&
                    _historyText.Text.Contains("〔角色发言〕\n" + original, StringComparison.Ordinal) &&
                    _historyText.Text.Contains("〔旁白〕\n" + narrator, StringComparison.Ordinal) &&
                    _historyText.Text.Contains("〔角色发言〕\n" + dialoguePart + "\n〔旁白〕\n" + narratorPart, StringComparison.Ordinal) &&
                    _historyText.Text.Contains(narratorPart + "\n" + partial, StringComparison.Ordinal) &&
                    !_historyText.Text.Contains("〔角色发言〕\n" + partial, StringComparison.Ordinal) &&
                    !_historyText.Text.Contains("〔旁白〕\n" + partial, StringComparison.Ordinal),
                    "Complete mixed original lines need ordered UTF-16 segments, while partial lines must remain plain.");
                await CaptureW1SurfaceAsync(capture, "history", _historyText);
                PressW1Button(_historyTechnical);
                AssertNative(_historyText.Text.Contains(original, StringComparison.Ordinal) &&
                    !_historyText.Text.Contains("〔角色发言〕", StringComparison.Ordinal),
                    "Technical history was overwritten by a display heading.");
                PressW1Button(_historyTechnical);
                PressW1Button(preview);
                AssertNative(_historyText.Text == raw && NextBridge.Latest?.RequestId == talked.RequestId,
                    "Toggling role presentation changed the raw record or consumed input.");
                GD.Print("ERATW_H07_HISTORY_PREVIEW:PASS original=true narrator=true role=true mixedOrdered=true partialPlain=true rawRestored=true sameWait=true");
            }
            long destination = _historyOffset;
            int backCount = 0;
            while (!_historyPrevious.Disabled && backCount < 24)
            {
                PressW1Button(_historyPrevious);
                deadline.Restart();
                while (_historyLoading && deadline.Elapsed.TotalSeconds < 4)
                    await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                backCount++;
            }
            AssertNative(destination > 0 && destination % HistoryPageSize != 0 && backCount > 0 &&
                _historyOffset == 0 && _historyPrevious.Disabled, $"History bookmark fixture not useful: destination={destination}, current={_historyOffset}, back={backCount}.");
            string firstHistoryRange = _historyLocation.Text;
            for (int forward = 0; forward < backCount && !_historyNext.Disabled; forward++)
            {
                PressW1Button(_historyNext);
                deadline.Restart();
                while (_historyLoading && deadline.Elapsed.TotalSeconds < 4)
                    await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            }
            AssertNative(_historyOffset == destination &&
                _historyText.Text.Contains("The gardener says the river is calm today.", StringComparison.Ordinal) &&
                NextBridge.Latest?.RequestId == talked.RequestId && NextBridge.Latest?.Receipt == talked.Receipt,
                $"W1_BOOKMARK_ROUNDTRIP: forward did not return to saved dialogue page {destination}, landed on {_historyOffset}.");
            AssertNative(firstHistoryRange.StartsWith($"记录 1–{destination % HistoryPageSize} /", StringComparison.Ordinal),
                $"The first bookmark page overlapped its successor: {firstHistoryRange}.");
            GD.Print("ERATW_W1_BOOKMARK_ROUNDTRIP:PASS firstPagePartition=true exactPage=true sameVM=true");
            PressW1Button(W1Button("HistoryReturn"));
            AssertNative(!ReadingHistory && jump.HasFocus() && NextBridge.Latest?.RequestId == talked.RequestId,
                "Reviewing recent native output consumed input or lost exploration focus.");
            var originalMenu = W1Button("WorldOriginal");
            PressW1Button(originalMenu);
            PressW1Button(conversationReturn);
            AssertNative(originalMenu.HasFocus() && !jump.HasFocus() &&
                NextBridge.Latest?.RequestId == talked.RequestId && NextBridge.Latest?.Receipt == talked.Receipt,
                "A manual original menu round trip focused the previous conversation or consumed input.");
            GD.Print("ERATW_W1_CONVERSATION_RETURN:PASS namedDestination=true keyboardReview=true manualNormalFocus=true sameWait=true");
            PressW1Button(W1Button("WorldBack"));
            AssertNative(_worldAtlas is { Visible: true } && NextBridge.Latest?.SessionId == first.SessionId,
                "Native interaction did not return through the existing atlas.");
            GD.Print("ERATW_W1_MOVEMENT:PASS observed=true explicit=true sameVM=true noPreviewInput=true encounter=true staleRefused=true cancel=true ambiguousFallback=true observedTarget=true observedConversation=true nativeTalk=true recentHistory=true surfaceContrast=true requestedWindow=true nativeAtlas=true readingPlace=true observedRelations=true nativePersonText=true");
            var saved = await SaveW1WorldAsync(talked);
            await TestWarmRestoreWorkbenchAsync(saved);
            await CloseAsync(0);
        }
        catch (Exception error)
        {
            GD.PushError("ERATW_W1_MOVEMENT:FAIL " + error);
            await CloseAsync(1);
        }
    }
}
