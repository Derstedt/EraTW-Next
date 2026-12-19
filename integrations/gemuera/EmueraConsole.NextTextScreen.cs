#nullable enable
using System;
using uEmuera.Drawing;

namespace MinorShift.Emuera.GameView;

internal sealed partial class EmueraConsole
{
    internal sealed record NextTextScreen(NativeTextDisplay Display, int NextLine, long LogicalLines,
        int ActiveGeneration, int NextGeneration, bool LastButtonIsInput, bool UpdatedGeneration, int Background);

    private bool NextHasOnlyCheckpointText()
    {
        lock (cbgLock)
            return cbgList.Count == 0 && cbgButtonMap is null && printBuffer.IsEmpty;
    }

    internal NextTextScreen? NextCaptureTextScreen()
    {
        if (!NextHasOnlyCheckpointText()) return null;
        lock (displayLineLock)
            return NativeTextDisplay.Capture(displayLineList) is { } display
                ? new(display, lineNo, logicalLineCount, lastButtonGeneration, newButtonGeneration,
                    lastButtonIsInput, updatedGeneration, bgColor.ToArgb())
                : null;
    }

    // Prepare without touching the visible console. The VM owner installs it
    // after revoking old input; refresh/publication follows the new wait.
    internal Action? NextPrepareTextScreen(NextTextScreen screen)
    {
        if (!NextHasOnlyCheckpointText()) return null;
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
                lastButtonGeneration = active;
                newButtonGeneration = next;
                lastButtonIsInput = screen.LastButtonIsInput;
                updatedGeneration = screen.UpdatedGeneration;
            }
        };
    }
}
