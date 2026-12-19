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
    if (args.Any(arg => arg.StartsWith("--only=", StringComparison.Ordinal)) &&
        !args.Contains("--only=" + name, StringComparer.Ordinal)) return;
    action(); passed++; Console.WriteLine("PASS " + name);
}
PresentationJournal New() => new(Path.Combine(root, Guid.NewGuid() + ".etnlog"), Guid.NewGuid());
try
{
    NativeFrame ChoiceFrame() => new(Guid.NewGuid(), 1, 2, "IntValue", 80, "WaitInput",
        ["Choose a path"], [new NativeChoice("East", "10")], false, "MAP.ERB", 8, "MAP");
    Test("observed_status_never_carries_unavailable_or_terminal_values", () =>
    {
        var f = ChoiceFrame() with { World = new NativeWorld(5, [
            new NativeWatchedValue("area", "A", [0], true, 42L, null),
            new NativeWatchedValue("room", "R", [0], false, 12L, "stale"),
            new NativeWatchedValue("target", "TARGET", [0], true, -1L, null),
            new NativeWatchedValue("private", "FLAG", [0], true, 123L, null)
        ]) };
        Check(NativeStatus.Describe(f) == "\u533a\u57df 42", "An unavailable, unset or private field leaked.");
        var read = JsonSerializer.Deserialize<NativeFrame>(JsonSerializer.Serialize(f))!;
        Check(NativeStatus.ReadNumber(read, "area") == 42 && NativeStatus.ReadNumber(read, "room") is null,
            "Journal roundtrip lost a numeric observation or promoted an unavailable value.");
        var withTarget = f with { World = new NativeWorld(null, [new("target", "TARGET", [0], true, 7L, null)]) };
        var target = JsonSerializer.Deserialize<NativeFrame>(JsonSerializer.Serialize(withTarget))!;
        Check(NativeStatus.ReadNumber(target, "target") == 7 &&
            NativeStatus.ReadNumber(target with { Error = "terminated" }, "target") is null, "Portrait target was not exact.");
        Check(NativeStatus.Describe(f with { Ended = true }) == "", "Ended status was displayed.");
        Check(NativeStatus.Describe(f with { World = null }) == "", "Missing world was displayed.");
    });
    Test("local_route_matches_only_exact_observed_native_option", () =>
    {
        var frame = ChoiceFrame() with { World = new NativeWorld(null, [
            new("area", "A", [0], true, 2L, null), new("room", "R", [0], true, 4L, null)
        ]) };
        var choice = frame.Choices[0];
        var route = new LocalRoute(2, 4, frame.SourceFile, frame.SourceLine, frame.FunctionName,
            choice.Value, choice.Label, 3, 4);
        string file = Path.Combine(root, "routes.json");
        File.WriteAllText(file, JsonSerializer.Serialize(new[] { route }));
        var routes = LocalRoutes.Load(file);
        Check(routes.Match(frame, choice) == route, "An exact native exit was not labelled.");
        var wrongArea = frame with { World = new NativeWorld(null, [
            new("area", "A", [0], true, 9L, null), new("room", "R", [0], true, 4L, null)
        ]) };
        Check(routes.Match(wrongArea, choice) is null, "Same room number elsewhere matched.");
        var reused = choice with { Label = "Inspect" };
        Check(routes.Match(frame with { Choices = [reused] }, reused) is null,
            "An input value reused by another branch inherited the destination.");
        Check(routes.Match(frame with { Choices = [choice, new NativeChoice("Other", choice.Value)] }, choice) is null,
            "An ambiguous native input was relabelled as a route.");
    });
    Test("native_save_restore_changes_identity_even_for_identical_visible_wait", () =>
    {
        var before = ChoiceFrame();
        before = before with { DecisionId = NativeDecision.Fingerprint(before) };
        var authority = new NativeInputAuthority();
        var permit = authority.Grant(before, before.DecisionId!, "player")!;
        Check(authority.Submit(before, permit.Id) is not null, "Old wait did not acquire its one permit.");
        var after = before with { LoadEpoch = 1, LastLoadedSlot = 2 };
        after = after with { DecisionId = NativeDecision.Fingerprint(after) };
        Check(!NativeDecision.KeepsChoicePage(before, after) &&
              !NativeDecision.Allows(after, before.DecisionId!, "10") &&
              !authority.BeginConsume(after, permit.Id, permit.Epoch),
            "A visually identical restored wait inherited pre-load permission.");
        Check(NativeDecision.Allows(after, after.DecisionId!, "10") &&
              NativeStatus.Describe(after).Contains("\u5df2\u8bfb\u6863 2"),
            "The restored native wait did not accept a fresh decision or report the native slot.");
    });
    Test("manual_checkpoint_keeps_the_last_successfully_displaced_version", () =>
    {
        string folder = Path.Combine(root, "manual-with-backup");
        var store = new WaitCheckpointStore(folder);
        var older = new CheckpointNode(Guid.NewGuid(), 1, "content-r1", "old");
        var later = older with { Ordinal = 2, Continuation = "later" };
        var newest = later with { Ordinal = 3, Continuation = "newest" };
        store.SaveManual(0, older, [1]);
        store.SaveManual(0, later, [2]);
        store.SaveManual(0, newest, [3]);
        store.SaveAutomatic(older, () => [1]);
        var reopened = new WaitCheckpointStore(folder);
        Check(reopened.Read(0, "content-r1").Node == newest &&
            reopened.ReadPreviousManual(0, "content-r1").Node == later,
            "Backup was not the immediately preceding successful manual state.");
        Throws<ArgumentException>(() => store.SaveManual(0, older, []));
        Check(reopened.ReadPreviousManual(0, "content-r1").Payload.SequenceEqual(new byte[] { 2 }) &&
            reopened.Read(null, "content-r1").Node == older,
            "A failed replacement or automatic save affected manual history.");
    });
    Test("wait_checkpoint_keeps_auto_and_manual_independent", () =>
    {
        string folder = Path.Combine(root, "checkpoint-slots");
        var store = new WaitCheckpointStore(folder);
        var first = new CheckpointNode(Guid.NewGuid(), 1, "content-r1", "first-choice");
        var second = first with { Ordinal = 2, Continuation = "second-choice" };
        Check(store.SaveAutomatic(first, () => [1]), "First waiting node was not saved.");
        Check(!store.SaveAutomatic(first, () => throw new Exception("Redraw captured again.")),
            "A redraw replaced the rolling save.");
        store.SaveManual(0, first, [1]);
        Check(store.SaveAutomatic(second, () => [2]), "A distinct node did not roll the automatic slot.");
        var reopened = new WaitCheckpointStore(folder);
        Check(reopened.Read(null, "content-r1").Node == second &&
            reopened.Read(null, "content-r1").Payload.SequenceEqual(new byte[] { 2 }) &&
            reopened.Read(0, "content-r1").Node == first, "Automatic save overwrote the free slot.");
        Throws<InvalidDataException>(() => reopened.Read(0, "content-r2"));
        Throws<IOException>(() => store.SaveAutomatic(second with { Ordinal = 3 },
            () => throw new IOException("VM snapshot failed.")));
        Check(reopened.Read(null, "content-r1").Node == second, "A failed capture erased the last valid save.");
    });
    Test("native_status_location_transition", () =>
    {
        NativeWorld Place(long area) => new(null, [
            new("area", "A", [0], true, area, null),
            new("room", "R", [0], true, 4L, null)
        ]);
        var wait = ChoiceFrame() with { World = Place(20) };
        var receipt = new NativeInputReceipt(wait.SessionId, 1, 0, "handled", wait.Revision)
        {
            Before = Place(10), After = wait.World, FollowingRequestId = wait.RequestId,
            Progress = "next-wait"
        };
        var observed = wait with { Receipt = receipt };
        Check(NativeStatus.Describe(observed).Contains("10/4 \u2192 20/4"),
            "A different area with the same room number was lost.");
        Check(!NativeStatus.Describe(observed with { Revision = wait.Revision + 1 }).Contains("\u2192"),
            "An old receipt leaked into a newer observation.");
        Check(!NativeStatus.Describe(observed with { Receipt = receipt with { Progress = "same-wait" } })
            .Contains("\u2192"), "An unfinished native wait was counted as movement.");
    });
    Test("choice_page_follows_decision_not_request", () =>
    {
        NativeFrame WithId(NativeFrame frame) => frame with { DecisionId = NativeDecision.Fingerprint(frame) };
        var first = WithId(ChoiceFrame());
        Check(NativeDecision.KeepsChoicePage(first, WithId(first with { RequestId = 100, Revision = 20 })),
            "Transport refresh forced page one.");
        Check(!NativeDecision.KeepsChoicePage(first, WithId(first with { Choices = [new NativeChoice("West", "20")] })),
            "Changed choices kept an old page.");
        Check(!NativeDecision.KeepsChoicePage(first, WithId(first with { SessionId = Guid.NewGuid() })),
            "New session inherited choice page.");
        Check(!NativeDecision.KeepsChoicePage(first, first with { Ended = true }), "Terminal frame kept a page.");
        Check(!NativeDecision.KeepsChoicePage(null, first), "First frame inherited choice page.");
    });
    Test("decision_refresh_excludes_transport_identity_only", () =>
    {
        var first = ChoiceFrame();
        Check(NativeDecision.Fingerprint(first) == NativeDecision.Fingerprint(first with { Revision = 9, RequestId = 20 }),
            "Transport-only refresh should preserve the choice guard.");
    });
    Test("decision_visible_and_world_changes_expire_intent", () =>
    {
        var first = ChoiceFrame();
        foreach (var changed in new[] {
            first with { Lines = ["Changed prompt"] },
            first with { Choices = [new NativeChoice("West", "10")] },
            first with { SourceLine = 9 },
            first with { FunctionName = "OTHER" },
            first with { InputType = "StrValue" },
            first with { SessionId = Guid.NewGuid() },
            first with { TimeoutMs = 50 },
            first with { World = new NativeWorld(1, [
                new NativeWatchedValue("location", "CFLAG", [0,300], true, 22L, null)]) },
        })
            Check(NativeDecision.Fingerprint(first) != NativeDecision.Fingerprint(changed), "Changed context reused guard.");
    });
    Test("decision_consumed_input_invalidates_identical_menu", () =>
    {
        var first = ChoiceFrame();
        foreach (string origin in new[] { "external", "native-ui" })
        {
            var consumed = first with { Receipt = new NativeInputReceipt(
                first.SessionId, first.RequestId, first.Revision, "handled", 3, origin) };
            Check(NativeDecision.Fingerprint(first) != NativeDecision.Fingerprint(consumed),
                "Same visible outcome allowed repeated effect.");
        }
    });
    Test("decision_selection_requires_advertised_live_button", () =>
    {
        var first = ChoiceFrame();
        first = first with { DecisionId = NativeDecision.Fingerprint(first) };
        Check(NativeDecision.Allows(first, first.DecisionId!, "10"), "Live choice rejected.");
        Check(!NativeDecision.Allows(first, first.DecisionId!, "11"), "Invented choice accepted.");
        Check(!NativeDecision.Allows(first, "old", "10"), "Old context accepted.");
        Check(!NativeDecision.Allows(first with { Ended = true }, first.DecisionId!, "10"), "Ended context accepted.");
        Check(!NativeDecision.Allows(first with { Error = "fault" }, first.DecisionId!, "10"), "Error context accepted.");
        Check(!NativeDecision.Allows(first with { InputType = "EnterKey" }, first.DecisionId!, "10"), "Enter gate became a menu.");
        Check(!NativeDecision.Allows(null, "", "10"), "Missing frame accepted.");
    });
    Test("native_authority_owner_redraw_and_exactly_once", () =>
    {
        var authority = new NativeInputAuthority();
        var frame = ChoiceFrame() with { DecisionId = "first" };
        Check(authority.PlayerMaySubmit(frame), "Default player was disabled.");
        Check(authority.Grant(frame, "first", "npc") is null, "NPC took player ownership.");
        var permit = authority.Grant(frame, "first", "player")!;
        Check(permit is not null && !authority.PlayerMaySubmit(frame), "Grant did not transfer ownership.");
        var refreshed = frame with { RequestId = 999, Revision = 999 };
        Check(authority.Grant(refreshed, "first", "player") == permit, "Redraw replaced a live permit.");
        Check(authority.Submit(refreshed, permit!.Id) is { Submitted: true }, "First submit rejected.");
        Check(authority.Submit(refreshed, permit.Id) is null && authority.Grant(refreshed, "first", "player") is null,
            "Redraw or duplicate grant unlocked a submitted intent.");
        Check(authority.BeginConsume(refreshed, permit.Id, permit.Epoch), "Owner consumption failed.");
        Check(!authority.BeginConsume(refreshed, permit.Id, permit.Epoch) && !authority.Revoke(frame.SessionId, permit.Id),
            "Started action was replayed or retroactively revoked.");
        authority.Observe(frame with { DecisionId = "following-wait" });
        Check(authority.PlayerMaySubmit(frame with { DecisionId = "following-wait" }), "Next native wait stayed locked.");
    });
    Test("native_authority_revoke_and_restart_do_not_revive_pending_input", () =>
    {
        var authority = new NativeInputAuthority();
        var frame = ChoiceFrame() with { DecisionId = "npc-wait", InputActor = new("npc", "npc", "7") };
        Check(!authority.PlayerMaySubmit(frame), "Player stole native NPC wait.");
        var permit = authority.Grant(frame, "npc-wait", "npc")!;
        authority.Submit(frame, permit.Id);
        Check(authority.Revoke(frame.SessionId, permit.Id), "Queued intent could not be revoked.");
        Check(!authority.BeginConsume(frame, permit.Id, permit.Epoch), "Queued revoked intent reached handler.");
        var second = authority.Grant(frame, "npc-wait", "npc")!;
        Check(second.Id != permit.Id && second.Epoch > permit.Epoch, "New explicit grant reused an old token.");
        authority.Submit(frame, second.Id);
        authority.Observe(frame with { SessionId = Guid.NewGuid() });
        Check(!authority.BeginConsume(frame, second.Id, second.Epoch), "Old session token revived.");
        authority.Reset();
        Check(!authority.BeginConsume(frame, second.Id, second.Epoch), "Restart revived a submitted token.");
    });
    Test("native_role_is_bound_to_actual_source_and_actor", () =>
    {
        string game = Path.Combine(root, "npc-game"); Directory.CreateDirectory(Path.Combine(game, "ERB"));
        string source = Path.Combine(game, "ERB", "NPC.ERB"); File.WriteAllText(source, "@NPC\nINPUT\n");
        string hash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(File.ReadAllBytes(source))).ToLowerInvariant();
        string profile = Path.Combine(root, "npc-points.json");
        File.WriteAllText(profile, JsonSerializer.Serialize(new[] { new { File = "ERB/NPC.ERB", Function = "NPC", Revision = hash, ActorKey = "npc" } }));
        NativeInputRoles.Configure(profile, game);
        var frame = ChoiceFrame() with { SourceFile = "NPC.ERB", FunctionName = "NPC", World = new(1, [
            new NativeWatchedValue("npc", "FLAG", [0], true, 7L, null)]) };
        frame = frame with { InputActor = NativeInputRoles.Capture(frame) };
        Check(frame.InputActor == new NativeInputActor("npc", "npc", "7") && NativeInputRoles.IsCurrent(frame), "Actual actor missing.");
        Check(NativeInputRoles.Capture(frame with { FunctionName = "OTHER" }).Kind == "player", "Other wait became NPC.");
        File.WriteAllText(source, "@NPC\nWAIT \n");
        Check(!NativeInputRoles.IsCurrent(frame), "Source replacement retained authority.");
        NativeInputRoles.Configure(null, game);
        Check(NativeInputRoles.Capture(frame).Kind == "player", "Optional profile could not be disabled.");
    });

    Test("local_backdrop_uses_observed_key_and_exact_export_bytes", () =>
    {
        byte[] png = Convert.FromBase64String("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+4/foAAAAASUVORK5CYII=");
        string name = "bg-" + Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(png)).ToLowerInvariant() + ".png";
        string export = Path.Combine(root, name);
        File.WriteAllBytes(export, png);
        string json = Path.Combine(root, "background-map.json");
        File.WriteAllText(json, JsonSerializer.Serialize(new { observation = "room", scenes = new Dictionary<string, string> { ["7"] = name } }));
        var profile = LocalBackdrop.Load(json);
        var atRoom = ChoiceFrame() with { World = new(null, [new("room", "ROOM", [0], true, 7L, null)]) };
        Check(profile.Select(atRoom) == name && profile.Read(name).SequenceEqual(png), "Export did not bind to the observed room.");
        Check(profile.Select(atRoom with { Ended = true }) is null && profile.Select(atRoom with { World = null }) is null,
            "A stale or unknown place displayed its backdrop.");
        File.WriteAllBytes(export, png.Concat(new byte[] { 0 }).ToArray());
        Throws<InvalidDataException>(() => profile.Read(name));
    });
    Test("legacy_paths_exact_case_and_missing_are_observable", () =>
    {
        string folder = Path.Combine(root, "Csv"); Directory.CreateDirectory(folder);
        string file = Path.Combine(folder, "Flag.csv"); File.WriteAllText(file, "1,neutral");
        Check(NativePaths.Resolve(file) == file, "Exact case path was changed.");
        Check(NativePaths.Resolve(Path.Combine(root, "csv", "FLAG.CSV")) == file ||
            OperatingSystem.IsWindows(), "Unique legacy file was not resolved.");
        Check(File.ReadAllText(NativePaths.Resolve(Path.Combine(root, "csv", "FLAG.CSV"))) == "1,neutral",
            "Resolution did not return the real file.");
        Check(Directory.Exists(NativePaths.Resolve(Path.Combine(root, "CSV"), true)), "Directory was not resolved.");
        string resolvedRoot = NativePaths.Resolve(Path.Combine(root, "csv") + Path.DirectorySeparatorChar, true);
        Check(Path.EndsInDirectorySeparator(resolvedRoot) && File.Exists(resolvedRoot + "Flag.csv"),
            "Resolving a directory lost the trailing separator used by legacy concatenation.");
        string missing = Path.Combine(root, "csv", "missing.csv");
        Check(NativePaths.Resolve(missing) == missing, "Missing reference silently redirected.");
        Check(NativePaths.Resolve(Path.Combine(file, "missing")) == Path.Combine(file, "missing"),
            "File treated as directory.");
    });
    Test("legacy_path_ambiguity_is_not_arbitrary_selection", () =>
    {
        // Case-sensitive hosts can represent the ambiguity; Windows aliases
        // cannot. The archive ambiguity is separately tested on both systems.
        string folder = Path.Combine(root, "ambiguous"); Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "Item.png"), "a");
        File.WriteAllText(Path.Combine(folder, "item.png"), "b");
        if (Directory.GetFiles(folder).Length == 2)
            Throws<IOException>(() => NativePaths.Resolve(Path.Combine(folder, "ITEM.png")));
        Check(NativePaths.Resolve(Path.Combine(folder, "Item.png")) == Path.Combine(folder, "Item.png"),
            "Exact match should remain usable.");
    });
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
    Test("kojo_metadata_preserves_history_and_old_display_cursor", () =>
    {
        using var log = New();
        var source = new KojoSource("ERB/ORIGINAL.ERB", 4, "SPEAK", 1, new string('A', 64));
        var trace = new KojoTrace("enter", 1, 1, 1, null, 2, source, 7, "COMMAND", 300,
            null, "unknown", "unknown");
        log.Append("append", "before");
        for (int i = 0; i < 130; i++) log.Append("kojo", kojo: trace);
        log.Append("append", "after");
        Check(log.ReadPage(1, 130).Count == 130 && log.ReadPage(1, 1)[0].Kojo == trace,
            "Ordered semantic evidence disappeared.");
        using var cursor = new PresentationCursor(log);
        var seen = new List<string>();
        var clock = Stopwatch.StartNew();
        while (cursor.Position < log.Count)
        {
            if (clock.Elapsed.TotalSeconds > 10) throw new TimeoutException("Metadata blocked display.");
            if (cursor.TryTake(out var entry)) seen.Add(entry.Text);
            else Thread.Sleep(1);
        }
        Check(seen.SequenceEqual(new[] { "before", "after" }) && cursor.Position == 132,
            "Diagnostic records changed old display semantics or sequence identity.");
        log.Append("kojo");
        Throws<InvalidOperationException>(() => {
            while (clock.Elapsed.TotalSeconds < 10) { cursor.TryTake(out _); Thread.Sleep(1); }
        });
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
