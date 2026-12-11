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

// Explicit test scene: same production player, bridge, interpreter and renderer.
public partial class NextScenario : NextPlayer
{
    private int _step;
    private int _cycles;
    private long _lastSequence;
    private Guid _identity;
    private InputCommand _oldCommand;
    private readonly Stopwatch _time = Stopwatch.StartNew();
    private readonly List<object> _events = new();
    private bool _completed;
    private bool _failed;
    private double _nextDiagnostic = 5;

    public override void _Process(double delta)
    {
        try
        {
            base._Process(delta);
            if (_time.Elapsed.TotalSeconds >= _nextDiagnostic)
            {
                _nextDiagnostic += 10;
                var console = MinorShift.Emuera.GlobalStatic.Console;
                GD.Print("NEXT_DIAGNOSTIC " + JsonSerializer.Serialize(new {
                    elapsed = _time.Elapsed.TotalSeconds, step = _step, cycles = _cycles,
                    worker = EmueraThread.instance.IsSessionActive,
                    session = Session?.Id, stopping = IsStopping,
                    terminal = Session?.Termination, frame = LastFrame?.Sequence,
                    consolePresent = console is not null,
                    waiting = console?.IsWaitingInput, request = console?.NextRequestId,
                    rows = console?.NextRows().TakeLast(12).Select(x => x.Text).ToArray()
                }));
            }
            if (!_failed && _time.Elapsed.TotalSeconds > 60)
                throw new TimeoutException("Real legacy scenario timed out at step " + _step);
        }
        catch (Exception error) { Fail(error); }
    }

    protected override void OnRuntimeFrame(RuntimeFrame frame)
    {
        if (_completed || _failed || IsStopping) return;
        if (_identity != frame.SessionId)
        {
            if (_identity != Guid.Empty)
                Check(_oldCommand is not null && LegacyBridge.Submit(_oldCommand) == SubmitResult.Stale,
                    "Old-session command must not reach restarted VM");
            _identity = frame.SessionId; _lastSequence = 0;
        }
        Check(frame.Sequence > _lastSequence, "Frame order"); _lastSequence = frame.Sequence;
        if (frame.Prompt is null) return;
        string text = string.Join("\n", frame.Rows.Select(x => x.Text));
        _events.Add(new { cycle = _cycles, step = _step, sequence = frame.Sequence,
            kind = frame.Prompt.Kind, lines = frame.Rows.Length, function = frame.Source?.Function });
        GD.Print($"NEXT_STEP cycle={_cycles} step={_step} request={frame.Prompt.Ticket.RequestId}");
        switch (_step)
        {
            case 0:
                Check(text.Contains("NEXT_READY"), "Real SYSTEM_TITLE output missing: " + text);
                Send(frame, "1", duplicate: true); _step++; break;
            case 1:
                Check(text.Contains("NUMBER_INPUT"), "Number input not reached: " + text);
                Send(frame, "7"); _step++; break;
            case 2:
                Check(text.Contains("SUM=12") && text.Contains("TEXT_INPUT"), "Numeric state changed incorrectly: " + text);
                Send(frame, "中文-hello"); _step++; break;
            case 3:
                Check(text.Contains("TEXT=中文-hello"), "String/Unicode mismatch: " + text);
                Check(text.Contains("GLOBAL=42"), "Legacy global save round trip failed: " + text);
                Check(text.Contains("HTML_COMPAT"), "Legacy HTML path not executed: " + text);
                Send(frame, "2"); _step++; break;
            case 4:
                Check(text.Contains("NEXT_DONE"), "Scenario incomplete: " + text);
                _oldCommand = Session.CreateCommand(frame.Prompt.Ticket, "1");
                _cycles++;
                if (_cycles < 3) { _step = 0; StopGame(restart: true); }
                else { _completed = true; StopGame(); }
                break;
        }
    }

    private void Send(RuntimeFrame frame, string value, bool duplicate = false)
    {
        var command = Session.CreateCommand(frame.Prompt.Ticket, value);
        Check(LegacyBridge.Submit(command) == SubmitResult.Queued, "Input was not queued");
        if (duplicate) Check(LegacyBridge.Submit(command) != SubmitResult.Queued, "Duplicate input accepted");
    }

    protected override void OnSessionStopped()
    {
        if (_failed) { GetTree().Quit(1); return; }
        if (!_completed) return;
        var report = new { result = "passed", scope = "real-legacy-synthetic-runtime", cycles = _cycles,
            elapsedMs = _time.Elapsed.TotalMilliseconds, managedBytes = GC.GetTotalMemory(false),
            events = _events, uncovered = new[] { "real EraTW corpus execution", "full game save interchange", "pixel rendering", "Android" } };
        string output = Argument("--next-report=") ?? "next-scenario.json";
        File.WriteAllText(output, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
        GD.Print("NEXT_SCENARIO_PASSED " + JsonSerializer.Serialize(report));
        GetTree().Quit(0);
    }

    private void Fail(Exception error)
    {
        if (_failed) return;
        _failed = true;
        GD.PrintErr("NEXT_SCENARIO_FAILED " + error);
        StopGame();
    }
    private static void Check(bool value, string message)
    { if (!value) throw new InvalidOperationException(message); }
}
