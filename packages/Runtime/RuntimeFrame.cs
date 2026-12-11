using System.Collections.Immutable;

namespace EraTW.Next.Runtime;

// Internal CLR contracts. The public cross-process schema remains tracked in #2.
public readonly record struct InputTicket(Guid SessionId, long RequestId);
public sealed record InputPrompt(InputTicket Ticket, string Kind, bool NeedsValue,
    bool OneInput, long TimeoutMilliseconds, long ButtonGeneration);
public sealed record InputCommand(long Serial, InputTicket Ticket, string Value,
    bool FromButton = true, bool Skip = false, int MouseButton = 0);
public sealed record Choice(string Label, string Value, bool IsInteger, long Generation);
public sealed record DisplayRow(int LineNumber, string Text, ImmutableArray<Choice> Choices);
public sealed record SourceAnchor(string File, int Line, string Function);
public sealed record RuntimeFrame(Guid SessionId, long Sequence,
    ImmutableArray<DisplayRow> Rows, InputPrompt? Prompt, SourceAnchor? Source,
    string? InputOutcome);
public sealed record SessionTermination(bool StopRequested, string? Error);
public enum SubmitResult { Queued, Busy, Stale, Duplicate, Stopped }
