#nullable enable
using System;
using System.Collections.Immutable;
using System.Text.Json.Serialization;

namespace EraTW.Next.GEmuera;

// Private integration types, not issue #2's public wire schema.
internal sealed record NativeChoice(string Label, string Value)
{
    public NativeSource? Source { get; init; }
}
internal sealed record NativeFrame(
    Guid SessionId, long Revision, long RequestId, string InputType, long TimeoutMs,
    string EngineState, ImmutableArray<string> Lines, ImmutableArray<NativeChoice> Choices,
    bool RequiresLegacy, string SourceFile, int SourceLine, string FunctionName,
    bool Ended = false, string? Error = null, NativeWorld? World = null, NativeInputReceipt? Receipt = null, string? DecisionId = null)
{
    public NativeRegionFrame? Region { get; init; }
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public KojoState? Kojo { get; init; }
    // Private display-context generation, not game state or a public schema field.
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingDefault)]
    public long ContentEpoch { get; init; }
    public long ButtonGeneration { get; init; }
    public NativeInputActor InputActor { get; init; } = new("player");
    public NativeInputAccess? InputControl { get; init; }
    // UI-only observation. Preserve the wire and journal contracts.
    [System.Text.Json.Serialization.JsonIgnore]
    internal bool AuthorShowsTimer { get; init; }
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingDefault)]
    public bool TrialTextInputComplete { get; init; }
    // Captured on the console owner. Unlike RequiresLegacy, this describes the
    // current input targets, not historical decoration in the display list.
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingDefault)]
    public bool TrialScrollInput { get; init; }
    public bool AtBuiltInTitle { get; init; }
    public long LoadEpoch { get; init; }
    [System.Text.Json.Serialization.JsonIgnore(Condition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
    public NativeCallSite[]? WaitCallPath { get; init; }
    public int? LastLoadedSlot { get; init; }
}
internal sealed record NativeSource(string File, int Line, string Function);
internal sealed record NativeCallSite(NativeSource Callee, NativeSource? ReturnSite);
internal sealed record NativeEvent(
    Guid SessionId, long Sequence, string Kind, string Text, int Count,
    NativeSource? Source = null, NativeFrame? State = null)
{
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public KojoTrace? Kojo { get; init; }
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public ImmutableArray<KojoSpan>? KojoSpans { get; init; }
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public NativeLineShape? Line { get; init; }
    // Optional UTF-16 offsets in Text; only the current modern reading surface uses them.
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public ImmutableArray<int>? MenuBreaks { get; init; }
}

internal sealed record NativeInputReceipt(Guid SessionId, long RequestId, long Revision,
    string Outcome, long ObservedRevision, string Origin = "external")
{
    public Guid? IntentId { get; init; }
    public string? DecisionId { get; init; }
    public string? Value { get; init; }
    public NativeSource? SubmittedAt { get; init; }
    public NativeWorld? Before { get; init; }
    public NativeWorld? After { get; init; }
    public long? FollowingRequestId { get; init; }
    // Transport progress, never a claim that a movement/event fully settled.
    public string Progress { get; init; } = "unconfirmed";
}

internal sealed record NativeInputActor(string Kind, string? Key = null, string? Identity = null, string? Error = null);
internal sealed record NativeAgentPermit(Guid Id, long Epoch, Guid SessionId, string DecisionId,
    NativeInputActor Actor, bool Submitted = false, bool Started = false);
internal sealed record NativeInputAccess(NativeInputActor Actor, string Owner, long Epoch,
    NativeAgentPermit? Permit, bool Pending);

internal sealed record NativeWatch(string Key, string Variable, long[] Indices, string? Character = null);
internal sealed record NativeWatchedValue(string Key, string Variable, ImmutableArray<long> Indices,
    bool Available, object? Value, string? Error);
internal sealed record NativeWorld(int? CharacterCount, ImmutableArray<NativeWatchedValue> Values);
