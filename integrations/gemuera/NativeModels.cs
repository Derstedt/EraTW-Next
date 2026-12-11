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
    bool Ended = false, string? Error = null);
internal sealed record NativeSource(string File, int Line, string Function);
internal sealed record NativeEvent(
    Guid SessionId, long Sequence, string Kind, string Text, int Count,
    NativeSource? Source = null, NativeFrame? State = null);
