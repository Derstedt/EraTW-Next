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
        string? Title, string? ErrorFile, int ErrorLine, NativeSource? Origin, Visual[]? Visuals = null, int FragmentGroup = 0);

    internal sealed record Visual(int Index, NextInlineImage? Image = null, NextInlineShape? Shape = null, NextInlineBox? Box = null)
    {
        internal string? Text => Image?.Part.Value ?? Shape?.Part.Value ?? Box?.Part.Value;
        internal AConsoleDisplayPart? Restore(EmueraConsole console, Func<long, long>? mapGeneration) =>
            Image is { } image ? ConsoleImagePart.NextRestoreImage(image) :
            Shape is { } shape ? ConsoleShapePart.NextRestoreShape(shape) :
            Box is { } box && box.Children.Restore(console, mapGeneration) is { } children
                ? ConsoleDivPart.NextRestoreBox(box, children) : null;
    }

    internal sealed record Line(Button[] Buttons, int Number, bool Logical, bool Temporary, bool Ends,
        DisplayLineAlignment Align, int? Background);

    internal static NativeTextDisplay? Capture(IEnumerable<ConsoleDisplayLine> source)
    {
        var lines = new List<Line>();
        // Use capture-local identities, never the submitted value: independent
        // actions can legitimately have the same value on a single screen.
        var groups = new Dictionary<object, int>(ReferenceEqualityComparer.Instance);
        foreach (var line in source)
        {
            if (line?.Buttons is null) return null;
            var buttons = new List<Button>();
            foreach (var button in line.Buttons)
            {
                var spans = new List<Text>();
                var visuals = new List<Visual>();
                int index = 0;
                foreach (var part in button.StrArray)
                {
                    if (part is null || part.Error) return null;
                    switch (part)
                    {
                        case ConsoleStyledString span: spans.Add(Text.Capture(span)); break;
                        case ConsoleImagePart image when image.NextCaptureImage() is { } saved:
                            visuals.Add(new(index, Image: saved)); break;
                        case ConsoleRectangleShapePart rect: visuals.Add(new(index, Shape: rect.NextCaptureRectangle())); break;
                        case ConsoleSpacePart space: visuals.Add(new(index, Shape: space.NextCaptureShape(true))); break;
                        case ConsoleDivPart box when Capture(box.Children) is { } children:
                            visuals.Add(new(index, Box: NextInlineBox.Capture(box, children))); break;
                        default: return null;
                    }
                    index++;
                }
                int group = 0;
                if (button.NextFragmentGroup is { } key && !groups.TryGetValue(key, out group))
                    groups.Add(key, group = groups.Count + 1);
                buttons.Add(new(spans.ToArray(), button.IsButton, button.IsInteger, button.Input, button.Inputs,
                    button.Generation, button.PointX, button.Width, button.XsubPixel, button.PointXisLocked,
                    button.RelativePointX, button.Title, button.ErrPos?.Filename, button.ErrPos?.LineNo ?? 0, button.NextOrigin,
                    visuals.Count == 0 ? null : visuals.ToArray(), group));
            }
            lines.Add(new(buttons.ToArray(), line.LineNo, line.IsLogicalLine, line.IsTemporary,
                line.IsLineEnd, line.Align, line.TextBackgroundColor?.ToArgb()));
        }
        return new(lines.ToArray());
    }

    internal static IEnumerable<string?> NativeText(Button button)
    {
        var visuals = button.Visuals ?? [];
        int text = 0, visual = 0;
        for (int i = 0; i < button.Spans.Length + visuals.Length; i++)
            yield return visual < visuals.Length && visuals[visual].Index == i
                ? visuals[visual++].Text : button.Spans[text++].Value;
    }
    internal ConsoleDisplayLine[]? Restore(EmueraConsole console, Func<long, long>? mapGeneration = null)
    {
        var lines = new List<ConsoleDisplayLine>();
        var groups = new Dictionary<int, (Button First, object Key)>();
        foreach (var saved in Lines)
        {
            var buttons = new List<ConsoleButtonString>();
            foreach (var button in saved.Buttons)
            {
                var visuals = button.Visuals ?? [];
                var spans = new AConsoleDisplayPart[button.Spans.Length + visuals.Length];
                int text = 0, visual = 0;
                for (int i = 0; i < spans.Length; i++)
                {
                    AConsoleDisplayPart? part = visual < visuals.Length && visuals[visual].Index == i
                        ? visuals[visual++].Restore(console, mapGeneration)
                        : text < button.Spans.Length ? button.Spans[text++].Restore() : null;
                    if (part is null || part.Error) return null;
                    spans[i] = part;
                }
                object? fragment = null;
                if (button.FragmentGroup != 0)
                {
                    if (!button.IsButton || button.FragmentGroup < 0) return null;
                    if (!groups.TryGetValue(button.FragmentGroup, out var group))
                    {
                        if (button.FragmentGroup != groups.Count + 1) return null;
                        group = (button, new object());
                        groups.Add(button.FragmentGroup, group);
                    }
                    var first = group.First;
                    if (first.Generation != button.Generation || first.Origin != button.Origin ||
                        first.IsInteger != button.IsInteger || first.Number != button.Number || first.Value != button.Value)
                        return null;
                    fragment = group.Key;
                }
                buttons.Add(ConsoleButtonString.NextRestoreTextButton(console, spans,
                    mapGeneration is null ? button : button with { Generation = mapGeneration(button.Generation) }, fragment));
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
        AConsoleDisplayPart[] spans, NativeTextDisplay.Button saved, object? fragment) => new(console, spans)
    {
        // The noninteractive constructor never changes the console's generation.
        IsButton = saved.IsButton, IsInteger = saved.IsInteger,
        Input = saved.Number, Inputs = saved.Value!, Generation = saved.Generation,
        PointX = saved.X, Width = saved.Width, XsubPixel = saved.SubPixel,
        PointXisLocked = saved.Locked, RelativePointX = saved.RelativeX, Title = saved.Title!,
        NextOrigin = saved.Origin, NextFragmentGroup = fragment!,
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
