#nullable enable
using System.Collections.Immutable;

namespace EraTW.Next.GEmuera;

// Private observations, not a public schema, save identity, permission, or executable sidecar.
// File revision + actual definition + statement locate K01; a line number alone is not an anchor.
internal sealed record KojoSource(string File, int Line, string Function, int DefinitionLine, string? Revision);
internal sealed record KojoAuthor(long CallId, KojoSource Resolver, long? Result, string? Prefix, string? DisplayName);
internal sealed record KojoVoice(string Kind, long? CharacterNumber, string Evidence);
internal sealed record KojoContext(long Epoch, long RootId, long CallId, long FragmentId,
    long? CommandRequestId, KojoSource Source, long? Target, KojoAuthor? Author,
    string Route, string Disposition, KojoVoice Voice);
internal sealed record KojoSpan(int Start, int Length, int OriginOffset, KojoContext Context);
internal sealed record NativeLineShape(int LineNo, bool IsLogicalLine, bool IsLineEnd);
internal sealed record KojoTrace(string Phase, long Epoch, long RootId, long CallId,
    long? ParentCallId, long? CommandRequestId, KojoSource Source, long? Target,
    string? Event, long? EventNumber, KojoAuthor? Author, string Route, string Disposition,
    string? Instruction = null, KojoSource? Selected = null, long? ReturnValue = null,
    string? Boundary = null);
internal sealed record KojoState(string Status, long Epoch, long? LastRootId, string? Error);

// Optional, reviewed declarations on an exact statement of a hash-bound file.
// They do NOT turn "no output" into silence and never derive a speaker from TARGET.
internal sealed record KojoAnnotation(string File, string Function, int Line,
    string Disposition = "unknown", string Voice = "unknown", long? CharacterNumber = null);
internal sealed record KojoProfile(KojoAnnotation[]? Annotations = null);
