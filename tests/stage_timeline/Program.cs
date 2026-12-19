using System.Collections.Immutable;
using EraTW.Next.GEmuera;
using static EraTW.Next.GEmuera.StageTrack;

static void Check(bool condition, string message)
{
    if (!condition) throw new InvalidOperationException(message);
}

var session = Guid.NewGuid();
var source = new NativeSource("RAIN.ERB", 7, "BRIDGE");
const string line = "雨停了。";
var live = new NativeFrame(session, 4, 9, "IntValue", 900, "WaitInput", [line],
    [new NativeChoice("过桥", "10"), new NativeChoice("等候", "20")], false,
    source.File, 8, source.Function);
string decision = NativeDecision.Fingerprint(live);
live = live with { DecisionId = decision };
var anchor = new StageAnchor(session, 3, decision, [new(1, source, line)]);
ImmutableArray<StageCue> cues = [
    new(Camera, 0, 400, 1, "pan"), new(Pose, 0, 150, 1, "stand"),
    new(Animation, 0, 400, 1, "close-umbrella"), new(Subtitle, 0, 400, 1),
    new(Music, 0, 400, 1, "theme", 100, 100, true), new(Ambience, 0, 400, 1, "river", Loop: true),
    new(Effect, 0, 120, 1, "click"), new(Voice, 0, 180, 1, "reading"), new(Pose, 150, 250, 1, "walk")
];
var ready = cues.Select(c => c.Asset).ToHashSet();
var mix = new StageMix(Device: true, Duck: .5f);
var path = Path.Combine(Path.GetTempPath(), $"s05-{session:N}.etnlog");
using (var log = new PresentationJournal(path, session))
{
    // Match NextBridge.Publish: fingerprint the live frame, then omit screen lines on disk.
    log.Append("append", line, source: source);
    log.Append("trace-return", count: 1, source: source);
    log.Append("state", state: live with { Lines = [] });
    log.Append("append", line, source: source);
    log.Append("state", state: live with { Lines = [], Revision = 5, RequestId = 10 });
}
try
{
    var bytes = File.ReadAllBytes(path);
    using var history = PresentationJournal.OpenReadOnly(path);
    var page = history.ReadPage(0, 3);
    var score = new LocalStageScore(new(source.File, 8, source.Function), [new(source, line)], [.. cues]);
    var segment = score.Bind(page) ?? throw new Exception("Score did not bind to the native wait");
    Check(segment.Anchor.Lines.SequenceEqual(anchor.Lines) && segment.Anchor.Boundary == anchor.Boundary &&
        (score with { Lines = [new(source, "other line")] }).Bind(page) is null &&
        (score with { Wait = source with { Line = 19 } }).Bind(page) is null,
        "A local score was attached to unrelated source text.");
    var script = score with
    {
        Lines = [new(source, line, StageTextRole.Dialogue),
            new(source with { Line = 9 }, "你收起了伞。", StageTextRole.Narration)],
        Cues = []
    };
    NativeEvent[] nativeText = [page[0],
        page[0] with { Sequence = 2, Source = source with { Line = 9 }, Text = "你收起了伞。" },
        page[2]];
    Check(script.BindText(nativeText).SequenceEqual(new[]
        { (1L, StageTextRole.Dialogue), (2L, StageTextRole.Narration) }) &&
        script.Bind(nativeText) is null &&
        !script.BindText([nativeText[0], nativeText[1] with { Source = source }, nativeText[2]]).Any() &&
        !script.BindText([nativeText[0], nativeText[1] with { Text = "modified" }, nativeText[2]]).Any(),
        "Text roles must follow exact source and rendered text, without requiring AV cues");
    Console.WriteLine("PASS anchored dialogue and narration roles without any media");
    var clock = new StageTimeline(session);
    Check(!clock.Start(segment, live with { Choices = [] }), "Changed choice with stale identity accepted");
    Check(clock.Start(segment, live) && !clock.Start(segment, live), "Redraw restarted playback");
    var delayed = new StageTimeline(session);
    delayed.Offer(segment);
    Check(!delayed.StartPublished(live with { Revision = live.Revision - 1 })
        && delayed.StartPublished(live) && !delayed.StartPublished(live),
        "Reading the journal before input publication lost or duplicated playback.");
    var obsolete = new StageTimeline(session);
    obsolete.Offer(segment);
    Check(!obsolete.StartPublished(live with { Revision = live.Revision + 1 })
        && !obsolete.StartPublished(live), "A superseded wait started retrospective playback.");
    var first = clock.Sample(live, 50, ready, mix);
    Check(first.Samples.Length == 8 && first.Samples.Single(s => s.Track == Music) is { Loop: true, Gain: .25f }
        && first.Samples.Single(s => s.Track == Subtitle).Value == line, "Concurrent projection or ducking");
    Check(clock.Sample(live, 20, ready, mix).Samples.SequenceEqual(first.Samples), "Clock ran backwards");
    var end = clock.Sample(live, 60, ready, mix, skip: true);
    Check(end.AtEnd && end.Samples.Length == 3 && end.Samples.All(s => s.Progress == 1)
        && end.Samples.Single(s => s.Track == Pose).Value == "walk"
        && clock.Sample(live, 0, ready, mix).Samples.SequenceEqual(end.Samples), "Skip replayed transients");
    Check(NativeDecision.Allows(live, decision, "20"), "Unanswered choice lost");
    Console.WriteLine("PASS concurrent tracks, redraw, skip to final pose, pending choice");

    var missing = new StageTimeline(session);
    Check(missing.Start(segment, live), "Second fixture failed");
    var silent = missing.Sample(live, 15, ready, mix with { Device = false });
    Check(silent.Samples.Length == 4 && silent.Samples.Any(s => s.Track == Subtitle), "Missing device lost text");
    Check(!missing.Sample(live, 45, ready, mix).Samples.Any(s => s.Track is Voice or Effect), "Late burst");
    var partial = ready.Where(id => id != "walk").ToHashSet();
    Check(!missing.Sample(live, 175, partial, mix).Samples.Any(s => s.Track == Pose), "Old pose leaked");
    Check(missing.Sample(live with { Revision = 5, RequestId = 10 }, 190, ready, mix).Samples.IsEmpty
        && missing.Sample(live, 200, ready, mix).Samples.IsEmpty, "Old loops revived");
    var both = history.ReadPage(0, 5);
    var across = anchor with { Boundary = 5, Lines = [new(1, source, line), new(4, source, line)] };
    Check(StageSegment.Bind(both, across, cues) is null &&
        StageSegment.Bind([both[0], both[4]], anchor with { Boundary = 5 }, cues) is null &&
        StageSegment.Bind([page[0], page[1] with { Kind = "clear" }, page[2]], anchor, cues) is null &&
        StageSegment.Bind(page, anchor with { Lines = [new(1, source with { Line = 8 }, line)] }, cues) is null &&
        StageSegment.Bind(page, anchor, [new(Voice, 0, 50, 1, "reading", Loop: true)]) is null,
        "Crossed state, gap, mutation, wrong source or looping speech accepted");
    Console.WriteLine("PASS silent device, missing layer, generation cancellation and invalid bindings");

    var authority = new NativeInputAuthority();
    var grant = authority.Grant(live, decision, "player") ?? throw new Exception("No test permit");
    var submitted = authority.Submit(live, grant.Id) ?? throw new Exception("Test submit failed");
    Check(authority.BeginConsume(live, submitted.Id, submitted.Epoch), "First consume failed");
    var review = segment.Review(50, ready, mix);
    var voice = segment.Review(50, ready, mix, requestVoice: true);
    Check(review.History && review.Samples.Length == 4 && voice.Samples.Length == 5 &&
        voice.Samples.Except(review.Samples).Single().Track == Voice &&
        segment.Review(50, ready, mix).Samples.SequenceEqual(review.Samples), "Implicit replay sound");
    Check(!authority.BeginConsume(live, submitted.Id, submitted.Epoch) && authority.Submit(live, grant.Id) is null
        && File.ReadAllBytes(path).SequenceEqual(bytes) && clock.Sample(live, 0, ready, mix).AtEnd,
        "Review changed consumption, journal or live position");
    Console.WriteLine("PASS read-only journal replay, explicit voice only, no second authority consumption");
}
finally { File.Delete(path); }
