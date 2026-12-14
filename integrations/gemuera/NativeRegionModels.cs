#nullable enable
using System;
using System.Collections.Immutable;
using System.Text.Json.Serialization;

namespace EraTW.Next.GEmuera;

// Experimental, optional H04 projection. VM data is authoritative; these are
// observations, never a second save format or issue #2's public contract.
internal sealed record RegionSource(string File, int Line, string Function, string Revision);
internal sealed record RegionPosition(long? Area, long? Room, string? Name, long? Day, long? Time);
internal sealed record RegionSample(RegionPosition Position, long? Energy, long? Spirit)
{
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public RegionObservation? Observation { get; init; }
}
// The containing frame/action supplies session and request identity. Before and
// After are historical; only FollowingRequestId binds the final training sample.
internal sealed record RegionObservation(string Phase, long Generation, ImmutableArray<RegionField> Fields,
    ImmutableDictionary<string, string> Unknown);
internal sealed record RegionField(string Variable, ImmutableArray<long> Indices, object? Value,
    string Unit, RegionSource Source, string? Unknown = null)
{
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public string? Key { get; init; }
}
internal sealed record RegionTile(long Area, long Room, string? Name, long Row, long Column,
    string Value, RegionSource Source);
internal sealed record RegionGate(long Area, long From, long To, long? Actor,
    string Kind, long? Result, RegionSource Source);
internal sealed record RegionCandidate(string Id, int ChoiceIndex, string Value, string Label,
    string Kind, long? Area, long? Room, long? Character, bool Unambiguous,
    string Availability, RegionSource Source, string? Unknown);
internal sealed record RegionPerson(string Id, long Index, long? Number, string? Name, bool IsTarget,
    ImmutableArray<RegionField> Fields);
internal sealed record RegionPresentation(string Kind, string? PersonId,
    ImmutableArray<string> Lines, RegionSource Source);
internal sealed record RegionAction(string Function, long RequestId, long? Destination,
    RegionSample Before, RegionSample? After, long? ReturnValue, string Progress, RegionSource Source)
{
    public RegionSample? FollowingTrainWait { get; init; }
    public long? FollowingRequestId { get; init; }
}
internal sealed record NativeRegionFrame(string Status, string? ProfileId, string? Error,
    RegionPosition? Current, ImmutableArray<string> Layout, ImmutableArray<RegionTile> Tiles,
    ImmutableArray<RegionGate> Gates, ImmutableArray<RegionCandidate> Candidates,
    ImmutableArray<RegionPerson> People, ImmutableArray<RegionPresentation> Presentation,
    RegionAction? Movement, RegionAction? Action)
{
    [JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)]
    public RegionObservation? Observation { get; init; }
    public long? MapPage { get; init; }
    public string? MapTitle { get; init; }
    public string? MapMode { get; init; }
}
