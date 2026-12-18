#nullable enable
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace EraTW.Next.GEmuera;

internal sealed record StageScoreLine(NativeSource Source, string Text);

// Cue.Line is a one-based index in Lines, not a persisted journal offset.
internal sealed record LocalStageScore(NativeSource Wait, StageScoreLine[] Lines, StageCue[] Cues)
{
    internal static LocalStageScore Load(string path)
    {
        using var stream = File.OpenRead(path);
        if (stream.Length > 64 * 1024) throw new InvalidDataException("Stage score exceeds 64 KiB.");
        var score = JsonSerializer.Deserialize<LocalStageScore>(stream,
            new JsonSerializerOptions { Converters = { new JsonStringEnumConverter() } });
        if (score is not { Wait.Line: > 0, Lines.Length: > 0 and <= 32, Cues.Length: > 0 and <= 128 } ||
            string.IsNullOrEmpty(score.Wait.File) || string.IsNullOrEmpty(score.Wait.Function) ||
            score.Lines.Any(line => line is null || line.Source is not { Line: > 0 } ||
                string.IsNullOrWhiteSpace(line.Text)) ||
            score.Cues.Any(cue => cue is null || cue.Line < 1 || cue.Line > score.Lines.Length))
            throw new InvalidDataException("Stage score needs ordered source lines and indexed cues.");
        return score;
    }

    internal StageSegment? Bind(IReadOnlyList<NativeEvent> tail)
    {
        if (tail.Count < Lines.Length + 1 ||
            tail[^1] is not { Kind: "state", State: { DecisionId: { } decision } state } boundary ||
            state.SourceFile != Wait.File || state.SourceLine != Wait.Line || state.FunctionName != Wait.Function)
            return null;
        var bound = new StageLine[Lines.Length];
        int start = tail.Count - 2;
        for (int i = Lines.Length - 1; i >= 0; i--, start--)
        {
            while (start >= 0 && tail[start].Kind is "trace-enter" or "trace-return") start--;
            if (start < 0 || tail[start] is not { Kind: "append", Source: { } source } line ||
                source != Lines[i].Source || line.Text != Lines[i].Text)
                return null;
            bound[i] = new(line.Sequence, source, line.Text);
        }
        return StageSegment.Bind(tail.Skip(start + 1).ToArray(),
            new(boundary.SessionId, boundary.Sequence, decision, [.. bound]),
            Cues.Select(cue => cue with { Line = bound[(int)cue.Line - 1].Sequence }).ToImmutableArray());
    }
}
