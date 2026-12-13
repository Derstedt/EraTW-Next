#nullable enable
using System;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private static string W1ObservedSnapshot(NativeFrame frame)
    {
        var region = frame.Region ?? throw new InvalidOperationException("No H04 observation.");
        var position = region.Current ?? throw new InvalidOperationException("No observed position.");
        return JsonSerializer.Serialize(new
        {
            session = frame.SessionId,
            decision = frame.DecisionId,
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

    private async Task SaveW1WorldAsync(NativeFrame before)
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
    }

    private async Task TestColdRestoreWorkbenchAsync(string oldDecision)
    {
        try
        {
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
            await RequireW1BackdropAsync(fresh, 192);
            PressW1Button(W1Button("WorldOpen"));
            PressW1Button(W1Button("WorldOriginal"));
            AssertNative(!NextBridge.Choose(oldDecision, "300"), "A previous process's decision could be submitted.");
            EmueraThread.instance.Input("601", true);
            var restored = await WaitFor(f => f.SessionId == fresh.SessionId && f.RequestId >= 0 &&
                f.RequestId != fresh.RequestId && f.FunctionName == "MENU" && f.Region?.Current?.Room == 22);
            await WaitForPresentationAsync(restored);
            var restoredArt = await RequireW1BackdropAsync(restored, 256);
            AssertNative(restored.Region!.Movement is null && restored.Region.Action is null && _stageTitle.Text == "Riverside",
                "Native load retained a previous action fact or scene title.");
            PressW1Button(W1Button("InlineNativeToggle"));
            AssertNative(_worldAtlas is { Visible: true } atlas &&
                atlas.GetChildren().OfType<Label>().Any(label => label.Text.Contains("Riverside", StringComparison.Ordinal)),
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
            var observation = FindChild("ObservedPersonAppearance", true, false) as Label;
            AssertNative(observation is not null && observation.IsVisibleInTree() &&
                observation.Text == "The gardener wears a plain coat and carries a watering can." &&
                NextBridge.Latest?.RequestId == restored.RequestId,
                "The reloaded person's description did not come from the new original session.");
            var gear = W1Button("EquipmentObservationToggle");
            var gearText = FindChild("ObservedPersonEquipment", true, false) as Label;
            AssertNative(gearText is not null && !gearText.IsVisibleInTree(), "Cold load restored client expansion state.");
            PressW1Button(gear);
            AssertNative(gearText!.IsVisibleInTree() && gearText.Text ==
                "Equipment: plain coat.\nEquipment: watering can." &&
                NextBridge.Latest?.RequestId == restored.RequestId,
                "Reloaded equipment was not read from the new native session.");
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
