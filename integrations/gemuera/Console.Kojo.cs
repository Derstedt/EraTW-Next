#nullable enable
using System.Collections.Generic;
using System.Collections.Immutable;
using EraTW.Next.GEmuera;

namespace MinorShift.Emuera.GameView;

// Provenance follows the native objects through layout; it never changes their segmentation.
abstract partial class AConsoleDisplayPart
{
    internal KojoContext? NextKojoOrigin = NativeKojo.OutputContext();
    internal ImmutableArray<KojoSpan>? NextKojoSpans;

    internal ImmutableArray<KojoSpan> NextSpans(int length) => NextKojoSpans ??
        (NextKojoOrigin is { } context && length > 0 ? [new(0, length, 0, context)] : []);

    internal void NextSplit(AConsoleDisplayPart right, int index)
    {
        var spans = NextSpans((Str?.Length ?? 0) + (right.Str?.Length ?? 0));
        if (spans.IsEmpty) { right.NextKojoOrigin = null; return; }
        NextKojoSpans = NativeKojo.Slice(spans, 0, index);
        right.NextKojoSpans = NativeKojo.Slice(spans, index, right.Str?.Length ?? 0);
        NextKojoOrigin = null; right.NextKojoOrigin = null;
    }
}

internal sealed partial class PrintStringBuffer
{
    private readonly List<KojoSpan> nextSpans = [];

    private void NextAppended(string accepted)
    {
        if (NativeKojo.OutputContext() is { } context && accepted.Length > 0)
            nextSpans.Add(new(builder.Length - accepted.Length, accepted.Length, 0, context));
    }

    private ConsoleStyledString NextBuffered(ConsoleStyledString part)
    {
        // The constructor runs at flush time; replace that attribution with append-time ranges.
        part.NextKojoOrigin = null;
        part.NextKojoSpans = nextSpans.Count == 0 ? null : nextSpans.ToImmutableArray();
        nextSpans.Clear();
        return part;
    }
}

internal sealed partial class EmueraConsole
{
    private static ImmutableArray<KojoSpan>? NextKojoSpans(ConsoleDisplayLine line)
    {
        var spans = ImmutableArray.CreateBuilder<KojoSpan>();
        int offset = 0;
        foreach (var button in line.Buttons)
            foreach (var part in button.StrArray)
            {
                int length = part.Str?.Length ?? 0;
                foreach (var span in part.NextSpans(length))
                    spans.Add(span with { Start = offset + span.Start });
                offset += length;
            }
        return spans.Count == 0 ? null : spans.ToImmutable();
    }
}
