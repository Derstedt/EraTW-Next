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
        var beforeRevocation = frame;
        Guid revokedIntent = EmueraThread.instance.AssertNextQueuedRevocation(frame);
        frame = await WaitFor(f => f.Receipt?.IntentId == revokedIntent);
        AssertNative(frame.Receipt is { Outcome: "stale-before-consumption", Progress: "rejected-or-failed" } &&
            frame.RequestId == beforeRevocation.RequestId &&
            JsonSerializer.Serialize(frame.World) == JsonSerializer.Serialize(beforeRevocation.World),
            "Queued revoked intent reached game rules or lost its rejection receipt.");
        var archive = NextBridge.Journal ?? throw new InvalidOperationException("No native journal.");
        long from = archive.Count;
        var submitted = frame;
        EmueraThread.instance.Input("60", true);
        frame = await WaitFor(f => f.RequestId != submitted.RequestId && f.Lines.Any(l => l.Contains("NEXT_TRANSIENT_DONE")));
        AssertNative(frame.Receipt is { Origin: "native-ui", IntentId: not null, Progress: "next-wait" } &&
            frame.Receipt.RequestId == submitted.RequestId && frame.Receipt.Revision == submitted.Revision &&
            frame.Receipt.FollowingRequestId == frame.RequestId,
            "Native UI input lost its original identity or authoritative following wait.");
        var waiting = frame;
        EmueraContent.instance.TestNextNativeButton("60", waiting.ButtonGeneration - 1);
        for (int i = 0; i < 3; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(NextBridge.Latest?.RequestId == waiting.RequestId && NextBridge.Latest?.Receipt == waiting.Receipt,
            "A stale native button advanced the following WAIT.");
        // A CURRENT native button can still advance WAIT; no blanket ban on
        // button input or special waits is used to fix the old-generation case.
        EmueraContent.instance.TestNextNativeButton("", waiting.ButtonGeneration);
        frame = await WaitFor(f => f.RequestId != waiting.RequestId && Transcript(f).Contains("NEXT_TRANSIENT_CONTINUED"));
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
        await TestHistoryViewsAsync(archive, transient[a].Sequence - 1, frame);

        from = archive.Count;
        frame = await Act(frame, "70", "NEXT_BURST_DONE");
        var burst = ReadEvents(archive, from).Where(e => e.Kind == "append" &&
            e.Text.StartsWith("NEXT_BURST_", StringComparison.Ordinal) && e.Text != "NEXT_BURST_DONE").ToArray();
        AssertNative(burst.Length == 1024, $"Slow reader lost burst records: {burst.Length}");
        for (int i = 0; i < burst.Length; i++)
            AssertNative(burst[i].Text == $"NEXT_BURST_{i}", "Burst output order changed.");
        await TestLatestHistoryPageAsync(archive, frame);

        frame = await Act(frame, "10", "NEXT_STATE:10:");
        await WaitForPresentationAsync(frame);
        AssertNative(_screen.Select(line => line.Raw).SequenceEqual(frame.Lines),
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

    private void AssertExplorationBackdrops()
    {
        if (_worldAtlas is null || _worldRoster is null) return;
        var atlas = _worldAtlas.FindChild("AtlasSceneImage", true, false) as TextureRect;
        var people = _worldRoster.FindChild("PeopleSceneImage", true, false) as TextureRect;
        AssertNative(atlas is not null && people is not null && atlas.MouseFilter == MouseFilterEnum.Ignore &&
            ReferenceEquals(atlas.Texture, _localBackdrop.Texture) &&
            ReferenceEquals(people.Texture, _localBackdrop.Texture ?? _panoramicFallback),
            "Exploration views did not share the observed scene texture or clear stale art.");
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
            if (expected is null && image.Texture is null) { AssertExplorationBackdrops(); return; }
            if (expected is not null && image.Texture is { } texture && !texture.GetSize().IsEqualApprox(Vector2.Zero))
            {
                using var pixels = texture.GetImage();
                if (pixels is not null && pixels.GetPixel(0, 0).IsEqualApprox(expected.Value))
                {
                    AssertExplorationBackdrops();
                    return;
                }
            }
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        } while (timeout.Elapsed.TotalSeconds < 4);
        throw new InvalidOperationException("Stage background did not match the current native observation.");
    }

    // Run through the actual workbench and interpreter, not the two study scenes.
    private async Task<NativeFrame> TestWorldNavigationAsync(NativeFrame frame)
    {
        Button Named(string name) => FindChild(name, true, false) as Button
            ?? throw new InvalidOperationException("Workbench navigation missing: " + name);
        void Activate(Button button)
        {
            AssertNative(button.IsVisibleInTree() && !button.Disabled, button.Name + " is not reachable.");
            button.GrabFocus();
            foreach (var down in new[] { true, false })
                GetWindow().PushInput(new InputEventKey { Keycode = Key.Enter, Pressed = down }, true);
        }
        Control Page(string name) => FindChild(name, true, false) as Control
            ?? throw new InvalidOperationException("Workbench page missing: " + name);
        var journal = NextBridge.Journal;
        Activate(Named("WorldOpen"));
        AssertExplorationBackdrops();
        AssertNative(Page("WorldAtlas").IsVisibleInTree() && !_modern.IsVisibleInTree(),
            "Map did not replace reading inside the workbench.");
        var detail = Page("WorldAtlas").FindChild("ExitDetail", true, false) as Label;
        var overview = Named("AtlasOverviewToggle");
        AssertNative(!overview.ButtonPressed && !Named("List_river_7").IsVisibleInTree(),
            "The developer atlas should also begin in the folded view.");
        Activate(overview);
        Activate(Named("List_river_7"));
        AssertNative(detail?.Text.Contains("当前只查看", StringComparison.Ordinal) == true,
            "First candidate lost its detail.");
        Activate(Named("List_river_bank"));
        AssertNative(detail?.Text.Contains("岸边小路通行未确认", StringComparison.Ordinal) == true,
            "Same destination collapsed two different exit candidates.");
        Activate(overview);
        AssertNative(!Named("List_river_7").IsVisibleInTree() && overview.HasFocus(),
            "Folding the sample atlas did not hide the routes and keep focus.");
        Activate(Named("Map_river_7"));
        AssertNative(overview.ButtonPressed && Named("List_river_7").HasFocus() &&
            detail?.Text.Contains("岸边小路通行未确认", StringComparison.Ordinal) == true,
            "A multi-route map marker selected a route instead of exposing the list.");
        var fallback = Page("WorldAtlas").FindChild("UnresolvedExit_3", true, false) as Label;
        AssertNative(fallback?.Text.Contains("请用原生菜单", StringComparison.Ordinal) == true,
            "Candidate without identity did not leave a native fallback.");
        Activate(Named("WorldPeople"));
        AssertNative(Page("WorldPeopleView").IsVisibleInTree(), "People page did not open from the map.");
        var roster = (NextPeoplePanel)Page("WorldPeopleView");
        Activate(roster.Entry("keeper"));
        AssertNative(roster.InspectedId == "keeper", "Keyboard did not inspect the expected person.");
        var stage = Page("WorldPeopleView").FindChild("PortraitStage", true, false) as NextPortraitStage;
        AssertNative(stage is { Visible: true, MouseFilter: MouseFilterEnum.Ignore },
            "Original layered portrait did not enter the existing people page.");
        AssertNative(stage?.CompositionBounds == new Rect2(0, -12, 296, 495),
            "Signed offsets or the atlas destination size were lost.");
        AssertNative(stage!.FrameAt(2, 499) == 0 && stage.FrameAt(2, 500) == 1 &&
            stage.FrameAt(2, 1050) == 0, "Exported frame cadence was lost.");
        var stageLayout = Page("WorldPeopleView").FindChild("PeopleStageComposition", true, false) as BoxContainer;
        var dossier = Page("WorldPeopleView").FindChild("PeopleDossier", true, false) as Control;
        var artwork = Page("WorldPeopleView").FindChild("PeopleSceneImage", true, false) as Control;
        AssertNative(stageLayout is not null && dossier is not null && artwork is not null,
            "Character stage is still the narrow artwork strip.");
        foreach (var (width, height, stacked, minimum) in new[]
            { (1280, 720, false, 278), (720, 600, true, 166) })
        {
            GetWindow().Size = new Vector2I(width, height);
            for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var sceneBox = artwork!.GetGlobalRect();
            var dossierBox = dossier!.GetGlobalRect();
            AssertNative(stageLayout!.Vertical == stacked && sceneBox.Size.Y >= minimum &&
                (stacked ? sceneBox.End.Y <= dossierBox.Position.Y : sceneBox.End.X <= dossierBox.Position.X) &&
                sceneBox.Encloses(stage!.GetGlobalRect()) && roster.InspectedId == "keeper",
                $"The portrait and dossier did not keep distinct readable areas at {width}: {sceneBox} / {dossierBox}.");
        }
        GetWindow().Size = new Vector2I(1280, 720);
        Activate(roster.Entry("traveller"));
        AssertNative(stage is { Visible: false }, "Unbound person inherited the previous portrait.");
        Activate(roster.Entry("keeper"));
        AssertNative(stage is { Visible: true }, "Returning to the bound person did not restore the portrait.");
        Activate(Named("WorldOriginal"));
        AssertNative(_native.IsVisibleInTree() && _native.HasFocus(), "Original VM surface was not reachable.");
        Activate(Named("InlineNativeToggle"));
        AssertNative(Page("WorldPeopleView").IsVisibleInTree() && !_native.IsVisibleInTree() &&
            roster.InspectedId == "keeper" && Named("WorldOriginal").HasFocus(),
            "Manual native fallback did not resume the originating people page.");
        Activate(Named("WorldBack"));
        AssertNative(Page("WorldAtlas").IsVisibleInTree() && Named("WorldPeople").HasFocus(),
            "Return from people did not restore the map and focus.");
        Activate(Named("WorldOriginal"));
        Activate(Named("InlineNativeToggle"));
        AssertNative(Page("WorldAtlas").IsVisibleInTree() && Named("WorldOriginal").HasFocus(),
            "Manual native fallback did not resume the atlas at the original entry.");
        Activate(Named("WorldBack"));
        AssertNative(_modern.IsVisibleInTree(), "Returning to reading hid the story.");
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var current = NextBridge.Latest;
        AssertNative(current?.SessionId == frame.SessionId && current.RequestId == frame.RequestId &&
            current.Receipt == frame.Receipt && ReferenceEquals(journal, NextBridge.Journal),
            "Read-only navigation consumed or replaced the native request.");
        // Exercise the real existing INPUTMOUSEKEY fixture through the
        // manual return route, separate from the no-submit checks above.
        Activate(Named("WorldOpen"));
        Activate(Named("WorldPeople"));
        Activate(roster.Entry("keeper"));
        Activate(Named("WorldOriginal"));
        EmueraThread.instance.Input("83", true);
        var pending = await WaitFor(f => f.InputType == "PrimitiveMouseKey" && f.RequiresLegacy);
        await WaitForPresentationAsync(pending);
        AssertNative(pending.SessionId == frame.SessionId && Named("InlineNativeToggle").Disabled &&
            _native.IsVisibleInTree(), "Manual world return hid a forced timed native wait.");
        Activate(_viewToggle);
        AssertNative(_surfaceMode == SurfaceMode.FullNative && _native.IsVisibleInTree(),
            "Forced native wait lost access to the full view.");
        Activate(_viewToggle);
        AssertNative(_surfaceMode == SurfaceMode.InlineNative && _native.IsVisibleInTree() &&
            !_viewport.GuiDisableInput && Named("InlineNativeToggle").Disabled &&
            NextBridge.Latest?.RequestId == pending.RequestId,
            "Full-view return hid or advanced the required native surface.");
        var next = await WaitFor(f => f.SessionId == frame.SessionId && f.RequestId != pending.RequestId &&
            f.InputType == "IntValue" && Transcript(f).Contains("NEXT_PRIMITIVE_DONE"));
        await WaitForPresentationAsync(next);
        Activate(Named("InlineNativeToggle"));
        AssertNative(Page("WorldPeopleView").IsVisibleInTree() && roster.InspectedId is null && Page("WorldHeading").HasFocus(),
            "Resuming after a different native decision retained a stale inspection.");
        Activate(Named("WorldBack"));
        Activate(Named("WorldBack"));
        GD.Print("ERATW_WORKBENCH_NAV:PASS sameVM=true original=true readOnly=true focus=true sameDestination=true portrait=true actorComposition=true resume=true forcedWait=true fullNativeRoundTrip=true");
        return next;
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
            await TestResourceWorkingSetAsync(frame);
            frame = await TestNativeResourceLoopAsync(frame);
            frame = await TestWorldNavigationAsync(frame);
            await TestBackdropCompositionAsync(frame, portrait: false);
            await TestAppearancePersistenceAsync(frame);
            await TestThemePreviewAsync(frame);
            await TestAppearanceKeyboardAsync(frame);
            await TestAccentPreviewAsync(frame);
            await TestReadingFontAsync(frame);
            await TestShortReadingViewportAsync(frame);
            await TestReadingToolOrderAsync(frame);
            await TestShortAppearancePreviewAsync(frame);
            await TestCompactHistoryAsync(frame);
            await TestControllerPanelReturnAsync(frame);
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
            frame = await TestActionPagingAsync(frame);
            frame = await TestWrappedActionAsync(frame);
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
            using var lateA = _backdropProfile is { } profile
                ? await System.Threading.Tasks.Task.Run(() => new BackdropWorkingSet(0, 0).Read(
                    new(_backdropGeneration, System.IO.Path.Combine(profile.Folder, "a.png")),
                    new System.Collections.Generic.HashSet<string>(), default))
                : null;
            frame = await Act(frame, "10", "NEXT_STATE:10:");
            await AssertBackdropAsync(frame, new Color("#245ca0"));
            await TestBackdropCompositionAsync(frame, portrait: true);
            if (lateA is not null)
            {
                AssertNative(lateA.Image is not null && lateA.Digest is not null, "Stale result test has no actual A pixels.");
                var current = _localBackdrop.Texture;
                ApplyBackdropResult(lateA);
                AssertNative(ReferenceEquals(current, _localBackdrop.Texture), "Late A replaced current B.");
                AssertExplorationBackdrops();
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
            frame = await TestBackdropCaptionAsync(frame);
            await AssertBackdropAsync(frame, null);
            if (lateA is not null)
            {
                ApplyBackdropResult(lateA);
                AssertNative(_localBackdrop.Texture is null && _fallbackBackdrop.Visible &&
                    _backdropNotice.Text == "默认背景" && _stageStatus.TooltipText.Contains("未配置", StringComparison.Ordinal),
                    "A stale read replaced the unmapped fallback.");
                frame = await Act(frame, "10", "NEXT_STATE:30:");
                await AssertBackdropAsync(frame, null);
                var timeout = System.Diagnostics.Stopwatch.StartNew();
                while (_backdropNotice.Text != "背景载入失败" && timeout.Elapsed.TotalSeconds < 4)
                    await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(_backdropNotice.Text == "背景载入失败" &&
                    _stageStatus.TooltipText.Contains("缺失", StringComparison.Ordinal) &&
                    _backdropNotice.AccessibilityName == _stageStatus.TooltipText &&
                    _localBackdrop.Texture is null && frame.SessionId == initial.SessionId,
                    "Missing file did not leave usable same-session fallback.");
                GD.Print("ERATW_LOCAL_BACKDROP:PASS twoImages=true staleIgnored=true unmappedFallback=true missingFallback=true sharedExploration=true");
            }
            frame = await Act(frame, "40", "NEXT_LOADED:10:访客🙂");
            AssertNative(Transcript(frame).Contains("NEXT_STATE:10:访客🙂"), "Native saved world was not restored.");
            frame = await TestTimedCueAsync(frame);
            frame = await Act(frame, "50", "NEXT_TIMEOUT");
            frame = await WaitFor(f => Transcript(f).Contains("NEXT_TIMED:99") && f.InputType == "IntValue");
            frame = await TestInputContextAsync(frame);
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
