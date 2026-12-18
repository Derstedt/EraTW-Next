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
            PackagePath = path, LayerOrder = layers, Visible = false,
            CustomMinimumSize = new(0, 128), MouseFilter = MouseFilterEnum.Ignore
        };
        column.AddChild(_portrait);
        _portrait.SetReducedMotion(args.Contains("--next-reduced-motion"));
    }

    private void ObservePortrait(NativeFrame? frame) =>
        _portrait?.ShowBoundPortrait(frame is { RequestId: >= 0 } &&
            NativeStatus.ReadNumber(frame, "target") == _portraitTarget);
}
