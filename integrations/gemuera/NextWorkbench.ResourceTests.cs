#nullable enable
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private static void ReportResource(string kind, string report)
    {
        GD.Print(kind + ":PASS " + report);
        string output = System.Environment.GetEnvironmentVariable("ERATW_RESOURCE_REPORT") ?? "";
        if (output.Length > 0)
            File.AppendAllText(output, "{\"kind\":" + JsonSerializer.Serialize(kind) + ",\"data\":" + report + "}\n");
    }

    private async Task<NativeFrame> TestNativeResourceLoopAsync(NativeFrame frame)
    {
        if (_backdropProfile is null) return frame;
        frame = await Act(frame, "88", "NEXT_RESOURCE_B");
        await AssertBackdropAsync(frame, new Color("#245ca0"));
        var blue = _localBackdrop.Texture;
        frame = await Act(frame, "", "NEXT_RESOURCE_A");
        await AssertBackdropAsync(frame, new Color("#c0382c"));
        var red = _localBackdrop.Texture;
        var until = Stopwatch.StartNew();
        while (!_backdropWorkingSet.Idle && until.Elapsed.TotalSeconds < 10)
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        AssertNative(_backdropWorkingSet.Idle && ReferenceEquals(red, _localBackdrop.Texture) &&
            NextBridge.Latest?.RequestId == frame.RequestId && NextBridge.Latest?.Receipt == frame.Receipt,
            "Prediction displayed the destination or advanced the real wait.");
        long uploads = _backdropWorkingSet.Uploads;
        frame = await Act(frame, "", "NEXT_RESOURCE_B_AGAIN");
        await AssertBackdropAsync(frame, new Color("#245ca0"));
        AssertNative(ReferenceEquals(blue, _localBackdrop.Texture) && _backdropWorkingSet.Uploads == uploads,
            "Real native return uploaded an unchanged scene again.");
        frame = await Act(frame, "", "NEXT_RESOURCE_LOOP_DONE");
        await AssertBackdropAsync(frame, new Color("#c0382c"));
        // Exercise a same-process native LOAD; the session may stay unchanged.
        frame = await Act(frame, "30", "NEXT_SAVED:");
        long epoch = frame.ContentEpoch;
        frame = await Act(frame, "10", "NEXT_STATE:10:");
        await AssertBackdropAsync(frame, new Color("#245ca0"));
        frame = await Act(frame, "40", "NEXT_LOADED:0:");
        await AssertBackdropAsync(frame, new Color("#c0382c"));
        AssertNative(frame.ContentEpoch > epoch &&
            _backdropPrediction.Observe(frame.SessionId, "0", frame.ContentEpoch) is null,
            "Native LOAD retained predictions from the discarded future.");
        ReportResource("ERATW_RESOURCE_NATIVE", JsonSerializer.Serialize(new {
            nativeLoadClearedPrediction = true, naturalErb = true, predictionDidNotAdvance = true, hotReturn = true,
            metrics = _backdropWorkingSet.Stats, physicalGpuVerified = false
        }));
        return await TestNativeBackdropAliasAsync(frame);
    }

    private async Task<NativeFrame> TestNativeBackdropAliasAsync(NativeFrame frame)
    {
        var scenes = _backdropProfile!.Scenes;
        string originalB = scenes["10"];
        scenes["10"] = scenes["0"];
        var texture = _localBackdrop.Texture;
        long uploads = _backdropWorkingSet.Uploads, hotHits = _backdropWorkingSet.HotHits;
        try
        {
            var there = await Act(frame, "88", "NEXT_RESOURCE_B");
            await WaitForPresentationAsync(there);
            var timer = Stopwatch.StartNew();
            do
            {
                AssertNative(ReferenceEquals(_localBackdrop.Texture, texture) && !_fallbackBackdrop.Visible &&
                    liveSameWait(there), "W1_SHARED_BACKDROP: a different scene key flashed fallback for the same PNG.");
                if (_backdropWorkingSet.HotHits > hotHits) break;
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            } while (timer.Elapsed.TotalSeconds < 4);
            AssertNative(_backdropWorkingSet.HotHits > hotHits && _backdropWorkingSet.Uploads == uploads,
                "Same backdrop was not revalidated or uploaded unnecessarily.");
            frame = await Act(there, "", "NEXT_RESOURCE_A");
            frame = await Act(frame, "", "NEXT_RESOURCE_B_AGAIN");
            frame = await Act(frame, "", "NEXT_RESOURCE_LOOP_DONE");
            await AssertBackdropAsync(frame, new Color("#c0382c"));
            GD.Print("ERATW_SHARED_BACKDROP:PASS sameFile=true noFallback=true sourceRechecked=true sameWait=true");
            return frame;
        }
        finally { scenes["10"] = originalB; }

        bool liveSameWait(NativeFrame f) => NextBridge.Latest is { } live && live.SessionId == f.SessionId &&
            live.RequestId == f.RequestId && live.Receipt == f.Receipt;
    }

    private async Task TestResourceWorkingSetAsync(NativeFrame frame)
    {
        string directory = Path.Combine(Path.GetTempPath(), "eratw-working-set-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        var cache = new BackdropWorkingSet();
        var tiny = new BackdropWorkingSet(0, 0);
        var pumps = new List<double>();
        var oldMain = new List<double>();
        var elapsed = Stopwatch.StartNew();
        try
        {
            string a = Path.Combine(directory, "a.png"), b = Path.Combine(directory, "b.png");
            // Original deterministic pixels. No private art or upstream font is written.
            const int width = 1024, height = 512;
            byte[] raw = new byte[width * height * 4];
            for (int i = 0; i < raw.Length; i += 4)
            {
                int pixel = i / 4;
                raw[i] = (byte)(pixel * 17); raw[i + 1] = (byte)(pixel / width);
                raw[i + 2] = (byte)(pixel * 13 + pixel / width); raw[i + 3] = 255;
            }
            using (var image = Image.CreateFromData(width, height, false, Image.Format.Rgba8, raw))
                AssertNative(image.SavePng(a) == Error.Ok, "Cannot write original working-set fixture.");
            File.Copy(a, b);

            async Task<ImageTexture?> Demand(BackdropWorkingSet target, long generation, string path)
            {
                ImageTexture? result = null;
                bool done = false;
                target.ReleaseCurrent();
                target.Request(new(generation, path));
                var deadline = Stopwatch.StartNew();
                while (!done && deadline.Elapsed.TotalSeconds < 10)
                {
                    long start = Stopwatch.GetTimestamp();
                    target.Pump(prepared => {
                        if (prepared.Generation != generation) return;
                        result = target.Texture(prepared); done = true;
                    });
                    pumps.Add(Stopwatch.GetElapsedTime(start).TotalMilliseconds);
                    if (!done) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                }
                AssertNative(done, "Resource demand did not complete.");
                return result;
            }
            async Task Drain(BackdropWorkingSet target)
            {
                var deadline = Stopwatch.StartNew();
                while (!target.Idle && deadline.Elapsed.TotalSeconds < 10)
                {
                    target.Pump(_ => throw new InvalidOperationException("Prediction attempted to publish a scene."));
                    await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                }
                AssertNative(target.Idle, "Prediction did not drain.");
            }

            // Baseline is the old scene-thread segment: PNG decode + texture upload.
            // File reads were already asynchronous before this patch and are excluded here.
            // Record dummy/headless separately; these timings are not physical GPU performance.
            for (int i = 0; i < 8; i++)
            {
                byte[] bytes = BackdropWorkingSet.ReadFile(a, BackdropWorkingSet.MaxFileBytes);
                long start = Stopwatch.GetTimestamp();
                using var image = new Image();
                AssertNative(image.LoadPngFromBuffer(bytes) == Error.Ok, "Original baseline PNG failed.");
                using var texture = ImageTexture.CreateFromImage(image);
                oldMain.Add(Stopwatch.GetElapsedTime(start).TotalMilliseconds);
            }
            var first = await Demand(cache, 1, a);
            AssertNative(first is not null, "Cold demand did not produce a texture.");
            for (int i = 0; i < 8; i++)
            {
                var next = await Demand(cache, i + 2, i % 2 == 0 ? b : a);
                AssertNative(ReferenceEquals(first, next), "Identical source bytes caused another texture upload.");
            }
            AssertNative(cache.Decodes == 1 && cache.Uploads == 1 && cache.HotHits == 8,
                "Hot return repeated PNG decode/upload.");
            using (var actual = first!.GetImage())
                AssertNative(actual.GetData().SequenceEqual(raw), "Background pixels changed.");

            // Same pathname and same timestamp are NOT content identity.
            var timestamp = File.GetLastWriteTimeUtc(a);
            raw[0] ^= 63;
            using (var image = Image.CreateFromData(width, height, false, Image.Format.Rgba8, raw))
                AssertNative(image.SavePng(a) == Error.Ok, "Cannot replace fixture pixels.");
            File.SetLastWriteTimeUtc(a, timestamp);
            var changed = await Demand(cache, 20, a);
            AssertNative(changed is not null && !ReferenceEquals(changed, first) &&
                cache.Decodes == 2 && cache.Uploads == 2, "Same-name replacement reused stale image.");
            using (var actual = changed!.GetImage())
                AssertNative(actual.GetData().SequenceEqual(raw), "Replacement was not displayed exactly.");
            File.Delete(a);
            AssertNative(await Demand(cache, 21, a) is null, "Missing source reused a hot image.");
            File.WriteAllBytes(a, new byte[] { 1, 2, 3, 4 });
            AssertNative(await Demand(cache, 22, a) is null, "Invalid PNG header reused a hot image.");

            // Warm prediction never uploads. A later real demand re-reads and reuses the decoded image.
            var warm = new BackdropWorkingSet();
            try
            {
                warm.Prefetch(22, b);
                await Drain(warm);
                AssertNative(warm.Decodes == 1 && warm.Uploads == 0, "Prefetch rendered a destination.");
                AssertNative(await Demand(warm, 23, b) is not null && warm.WarmHits == 1 && warm.Uploads == 1,
                    "Demand did not adopt the reverified warm image.");
                var prediction = new BackdropPrediction();
                Guid session = Guid.NewGuid();
                AssertNative(prediction.Observe(session, "A") is null &&
                    prediction.Observe(session, "B") is null &&
                    prediction.Observe(session, "A") == "B" &&
                    prediction.Observe(session, "A", 1) is null && prediction.Observe(Guid.NewGuid(), "A") is null,
                    "Prediction guessed an unseen transition or crossed sessions.");
            }
            finally { await warm.StopAsync(); }

            var bounded = new BackdropWorkingSet(raw.Length, raw.Length);
            try
            {
                string c = Path.Combine(directory, "c.png");
                using (var image = Image.CreateFromData(width, height, false, Image.Format.Rgba8, raw))
                    AssertNative(image.SavePng(c) == Error.Ok, "Cannot write eviction fixture.");
                await Demand(bounded, 30, b);
                bounded.Prefetch(30, c); await Drain(bounded);
                AssertNative(bounded.WarmBytes <= raw.Length && bounded.TextureBytes <= raw.Length,
                    "Prediction exceeded retained payload budgets.");
                long decodes = bounded.Decodes;
                await Demand(bounded, 31, b);
                AssertNative(bounded.Decodes == decodes && bounded.HotHits == 1,
                    "Prediction evicted the useful demanded image.");
                await Demand(bounded, 32, c);
                await Demand(bounded, 33, b);
                AssertNative(bounded.Uploads == 3 && bounded.Decodes == decodes + 2 &&
                    bounded.WarmBytes == raw.Length && bounded.TextureBytes == raw.Length,
                    "LRU eviction failed or used an uncounted cache.");
            }
            finally { await bounded.StopAsync(); }

            // Zero retained budgets do not reject a valid demand or retain evicted data.
            AssertNative(await Demand(tiny, 24, b) is not null && tiny.WarmBytes == 0 && tiny.TextureBytes == 0,
                "Cache budget removed demand functionality.");
            AssertNative(await Demand(tiny, 25, b) is not null && tiny.Decodes == 2,
                "Uncached demand did not reload correctly.");
            using var cancel = new CancellationTokenSource();
            cancel.Cancel();
            using (var cancelled = await Task.Run(() => tiny.Read(new(26, b), new(), cancel.Token)))
                AssertNative(cancelled.Generation == long.MinValue && cancelled.Image is null,
                    "Cancelled read escaped the generation guard.");
            tiny.ReleaseCurrent();
            tiny.Prefetch(27, b);
            tiny.Request(new(28, b));
            bool newest = false;
            while (!tiny.Idle)
            {
                tiny.Pump(result => {
                    AssertNative(result.Generation == 28 && !result.Prediction, "Old prediction reached presentation.");
                    newest = tiny.Texture(result) is not null;
                });
                if (!tiny.Idle) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            }
            AssertNative(newest, "Demand did not supersede a queued prediction.");
            tiny.Prefetch(29, b);
            tiny.Pump(_ => throw new InvalidOperationException("Unexpected demand."));
            await tiny.StopAsync();
            AssertNative(tiny.Idle && tiny.WarmBytes == 0 && tiny.TextureBytes == 0,
                "Shutdown left resource work or retained payloads.");

            AssertNative(NextBridge.Latest?.SessionId == frame.SessionId &&
                NextBridge.Latest?.RequestId == frame.RequestId && NextBridge.Latest?.Receipt == frame.Receipt,
                "Resource prediction changed native input or settlement.");
            string report = JsonSerializer.Serialize(new {
                coldHot = cache.Stats, sourceReplacement = true, predictionCpuOnly = true,
                cancelled = true, bounded = true, sameVM = true, pixelsExact = true,
                baselineMainMs = oldMain, pumpMainMs = pumps, elapsedMs = elapsed.Elapsed.TotalMilliseconds,
                display = DisplayServer.GetName(), adapter = RenderingServer.GetVideoAdapterName(),
                physicalGpuVerified = false
            });
            ReportResource("ERATW_RESOURCE_WORKING_SET", report);
        }
        finally
        {
            await cache.StopAsync();
            await tiny.StopAsync();
            Directory.Delete(directory, true);
        }
    }
}
