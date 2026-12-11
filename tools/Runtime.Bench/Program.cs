using System.Collections.Immutable;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using EraTW.Next.Runtime;

// Microbenchmark of transport only: never presented as a full-game speedup.
const int count = 100000;
var rows = ImmutableArray.Create(new DisplayRow(1, "用于测量桥接开销的固定台词", ImmutableArray<Choice>.Empty));
async Task<object> Measure()
{
    var session = new RuntimeSession(8);
    var startBytes = GC.GetTotalAllocatedBytes(true);
    var sw = Stopwatch.StartNew();
    var writer = Task.Run(async () =>
    {
        for (int i = 0; i < count; i++) await session.PublishAsync(rows, null);
        session.Finish();
    });
    long seen = 0;
    await foreach (var frame in session.Frames.ReadAllAsync())
        if (frame.Sequence != ++seen) throw new Exception("Frame loss or reordering");
    await writer;
    sw.Stop();
    if (seen != count) throw new Exception("Incomplete benchmark");
    return new { frames = seen, elapsedMs = sw.Elapsed.TotalMilliseconds,
        framesPerSecond = seen / sw.Elapsed.TotalSeconds,
        allocatedBytes = GC.GetTotalAllocatedBytes(true) - startBytes };
}
await Measure(); // JIT warm-up, not included in the recorded samples.
var samples = new List<object>();
for (int run = 0; run < 5; run++) samples.Add(await Measure());
Console.WriteLine(JsonSerializer.Serialize(new {
    scope = "bounded-runtime-transport-only", os = RuntimeInformation.OSDescription,
    framework = RuntimeInformation.FrameworkDescription, cpuCount = Environment.ProcessorCount,
    capacity = 8, sharedImmutablePayload = true, samples,
    limitation = "No rendering, engine execution, real-game latency or speedup is measured."
}, new JsonSerializerOptions { WriteIndented = true }));
