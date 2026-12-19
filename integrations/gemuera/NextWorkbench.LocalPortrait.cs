#nullable enable
using System;
using System.Globalization;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private NextPortraitStage? _portrait;
    private long _portraitTarget;

    private void BuildPortrait(VBoxContainer column)
    {
        var args = OS.GetCmdlineUserArgs();
        string? Option(string name) => args.FirstOrDefault(a => a.StartsWith(name, StringComparison.Ordinal))?[name.Length..];
        var path = Option("--next-portrait=");
        if (path is null) return;
        var layers = Option("--next-portrait-layers=")?.Split(',');
        if (layers is not { Length: >= 1 and <= 8 } || layers.Any(string.IsNullOrWhiteSpace) ||
            !long.TryParse(Option("--next-portrait-target="), NumberStyles.None, CultureInfo.InvariantCulture,
                out _portraitTarget))
        {
            GD.PushWarning("Local portrait needs ordered layers and an exact observed target.");
            return;
        }
        _portrait = new NextPortraitStage {
            Name = "NativeTargetPortrait", Assets = new NextPortraitStage.OriginalAssets(path, layers), Visible = false,
            CustomMinimumSize = new(0, 128), MouseFilter = MouseFilterEnum.Ignore
        };
        _portrait.GuiInput += input =>
        {
            if (input is InputEventMouseButton { ButtonIndex: MouseButton.Left, Pressed: false } &&
                _portrait.IsVisibleInTree() && SelectTarget(_shown, _portraitTarget))
                GetViewport().SetInputAsHandled();
        };
        column.AddChild(_portrait);
        _portrait.SetReducedMotion(args.Contains("--next-reduced-motion"));
    }

    private void ObservePortrait(NativeFrame? frame)
    {
        if (_portrait is null) return;
        bool offered = NativeDecision.TargetChoice(frame, _portraitTarget) is not null;
        bool visible = _portrait.ShowOriginal(offered || frame is { RequestId: >= 0 } &&
            NativeStatus.ReadNumber(frame, "target") == _portraitTarget);
        bool clickable = visible && offered && CanSelectTarget(frame);
        _portrait.MouseFilter = clickable ? MouseFilterEnum.Stop : MouseFilterEnum.Ignore;
        _portrait.MouseDefaultCursorShape = clickable ? CursorShape.PointingHand : CursorShape.Arrow;
    }
}
