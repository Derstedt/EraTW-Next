#nullable enable
using System;
using System.Linq;
using MinorShift.Emuera.Content;
using MinorShift.Emuera.GameProc;
using uEmuera.Drawing;

namespace MinorShift.Emuera.GameView;

// No game expression evaluation, file path or graphics handle is restored from disk.
internal sealed record NextSpriteRef(string Name, int X, int Y)
{
    internal static NextSpriteRef? Capture(ASprite? sprite) =>
        sprite is ASpriteSingle { BaseImage: ConstImage, IsCreated: true } && sprite.Name.Length != 0 &&
        ReferenceEquals(AppContents.GetSprite(sprite.Name), sprite)
            ? new(sprite.Name, sprite.DestBasePosition.X, sprite.DestBasePosition.Y) : null;

    internal ASprite? Resolve()
    {
        var sprite = AppContents.GetSprite(Name);
        return sprite is ASpriteSingle { BaseImage: ConstImage, IsCreated: true } &&
            sprite.DestBasePosition.X == X && sprite.DestBasePosition.Y == Y ? sprite : null;
    }
}

internal sealed record NextConsolePart(string? Value, string? Alt, int X, int Width, float SubPixel, float WidthF)
{
    internal static NextConsolePart Capture(AConsoleDisplayPart part) =>
        new(part.Str, part.AltText, part.PointX, part.Width, part.XsubPixel, part.WidthF);

    internal void Place(AConsoleDisplayPart part)
    {
        part.PointX = X;
        part.Width = Width;
        part.XsubPixel = SubPixel;
        part.WidthF = WidthF;
    }
}

internal sealed record NextInlineImage(NextConsolePart Part, NextSpriteRef? Image, NextSpriteRef? Focus,
    NextSpriteRef? Hit, DisplayMode Display, int PositionX, int Top, int Bottom,
    int X, int Y, int W, int H, bool FlipX, bool FlipY, string Log, string? MatrixName, float[][]? Matrix,
    string? Resource = null, string? FocusResource = null, string? HitResource = null);

partial class ConsoleImagePart
{
    internal NextInlineImage? NextCaptureImage()
    {
        var image = NextSpriteRef.Capture(cImage);
        var focus = NextSpriteRef.Capture(cImageB);
        var hit = NextSpriteRef.Capture(cImageM);
        // Upstream keeps a real image part even when the native sprite is absent:
        // its geometry, HTML fallback, and render source are still observable.
        // A present but unsnapshotable sprite is not the same as an absent one.
        if (Error || image is null && (cImage is not null || !ErbLoader.N01Selected) ||
            cImageB is not null && focus is null || cImageM is not null && hit is null) return null;
        return new(NextConsolePart.Capture(this), image, focus, hit, Display, PositionX, top, bottom,
            destRect.X, destRect.Y, destRect.Width, destRect.Height, FlipX, FlipY, LogText,
            ColorMatrixVariableName, ColorMatrix?.Select(row => row.ToArray()).ToArray(),
            ResourceName, ButtonResourceName, MappingGraphName);
    }

    internal static ConsoleImagePart? NextRestoreImage(NextInlineImage saved)
    {
        if (saved.Image is null && (!ErbLoader.N01Selected || saved.Resource is null || saved.Focus is not null))
            return null;
        var main = saved.Image?.Resolve();
        var focus = saved.Focus?.Resolve();
        var hit = saved.Hit?.Resolve();
        return saved.Image is not null && main is null ||
            saved.Focus is not null && focus is null || saved.Hit is not null && hit is null
            ? null : new(saved, main, focus, hit);
    }

    private ConsoleImagePart(NextInlineImage saved, ASprite? main, ASprite? focus, ASprite? hit)
    {
        cImage = main!; cImageB = focus!; cImageM = hit!;
        ResourceName = (saved.Resource ?? main?.Name)!;
        ButtonResourceName = (saved.Resource is null ? focus?.Name : saved.FocusResource)!;
        MappingGraphName = (saved.Resource is null ? hit?.Name : saved.HitResource)!;
        Display = saved.Display;
        PositionX = saved.PositionX;
        top = saved.Top; bottom = saved.Bottom;
        destRect = new Rectangle(saved.X, saved.Y, saved.W, saved.H);
        FlipX = saved.FlipX; FlipY = saved.FlipY;
        ColorMatrixVariableName = saved.MatrixName!;
        ColorMatrix = saved.Matrix!;
        LogText = saved.Log;
        Str = saved.Part.Value!;
        AltText = saved.Part.Alt!;
        saved.Part.Place(this);
    }
}

internal sealed record NextInlineShape(NextConsolePart Part, bool Space, bool Visible,
    float X, float Y, float W, float H, int DrawX, int DrawY, int DrawW, int DrawH,
    int Fore, int Focus, bool ColorChanged, string? Log);

abstract partial class ConsoleShapePart
{
    internal NextInlineShape NextCaptureShape(bool space, bool visible = false,
        RectangleF original = default, Rectangle rendered = default) =>
        new(NextConsolePart.Capture(this), space, visible, original.X, original.Y, original.Width, original.Height,
            rendered.X, rendered.Y, rendered.Width, rendered.Height, Color.ToArgb(), ButtonColor.ToArgb(), colorChanged, LogText);

    internal static ConsoleShapePart NextRestoreShape(NextInlineShape saved)
    {
        ConsoleShapePart part = saved.Space
            ? new ConsoleSpacePart(new RectangleF(0, 0, saved.Part.WidthF, 0))
            : ConsoleRectangleShapePart.NextRestoreRectangle(saved);
        part.Color = Color.FromArgb(saved.Fore);
        part.ButtonColor = Color.FromArgb(saved.Focus);
        part.colorChanged = saved.ColorChanged;
        part.LogText = saved.Log!;
        part.Str = saved.Part.Value!;
        part.AltText = saved.Part.Alt!;
        saved.Part.Place(part);
        return part;
    }
}

internal sealed partial class ConsoleRectangleShapePart
{
    internal NextInlineShape NextCaptureRectangle() => NextCaptureShape(false, visible, originalRectF, rect);

    internal static ConsoleRectangleShapePart NextRestoreRectangle(NextInlineShape saved) =>
        new(new RectangleF(saved.X, saved.Y, saved.W, saved.H)) {
            rect = new Rectangle(saved.DrawX, saved.DrawY, saved.DrawW, saved.DrawH), visible = saved.Visible
        };
}

internal sealed record NextInlineBox(NextConsolePart Part, int X, int Y, int W, int H, int Depth,
    int? Background, bool Relative, DisplayMode Mode, int[]? Margin, int[]? Padding, int[]? Border,
    int[]? Radius, int[]? BorderColor, NativeTextDisplay Children)
{
    internal static NextInlineBox Capture(ConsoleDivPart box, NativeTextDisplay children) =>
        new(NextConsolePart.Capture(box), box.X, box.Y, box.DivWidth, box.DivHeight, box.Depth,
            box.BackgroundColor?.ToArgb(), box.IsRelative, box.Display, box.StyledBox?.Margin?.ToArray(),
            box.StyledBox?.Padding?.ToArray(), box.StyledBox?.Border?.ToArray(), box.StyledBox?.Radius?.ToArray(),
            box.StyledBox?.BorderColor?.ToArray(), children);
}

internal sealed partial class ConsoleDivPart
{
    internal static ConsoleDivPart NextRestoreBox(NextInlineBox saved, ConsoleDisplayLine[] children)
    {
        MixedNum Px(int value) => new() { num = value, isPx = true };
        var box = saved.Margin is null && saved.Padding is null && saved.Border is null &&
            saved.Radius is null && saved.BorderColor is null ? null : new StyledBoxModel
        {
            Margin = saved.Margin!, Padding = saved.Padding!, Border = saved.Border!,
            Radius = saved.Radius!, BorderColor = saved.BorderColor!
        };
        var part = new ConsoleDivPart(Px(saved.X), Px(saved.Y), Px(saved.W), Px(saved.H), saved.Depth,
            saved.Background ?? int.MinValue, box, saved.Relative, saved.Mode, children)
        {
            BackgroundColor = saved.Background is int argb ? Color.FromArgb(argb) : null,
            Str = saved.Part.Value!, AltText = saved.Part.Alt!
        };
        saved.Part.Place(part);
        return part;
    }
}
