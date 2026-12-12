#nullable enable
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task TestReadingToolOrderAsync(NativeFrame waiting)
    {
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        var size = (Button)FindChild("ReadingSize", true, false)!;
        size.GrabFocus();
        async Task Tab()
        {
            using var down = new InputEventKey { Keycode = Key.Tab, Pressed = true };
            using var up = new InputEventKey { Keycode = Key.Tab, Pressed = false };
            GetWindow().PushInput(down, true);
            GetWindow().PushInput(up, true);
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        }

        await Tab();
        AssertNative(_historyOpen.HasFocus(), "History no longer follows the reading size.");
        await Tab();
        AssertNative(_themeOpen.HasFocus(), "Appearance was not grouped before the compatibility switches.");
        await Tab();
        AssertNative(_inlineToggle.HasFocus(), "Inline native was no longer accessible after the reading tools.");
        await Tab();
        AssertNative(_viewToggle.HasFocus(), "Full native was no longer accessible from the compatibility group.");
        await Tab();
        AssertNative(GetWindow().GuiGetFocusOwner() is Button { Text: "诊断" } details &&
            details.GetParent() == _viewToggle.GetParent() && _themeOpen.GetParent() == size.GetParent() &&
            size.GetParent() != _viewToggle.GetParent(),
            "Diagnostics and focused compatibility controls were not separated from reading controls.");
        var reading = ((Control)size.GetParent()).GetGlobalRect();
        var compat = ((Control)_viewToggle.GetParent()).GetGlobalRect();
        var host = _toolbarShell.GetGlobalRect().Grow(1);
        AssertNative(reading.End.X < compat.Position.X && host.Encloses(reading) && host.Encloses(compat) &&
            NextBridge.Latest?.SessionId == waiting.SessionId && NextBridge.Latest?.RequestId == waiting.RequestId &&
            NextBridge.Latest?.Receipt == waiting.Receipt,
            "Toolbar groups overlapped, escaped their host, or consumed a VM decision.");
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        GD.Print("ERATW_READING_TOOLBAR:PASS order=true compact=true sameVM=true");
    }
}
