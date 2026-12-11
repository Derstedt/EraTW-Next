using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using EraTW.Next.GEmuera;
using EraTW.Next.Player;
using EraTW.Next.Runtime;
using Godot;

namespace EraTW.Next.Tests;

public partial class NextStress : NextPlayer
{
    private int _mode;
    private bool _submitted;
    private bool _failed;
    private int _peakQueue;
    private readonly Stopwatch _total = Stopwatch.StartNew();
    private readonly Stopwatch _stage = new();
    private readonly Stopwatch _stop = new();
    private readonly List<object> _results = new();

    public override void _Process(double delta)
    {
        try
        {
            base._Process(delta);
            if (_failed || !_submitted || IsStopping) return;
            if (_mode == 0 && _stage.ElapsedMilliseconds >= 250)
            {
                Check(Session.CurrentPrompt is null, "CPU test never entered actual ERB execution");
                _stop.Restart(); StopGame();
            }
            if (_mode == 1)
            {
                _peakQueue = Math.Max(_peakQueue, Session.Frames.Count);
                Check(_peakQueue <= 8, "Output channel exceeded its capacity");
                if (_peakQueue == 8)
                {
                    _stop.Restart(); StopGame(); Host.SetProcess(true);
                }
                else if (_stage.Elapsed.TotalSeconds > 10)
                    throw new TimeoutException("Real output producer did not fill the paused presentation queue");
            }
            if (_total.Elapsed.TotalSeconds > 45) throw new TimeoutException("Stress test timed out");
        }
        catch (Exception error) { Fail(error); }
    }

    protected override void OnRuntimeFrame(RuntimeFrame frame)
    {
        try
        {
            if (_failed || _submitted || frame.Prompt is null) return;
            Check(frame.Rows.Any(x => x.Text.Contains("STRESS_READY")), "Stress fixture not loaded");
            var command = Session.CreateCommand(frame.Prompt.Ticket, _mode == 0 ? "1" : "2");
            Check(LegacyBridge.Submit(command) == SubmitResult.Queued, "Stress input failed");
            _submitted = true; _stage.Restart();
            // Stop only the transport consumer, not the legacy renderer/resource pump.
            if (_mode == 1) Host.SetProcess(false);
        }
        catch (Exception error) { Fail(error); }
    }

    protected override void OnSessionStopped()
    {
        try
        {
            if (_failed) { GetTree().Quit(1); return; }
            Check(_stop.Elapsed.TotalSeconds < 5, "Cooperative stop exceeded 5 seconds");
            Check(!EmueraThread.instance.IsSessionActive, "Old worker survived cleanup");
            Check(Session?.Termination?.Error is null, "Stop was misreported as an engine fault");
            _results.Add(new { mode = _mode == 0 ? "busy-erb" : "full-output-queue",
                stopMs = _stop.Elapsed.TotalMilliseconds, peakQueuedFrames = _peakQueue,
                managedBytes = GC.GetTotalMemory(false) });
            if (_mode++ == 0)
            {
                _submitted = false;
                StartGame(Argument("--next-game="), "snake");
                return;
            }
            var report = new { result = "passed", scope = "real-legacy-cooperative-stop", cases = _results };
            File.WriteAllText(Argument("--next-report="), JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            GD.Print("NEXT_STRESS_PASSED " + JsonSerializer.Serialize(report));
            GetTree().Quit(0);
        }
        catch (Exception error) { Fail(error); }
    }
    private void Fail(Exception error)
    {
        if (_failed) return;
        _failed = true; GD.PrintErr("NEXT_STRESS_FAILED " + error);
        Host.SetProcess(true); StopGame();
    }
    private static void Check(bool value, string message)
    { if (!value) throw new InvalidOperationException(message); }
}
