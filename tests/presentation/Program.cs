using System.Diagnostics;
using System.Text.Json;
using EraTW.Next.GEmuera;

string root = Path.Combine(Path.GetTempPath(), "eratw-presentation-" + Guid.NewGuid().ToString("N"));
Directory.CreateDirectory(root);
int passed = 0;
void Check(bool condition, string message)
{
    if (!condition) throw new InvalidOperationException(message);
}
void Throws<T>(Action action) where T : Exception
{
    try { action(); } catch (T) { return; }
    throw new InvalidOperationException("Expected " + typeof(T).Name);
}
void Test(string name, Action action)
{
    action(); passed++; Console.WriteLine("PASS " + name);
}
PresentationJournal New() => new(Path.Combine(root, Guid.NewGuid() + ".etnlog"), Guid.NewGuid());
try
{
    Test("intermediate_output_survives_clear", () =>
    {
        using var log = New();
        log.Append("append", "第一句");
        log.Append("append", "第二句🙂");
        log.Append("clear");
        log.Append("append", "最终画面");
        var page = log.ReadPage(0);
        Check(page.Select(e => e.Sequence).SequenceEqual(new long[] { 1, 2, 3, 4 }), "Sequence gap.");
        Check(page[0].Text == "第一句" && page[1].Text == "第二句🙂" && page[2].Kind == "clear",
            "Intermediate output lost.");
    });
    Test("slow_reader_sparse_index_and_pagination", () =>
    {
        using var log = New();
        for (int i = 0; i < 20000; i++) log.Append("append", "line-" + i);
        Check(log.IndexEntries == (20000 + 255) / 256, "Payload-sized index.");
        long cursor = 0;
        while (cursor < log.Count)
        {
            var page = log.ReadPage(cursor, 31);
            foreach (var entry in page) Check(entry.Text == "line-" + cursor++, "Replay reordered.");
        }
        Check(cursor == 20000, "Dropped output.");
        Check(log.ReadPage(19999, 200).Count == 1 && log.ReadPage(20000).Count == 0, "Page bounds.");
    });
    Test("independent_readers", () =>
    {
        using var log = New();
        for (int i = 0; i < 1000; i++) log.Append("append", i.ToString());
        Parallel.For(0, 4, _ =>
        {
            for (int i = 0; i < 1000; i += 73)
                Check(log.ReadPage(i, 73)[0].Text == i.ToString(), "Shared reader cursor.");
        });
    });
    Test("concurrent_publication_complete_sequences", () =>
    {
        using var log = New();
        Parallel.For(0, 500, i => log.Append("append", i.ToString()));
        var page = log.ReadPage(0, 500);
        Check(page.Count == 500 && page.Select(x => x.Text).Distinct().Count() == 500, "Lost writer.");
    });
    Test("large_unicode_no_hidden_truncation", () =>
    {
        using var log = New();
        string text = string.Concat(Enumerable.Repeat("长中文🙂\r\n", 30000));
        log.Append("append", text, source: new("测试.ERB", 42, "口上"));
        var entry = log.ReadPage(0)[0];
        Check(entry.Text == text && entry.Source?.Function == "口上", "Unicode/source was truncated.");
    });
    Test("reopen_closed_session_and_reject_append", () =>
    {
        var log = New();
        log.Append("append", "previous session");
        log.Dispose();
        Check(log.ReadPage(0)[0].Text == "previous session", "Closed history unavailable.");
        Throws<InvalidOperationException>(() => log.Append("append"));
        using var reopened = PresentationJournal.OpenReadOnly(log.Path);
        Check(reopened.SessionId == log.SessionId && reopened.Count == 1, "Reopen identity.");
        Check(reopened.ReadPage(0)[0].Text == "previous session", "Reopen payload.");
        Throws<InvalidOperationException>(() => reopened.Append("append"));
    });
    Test("no_clobber_and_invalid_ranges", () =>
    {
        using var log = New();
        Throws<IOException>(() => { using var duplicate = new PresentationJournal(log.Path, Guid.NewGuid()); });
        Throws<ArgumentOutOfRangeException>(() => log.ReadPage(-1));
        Throws<ArgumentOutOfRangeException>(() => log.ReadPage(0, 0));
    });
    Test("truncated_log_is_error_not_empty_success", () =>
    {
        var log = New();
        log.Append("append", "do not silently skip me");
        log.Dispose();
        using (var file = new FileStream(log.Path, FileMode.Open, FileAccess.Write))
            file.SetLength(file.Length - 3);
        Throws<InvalidDataException>(() => { using var broken = PresentationJournal.OpenReadOnly(log.Path); });
    });
    Test("asynchronous_cursor_keeps_all_slow_consumer_events", () =>
    {
        using var log = New();
        for (int i = 0; i < 5000; i++) log.Append("append", "cursor-" + i);
        using var cursor = new PresentationCursor(log);
        int caller = Environment.CurrentManagedThreadId;
        var clock = Stopwatch.StartNew();
        int count = 0;
        while (count < 5000)
        {
            if (clock.Elapsed.TotalSeconds > 10) throw new TimeoutException("Cursor stalled.");
            if (cursor.TryTake(out var entry))
                Check(entry.Text == "cursor-" + count++, "Cursor lost/reordered data.");
            else Thread.Sleep(1);
        }
        Check(cursor.Position == 5000 && cursor.LastReadThreadId != caller, "IO ran on the UI caller.");
        log.Append("append", "later");
        NativeEvent tail;
        while (!cursor.TryTake(out tail))
        {
            if (clock.Elapsed.TotalSeconds > 10) throw new TimeoutException("Cursor missed later publication.");
            Thread.Sleep(1);
        }
        Check(cursor.Position == 5001 && tail.Text == "later", "New tail was skipped.");
    });
    Test("cursor_failure_is_observable_not_an_empty_page", () =>
    {
        var log = New();
        log.Append("append", "bad-tail");
        log.Dispose();
        using (var file = new FileStream(log.Path, FileMode.Open, FileAccess.Write))
            file.SetLength(file.Length - 1);
        using var cursor = new PresentationCursor(log);
        var clock = Stopwatch.StartNew();
        Throws<InvalidDataException>(() =>
        {
            while (clock.Elapsed.TotalSeconds < 5) { cursor.TryTake(out _); Thread.Sleep(1); }
            throw new TimeoutException("Corrupt page was silently retried.");
        });
    });
    Test("disposing_old_cursor_retains_history_and_new_session", () =>
    {
        using var oldLog = New();
        oldLog.Append("append", "old");
        var oldCursor = new PresentationCursor(oldLog);
        oldCursor.TryTake(out _);
        oldCursor.Dispose();
        Throws<ObjectDisposedException>(() => oldCursor.TryTake(out _));
        Check(oldLog.ReadPage(0)[0].Text == "old", "Cursor deleted its source.");
        using var newLog = New();
        newLog.Append("append", "new");
        using var current = new PresentationCursor(newLog);
        var clock = Stopwatch.StartNew();
        NativeEvent entry;
        while (!current.TryTake(out entry))
        {
            if (clock.Elapsed.TotalSeconds > 5) throw new TimeoutException("New session stalled.");
            Thread.Sleep(1);
        }
        Check(entry.Text == "new" && entry.SessionId != oldLog.SessionId, "Old cursor contaminated new session.");
    });
    Console.WriteLine(JsonSerializer.Serialize(new { suite = "presentation-journal", tests = passed, failures = 0 }));
    if (args.Contains("--benchmark"))
    {
        var samples = new List<object>();
        for (int repeat = 0; repeat < 6; repeat++)
        {
            using var log = New();
            long before = GC.GetTotalAllocatedBytes(true);
            var clock = Stopwatch.StartNew();
            for (int i = 0; i < 10000; i++) log.Append("append", "原创测试中文🙂-" + i);
            long cursor = 0;
            while (cursor < log.Count) cursor += log.ReadPage(cursor).Count;
            clock.Stop();
            samples.Add(new { repetition = repeat, warmup = repeat == 0, count = cursor,
                milliseconds = clock.Elapsed.TotalMilliseconds,
                allocatedBytes = GC.GetTotalAllocatedBytes(true) - before,
                fileBytes = new FileInfo(log.Path).Length, sparseIndexEntries = log.IndexEntries });
        }
        Console.WriteLine(JsonSerializer.Serialize(new { benchmark = "disk-journal-append-and-replay",
            runtime = Environment.Version.ToString(), os = Environment.OSVersion.ToString(), samples,
            scope = "local presentation log only; NOT game FPS or full ERB compatibility" }));
    }
}
finally { Directory.Delete(root, recursive: true); }
