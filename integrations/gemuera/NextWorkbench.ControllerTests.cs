#nullable enable
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestControllerPanelReturnAsync(NativeFrame waiting)
    {
        async Task CancelFromController()
        {
            using var down = new InputEventJoypadButton { ButtonIndex = JoyButton.B, Pressed = true };
            using var up = new InputEventJoypadButton { ButtonIndex = JoyButton.B, Pressed = false };
            GetWindow().PushInput(down, true);
            GetWindow().PushInput(up, true);
            for (int i = 0; i < 3; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }

        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        _historyOpen.GrabFocus();
        PushEnter();
        for (int i = 0; i < 3; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(ReadingHistory, "History did not open before the controller check.");
        await CancelFromController();
        AssertNative(!ReadingHistory && _historyOpen.HasFocus(),
            "Mapped controller cancel did not close History and restore its opener.");
        _themeOpen.GrabFocus();
        PushEnter();
        for (int i = 0; i < 3; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(EditingPalette, "Appearance did not open before the controller check.");
        var previous = _appliedPalette;
        (previous == WarmPaper ? _themeNight : _themePaper).GrabFocus();
        PushEnter();
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(CurrentPalette != previous, "The neutral test did not preview an alternate theme.");
        await CancelFromController();
        AssertNative(!EditingPalette && _themeOpen.HasFocus() && CurrentPalette == previous &&
            NextBridge.Latest?.SessionId == waiting.SessionId && NextBridge.Latest?.RequestId == waiting.RequestId &&
            NextBridge.Latest?.Receipt == waiting.Receipt,
            "Controller cancel applied the appearance draft, lost opener focus, or consumed native input.");
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_CONTROLLER_RETURN:PASS history=true appearance=true sameVM=true");
    }
}
