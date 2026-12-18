using System.Collections.Immutable;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using EraTW.Next.Runtime;
using EraTW.Next.GEmuera;
using EraTW.Next.Demo;

internal static class Program
{
    private static readonly TimeSpan Deadline = TimeSpan.FromSeconds(5);

    private static async Task<int> Main(string[] args)
    {
        if (args.Contains("--benchmark"))
            return await Benchmark();
        var cases = new (string Name, Func<Task> Run)[]
        {
            ("ordered_lossless_output", OrderedOutput),
            ("bounded_backpressure", Backpressure),
            ("cancel_full_queue", CancelFullQueue),
            ("lantern_branches_are_distinct_and_once_only", LanternBranches),
            ("authored_wait_checkpoint_resumes_without_advancing_time", CheckpointResume),
            ("duplicate_click_one_effect", DuplicateClicks),
            ("choice_id_maps_engine_value", ChoiceMapping),
            ("invalid_input_keeps_request", InvalidInput),
            ("stale_request_rejected", StaleRequest),
            ("wrong_session_rejected", WrongSession),
            ("timeout_resolves_once", TimeoutInput),
            ("timeout_click_race", TimeoutRace),
            ("pure_wait_rejects_input", PureWait),
            ("stop_pending_input", StopPendingInput),
            ("noncooperative_stop_retains_ownership", StopTimeout),
            ("driver_failure_is_not_success", DriverFailure),
            ("large_unicode_text_is_lossless", UnicodeChunks),
            ("overlapping_requests_fail", OverlappingRequests),
            ("synchronous_driver_boundary", SyncDriver),
            ("parallel_publication_sequence", ConcurrentOutput),
            ("fragmented_blocks_do_not_interleave", ContiguousBlocks),
            ("restart_is_new_generation", Restart),
            ("large_scene_metadata_is_lossless", OversizeEvent),
            ("large_menu_is_not_rejected_by_text_budget", LargeMenu),
            ("long_speaker_preserved_across_fragments", LongSpeaker)
        };
        if (args.Length > 0)
        {
            cases = cases.Where(test => args.Contains("--only=" + test.Name, StringComparer.Ordinal)).ToArray();
            if (cases.Length == 0) return 2;
        }
        var results = new List<object>();
        int failures = 0;
        foreach (var test in cases)
        {
            var timer = Stopwatch.StartNew();
            try
            {
                await test.Run().WaitAsync(TimeSpan.FromSeconds(15));
                Console.WriteLine($"PASS {test.Name}");
                results.Add(new { test.Name, status = "passed", milliseconds = timer.Elapsed.TotalMilliseconds });
            }
            catch (Exception error)
            {
                failures++;
                Console.Error.WriteLine($"FAIL {test.Name}: {error}");
                results.Add(new { test.Name, status = "failed", error = error.ToString() });
            }
        }
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            suite = "runtime-conformance", runtime = Environment.Version.ToString(),
            tests = cases.Length, failures, results,
            scope = "synthetic driver, NOT real ERB compatibility"
        }));
        return failures == 0 ? 0 : 1;
    }

    private static void Check(bool condition, string message = "Assertion failed")
    {
        if (!condition) throw new InvalidOperationException(message);
    }
    private static async Task<Frame> Next(RuntimeSession session) =>
        await session.Frames.ReadAsync().AsTask().WaitAsync(Deadline);
    private static async Task<InputOutput> Request(RuntimeSession session)
    {
        while (true)
            if ((await Next(session)).Output is InputOutput input) return input;
    }
    private static Prompt ChoicePrompt() => new(InputKind.Choice, "choose",
        ImmutableArray.Create(new Choice("ui-walk", "walk", "47"), new Choice("ui-rest", "rest", "81")));
    private static async Task Exit(RuntimeSession session, ExitKind expected)
    {
        var result = await session.Completion.WaitAsync(Deadline);
        Check(result.Kind == expected, $"Expected {expected}, got {result.Kind}: {result.Error}");
    }

    private static async Task CheckpointResume()
    {
        string folder = Path.Combine(Path.GetTempPath(), "eratw-demo-node-" + Guid.NewGuid().ToString("N"));
        var store = new WaitCheckpointStore(folder);
        var host = new SessionHost();
        try
        {
            var before = host.Start(new SyntheticRuntime { Checkpoints = store });
            var menu = await Request(before);
            Check(before.Submit(new(before.Id, menu.RequestId, "walk")) == SubmitStatus.Accepted);
            menu = await Request(before);
            var checkpoint = store.Read(null, SyntheticRuntime.CheckpointRevision);
            Check(JsonSerializer.Deserialize<long>(checkpoint.Payload) == 10 && checkpoint.Node.Continuation == "menu");
            store.SaveManual(0, checkpoint.Node, checkpoint.Payload);
            Check(before.Submit(new(before.Id, menu.RequestId, "name")) == SubmitStatus.Accepted);
            var name = await Request(before);
            Check(name.Prompt.Kind == InputKind.Text &&
                store.Read(null, SyntheticRuntime.CheckpointRevision).Node.Continuation == "name");
            Check(await host.StopAsync(Deadline));

            var resumed = host.Start(new SyntheticRuntime { Checkpoints = store,
                Resume = store.Read(0, SyntheticRuntime.CheckpointRevision) });
            var restored = await Request(resumed);
            Check(restored.Prompt.Kind == InputKind.Choice &&
                store.Read(null, SyntheticRuntime.CheckpointRevision).Node.Continuation == "name",
                "Read executed an action or overwrote the rolling save.");
            Check(resumed.Submit(new(before.Id, name.RequestId, "")) == SubmitStatus.WrongSession);
            Check(resumed.Submit(new(resumed.Id, restored.RequestId, "rest")) == SubmitStatus.Accepted);
            await Request(resumed);
            Check(JsonSerializer.Deserialize<long>(store.Read(null, SyntheticRuntime.CheckpointRevision).Payload) == 15,
                "Resume advanced time before the next user action.");
            Check(JsonSerializer.Deserialize<long>(store.Read(0, SyntheticRuntime.CheckpointRevision).Payload) == 10);
        }
        finally
        {
            await host.StopAsync(Deadline);
            if (Directory.Exists(folder))
            {
                foreach (var file in Directory.GetFiles(folder)) File.Delete(file);
                Directory.Delete(folder);
            }
        }
    }

    private static async Task OrderedOutput()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
        {
            for (int i = 0; i < 1000; i++) await port.WriteTextAsync(i.ToString(), token: ct);
        }), new SessionOptions(Capacity: 4));
        int count = 0;
        await foreach (var frame in session.Frames.ReadAllAsync())
        {
            Check(frame.Sequence == count + 1);
            Check(((TextOutput)frame.Output).Text == (count++).ToString());
        }
        Check(count == 1000);
        await Exit(session, ExitKind.Completed);
    }

    private static async Task Backpressure()
    {
        var attempted = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var secondFinished = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var session = new RuntimeSession(new Driver(async (port, ct) =>
        {
            await port.WriteTextAsync("1", token: ct);
            attempted.SetResult();
            await port.WriteTextAsync("2", token: ct);
            secondFinished.SetResult();
        }), new SessionOptions(Capacity: 1));
        await attempted.Task.WaitAsync(Deadline);
        Check(!secondFinished.Task.IsCompleted, "Producer escaped capacity=1 before a consumer read.");
        Check(((TextOutput)(await Next(session)).Output).Text == "1");
        await secondFinished.Task.WaitAsync(Deadline);
        Check(((TextOutput)(await Next(session)).Output).Text == "2");
        await Exit(session, ExitKind.Completed);
    }

    private static async Task CancelFullQueue()
    {
        var filled = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var session = new RuntimeSession(new Driver(async (port, ct) =>
        {
            await port.WriteTextAsync("buffered", token: ct);
            filled.SetResult();
            while (true) await port.WriteTextAsync("backpressure", token: ct);
        }), new SessionOptions(Capacity: 1));
        await filled.Task.WaitAsync(Deadline);
        Check(await session.StopAsync(Deadline));
        await Exit(session, ExitKind.Cancelled);
    }

    private static async Task LanternBranches()
    {
        Guid prior = Guid.Empty, priorRequest = Guid.Empty;
        foreach (var (choice, minutes) in new[] { ("t05.walk", 10), ("t05.listen", 5) })
        {
            var session = new RuntimeSession(new EraTW.Next.Demo.SyntheticRuntime { RiversideLantern = true });
            var request = await Request(session);
            if (prior != Guid.Empty)
                Check(session.Submit(new(prior, priorRequest, choice)) == SubmitStatus.WrongSession);
            Check(session.Submit(new(session.Id, request.RequestId, choice)) == SubmitStatus.Accepted);
            Check(session.Submit(new(session.Id, request.RequestId, choice)) != SubmitStatus.Accepted);
            var settlement = new List<string>();
            await foreach (var frame in session.Frames.ReadAllAsync())
                if (frame.Output is TextOutput text && text.Text.StartsWith("\u5df2\u6267\u884c", StringComparison.Ordinal))
                    settlement.Add(text.Text);
            await Exit(session, ExitKind.Completed);
            Check(settlement.Count == 1 && settlement[0].Contains($" {minutes} ", StringComparison.Ordinal),
                "Expected exactly one settlement with this branch's elapsed minutes.");
            prior = session.Id;
            priorRequest = request.RequestId;
        }
    }

    private static async Task DuplicateClicks()
    {
        int effects = 0;
        var session = new RuntimeSession(new Driver(async (port, ct) =>
        {
            await port.RequestAsync(ChoicePrompt(), ct);
            Interlocked.Increment(ref effects);
            await Task.Delay(Timeout.Infinite, ct);
        }));
        var request = await Request(session);
        int accepted = 0;
        Parallel.For(0, 128, _ =>
        {
            if (session.Submit(new(session.Id, request.RequestId, "ui-walk")) == SubmitStatus.Accepted)
                Interlocked.Increment(ref accepted);
        });
        Check(accepted == 1);
        Check(await session.StopAsync(Deadline));
        Check(effects == 1);
    }

    private static async Task ChoiceMapping()
    {
        string? value = null;
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            value = (await port.RequestAsync(ChoicePrompt(), ct)).Value));
        var request = await Request(session);
        Check(session.Submit(new(session.Id, request.RequestId, "ui-walk")) == SubmitStatus.Accepted);
        await Exit(session, ExitKind.Completed);
        Check(value == "47");
    }

    private static async Task InvalidInput()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await port.RequestAsync(new Prompt(InputKind.Integer, "number", []), ct)));
        var request = await Request(session);
        Check(session.Submit(new(session.Id, request.RequestId, "not-a-number")) == SubmitStatus.Invalid);
        Check(session.Submit(new(session.Id, request.RequestId, "9223372036854775808")) == SubmitStatus.Invalid);
        Check(session.Submit(new(session.Id, request.RequestId, "-42")) == SubmitStatus.Accepted);
        await Exit(session, ExitKind.Completed);
    }

    private static async Task StaleRequest()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
        {
            await port.RequestAsync(Prompt.Text("first"), ct);
            await port.RequestAsync(Prompt.Text("second"), ct);
        }));
        var first = await Request(session);
        Check(session.Submit(new(session.Id, first.RequestId, "")) == SubmitStatus.Accepted);
        var second = await Request(session);
        Check(session.Submit(new(session.Id, first.RequestId, "late")) == SubmitStatus.Duplicate);
        Check(session.Submit(new(session.Id, Guid.NewGuid(), "random")) == SubmitStatus.Expired);
        Check(session.Submit(new(session.Id, second.RequestId, "")) == SubmitStatus.Accepted);
        await Exit(session, ExitKind.Completed);
    }

    private static async Task WrongSession()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await port.RequestAsync(Prompt.Text("name"), ct)));
        var request = await Request(session);
        Check(session.Submit(new(Guid.NewGuid(), request.RequestId, "x")) == SubmitStatus.WrongSession);
        Check(await session.StopAsync(Deadline));
    }

    private static async Task TimeoutInput()
    {
        InputAnswer? answer = null;
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            answer = await port.RequestAsync(new(InputKind.Text, "timed", [], TimeSpan.Zero), ct)));
        await Request(session);
        await Exit(session, ExitKind.Completed);
        Check(answer?.TimedOut == true);
    }

    private static async Task TimeoutRace()
    {
        for (int i = 0; i < 100; i++)
        {
            InputAnswer? answer = null;
            var session = new RuntimeSession(new Driver(async (port, ct) =>
                answer = await port.RequestAsync(new(InputKind.Text, "race", [],
                    TimeSpan.FromMilliseconds(1)), ct)));
            var request = await Request(session);
            var status = await Task.Run(() => session.Submit(new(session.Id, request.RequestId, "value")));
            await Exit(session, ExitKind.Completed);
            Check(answer is not null);
            Check((status == SubmitStatus.Accepted) != answer!.TimedOut);
        }
    }

    private static async Task PureWait()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await port.WaitAsync(TimeSpan.FromMilliseconds(50), ct)));
        Check((await Next(session)).Output is WaitOutput);
        Check(session.Submit(new(session.Id, Guid.NewGuid(), "")) == SubmitStatus.Expired);
        await Exit(session, ExitKind.Completed);
    }

    private static async Task StopPendingInput()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await port.RequestAsync(Prompt.Text("pending"), ct)));
        await Request(session);
        Check(await session.StopAsync(Deadline));
        await Exit(session, ExitKind.Cancelled);
    }

    private static async Task StopTimeout()
    {
        var started = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var release = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var host = new SessionHost();
        var session = host.Start(new Driver(async (_, _) => { started.SetResult(); await release.Task; }));
        await started.Task.WaitAsync(Deadline);
        Check(!await host.StopAsync(TimeSpan.FromMilliseconds(10)));
        bool refused = false;
        try { host.Start(new Driver((_, _) => Task.CompletedTask)); }
        catch (InvalidOperationException) { refused = true; }
        Check(refused);
        release.SetResult();
        await Exit(session, ExitKind.Cancelled);
        await Exit(host.Start(new Driver((_, _) => Task.CompletedTask)), ExitKind.Completed);
    }

    private static async Task DriverFailure()
    {
        var session = new RuntimeSession(new Driver((_, _) => throw new IOException("engine failed")));
        await Exit(session, ExitKind.Failed);
        Check((await session.Completion).Error is IOException);
    }

    private static async Task UnicodeChunks()
    {
        string text = string.Concat(Enumerable.Repeat("中🙂文", 1000));
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await port.WriteTextAsync(text, token: ct)), new SessionOptions(2, 7));
        var result = new StringBuilder();
        await foreach (var frame in session.Frames.ReadAllAsync())
        {
            var block = (TextOutput)frame.Output;
            _ = new UTF8Encoding(false, true).GetByteCount(block.Text);
            result.Append(block.Text);
        }
        Check(result.ToString() == text);
        await Exit(session, ExitKind.Completed);
    }

    private static async Task OverlappingRequests()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
        {
            var first = port.RequestAsync(Prompt.Text("a"), ct);
            try { await port.RequestAsync(Prompt.Text("b"), ct); }
            finally { _ = first; }
        }));
        await Request(session);
        await Exit(session, ExitKind.Failed);
    }

    private static async Task SyncDriver()
    {
        string? value = null;
        var session = new RuntimeSession(new SynchronousRuntimeDriver((port, ct) =>
        {
            port.Text("hello");
            value = port.Input(Prompt.Text("name")).Value;
            ct.ThrowIfCancellationRequested();
        }));
        Check((await Next(session)).Output is TextOutput);
        var request = await Request(session);
        Check(session.Submit(new(session.Id, request.RequestId, "visitor")) == SubmitStatus.Accepted);
        await Exit(session, ExitKind.Completed);
        Check(value == "visitor");
    }

    private static async Task ConcurrentOutput()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await Task.WhenAll(Enumerable.Range(0, 200)
                .Select(i => port.WriteTextAsync(i.ToString(), token: ct).AsTask()))),
            new SessionOptions(Capacity: 2));
        long seq = 0;
        var seen = new HashSet<string>();
        await foreach (var frame in session.Frames.ReadAllAsync())
        {
            Check(frame.Sequence == ++seq);
            seen.Add(((TextOutput)frame.Output).Text);
        }
        Check(seq == 200 && seen.Count == 200);
        await Exit(session, ExitKind.Completed);
    }


    private static async Task ContiguousBlocks()
    {
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await Task.WhenAll(Enumerable.Range(0, 8).Select(i =>
                port.WriteTextAsync(new string((char)('A' + i), 200), i.ToString(), ct).AsTask()))),
            new SessionOptions(Capacity: 2, MaxEventCharacters: 8));
        var blocks = new List<string>();
        var text = new StringBuilder();
        string? speaker = null;
        await foreach (var frame in session.Frames.ReadAllAsync())
        {
            var output = (TextOutput)frame.Output;
            if (speaker is null) speaker = output.Speaker;
            Check(speaker == output.Speaker, "Parallel logical blocks interleaved.");
            text.Append(output.Text);
            if (!output.EndOfBlock) continue;
            Check(text.Length == 200 && text.ToString().Distinct().Count() == 1);
            blocks.Add(text.ToString());
            text.Clear();
            speaker = null;
        }
        Check(blocks.Count == 8 && blocks.Distinct().Count() == 8 && text.Length == 0);
        await Exit(session, ExitKind.Completed);
    }

    private static async Task Restart()
    {
        var host = new SessionHost();
        var first = host.Start(new Driver((_, _) => Task.CompletedTask));
        await Exit(first, ExitKind.Completed);
        var second = host.Start(new Driver(async (port, ct) => await port.RequestAsync(Prompt.Text("x"), ct)));
        var request = await Request(second);
        Check(first.Id != second.Id);
        Check(second.Submit(new(first.Id, request.RequestId, "")) == SubmitStatus.WrongSession);
        Check(await host.StopAsync(Deadline));
    }

    private static async Task OversizeEvent()
    {
        string id = new string('x', 100);
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await port.SceneAsync(id, token: ct)), new SessionOptions(2, 10));
        Check((await Next(session)).Output is SceneOutput scene && scene.SceneId == id);
        await Exit(session, ExitKind.Completed);
    }

    private static async Task LargeMenu()
    {
        var choices = Enumerable.Range(0, 2000).Select(i =>
            new Choice($"option-{i}", "完整选择内容-" + new string('中', 40), i.ToString())).ToImmutableArray();
        var prompt = new Prompt(InputKind.Choice, new string('题', 100), choices);
        string? selected = null;
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            selected = (await port.RequestAsync(prompt, ct)).Value), new SessionOptions(1, 8));
        var request = await Request(session);
        Check(ReferenceEquals(request.Prompt, prompt), "Menu was duplicated or truncated.");
        Check(request.Prompt.Choices.Length == 2000 && request.Prompt.Label == prompt.Label);
        Check(session.Submit(new(session.Id, request.RequestId, "option-1999")) == SubmitStatus.Accepted);
        await Exit(session, ExitKind.Completed);
        Check(selected == "1999", "Last menu option became unreachable.");
    }

    private static async Task LongSpeaker()
    {
        string speaker = new string('名', 1000);
        const string expected = "长中文🙂与长名字同时保留";
        var session = new RuntimeSession(new Driver(async (port, ct) =>
            await port.WriteTextAsync(expected, speaker, ct)), new SessionOptions(1, 4));
        var actual = new StringBuilder();
        await foreach (var frame in session.Frames.ReadAllAsync())
        {
            var text = (TextOutput)frame.Output;
            Check(ReferenceEquals(text.Speaker, speaker), "Speaker metadata copied or lost.");
            Check(text.Text.Length <= 4);
            _ = new UTF8Encoding(false, true).GetByteCount(text.Text);
            actual.Append(text.Text);
        }
        await Exit(session, ExitKind.Completed);
        Check(actual.ToString() == expected);
    }

    private static async Task<int> Benchmark()
    {
        const int count = 100000;
        var samples = new List<object>();
        for (int repetition = 0; repetition < 6; repetition++)
        {
            long before = GC.GetTotalAllocatedBytes(true);
            var timer = Stopwatch.StartNew();
            var session = new RuntimeSession(new Driver(async (port, ct) =>
            {
                for (int i = 0; i < count; i++)
                    await port.WriteTextAsync("中性基准文本🙂", token: ct);
            }));
            int received = 0;
            await foreach (var frame in session.Frames.ReadAllAsync()) received++;
            await Exit(session, ExitKind.Completed);
            timer.Stop();
            if (received != count) return 1;
            samples.Add(new
            {
                repetition, warmup = repetition == 0, count,
                milliseconds = timer.Elapsed.TotalMilliseconds,
                eventsPerSecond = count / timer.Elapsed.TotalSeconds,
                allocatedBytes = GC.GetTotalAllocatedBytes(true) - before
            });
        }
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            benchmark = "lossless-runtime-channel", runtime = Environment.Version.ToString(),
            os = System.Runtime.InteropServices.RuntimeInformation.OSDescription,
            processorCount = Environment.ProcessorCount, samples,
            scope = "bridge throughput only; not ERB execution or Godot frame rate"
        }));
        return 0;
    }

    private sealed class Driver(Func<RuntimePort, CancellationToken, Task> run) : IRuntimeDriver
    {
        public Task RunAsync(RuntimePort port, CancellationToken token) => run(port, token);
    }
}
