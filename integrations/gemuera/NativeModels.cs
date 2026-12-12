#nullable enable
using System;
using System.Collections.Immutable;

namespace EraTW.Next.GEmuera;

// Private integration types, not issue #2's public wire schema.
internal sealed record NativeChoice(string Label, string Value);
internal sealed record NativeFrame(
    Guid SessionId, long Revision, long RequestId, string InputType, long TimeoutMs,
    string EngineState, ImmutableArray<string> Lines, ImmutableArray<NativeChoice> Choices,
    bool RequiresLegacy, string SourceFile, int SourceLine, string FunctionName,
    bool Ended = false, string? Error = null, NativeWorld? World = null, NativeInputReceipt? Receipt = null, string? DecisionId = null)
{
    // UI-only observation. Preserve the wire and journal contracts.
    [System.Text.Json.Serialization.JsonIgnore]
    internal bool AuthorShowsTimer { get; init; }
}
internal sealed record NativeSource(string File, int Line, string Function);
internal sealed record NativeEvent(
    Guid SessionId, long Sequence, string Kind, string Text, int Count,
    NativeSource? Source = null, NativeFrame? State = null);

internal sealed record NativeInputReceipt(Guid SessionId, long RequestId, long Revision,
    string Outcome, long ObservedRevision, string Origin = "external");

internal sealed record NativeWatch(string Key, string Variable, long[] Indices, string? Character = null);
internal sealed record NativeWatchedValue(string Key, string Variable, ImmutableArray<long> Indices,
    bool Available, object? Value, string? Error);
internal sealed record NativeWorld(int? CharacterCount, ImmutableArray<NativeWatchedValue> Values);
