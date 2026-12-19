#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using uEmuera.Drawing;

namespace MinorShift.Emuera.GameView;

internal sealed partial class EmueraConsole
{
    internal sealed record NextTextScreen(NativeTextDisplay Display, int NextLine, long LogicalLines,
        int ActiveGeneration, int NextGeneration, bool LastButtonIsInput, bool UpdatedGeneration, int Background,
        NextStaticLayer[]? Layers = null);

    internal sealed record NextStaticLayer(NextSpriteRef? Image, NextSpriteRef? Focus, int X, int Y, int Z, int Width,
        int Height, float Opacity, float[][]? Matrix, bool Scroll, int InitialScroll, bool SnakeLayer,
        long SnakeDepth, string? SnakeName, bool Button, int ButtonValue, string? Tooltip)
    {
        internal ClientBackGroundImage? Restore()
        {
            var image = Image?.Resolve();
            var focus = Focus?.Resolve();
            if (Image is not null && image is null || Focus is not null && focus is null) return null;
            return new ClientBackGroundImage(Z)
            {
                Img = image!, ImgB = focus!, x = X, y = Y, width = Width, height = Height, opacity = Opacity,
                colorMatrix = Matrix!, followScroll = Scroll, initialScrollY = InitialScroll, isSnakeImageLayer = SnakeLayer,
                snakeImageDepth = SnakeDepth, snakeImageName = SnakeName!, isButton = Button,
                buttonValue = ButtonValue, tooltipString = Tooltip!
            };
        }
    }

    private NextStaticLayer[]? NextCaptureLayers()
    {
        lock (cbgLock)
        {
            if (cbgButtonMap is not null || !printBuffer.IsEmpty) return null;
            var layers = new List<NextStaticLayer>();
            foreach (var layer in cbgList)
            {
                var main = NextSpriteRef.Capture(layer.Img);
                var focus = NextSpriteRef.Capture(layer.ImgB);
                if (layer.Img is not null && main is null || layer.ImgB is not null && focus is null) return null;
                layers.Add(new(main, focus, layer.x, layer.y, layer.zdepth, layer.width, layer.height, layer.opacity,
                    layer.colorMatrix?.Select(row => row.ToArray()).ToArray(), layer.followScroll, layer.initialScrollY,
                    layer.isSnakeImageLayer, layer.snakeImageDepth, layer.snakeImageName, layer.isButton,
                    layer.buttonValue, layer.tooltipString));
            }
            return layers.ToArray();
        }
    }

    internal string NextDescribeCheckpointDisplay()
    {
        lock (cbgLock)
        {
            if (cbgButtonMap is not null) return "raw CBG hit map";
            if (!printBuffer.IsEmpty) return "unflushed display";
            if (NextCaptureLayers() is null) return "unbound or mutable CBG layer";
        }
        lock (displayLineLock)
        {
            if (NativeTextDisplay.Capture(displayLineList) is not null) return "display is supported";
            return "unsupported display parts: " + string.Join(", ", displayLineList.SelectMany(line => line.Buttons)
                .SelectMany(button => button.StrArray).Select(part => part.GetType().Name).Distinct());
        }
    }

    internal NextTextScreen? NextCaptureTextScreen()
    {
        if (NextCaptureLayers() is not { } layers) return null;
        lock (displayLineLock)
            return NativeTextDisplay.Capture(displayLineList) is { } display
                ? new(display, lineNo, logicalLineCount, lastButtonGeneration, newButtonGeneration,
                    lastButtonIsInput, updatedGeneration, bgColor.ToArgb(), layers) : null;
    }

    // Prepare without touching the visible console. The VM owner installs it
    // after revoking old input; refresh/publication follows the new wait.
    internal Action? NextPrepareTextScreen(NextTextScreen screen)
    {
        if (NextCaptureLayers() is null) return null;
        var layers = (screen.Layers ?? []).Select(layer => layer.Restore()).ToArray();
        if (layers.Any(layer => layer is null)) return null;
        // Native pointer input uses only the button generation. The restored
        // wait must not accept a click retained by the abandoned screen.
        int active = unchecked(newButtonGeneration + 2);
        while (active == 0 || active == lastButtonGeneration || active == newButtonGeneration)
            active = unchecked(active + 1);
        int next = unchecked(active + screen.NextGeneration - screen.ActiveGeneration);
        if (next == 0) next = 1;
        int inactive = active == 1 ? -1 : active - 1;
        long Rebase(long generation) =>
            generation == screen.ActiveGeneration ? active :
            generation == 0 ? 0 :
            generation == screen.NextGeneration ? next : inactive;
        if (screen.Display.Restore(this, Rebase) is not { } lines) return null;
        return () =>
        {
            lock (displayLineLock)
            {
                displayLineList.Clear();
                foreach (var line in lines) displayLineList.Insert(displayLineList.Count, line);
                lineNo = screen.NextLine;
                logicalLineCount = screen.LogicalLines;
                bgColor = Color.FromArgb(screen.Background);
                lastDrawnLineNo = -1;
                selectingButton = lastSelectingButton = null;
            }
            lock (cbgLock)
            {
                cbgList.Clear();
                cbgList.AddRange(layers.Select(layer => layer!));
                selectingCBGButtonInt = lastSelectingCBGButtonInt = -1;
                lastButtonGeneration = active;
                newButtonGeneration = next;
                lastButtonIsInput = screen.LastButtonIsInput;
                updatedGeneration = screen.UpdatedGeneration;
            }
        };
    }
}
