#nullable enable
using System;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private void ApplyRequestedWindowSize()
    {
        const string prefix = "--next-window-size=";
        var argument = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(prefix, StringComparison.Ordinal));
        var axes = argument?[prefix.Length..].Split('x');
        if (axes is not { Length: 2 } || !int.TryParse(axes[0], out int width) ||
            !int.TryParse(axes[1], out int height) || width is < 320 or > 4096 || height is < 240 or > 4096) return;
        // ResolutionHelper.Apply runs synchronously in the native child's
        // _Ready. Honor the opt-in QA size once afterwards; do not fight
        // later user resizes or native settings.
        var size = new Vector2I(width, height);
        Callable.From(() =>
        {
            if (IsInsideTree() && !_closing) GetWindow().Size = size;
        }).CallDeferred();
    }

    private void ApplyWorkbenchChrome(ReadingPalette palette)
    {
        var chrome = new WorkbenchSurface.ButtonSkin(palette.Frame, palette.FrameText,
            WorkbenchSurface.WorldMuted, ChromeAccent(palette), palette.Frame, 10, 5);
        foreach (var button in _sceneToolbar.FindChildren("*", "Button", true, false).OfType<Button>())
            chrome.Apply(button);
        ApplyWorldChrome();
    }

    private void ApplyWorldChrome()
    {
        if (_worldShell is null) return;
        var surface = WorkbenchSurface.World;
        var accent = ChosenAccent ?? CurrentPalette.FrameAccent;
        var buttons = new WorkbenchSurface.ButtonSkin(surface, WorkbenchSurface.WorldInk,
            WorkbenchSurface.WorldMuted, accent, WorkbenchSurface.WorldBorder);
        // Reserve a filled treatment for controls that submit an
        // original action. The same theme still owns navigation and
        // inspection, and disabling a commit removes its emphasis.
        var fallback = WorkbenchSurface.Legible(CurrentPalette.FrameAccent, surface, 7);
        var primaryFill = WorkbenchSurface.Contrast(accent, surface) >= 7 ? accent : fallback;
        var primary = new WorkbenchSurface.ButtonSkin(primaryFill, surface,
            WorkbenchSurface.WorldMuted, surface, WorkbenchSurface.WorldBorder, disabledSurface: surface);
        foreach (var button in _explorationTabs.GetChildren().Concat(_explorationActions.GetChildren()).OfType<Button>())
        {
            var commitsNativeInput = button == _depart || button == _confirmTarget || button == _confirmConversation;
            (commitsNativeInput ? primary : buttons).Apply(button);
        }
        WorkbenchSurface.Label(_worldHeading, accent, surface);
        WorkbenchSurface.Label(_worldStatus, WorkbenchSurface.WorldMuted, surface);
        WorkbenchSurface.Label(_worldFallbackTitle, accent, surface);
        WorkbenchSurface.Label(_worldFallbackDetail, WorkbenchSurface.WorldMuted, surface);
        buttons.Apply(_worldFallbackNative);
        WorkbenchSurface.Label(_departureStatus, WorkbenchSurface.WorldInk, surface);
        _worldAtlas?.SetAccent(ChosenAccent);
        _worldRoster?.SetAccent(ChosenAccent);
        PaintOtherNativeOptions();
    }
}
