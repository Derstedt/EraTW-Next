#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using EraTW.Next.GEmuera;

using MinorShift.Emuera.Sub;
using uEmuera.Drawing;

namespace MinorShift.Emuera.GameView;

// No VM calls or console refreshes are made while preparing display lines.
internal sealed record NativeTextDisplay(NativeTextDisplay.Line[] Lines)
{
    internal sealed record Text(string Value, int Foreground, int Focus, bool HasColor, FontStyle Style,
        string Font, FontVerticalAlign? StyleAlign, string? RenderMode, string? FontEdging,
        string? FontHinting, float? FontSize, FontVerticalAlign? Align, int X, int Width, float SubPixel, float WidthF)
    {
        internal static Text Capture(ConsoleStyledString span)
        {
            var style = span.StringStyle;
            return new(span.Str, style.Color.ToArgb(), style.ButtonColor.ToArgb(), style.ColorChanged,
                style.FontStyle, style.Fontname, style.VerticalAlign, span.RenderMode, span.FontEdging,
                span.FontHinting, span.FontSize, span.VerticalAlign, span.PointX, span.Width, span.XsubPixel, span.WidthF);
        }

        internal ConsoleStyledString Restore() => new(Value,
            new StringStyle(Color.FromArgb(Foreground), HasColor, Color.FromArgb(Focus), Style, Font, StyleAlign),
            RenderMode!, FontEdging!, FontHinting!, FontSize, Align)
        {
            PointX = X, Width = Width, XsubPixel = SubPixel, WidthF = WidthF
        };
    }

    internal sealed record Button(Text[] Spans, bool IsButton, bool IsInteger, long Number, string? Value,
        long Generation, int X, int Width, float SubPixel, bool Locked, int RelativeX,
        string? Title, string? ErrorFile, int ErrorLine, NativeSource? Origin);

    internal sealed record Line(Button[] Buttons, int Number, bool Logical, bool Temporary, bool Ends,
        DisplayLineAlignment Align, int? Background);

    internal static NativeTextDisplay? Capture(IEnumerable<ConsoleDisplayLine> source)
    {
        var lines = new List<Line>();
        foreach (var line in source)
        {
            if (line?.Buttons is null) return null;
            var buttons = new List<Button>();
            foreach (var button in line.Buttons)
            {
                var spans = new List<Text>();
                foreach (var part in button.StrArray)
                {
                    if (part is not ConsoleStyledString { Error: false } span) return null;
                    spans.Add(Text.Capture(span));
                }
                buttons.Add(new(spans.ToArray(), button.IsButton, button.IsInteger, button.Input, button.Inputs,
                    button.Generation, button.PointX, button.Width, button.XsubPixel, button.PointXisLocked,
                    button.RelativePointX, button.Title, button.ErrPos?.Filename, button.ErrPos?.LineNo ?? 0, button.NextOrigin));
            }
            lines.Add(new(buttons.ToArray(), line.LineNo, line.IsLogicalLine, line.IsTemporary,
                line.IsLineEnd, line.Align, line.TextBackgroundColor?.ToArgb()));
        }
        return new(lines.ToArray());
    }

    internal ConsoleDisplayLine[]? Restore(EmueraConsole console, Func<long, long>? mapGeneration = null)
    {
        var lines = new List<ConsoleDisplayLine>();
        foreach (var saved in Lines)
        {
            var buttons = new List<ConsoleButtonString>();
            foreach (var button in saved.Buttons)
            {
                var spans = button.Spans.Select(part => part.Restore()).ToArray();
                if (spans.Any(part => part.Error)) return null;
                buttons.Add(ConsoleButtonString.NextRestoreTextButton(console, spans,
                    mapGeneration is null ? button : button with { Generation = mapGeneration(button.Generation) }));
            }
            var line = new ConsoleDisplayLine(buttons.ToArray(), saved.Logical, saved.Temporary)
            {
                LineNo = saved.Number, IsLineEnd = saved.Ends,
                TextBackgroundColor = saved.Background is int color ? Color.FromArgb(color) : null
            };
            line.NextSetTextAlignment(saved.Align);
            lines.Add(line);
        }
        return lines.ToArray();
    }
}

internal sealed partial class ConsoleButtonString
{
    internal static ConsoleButtonString NextRestoreTextButton(EmueraConsole console,
        AConsoleDisplayPart[] spans, NativeTextDisplay.Button saved) => new(console, spans)
    {
        // The noninteractive constructor never changes the console's generation.
        IsButton = saved.IsButton, IsInteger = saved.IsInteger,
        Input = saved.Number, Inputs = saved.Value!, Generation = saved.Generation,
        PointX = saved.X, Width = saved.Width, XsubPixel = saved.SubPixel,
        PointXisLocked = saved.Locked, RelativePointX = saved.RelativeX, Title = saved.Title!,
        NextOrigin = saved.Origin,
        ErrPos = saved.ErrorFile is { } file ? new ScriptPosition(file, saved.ErrorLine) : null
    };
}

internal sealed partial class ConsoleDisplayLine
{
    internal void NextSetTextAlignment(DisplayLineAlignment restored)
    {
        align = restored;
        aligned = true; // Coordinates came from the original aligned line.
    }
}
