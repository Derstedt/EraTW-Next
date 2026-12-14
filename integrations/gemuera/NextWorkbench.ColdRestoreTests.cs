#nullable enable
using System;
using System.Linq;
using System.IO;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private static string W1ObservedSnapshot(NativeFrame frame, bool includeIdentity = true)
    {
        var region = frame.Region ?? throw new InvalidOperationException("No H04 observation.");
        var position = region.Current ?? throw new InvalidOperationException("No observed position.");
        return JsonSerializer.Serialize(new
        {
            session = includeIdentity ? frame.SessionId : (Guid?)null,
            decision = includeIdentity ? frame.DecisionId : null,
            position,
            // A person ID carries the live session; only the actual observed
            // slot, name, target and public-to-this-menu fields persist.
            people = region.People.Select(p => new
            {
                p.Index, p.Number, p.Name, p.IsTarget,
                fields = p.Fields.Select(f => new { f.Variable, f.Indices, f.Value, f.Unit }),
            }),
        });
    }

    private async Task<NativeFrame> SaveW1WorldAsync(NativeFrame before)
    {
        PressW1Button(W1Button("WorldOriginal"));
        EmueraThread.instance.Input("600", true);
        var saved = await WaitFor(f => f.SessionId == before.SessionId && f.RequestId != before.RequestId &&
            f.RequestId >= 0 && f.FunctionName == "MENU" && f.Receipt is { Value: "600", Outcome: "handled" });
        await WaitForPresentationAsync(saved);
        AssertNative(saved.Region?.Current?.Room == 22 &&
            saved.Region.People.Any(p => p.IsTarget && p.Name == "Gardener"),
            "Original save did not follow the completed workbench trip.");
        GD.Print("ERATW_W1_SAVED:" + W1ObservedSnapshot(saved));
        return saved;
    }

    private async Task TestWarmRestoreWorkbenchAsync(NativeFrame saved)
    {
        AssertNative(saved.Region?.ProfileId == "original-neutral-W1", "Warm restore checks use the original fixture only.");
        string[] SaveDigests() => Directory.EnumerateFiles(_gameRoot, "save01.*", SearchOption.AllDirectories)
            .Order(StringComparer.Ordinal).Select(path => Convert.ToHexString(SHA256.HashData(System.IO.File.ReadAllBytes(path))))
            .ToArray();
        var bytes = SaveDigests();
        AssertNative(bytes.Length > 0, "The original save did not exist before warm restore.");

        // Move the actual native world away from the saved position before
        // loading. Reopening an unchanged menu would not prove rollback.
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(FindChild("RecentConversationObservation", true, false) is not Label { Visible: true },
            "A prior call's player readings survived the next original decision after Save.");
        PressW1Button(W1Button("WorldBack"));
        if (W1ObservedBackdrop)
        {
            PressW1Button(W1Button("PaletteOpen"));
            PressW1Button(W1Button("PaletteReduceMotion"));
            PressW1Button(W1Button("PaletteApply"));
            AssertNative(ReduceMotion && NextBridge.Latest?.RequestId == saved.RequestId,
                "Enabling reduced motion before travel changed native input.");
        }
        EmueraThread.instance.Input("400", true);
        var map = await WaitFor(f => f.SessionId == saved.SessionId && f.FunctionName == "COM400" &&
            f.Region?.Candidates.Any(c => c.Kind == "exit" && c.Value == "53") == true);
        await WaitForPresentationAsync(map);
        PressW1Button(W1Button("WorldOpen"));
        var lantern = map.Region!.Candidates.Single(c => c.Kind == "exit" && c.Value == "53");
        PressW1Button(W1Button($"List_native_{lantern.ChoiceIndex}"));
        PressW1Button(W1Button("ConfirmWorldExit"));
        var encounter = await WaitFor(f => f.SessionId == saved.SessionId && f.Region?.Movement?.Progress == "in-progress");
        await WaitForPresentationAsync(encounter);
        EmueraThread.instance.Input("1", true);
        var away = await WaitFor(f => f.SessionId == saved.SessionId && f.FunctionName == "MENU" &&
            f.Region?.Current?.Room == 53 && f.Region.Movement?.Progress == "arrived");
        await WaitForPresentationAsync(away);
        var awayArt = await RequireW1BackdropAsync(away, 192);
        if (awayArt is not null)
        {
            AssertNative(_localBackdrop.SelfModulate.A == 1 &&
                (FindChild("AtlasSceneImage", true, false) as TextureRect)?.SelfModulate.A == 1 &&
                (FindChild("PeopleSceneImage", true, false) as TextureRect)?.SelfModulate.A == 1,
                "Reduced motion did not show the new observed backdrop immediately.");
            GD.Print("ERATW_W1_BACKDROP_REDUCED:PASS newSceneImmediate=true");
        }
        AssertNative(_stageTitle.Text == "Lantern room" && away.Region!.Current!.Time != saved.Region!.Current!.Time,
            "The warm-load test did not actually leave the saved world state.");
        PressW1Button(W1Button("InlineNativeToggle"));
        RequireW1SharedBackdrop("AtlasSceneImage", awayArt);
        PressW1Button(W1Button("WorldPeople"));
        var visitor = away.Region.People.Single(person => person.Index == 0);
        PressW1Button(_worldRoster!.Entry(visitor.Id));
        AssertNative(_worldRoster.InspectedId == visitor.Id && NextBridge.Latest?.RequestId == away.RequestId,
            "The future person selection was not present before warm load.");
        PressW1Button(W1Button("WorldOriginal"));
        var existingHost = _nativeMain;
        EmueraThread.instance.Input("601", true);
        var restored = await WaitFor(f => f.SessionId == saved.SessionId && f.RequestId != away.RequestId &&
            f.FunctionName == "MENU" && f.Region?.Current?.Room == 22);
        await WaitForPresentationAsync(restored);
        var restoredArt = await RequireW1BackdropAsync(restored, 256);
        AssertNative(restoredArt is null || _localBackdrop.SelfModulate.A == 1,
            "Native LOAD replayed a travel reveal from a future place.");
        AssertNative(ReferenceEquals(_nativeMain, existingHost) && restored.DecisionId != away.DecisionId &&
            W1ObservedSnapshot(restored, includeIdentity: false) == W1ObservedSnapshot(saved, includeIdentity: false) &&
            restored.Region!.Movement is null && restored.Region.Action is null &&
            _stageTitle.Text == "Riverside" && bytes.SequenceEqual(SaveDigests()) &&
            !NextBridge.Choose(away.DecisionId!, "300"),
            "Warm load failed to discard the future state, preserve the native save or reject old input.");
        PressW1Button(W1Button("InlineNativeToggle"));
        RequireW1SharedBackdrop("PeopleSceneImage", restoredArt);
        AssertNative(_worldPage == WorldPage.People && _worldRoster?.InspectedId is null &&
            FindChild("RecentConversationHistory", true, false) is not Button { Visible: true } &&
            FindChild("RecentConversationObservation", true, false) is not Label { Visible: true } &&
            NextBridge.Latest?.RequestId == restored.RequestId,
            "Warm load revived an obsolete person selection or recent-conversation shortcut.");
        PressW1Button(W1Button("WorldBack"));
        RequireW1SharedBackdrop("AtlasSceneImage", restoredArt);
        GD.Print("ERATW_W1_WARM_RESTORE:PASS sameHost=true sameSession=true newDecision=true " +
            "rewoundPositionAndPeople=true saveBytes=true oldDecisionRefused=true");
    }

    private async Task TestColdRestoreWorkbenchAsync(string oldDecision)
    {
        try
        {
            await ExerciseW1AuthorTitleAsync();
            var fresh = await WaitFor(f => f.FunctionName == "MENU" && f.Region?.Current?.Room == 53 &&
                f.RequestId >= 0);
            await WaitForPresentationAsync(fresh);
            AssertNative(GetWindow().Size == new Vector2I(1280, 720) &&
                GetViewportRect().Size == new Vector2(1280, 720),
                $"Native relaunch changed the requested size: root={GetWindow().Size}, viewport={GetViewportRect().Size}");
            GD.Print($"ERATW_W1_WINDOW:PASS root={GetWindow().Size} viewport={GetViewportRect().Size}");
            AssertNative(fresh.Region!.People.Any(p => p.IsTarget && p.Index == 0) &&
                fresh.Region.Movement is null && fresh.Region.Action is null && _stageTitle.Text == "Lantern room",
                "Second process did not open the original fresh-game menu.");
            var initialArt = await RequireW1BackdropAsync(fresh, 192);
            AssertNative(initialArt is null || (!ReduceMotion && _localBackdrop.SelfModulate.A == 1),
                "A fresh launch was treated as travel, or test motion leaked across processes.");
            PressW1Button(W1Button("WorldOpen"));
            PressW1Button(W1Button("WorldOriginal"));
            AssertNative(!NextBridge.Choose(oldDecision, "300"), "A previous process's decision could be submitted.");
            EmueraThread.instance.Input("601", true);
            var restored = await WaitFor(f => f.SessionId == fresh.SessionId && f.RequestId >= 0 &&
                f.RequestId != fresh.RequestId && f.FunctionName == "MENU" && f.Region?.Current?.Room == 22);
            await WaitForPresentationAsync(restored);
            var restoredArt = await RequireW1BackdropAsync(restored, 256);
            AssertNative(restoredArt is null || _localBackdrop.SelfModulate.A == 1,
                "Cold native LOAD was treated as travel despite no arrival.");
            AssertNative(restored.Region!.Movement is null && restored.Region.Action is null && _stageTitle.Text == "Riverside",
                "Native load retained a previous action fact or scene title.");
            PressW1Button(W1Button("InlineNativeToggle"));
            AssertNative(_worldAtlas is { Visible: true } atlas &&
                atlas.FindChild("AtlasCurrentContext", true, false) is Label { Visible: true } label &&
                label.Text.Contains("Riverside", StringComparison.Ordinal) &&
                !atlas.OverviewOpen,
                "The loaded location did not reach the existing explorer.");
            RequireW1SharedBackdrop("AtlasSceneImage", restoredArt);
            PressW1Button(W1Button("WorldPeople"));
            RequireW1SharedBackdrop("PeopleSceneImage", restoredArt);
            if (W1ObservedBackdrop) GD.Print("ERATW_W1_BACKDROP_RESTORE:PASS newlyObserved=true");
            AssertNative(FindChild("RecentConversationHistory", true, false) is not Button { Visible: true },
                "A cold load revived a previous process's conversation bookmark.");
            var target = restored.Region.People.Single(p => p.IsTarget);
            RequireW1Portrait(false, restored);
            PressW1Button(_worldRoster!.Entry(target.Id));
            RequireW1Portrait(true, restored);
            if (W1OriginalPortrait) GD.Print("ERATW_W1_PORTRAIT_RESTORE:PASS freshSelection=true");
            AssertNative(_worldRoster.InspectedName == "Gardener" && target.Id.StartsWith(
                restored.SessionId.ToString("N"), StringComparison.Ordinal) &&
                NextBridge.Latest?.RequestId == restored.RequestId, "Restored roster did not use the new session.");
            var relationship = FindChild("ObservedPersonRelationships", true, false) as Label;
            AssertNative(relationship is not null && relationship.IsVisibleInTree() &&
                relationship.Text.Contains("好感：14", StringComparison.Ordinal) &&
                relationship.Text.Contains("信任：7", StringComparison.Ordinal) &&
                NextBridge.Latest?.RequestId == restored.RequestId,
                "Cold restore did not display the new session's native relationship values.");
            RequireW1UnattributedPersonOutput(restored);
            GD.Print("ERATW_W1_PERSON_OUTPUT_RESTORE:PASS nativeText=true noAttribution=true");
            GD.Print("ERATW_W1_RESTORED:" + W1ObservedSnapshot(restored));
            await CloseAsync(0);
        }
        catch (Exception error)
        {
            GD.PushError("ERATW_W1_RESTORE:FAIL " + error);
            await CloseAsync(1);
        }
    }
}
