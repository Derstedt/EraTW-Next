#nullable enable
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Linq;

namespace EraTW.Next.GEmuera;

// Internal projection of a reviewed slice of the existing journal. Never an input driver.
internal enum StageTrack { Camera, Pose, Animation, Subtitle, Music, Ambience, Effect, Voice }
internal sealed record StageCue(StageTrack Track, int StartMs, int DurationMs,
    long Line, string Asset = "", int FadeInMs = 0, int FadeOutMs = 0, bool Loop = false);
internal sealed record StageLine(long Sequence, NativeSource Source, string Text);
internal sealed record StageAnchor(Guid Session, long Boundary, string Decision,
    ImmutableArray<StageLine> Lines);
internal sealed record StageMix(bool Device, bool Muted = false, bool Subtitles = true,
    float Music = 1, float Ambience = 1, float Effect = 1, float Voice = 1, float Duck = .35f)
{
    internal float Gain(StageTrack track)
    {
        if (!Device || Muted) return 0;
        float value = track switch
        {
            StageTrack.Music => Music, StageTrack.Ambience => Ambience,
            StageTrack.Effect => Effect, StageTrack.Voice => Voice, _ => 0
        };
        return float.IsFinite(value) ? Math.Clamp(value, 0, 1) : 0;
    }
}

// Audio is a desired set, not a list of Play commands. Keep a handle by (session,
// boundary, track, start); an absent key means stop. Only reconcile this layer's handles.
internal sealed record StageSample(StageTrack Track, int StartMs, string Value, int OffsetMs,
    float Progress, float Gain = 1, bool Loop = false);
internal sealed record StageView(Guid Session, long Boundary, bool History, bool AtEnd,
    ImmutableArray<StageSample> Samples);

internal sealed class StageSegment
{
    internal StageAnchor Anchor { get; }
    internal NativeFrame Wait { get; }
    internal ImmutableArray<StageCue> Cues { get; }
    internal int DurationMs { get; }

    private StageSegment(StageAnchor anchor, NativeFrame wait, ImmutableArray<StageCue> cues)
    {
        Anchor = anchor;
        Wait = wait;
        Cues = cues;
        DurationMs = cues.Max(c => c.StartMs + c.DurationMs);
    }

    // The caller supplies the full contiguous slice, not just its printable rows.
    // No identity by matching text alone. A mutation, unknown op or earlier
    // state requires a new binding.
    internal static StageSegment? Bind(IReadOnlyList<NativeEvent> events, StageAnchor anchor,
        ImmutableArray<StageCue> cues)
    {
        if (events.Count < 2 || anchor.Session == Guid.Empty || anchor.Lines.IsDefaultOrEmpty ||
            cues.IsDefaultOrEmpty || string.IsNullOrWhiteSpace(anchor.Decision) ||
            events[^1] is not { Kind: "state", State: { } wait } boundary ||
            boundary.Sequence != anchor.Boundary || boundary.SessionId != anchor.Session ||
            wait.SessionId != anchor.Session ||
            wait.DecisionId != anchor.Decision || !Eligible(wait)) return null;

        int printed = 0;
        for (int i = 0; i < events.Count - 1; i++)
        {
            var e = events[i];
            if (e.SessionId != anchor.Session || e.Sequence <= 0 ||
                e.Sequence != anchor.Boundary - (events.Count - 1 - i) || e.State is not null) return null;
            if (e.Kind is "trace-enter" or "trace-return") continue;
            if (e.Kind != "append" || e.MenuBreaks is not null || printed >= anchor.Lines.Length ||
                e.Source is not { Line: > 0 } source || string.IsNullOrWhiteSpace(source.File) ||
                string.IsNullOrWhiteSpace(e.Text) ||
                anchor.Lines[printed++] != new StageLine(e.Sequence, source, e.Text)) return null;
        }
        if (printed != anchor.Lines.Length) return null;

        var end = new Dictionary<StageTrack, int>();
        int lastStart = 0;
        long lastLine = 0;
        foreach (var cue in cues)
        {
            if (!Enum.IsDefined(cue.Track) || cue.StartMs < lastStart || cue.DurationMs <= 0 ||
                cue.StartMs > int.MaxValue - cue.DurationMs || cue.FadeInMs < 0 || cue.FadeOutMs < 0 ||
                cue.FadeInMs > cue.DurationMs - cue.FadeOutMs ||
                cue.StartMs < end.GetValueOrDefault(cue.Track) ||
                cue.Line < lastLine || !anchor.Lines.Any(l => l.Sequence == cue.Line) ||
                (cue.Loop && cue.Track is not (StageTrack.Music or StageTrack.Ambience)) ||
                (cue.Track == StageTrack.Subtitle ? cue.Asset != "" : string.IsNullOrWhiteSpace(cue.Asset)))
                return null;
            end[cue.Track] = cue.StartMs + cue.DurationMs;
            lastStart = cue.StartMs;
            lastLine = cue.Line;
        }
        return new StageSegment(anchor, wait, cues);
    }

    private static bool Eligible(NativeFrame frame) => !frame.Ended && frame.Error is null &&
        frame.RequestId >= 0 && !frame.RequiresLegacy &&
        frame.InputType is "IntValue" or "StrValue" or "EnterKey" or "AnyKey";

    // The bridge computes DecisionId before stripping Lines from the journal state.
    // Compare that identity; do not hash the truncated state as if it were live.
    internal bool Matches(NativeFrame? current) => current is not null && Eligible(current) &&
        current.SessionId == Wait.SessionId && current.RequestId == Wait.RequestId &&
        current.Revision == Wait.Revision && current.ContentEpoch == Wait.ContentEpoch &&
        current.DecisionId == Wait.DecisionId && current.InputType == Wait.InputType;

    internal StageView Review(int atMs, IReadOnlySet<string> available, StageMix mix,
        bool requestVoice = false) => Project(Math.Clamp(atMs, 0, DurationMs), available, mix,
            history: true, requestVoice, null);

    internal StageView Project(int ms, IReadOnlySet<string> available, StageMix mix,
        bool history, bool requestVoice, HashSet<StageCue>? suppressed)
    {
        var samples = new Dictionary<StageTrack, StageSample>();
        foreach (var cue in Cues)
        {
            if (cue.StartMs > ms) break;
            int elapsed = ms - cue.StartMs;
            float progress = Math.Min(1, (float)elapsed / cue.DurationMs);
            var track = cue.Track;
            // A missing replacement must not leave the previous person's pose on stage.
            samples.Remove(track);
            if (track == StageTrack.Subtitle)
            {
                if (mix.Subtitles && elapsed < cue.DurationMs)
                    samples[track] = new(track, cue.StartMs, Anchor.Lines.First(l => l.Sequence == cue.Line).Text,
                        elapsed, progress);
                continue;
            }
            bool ready = available.Contains(cue.Asset);
            if (track is StageTrack.Camera or StageTrack.Pose or StageTrack.Animation)
            {
                if (ready) samples[track] = new(track, cue.StartMs, cue.Asset,
                    Math.Min(elapsed, cue.DurationMs), progress);
                continue;
            }
            if (elapsed >= cue.DurationMs || (history && !(requestVoice && track == StageTrack.Voice))) continue;
            float gain = mix.Gain(track);
            if (!ready || gain == 0)
            {
                if (track is StageTrack.Voice or StageTrack.Effect) suppressed?.Add(cue);
                continue;
            }
            if (suppressed?.Contains(cue) == true) continue;
            if (elapsed < cue.FadeInMs) gain *= (float)elapsed / cue.FadeInMs;
            int remaining = cue.DurationMs - elapsed;
            if (remaining < cue.FadeOutMs) gain *= (float)remaining / cue.FadeOutMs;
            samples[track] = new(track, cue.StartMs, cue.Asset, elapsed, progress, gain, cue.Loop);
        }
        if (samples.TryGetValue(StageTrack.Voice, out var voice) && voice.Gain > 0)
        {
            float duck = float.IsFinite(mix.Duck) ? Math.Clamp(mix.Duck, 0, 1) : 1;
            foreach (var track in new[] { StageTrack.Music, StageTrack.Ambience })
                if (samples.TryGetValue(track, out var bed)) samples[track] = bed with { Gain = bed.Gain * duck };
        }
        return new(Anchor.Session, Anchor.Boundary, history, ms == DurationMs, [.. samples.Values]);
    }
}

// One owner per session. Resolve clips and perform IO outside the frame loop.
internal sealed class StageTimeline(Guid session)
{
    private StageSegment? _active, _pending;
    private long _boundary;
    private string? _decision;
    private int _position;
    private readonly HashSet<StageCue> _suppressed = new();

    // The journal publishes its boundary before the owner exposes the same live input.
    internal void Offer(StageSegment? segment) => _pending = segment;

    internal bool StartPublished(NativeFrame? current)
    {
        if (_pending is not { } clip || current is null || current.SessionId != session ||
            current.Revision < clip.Wait.Revision) return false;
        _pending = null;
        return Start(clip, current);
    }

    internal bool Start(StageSegment segment, NativeFrame? current)
    {
        if (current is null || !segment.Matches(current) || segment.Anchor.Session != session ||
            segment.Anchor.Boundary <= _boundary || segment.Anchor.Decision == _decision ||
            NativeDecision.Fingerprint(current) != segment.Anchor.Decision) return false;
        _boundary = segment.Anchor.Boundary;
        _decision = segment.Anchor.Decision;
        _active = segment;
        _position = 0;
        _suppressed.Clear();
        return true;
    }

    // Absolute segment time, not the game's timeout. A stale frame cancels the
    // whole projection, including loops. Skip never advances a native wait.
    internal StageView Sample(NativeFrame? current, int elapsedMs, IReadOnlySet<string> available,
        StageMix mix, bool skip = false)
    {
        if (_active is not { } clip || !clip.Matches(current)) return Stop();
        _position = skip ? clip.DurationMs : Math.Clamp(elapsedMs, _position, clip.DurationMs);
        return clip.Project(_position, available, mix, false, false, _suppressed);
    }

    internal StageView Stop()
    {
        _active = null;
        _suppressed.Clear();
        return new(session, _boundary, false, true, []);
    }
}
