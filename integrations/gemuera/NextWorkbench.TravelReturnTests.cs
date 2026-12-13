#nullable enable
using System;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private async Task TestW1TravelRecoveryAsync(NativeFrame first)
    {
        // An ambiguous entry is exercised in the original menu, not guessed
        // by the modern atlas. The switch and return never submit a choice.
        PressW1Button(W1Button("WorldOpen"));
        PressW1Button(W1Button("WorldOriginal"));
        EmueraThread.instance.Input("400", true);
        var originalMap = await WaitFor(f => f.SessionId == first.SessionId &&
            f.FunctionName == "COM400" && f.RequestId >= 0 && f.Region?.Candidates.Count(c => c.Value == "99") == 2);
        await WaitForPresentationAsync(originalMap);
        EmueraThread.instance.Input("99", true);
        var denied = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.RequestId != originalMap.RequestId && f.Lines.Any(l => l.Contains("H04_DENIED", StringComparison.Ordinal)));
        await WaitForPresentationAsync(denied);
        AssertNative(_native.IsVisibleInTree() && denied.Region?.Current?.Room == 53 &&
            denied.Region.Movement is null && denied.Region.Gates.Any(g => g.Kind == "MAP_CAN_MOVE" && g.Result == 0),
            "The real original gate denial did not preserve the location and original input surface.");
        EmueraThread.instance.Input("0", true);
        var backMenu = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.RequestId != denied.RequestId && f.FunctionName == "COM400");
        await WaitForPresentationAsync(backMenu);
        EmueraThread.instance.Input("100", true);
        var back = await WaitFor(f => f.SessionId == first.SessionId && f.RequestId >= 0 &&
            f.FunctionName == "MENU" && f.RequestId != first.RequestId);
        await WaitForPresentationAsync(back);
        PressW1Button(W1Button("InlineNativeToggle"));
        AssertNative(_worldAtlas is { Visible: true } && NextBridge.Latest?.RequestId == back.RequestId,
            "Returning after denial consumed original input.");
        PressW1Button(W1Button("WorldBack"));

        EmueraThread.instance.Input("400", true);
        var map = await WaitFor(f => f.SessionId == first.SessionId && f.FunctionName == "COM400" &&
            f.RequestId >= 0 && f.Region?.Candidates.Any(c => c.Value == "22") == true);
        await WaitForPresentationAsync(map);
        PressW1Button(W1Button("WorldOpen"));
        var route = map.Region!.Candidates.Single(c => c.Value == "22");
        PressW1Button(W1Button($"List_native_{route.ChoiceIndex}"));
        PressW1Button(W1Button("ConfirmWorldExit"));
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
