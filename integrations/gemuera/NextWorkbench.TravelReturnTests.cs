#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestW1WorldFallbackAsync()
    {
        try
        {
            var start = await WaitFor(f => f.RequestId >= 0 && f.FunctionName is "SYSTEM_TITLE" or "MENU");
            if (start.FunctionName == "SYSTEM_TITLE")
                EmueraThread.instance.Input("710", true); // Explicit original author-title choice.
            var original = await WaitFor(f => f.SessionId == start.SessionId && f.RequestId >= 0 && f.FunctionName == "MENU");
            await WaitForPresentationAsync(original);
            AssertNative(original.Region is not { Status: "observed" }, "Fallback verification accidentally loaded H04.");
            foreach (var size in new[] { new Vector2I(720, 600), new Vector2I(1280, 720) })
            {
                GetWindow().Size = size;
                for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                PressW1Button(W1Button("WorldOpen"));
                var hint = FindChild("WorldFallbackTitle", true, false) as Label;
                var native = W1Button("WorldFallbackNative");
                AssertNative(hint is not null && hint.IsVisibleInTree() &&
                    hint.Text.Contains("地图和出口", StringComparison.Ordinal) &&
                    GetViewportRect().Grow(1).Encloses(native.GetGlobalRect()) && _worldAtlas is null,
                    "A real game without map projection did not offer an honest fallback.");
                PressW1Button(native);
                AssertNative(_native.IsVisibleInTree() && _native.HasFocus() &&
                    NextBridge.Latest?.RequestId == original.RequestId && NextBridge.Latest?.Receipt == original.Receipt,
                    "Opening native fallback consumed an original choice.");
                PressW1Button(W1Button("InlineNativeToggle"));
                AssertNative(native.HasFocus() && NextBridge.Latest?.Receipt == original.Receipt,
                    "Unchanged map wait did not restore its original menu entry focus.");
                PressW1Button(W1Button("WorldPeople"));
                AssertNative(hint!.Text.Contains("人物", StringComparison.Ordinal) && native.IsVisibleInTree() &&
                    _worldRoster is null && NextBridge.Latest?.SessionId == original.SessionId,
                    "Missing projection was misrepresented as a real empty roster.");
                PressW1Button(native);
                AssertNative(_native.IsVisibleInTree() && _native.HasFocus() &&
                    NextBridge.Latest?.RequestId == original.RequestId && NextBridge.Latest?.Receipt == original.Receipt,
                    "People fallback did not preserve its native wait.");
                PressW1Button(W1Button("InlineNativeToggle"));
                AssertNative(native.HasFocus() && NextBridge.Latest?.DecisionId == original.DecisionId,
                    "Unchanged people wait did not restore its original menu entry focus.");
                PressW1Button(W1Button("WorldBack"));
                PressW1Button(W1Button("WorldBack"));
            }
            PressW1Button(W1Button("InlineNativeToggle"));
            EmueraThread.instance.Input("602", true);
            var after = await WaitFor(f => f.SessionId == original.SessionId && f.FunctionName == "MENU" &&
                f.RequestId != original.RequestId && f.Lines.Any(line => line.Contains("H04_STATE:1:", StringComparison.Ordinal)));
            await WaitForPresentationAsync(after);
            AssertNative(after.Region is not { Status: "observed" } && after.Receipt is { Value: "602", Outcome: "handled" },
                "The projection-free game could not continue using a real native option.");
            GD.Print("ERATW_W1_WORLD_FALLBACK:PASS noSamples=true nativeMenu=true sameWait=true nativeOption=true twoSizes=true");
            await CloseAsync(0);
        }
        catch (Exception error)
        {
            GD.PushError("ERATW_W1_WORLD_FALLBACK:FAIL " + error);
            await CloseAsync(1);
        }
    }

    private async Task TestW1AuthoredShopSceneAsync(Guid session, string? capture)
    {
        EmueraThread.instance.Input("606", true); // The original authored demonstration, not a product shortcut.
        var opened = await WaitFor(f => f.SessionId == session && f.FunctionName == "SHOW_SHOP" &&
            f.RequestId >= 0 && f.Choices.Any(c => c.Source?.Function == "SHOW_SHOP"));
        await WaitForPresentationAsync(opened);
        var oldSize = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(_stageEyebrow.IsVisibleInTree() && _stageEyebrow.Text.StartsWith("原生商店", StringComparison.Ordinal) &&
                _stageTitle.Text == "Lantern room" && _transcript.Text.Contains("原创摊位 · 河灯陈列", StringComparison.Ordinal) &&
                FindChild("AuthoredShopNote", true, false) is Label { } note && note.IsVisibleInTree() &&
                !_native.IsVisibleInTree() && _readingRail.GetGlobalRect().Grow(1).Encloses(note.GetGlobalRect()) &&
                NextBridge.Latest?.RequestId == opened.RequestId && NextBridge.Latest?.Receipt == opened.Receipt,
                $"The actual authored shop wait did not show its original scene context at {size}.");
        }
        GetWindow().Size = oldSize;
        Button FindOriginal(string label)
        {
            int index = Array.FindIndex(_choiceLabels, visual => visual.Text == label);
            AssertNative(index >= 0, "An original shop choice was lost.");
            return _choiceButtons[index];
        }
        PressW1Button(FindOriginal("查看陈列"));
        var viewed = await WaitFor(f => f.SessionId == session && f.FunctionName == "SHOW_SHOP" &&
            f.InputType == "EnterKey" && f.Choices.Length == 0 && f.RequestId >= 0 &&
            f.RequestId != opened.RequestId && f.Receipt is { Value: "706", Outcome: "handled" });
        await WaitForPresentationAsync(viewed);
        AssertNative(_transcript.Text.Contains("河灯隔着纸罩透出暖光。", StringComparison.Ordinal) &&
            viewed.Region?.Current == opened.Region?.Current, "Original inspect text or position changed unexpectedly.");
        var pauseNote = FindChild("AuthoredShopNote", true, false) as Label;
        AssertNative(pauseNote is { } && pauseNote.IsVisibleInTree() && _stageEyebrow.Text == "原生商店" &&
            _send.IsVisibleInTree() && !_choiceScroll.IsVisibleInTree() &&
            NextBridge.Latest?.RequestId == viewed.RequestId && NextBridge.Latest?.Receipt == viewed.Receipt,
            "The authored no-choice reading wait lost its shop context or offered a non-native choice.");
        await CaptureW1SurfaceAsync(capture, "shop", pauseNote!);
        PressW1Button(_send);
        var returned = await WaitFor(f => f.SessionId == session && f.FunctionName == "SHOW_SHOP" &&
            f.InputType == "IntValue" && f.Choices.Any(c => c.Label == "离开摊位") &&
            f.RequestId >= 0 && f.RequestId != viewed.RequestId);
        await WaitForPresentationAsync(returned);
        AssertNative(_stageEyebrow.Text == "原生商店" && returned.Receipt?.RequestId == viewed.RequestId,
            "Continuing the original prose did not return to the same authored shop menu.");
        PressW1Button(FindOriginal("离开摊位"));
        var left = await WaitFor(f => f.SessionId == session && f.FunctionName == "MENU" && f.RequestId >= 0 &&
            f.Receipt is { Value: "0", Outcome: "handled" });
        await WaitForPresentationAsync(left);
        AssertNative(!_stageEyebrow.Text.Contains("原生商店", StringComparison.Ordinal) &&
            _stageTitle.Text == "Lantern room" &&
            !(FindChild("AuthoredShopNote", true, false) is Control shopNote && shopNote.IsVisibleInTree()) &&
            NextBridge.Latest?.RequestId == left.RequestId,
            "Leaving the original shop retained its context or switched VM.");
        GD.Print("ERATW_W1_AUTHORED_SHOP:PASS authoredWait=true rawInspect=true rawExit=true sameVM=true twoSizes=true noEconomy=true authorPause=true");
    }

    private async Task TestW1EncounterRouteAsync(NativeFrame encounter)
    {
        var original = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(_inlineNativeNotice.IsVisibleInTree() &&
                _inlineNativeNotice.Text.Contains("出发：Lantern room", StringComparison.Ordinal) &&
                _inlineNativeNotice.Text.Contains("拟到：Riverside", StringComparison.Ordinal) &&
                (W1DenseAtlas
                    ? _inlineNativeNotice.Text.Contains("已选路线：沿河绕行，经过芦苇浅滩", StringComparison.Ordinal)
                    : !_inlineNativeNotice.Text.Contains("已选路线：Riverside", StringComparison.Ordinal)) &&
                _inlineNativeNotice.Text.Contains("尚未确认到达", StringComparison.Ordinal) &&
                !_inlineNativeNotice.GetGlobalRect().Intersects(_native.GetGlobalRect()) &&
                _readingRail.GetGlobalRect().Grow(1).Encloses(_inlineNativeNotice.GetGlobalRect()) &&
                _native.HasFocus() && !_native.InputSuspended && _stageTitle.Text == "Lantern room" &&
                NextBridge.Latest?.RequestId == encounter.RequestId && NextBridge.Latest?.Receipt == encounter.Receipt,
                $"The real original encounter lost planned-route context, layout or native input at {size}.");
        }
        GetWindow().Size = original;
        for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        GD.Print("ERATW_W1_ENCOUNTER_ROUTE:PASS origin=true intendedNotArrived=true nativeFocus=true twoSizes=true separateSource=true");
    }

    private async Task<NativeFrame> TestW1ArrivalContextAsync(NativeFrame arrival)
    {
        PressW1Button(W1Button("WorldOriginal"));
        EmueraThread.instance.Input("602", true);
        var across = await WaitFor(f => f.SessionId == arrival.SessionId &&
            f.FunctionName == "MENU" && f.RequestId >= 0 && f.Region?.Current?.Area == 1);
        await WaitForPresentationAsync(across);
        var acrossArt = await RequireW1BackdropAsync(across, 320);
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(across.Region?.Movement is { Progress: "arrived", After.Position.Area: 0 } prior &&
            prior.RequestId == arrival.Region?.Movement?.RequestId && across.Region.Current?.Room == 22 &&
            _worldAtlas?.IsVisibleInTree() == true && !_worldStatus.Text.Contains("已确认到达", StringComparison.Ordinal) &&
            !_backdropArrival && _backdropRevealStart == 0,
            "A stale arrival was applied to an authored area switch with the same room number.");
        RequireW1SharedBackdrop("AtlasSceneImage", acrossArt);
        PressW1Button(W1Button("WorldOriginal"));
        EmueraThread.instance.Input("603", true);
        var back = await WaitFor(f => f.SessionId == arrival.SessionId &&
            f.FunctionName == "MENU" && f.RequestId >= 0 && f.Region?.Current?.Area == 0);
        await WaitForPresentationAsync(back);
        await RequireW1BackdropAsync(back, 256);
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(back.Region?.Movement?.RequestId == arrival.Region?.Movement?.RequestId &&
            !_backdropArrival && _backdropRevealStart == 0 && _worldAtlas?.IsVisibleInTree() == true &&
            NextBridge.Latest?.RequestId == back.RequestId && NextBridge.Latest?.Receipt == back.Receipt,
            "Returning to the original backdrop replayed an already presented arrival or changed input.");
        GD.Print("ERATW_W1_ARRIVAL_CONTEXT:PASS sameRoomOtherArea=true otherArtImmediate=true noReplay=true sameVM=true");
        return back;
    }

    private async Task TestW1AtlasContextAsync(Guid session)
    {
        EmueraThread.instance.Input("605", true); // Original dense-atlas clock repro.
        var map = await WaitFor(f => f.SessionId == session && f.FunctionName == "COM400" &&
            f.RequestId >= 0 && f.TimeoutMs == 900 && f.Region?.Candidates.Any(c => c.Value == "22") == true);
        await WaitForPresentationAsync(map);
        PressW1Button(W1Button("WorldOpen"));
        var atlas = _worldAtlas;
        var zoom = W1Button("AtlasFocus");
        var route = map.Region!.Candidates.Single(c => c.Value == "22");
        var row = W1Button($"List_native_{route.ChoiceIndex}");
        PressW1Button(zoom);
        PressW1Button(row);
        AssertNative(_depart.IsVisibleInTree() && !_depart.Disabled && row.HasFocus() && zoom.ButtonPressed,
            "The original map did not start with an inspected route and nearby view.");
        long? initialTime = map.Region.Current?.Time;
        var tick = await WaitFor(f => f.SessionId == session && f.FunctionName == "COM400" &&
            f.RequestId >= 0 && f.Region?.Current?.Time == initialTime + 1);
        await WaitForPresentationAsync(tick);
        var status = FindChild("AtlasCurrentContext", true, false) as Label;
        AssertNative(tick.DecisionId != map.DecisionId && tick.Region!.Current!.Room == map.Region.Current?.Room &&
            !NextBridge.Choose(map.DecisionId!, route.Value) && !_depart.IsVisibleInTree() && _exitIntent is null &&
            _worldAtlas?.Selection is null,
            "The changed native clock should invalidate the queued-capable exit, not move or replay it.");
        AssertNative(ReferenceEquals(atlas, _worldAtlas) && zoom.ButtonPressed && row.HasFocus() &&
            status is not null && status.Text.Contains($"原生时间 {initialTime + 1}", StringComparison.Ordinal),
            "Native time refresh rebuilt the map and lost view or focus instead of updating the header.");

        PressW1Button(W1Button("WorldOriginal"));
        EmueraThread.instance.Input("100", true);
        var back = await WaitFor(f => f.SessionId == session && f.FunctionName == "MENU" && f.RequestId >= 0);
        await WaitForPresentationAsync(back);
        PressW1Button(W1Button("InlineNativeToggle"));
        PressW1Button(W1Button("WorldBack"));
        GD.Print("ERATW_W1_ATLAS_CONTEXT:PASS nativeClock=true stayedInPlace=true viewPreserved=true focusPreserved=true oldChoiceCleared=true");
    }

    private async Task TestW1WithdrawnAtlasFocusAsync(Guid session)
    {
        var oldSize = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(720, 600), new Vector2I(1280, 720) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            EmueraThread.instance.Input("607", true);
            var map = await WaitFor(f => f.SessionId == session && f.FunctionName == "COM400" &&
                f.TimeoutMs == 900 && f.RequestId >= 0 && f.Region?.Candidates.Any(c => c.Value == "22") == true);
            await WaitForPresentationAsync(map);
            PressW1Button(W1Button("WorldOpen"));
            var atlas = _worldAtlas;
            var candidate = map.Region!.Candidates.Single(c => c.Value == "22");
            var focusRow = W1Button($"List_native_{candidate.ChoiceIndex}");
            PressW1Button(focusRow);
            AssertNative(focusRow.HasFocus() && _depart.IsVisibleInTree() && !_depart.Disabled,
                "The original withdrawal test did not start with an inspected and focused route.");

            var refreshed = await WaitFor(f => f.SessionId == session && f.FunctionName == "COM400" &&
                f.RequestId > map.RequestId && f.Region is { } region && region.Candidates.All(c => c.Value != "22"));
            await WaitForPresentationAsync(refreshed);
            AssertNative(!ReferenceEquals(atlas, _worldAtlas) && _worldPage == WorldPage.Atlas &&
                !NativeSurfaceActive && refreshed.DecisionId != map.DecisionId &&
                refreshed.Region!.Current!.Room == map.Region.Current?.Room &&
                refreshed.Region.Current.Time == map.Region.Current?.Time + 1 &&
                refreshed.Receipt == map.Receipt && _exitIntent is null &&
                _worldAtlas?.Selection is null && !_depart.IsVisibleInTree(),
                "The original withdrawal must refresh the map without moving, selecting, or consuming an action.");
            AssertNative(GetWindow().Size == size && _worldHeading.HasFocus(),
                $"A withdrawn atlas row left no safe keyboard return at {size}.");

            PressW1Button(W1Button("WorldOriginal"));
            await WaitForFreshW1TimedMapAsync(refreshed);
            EmueraThread.instance.Input("100", true);
            var back = await WaitFor(f => f.SessionId == session && f.FunctionName == "MENU" &&
                f.RequestId > refreshed.RequestId);
            await WaitForPresentationAsync(back);
            PressW1Button(W1Button("InlineNativeToggle"));
            PressW1Button(W1Button("WorldBack"));
        }
        GetWindow().Size = oldSize;
        GD.Print("ERATW_W1_ATLAS_WITHDRAW_FOCUS:PASS nativeWithdrawal=true safeHeading=true twoSizes=true noAction=true");
    }

    private async Task TestW1ExpiredExitAsync(Guid session)
    {
        EmueraThread.instance.Input("400", true);
        var map = await WaitFor(f => f.SessionId == session && f.FunctionName == "COM400" &&
            f.RequestId >= 0 && f.Region?.Candidates.Any(c => c.Value == "22") == true);
        await WaitForPresentationAsync(map);
        PressW1Button(W1Button("WorldOpen"));
        var route = map.Region!.Candidates.Single(c => c.Value == "22");
        PressW1Button(W1Button($"List_native_{route.ChoiceIndex}"));
        await WaitFor(f => f.DecisionId == map.DecisionId && f.RequestId != map.RequestId);
        Guid intent = EmueraThread.instance.AssertNextObservedChoiceStales(() =>
            PressW1Button(W1Button("ConfirmWorldExit")));
        var refused = await WaitFor(f => f.Receipt?.IntentId == intent);
        await WaitForPresentationAsync(refused);
        AssertNative(refused.Receipt is { Outcome: "stale-before-consumption", Value: "22" } &&
            refused.Region?.Current == map.Region.Current && refused.Region?.Movement?.Progress != "in-progress" &&
            _native.IsVisibleInTree() && _inlineNativeNotice.Text.Contains("原生未执行", StringComparison.Ordinal),
            "An actual stale native exit did not explain why no movement began.");
        var refreshed = await WaitFor(f => f.SessionId == session && f.FunctionName == "COM400" &&
            f.RequestId != refused.RequestId && f.Receipt?.IntentId == intent);
        await WaitForPresentationAsync(refreshed);
        AssertNative(_inlineNativeNotice.Text.Contains("原生未执行", StringComparison.Ordinal) &&
            refreshed.Receipt?.IntentId == intent && refreshed.Region?.Current == refused.Region?.Current,
            "A timed redraw erased the refusal or retried the route.");

        // A different, explicit native decision consumes the Back choice.
        EmueraThread.instance.Input("100", true);
        var back = await WaitFor(f => f.SessionId == session && f.FunctionName == "MENU" &&
            f.RequestId >= 0 && f.Receipt is { Value: "100", Outcome: "handled" });
        await WaitForPresentationAsync(back);
        AssertNative(!_inlineNativeNotice.Text.Contains("原生未执行", StringComparison.Ordinal),
            "An unrelated native choice carried a stale exit message.");
        PressW1Button(W1Button("InlineNativeToggle"));
        PressW1Button(W1Button("WorldBack"));
        Godot.GD.Print("ERATW_W1_EXPIRED_EXIT:PASS realReceipt=true noMove=true redrawStable=true explicitBack=true");
    }

    // Scope: successful scripted inputs in this original timed fixture.
    // A request merely different from the map-opening request can already
    // be about to expire once navigation and resizing have finished.
    private async Task<NativeFrame> WaitForFreshW1TimedMapAsync(NativeFrame opened)
    {
        var anchor = NextBridge.Latest;
        if (anchor is not { Ended: false, FunctionName: "COM400", TimeoutMs: > 0, DecisionId: not null } ||
            anchor.SessionId != opened.SessionId || anchor.DecisionId != opened.DecisionId)
            throw new InvalidOperationException("A timed map action needs the original displayed decision.");
        var ready = await WaitFor(f => f.SessionId == anchor.SessionId &&
            f.DecisionId == anchor.DecisionId && f.RequestId > anchor.RequestId && f.Revision > anchor.Revision &&
            f is { Ended: false, FunctionName: "COM400", TimeoutMs: > 0 } &&
            _shown is { } shown && shown.SessionId == f.SessionId &&
            shown.RequestId == f.RequestId && shown.Revision == f.Revision);
        return ready;
    }

    private async Task TestW1VisibleNamesakesAsync(Guid session)
    {
        EmueraThread.instance.Input("608", true);
        var shared = await WaitFor(f => f.SessionId == session && f.RequestId >= 0 &&
            f.FunctionName == "MENU" && f.Region is { } region && region.People.Count(p => p.Name == "Gardener") == 2);
        await WaitForPresentationAsync(shared);
        PressW1Button(W1Button("WorldOpen"));
        var overview = FindChild("AtlasOverviewToggle", true, false) as Button;
        var rail = FindChild("AtlasOverview", true, false) as Control;
        AssertNative(overview is { Visible: true, ButtonPressed: false } &&
            rail is not null && !rail.IsVisibleInTree(), "ATLAS_OVERVIEW: a new session starts with the atlas overview folded.");
        PressW1Button(overview!);
        AssertNative(rail!.IsVisibleInTree() && NextBridge.Latest?.RequestId == shared.RequestId &&
            NextBridge.Latest?.Receipt == shared.Receipt, "ATLAS_OVERVIEW: expanding only reveals information.");
        PressW1Button(overview!);
        AssertNative(!rail.IsVisibleInTree() && overview!.HasFocus() &&
            NextBridge.Latest?.Receipt == shared.Receipt, "ATLAS_OVERVIEW: folding returns focus without input.");
        PressW1Button(overview!);
        var preview = FindChild("AtlasPeopleEntries", true, false);
        var entries = preview?.GetChildren().OfType<Button>().ToArray() ?? [];
        AssertNative(entries.Length == 2 && entries.All(e => e.IsVisibleInTree()) &&
            entries[0].AccessibilityName != entries[1].AccessibilityName,
            "ATLAS_PERSON_DETAIL_MISSING: two observed namesakes need distinct direct-focus controls.");
        var atlasSize = GetWindow().Size;
        var nativeTarget = shared.Region!.People.SingleOrDefault(p => p.IsTarget)?.Id;
        foreach (var size in new[] { new Vector2I(720, 600), new Vector2I(1280, 720) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var visited = new HashSet<string>();
            foreach (var entry in entries)
            {
                int atlasScroll = _worldScroll.ScrollVertical;
                PressW1Button(entry);
                var person = _worldRoster?.InspectedId;
                AssertNative(_worldPage == WorldPage.People && person is not null && visited.Add(person) &&
                    _worldRoster!.Entry(person).HasFocus() && entry.AccessibilityName == "查看 " + _worldRoster.InspectedName &&
                    NextBridge.Latest is { } after && after.SessionId == shared.SessionId &&
                    after.RequestId == shared.RequestId && after.Receipt == shared.Receipt &&
                    after.Region?.People.SingleOrDefault(p => p.IsTarget)?.Id == nativeTarget,
                    "Map person shortcut did not open the matching read-only dossier.");
                PressW1Button(W1Button("WorldBack"));
                for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(_worldPage == WorldPage.Atlas && entry.HasFocus() &&
                    _worldScroll.ScrollVertical == atlasScroll && NextBridge.Latest?.Receipt == shared.Receipt,
                    "Map person shortcut did not restore its atlas focus and scroll.");
            }
        }
        GetWindow().Size = atlasSize;
        GD.Print("ERATW_W1_ATLAS_PERSON_DETAILS:PASS namesakes=true sameWait=true focusReturn=true twoSizes=true");
        PressW1Button(W1Button("WorldPeople"));
        var people = shared.Region!.People.Where(p => p.Name == "Gardener").ToArray();
        var firstRow = _worldRoster!.Entry(people[0].Id);
        var secondRow = _worldRoster.Entry(people[1].Id);
        var savedSize = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(720, 600), new Vector2I(1280, 720) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(GetWindow().Size == size && firstRow.IsVisibleInTree() && secondRow.IsVisibleInTree() &&
                firstRow.AccessibilityName != secondRow.AccessibilityName &&
                firstRow.AccessibilityName.Contains("同名", StringComparison.Ordinal) &&
                secondRow.AccessibilityName.Contains("同名", StringComparison.Ordinal),
                $"Different live roster identities had an indistinguishable namesake label at {size}.");
            foreach (var (person, row) in new[] { (people[0], firstRow), (people[1], secondRow) })
            {
                PressW1Button(row);
                AssertNative(row.HasFocus() && _worldRoster.InspectedId == person.Id &&
                    _worldRoster.InspectedName.Contains("同名", StringComparison.Ordinal) &&
                    row.AccessibilityName == "查看 " + _worldRoster.InspectedName &&
                    NextBridge.Latest?.RequestId == shared.RequestId && NextBridge.Latest?.Receipt == shared.Receipt,
                    "Inspecting a namesake crossed identity, lost focus, or consumed native input.");
            }
        }
        GetWindow().Size = savedSize;

        PressW1Button(W1Button("WorldOriginal"));
        EmueraThread.instance.Input("609", true);
        var separated = await WaitFor(f => f.SessionId == session && f.RequestId > shared.RequestId &&
            f.FunctionName == "MENU" && f.Region?.People.Any(p => p.Id == people[0].Id && p.Name == "Visitor") == true);
        await WaitForPresentationAsync(separated);
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(_worldPage == WorldPage.People && _worldRoster.Entry(people[0].Id) == firstRow &&
            _worldRoster.Entry(people[1].Id) == secondRow && firstRow.AccessibilityName == "查看 Visitor" &&
            secondRow.AccessibilityName == "查看 Gardener",
            "Old same-name labels survived the authoritative visible-name refresh.");
        PressW1Button(W1Button("WorldBack"));
        var withdrawn = FindChild("AtlasPeopleEntries", true, false)!.GetChildren()
            .OfType<Button>().Single(entry => entry.Text == "Gardener");
        EmueraThread.instance.Input("610", true);
        // Keep the atlas one frame behind the actual original VM. This is a
        // controlled UI delivery order, not a claim about physical timing.
        AssertNative(System.Threading.SpinWait.SpinUntil(() =>
            NextBridge.Latest is { } live && live.SessionId == session && live.RequestId > separated.RequestId &&
                live.FunctionName == "MENU" && live.Region is { } region &&
                region.People.All(person => person.Id != people[1].Id), 4000),
            "The original fixture did not withdraw the observed Gardener.");
        var afterDeparture = NextBridge.Latest!;
        PressW1Button(withdrawn);
        AssertNative(_worldPage == WorldPage.Atlas && NextBridge.Latest?.Receipt == afterDeparture.Receipt,
            "A stale map shortcut opened a departed person or submitted another input.");
        await WaitForPresentationAsync(afterDeparture);
        AssertNative(!GodotObject.IsInstanceValid(withdrawn) || !withdrawn.IsInsideTree(),
            "A departed person still had an atlas entry.");
        PressW1Button(W1Button("WorldOriginal"));
        EmueraThread.instance.Input("611", true);
        var restored = await WaitFor(f => f.SessionId == session && f.RequestId > afterDeparture.RequestId &&
            f.FunctionName == "MENU" && f.Region?.People.Any(person => person.Id == people[1].Id) == true);
        await WaitForPresentationAsync(restored);
        PressW1Button(W1Button("InlineNativeToggle"));
        PressW1Button(W1Button("WorldBack"));
        GD.Print("ERATW_W1_ATLAS_PERSON_WITHDRAWN:PASS authoredDeparture=true staleClickIgnored=true");
        GD.Print("ERATW_W1_NAMESAKES:PASS actualObserved=true twoSizes=true separateIdentity=true noConsumedInput=true clearOnRename=true");
    }

    private async Task TestW1TravelRecoveryAsync(NativeFrame first)
    {
        await TestW1VisibleNamesakesAsync(first.SessionId);
        // An ambiguous entry is exercised in the original menu, not guessed
        // by the modern atlas. The switch and return never submit a choice.
        PressW1Button(W1Button("WorldOpen"));
        var originalEntry = W1Button("WorldOriginal");
        var untouched = NextBridge.Latest!;
        var peoplePeek = FindChild("AtlasPeoplePreview", true, false) as Label;
        AssertNative(untouched.Region?.People.Any(p => p.Name == "Gardener") == true &&
            untouched.Region.People.All(p => p.Name != "Unseen keeper"),
            "Original map roster check did not begin in the authored visible company.");
        var priorSize = GetWindow().Size;
        foreach (var size in new[] { new Vector2I(720, 600), new Vector2I(1280, 720) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            var header = FindChild("AtlasCurrentContext", true, false) as Label;
            var guide = FindChild("AtlasNoObservedExits", true, false) as Label;
            var sideEntry = FindChild("AtlasOpenOriginalMenu", true, false) as Button;
            AssertNative(untouched.Region?.Candidates.All(c => c.Kind != "exit") == true &&
                guide is not null && sideEntry is not null && guide.IsVisibleInTree() &&
                guide.Text.Contains("还没有观察到出口", StringComparison.Ordinal) &&
                _worldScroll.GetGlobalRect().Grow(1).Encloses(sideEntry.GetGlobalRect()) &&
                !_depart.IsVisibleInTree(), $"Map with an observed position but no exit candidates gave no honest way forward at {size}: " +
                $"side {sideEntry?.GetGlobalRect()}, scroll {_worldScroll.GetGlobalRect()}, guide={guide?.Text}, " +
                $"exitCandidates={untouched.Region?.Candidates.Count(c => c.Kind == "exit")}, depart={_depart.IsVisibleInTree()}.");
            PressW1Button(sideEntry!);
            AssertNative(_native.HasFocus() && NextBridge.Latest?.RequestId == untouched.RequestId &&
                NextBridge.Latest?.DecisionId == untouched.DecisionId && NextBridge.Latest?.Receipt == untouched.Receipt,
                "Opening the contextual native entry submitted a game action.");
            PressW1Button(W1Button("InlineNativeToggle"));
            AssertNative(sideEntry!.HasFocus() && NextBridge.Latest?.Receipt == untouched.Receipt,
                "The same unchanged original wait lost the contextual entry focus.");
            var links = FindChild("AtlasPeopleEntries", true, false)?.GetChildren().OfType<Button>()
                .Where(link => link.IsVisibleInTree()).Select(link => link.Text).ToArray() ?? [];
            AssertNative(peoplePeek is { MouseFilter: MouseFilterEnum.Ignore, ClipText: true } &&
                peoplePeek.IsVisibleInTree() && links.Contains("Gardener") && links.Contains("Visitor") &&
                !links.Contains("Unseen keeper") &&
                header is not null && peoplePeek.GetGlobalRect().Position.Y >= header.GetGlobalRect().End.Y &&
                _worldScroll.GetGlobalRect().Grow(1).Encloses(peoplePeek.GetGlobalRect()) &&
                NextBridge.Latest?.RequestId == untouched.RequestId && NextBridge.Latest?.Receipt == untouched.Receipt,
                $"Known people did not have a read-only, visible atlas preview at {size}.");
        }
        GetWindow().Size = priorSize;
        PressW1Button(W1Button("WorldPeople"));
        AssertNative(_worldRoster is { Visible: true } && !peoplePeek!.IsVisibleInTree() &&
            NextBridge.Latest?.DecisionId == untouched.DecisionId && NextBridge.Latest?.Receipt == untouched.Receipt,
            "Opening the full original roster kept the map preview or consumed a choice.");
        PressW1Button(W1Button("WorldBack"));
        GD.Print("ERATW_W1_ATLAS_ROSTER:PASS originalNames=true unseenHidden=true twoSizes=true sameWait=true fullRoster=true");
        GD.Print("ERATW_W1_ROUTE_PANEL:PASS observedLocation=true candidatesUnknown=true nativeEntry=true noInput=true twoSizes=true");
        PressW1Button(originalEntry);
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(_worldPage == WorldPage.Atlas && originalEntry.HasFocus() &&
            NextBridge.Latest?.RequestId == untouched.RequestId &&
            NextBridge.Latest?.DecisionId == untouched.DecisionId && NextBridge.Latest?.Receipt == untouched.Receipt,
            "The observed map did not return keyboard focus to its same-wait original menu entry.");
        PressW1Button(originalEntry);
        EmueraThread.instance.Input("400", true);
        var originalMap = await WaitFor(f => f.SessionId == first.SessionId &&
            f.FunctionName == "COM400" && f.RequestId >= 0 && f.Region?.Candidates.Count(c => c.Value == "99") == 2);
        await WaitForPresentationAsync(originalMap);
        var oldSize = GetWindow().Size;
        var exitCount = originalMap.Region!.Candidates.Count(candidate => candidate.Kind == "exit");
        foreach (var size in new[] { new Vector2I(1280, 720), new Vector2I(720, 600) })
        {
            GetWindow().Size = size;
            for (int i = 0; i < 4; ++i) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(_inlineNativeNotice.IsVisibleInTree() &&
                _inlineNativeNotice.Text.Contains("当前位置：Lantern room", StringComparison.Ordinal) &&
                _inlineNativeNotice.Text.Contains($"已观察 {exitCount} 个原生出口选项", StringComparison.Ordinal) &&
                _inlineNativeNotice.Text.Contains("同值选项请在原生区区分", StringComparison.Ordinal) &&
                !_inlineNativeNotice.GetGlobalRect().Intersects(_native.GetGlobalRect()) &&
                _readingRail.GetGlobalRect().Grow(1).Encloses(_inlineNativeNotice.GetGlobalRect()) &&
                _native.HasFocus() && !_native.InputSuspended &&
                NextBridge.Latest?.DecisionId == originalMap.DecisionId && NextBridge.Latest?.Receipt == originalMap.Receipt,
                $"The actual timed native atlas did not preserve readable route context and original focus at {size}.");
        }
        GetWindow().Size = oldSize;
        var alreadyRedisplayed = await WaitFor(f => f.SessionId == originalMap.SessionId &&
            f.DecisionId == originalMap.DecisionId && f.RequestId > originalMap.RequestId);
        var readyToDeliver = await WaitForFreshW1TimedMapAsync(originalMap);
        AssertNative(readyToDeliver.RequestId > alreadyRedisplayed.RequestId,
            $"Expected a new native wait after capturing the redisplay; anchor={alreadyRedisplayed.RequestId} returned={readyToDeliver.RequestId}.");
        EmueraThread.instance.Input("99", true);
        GD.Print($"ERATW_W1_TIMED_FIXTURE:PASS anchor={alreadyRedisplayed.RequestId} ready={readyToDeliver.RequestId}");
        GD.Print("ERATW_W1_NATIVE_MAP_PEEK:PASS observedContext=true duplicatesKept=true scopeReadOnly=true twoSizes=true");
        var denied = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.RequestId != originalMap.RequestId && f.Lines.Any(l => l.Contains("H04_DENIED", StringComparison.Ordinal)));
        await WaitForPresentationAsync(denied);
        AssertNative(_native.IsVisibleInTree() && denied.Region?.Current?.Room == 53 &&
            denied.Region.Movement is null && denied.Region.Gates.Any(g => g.Kind == "MAP_CAN_MOVE" && g.Result == 0),
            "The real original gate denial did not preserve the location and original input surface.");
        AssertNative(!_inlineNativeNotice.Text.Contains("原生出口选项", StringComparison.Ordinal),
            "The native refusal wait retained the previous map menu context.");
        EmueraThread.instance.Input("0", true);
        var backMenu = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.RequestId != denied.RequestId && f.FunctionName == "COM400");
        await WaitForFreshW1TimedMapAsync(backMenu);
        EmueraThread.instance.Input("100", true);
        var back = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.FunctionName == "MENU" && f.RequestId != first.RequestId);
        await WaitForPresentationAsync(back);
        var mapReturn = W1Button("InlineNativeToggle");
        string destination = mapReturn.Text;
        PressW1Button(mapReturn);
        AssertNative(destination == "返回地图" && _worldAtlas is { Visible: true } &&
            _worldHeading.HasFocus() && NextBridge.Latest?.RequestId == back.RequestId,
            "Returning after denial did not announce the atlas, restore ordinary focus, or preserve native input.");
        PressW1Button(W1Button("WorldBack"));

        EmueraThread.instance.Input("400", true);
        var map = await WaitFor(f => f.SessionId == first.SessionId && f.FunctionName == "COM400" &&
            f.RequestId >= 0 && f.Region?.Candidates.Any(c => c.Value == "22") == true);
        await WaitForPresentationAsync(map);
        PressW1Button(W1Button("WorldOpen"));
        var route = map.Region!.Candidates.Single(c => c.Value == "22");
        PressW1Button(W1Button($"List_native_{route.ChoiceIndex}"));
        // Observe the next redisplay from this moment, then press just once.
        var confirm = W1Button("ConfirmWorldExit");
        await WaitForFreshW1TimedMapAsync(map);
        PressW1Button(confirm);
        var encounter = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.Region?.Movement?.Progress == "in-progress");
        await WaitForPresentationAsync(encounter);
        AssertNative(encounter.Region!.Current?.Room == 53 && _native.IsVisibleInTree() &&
            !NextBridge.Choose(map.DecisionId!, "22"), "A move transport receipt was treated as final or allowed twice.");
        EmueraThread.instance.Input("2", true);
        var stopped = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.FunctionName == "MENU" && f.Region?.Movement?.Progress == "interrupted-or-diverted");
        await WaitForPresentationAsync(stopped);
        AssertNative(stopped.Region!.Current is { Room: 53, Time: 421 } &&
            stopped.Region.Movement?.Destination == 22, "Stop here should preserve location despite real native time cost.");
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(_worldAtlas is { Visible: true } && !W1Button("ConfirmWorldExit").IsVisibleInTree() &&
            _worldStatus.Text.Contains("当前位置：Lantern room", StringComparison.Ordinal) &&
            _worldStatus.Text.Contains("重新选路", StringComparison.Ordinal) &&
            !_worldStatus.Text.Contains("Riverside", StringComparison.Ordinal) &&
            NextBridge.Latest?.RequestId == stopped.RequestId && _worldHeading.HasFocus(),
            "Interrupted atlas did not show the observed place with a safe route back to the original menu.");
        PressW1Button(W1Button("WorldBack"));
        AssertNative(_stageTitle.Text == "Lantern room" && NextBridge.Latest?.RequestId == stopped.RequestId,
            "Returning to reading after native interruption predicted arrival or advanced input.");
        Godot.GD.Print("ERATW_W1_TRAVEL_RECOVERY:PASS deniedNative=true interrupted=true actualLocation=true timeObserved=true safeReturn=true sameVM=true");
    }
}
