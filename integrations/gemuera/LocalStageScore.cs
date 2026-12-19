#nullable enable
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace EraTW.Next.GEmuera;

internal enum StageTextRole { Unspecified, Dialogue, Narration }
internal sealed record StageScoreLine(NativeSource Source, string Text, StageTextRole Role = StageTextRole.Unspecified);

// Cue.Line is a one-based index in Lines, not a persisted journal offset.
internal sealed record LocalStageScore(NativeSource Wait, StageScoreLine[] Lines, StageCue[] Cues)
{
    internal static LocalStageScore Load(string path)
    {
        using var stream = File.OpenRead(path);
        if (stream.Length > 64 * 1024) throw new InvalidDataException("Stage score exceeds 64 KiB.");
        var score = JsonSerializer.Deserialize<LocalStageScore>(stream,
            new JsonSerializerOptions { Converters = { new JsonStringEnumConverter() } });
        if (score is not { Wait.Line: > 0, Lines.Length: > 0 and <= 32, Cues.Length: <= 128 } ||
            string.IsNullOrEmpty(score.Wait.File) || string.IsNullOrEmpty(score.Wait.Function) ||
            score.Lines.Any(line => line is null || line.Source is not { Line: > 0 } ||
                string.IsNullOrWhiteSpace(line.Text) || !System.Enum.IsDefined(line.Role)) ||
            (score.Cues.Length == 0 && score.Lines.All(line => line.Role is StageTextRole.Unspecified)) ||
            score.Cues.Any(cue => cue is null || cue.Line < 1 || cue.Line > score.Lines.Length))
            throw new InvalidDataException("Stage score needs ordered source lines and a text role or indexed cue.");
        return score;
    }

    private StageLine[]? MatchLines(IReadOnlyList<NativeEvent> tail, out int start)
    {
        start = -1;
        if (tail.Count < Lines.Length + 1 ||
            tail[^1] is not { Kind: "state", State: { DecisionId: not null } state } boundary ||
            state.SessionId != boundary.SessionId ||
            state.SourceFile != Wait.File || state.SourceLine != Wait.Line || state.FunctionName != Wait.Function)
            return null;
        var bound = new StageLine[Lines.Length];
        start = tail.Count - 2;
        for (int i = Lines.Length - 1; i >= 0; i--, start--)
        {
            while (start >= 0 && tail[start].Kind is "trace-enter" or "trace-return") start--;
            if (start < 0 || tail[start] is not { Kind: "append", Source: { } source } line ||
                line.SessionId != boundary.SessionId ||
                line.Sequence != boundary.Sequence - (tail.Count - 1 - start) ||
                source != Lines[i].Source || line.Text != Lines[i].Text)
                return null;
            bound[i] = new(line.Sequence, source, line.Text);
        }
        return bound;
    }

    internal IEnumerable<(long Sequence, StageTextRole Role)> BindText(IReadOnlyList<NativeEvent> tail)
    {
        if (MatchLines(tail, out _) is not { } bound) yield break;
        for (int i = 0; i < bound.Length; i++)
            if (Lines[i].Role is not StageTextRole.Unspecified)
                yield return (bound[i].Sequence, Lines[i].Role);
    }

    internal StageSegment? Bind(IReadOnlyList<NativeEvent> tail)
    {
        if (Cues.Length == 0 || MatchLines(tail, out int start) is not { } bound) return null;
        var boundary = tail[^1];
        return StageSegment.Bind(tail.Skip(start + 1).ToArray(),
            new(boundary.SessionId, boundary.Sequence, boundary.State!.DecisionId!, [.. bound]),
            Cues.Select(cue => cue with { Line = bound[(int)cue.Line - 1].Sequence }).ToImmutableArray());
    }
}
