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

// Both modes execute the same production ERB VM. Reference mode disables the
// enhancement channel and uses the legacy input path, not a replacement parser.
public partial class NextScenario : NextPlayer
{
    private int _step;
    private int _cycles;
    private long _lastSequence;
    private long _referenceRequest = -1;
    private Guid _identity;
    private InputCommand _oldCommand;
    private InputCommand _invalidCommand;
    private readonly Stopwatch _time = Stopwatch.StartNew();
    private readonly List<object> _events = new();
    private readonly List<string[]> _markers = new();
    private bool _completed;
    private bool _failed;
    private bool Reference => Argument("--next-reference=") == "true";
    protected override bool BridgeEnabled => !Reference;

    public override void _Ready()
    {
        base._Ready();
        // Regression: cancel before deferred startup creates its worker, then retry.
        StopGame(restart: true);
    }

    public override void _Process(double delta)
    {
        try
        {
            base._Process(delta);
            if (Reference && !IsStopping && !_completed && !_failed)
            {
                var console = MinorShift.Emuera.GlobalStatic.Console;
                if (console?.IsWaitingInput == true && console.NextRequestId != _referenceRequest)
                {
                    _referenceRequest = console.NextRequestId;
                    Accept(new RuntimeFrame(Guid.Empty, _referenceRequest + 1, console.NextRows(),
                        console.NextPrompt(Guid.Empty), console.NextSource(), null));
                }
            }
            if (!_failed && _time.Elapsed.TotalSeconds > 60)
                throw new TimeoutException($"Scenario timeout: step={_step}, cycles={_cycles}, stopping={IsStopping}, worker={EmueraThread.instance.IsSessionActive}");
        }
        catch (Exception error) { Fail(error); }
    }

    protected override void OnRuntimeFrame(RuntimeFrame frame)
    {
        try { Accept(frame); }
        catch (Exception error) { Fail(error); }
    }

    private void Accept(RuntimeFrame frame)
    {
        if (_completed || _failed || IsStopping) return;
        if (!Reference)
        {
            if (_identity != frame.SessionId)
            {
                if (_identity != Guid.Empty)
                    Check(_oldCommand is not null && LegacyBridge.Submit(_oldCommand) == SubmitResult.Stale,
                        "Old-session command must not reach restarted VM");
                _identity = frame.SessionId; _lastSequence = 0;
            }
            Check(frame.Sequence > _lastSequence, "Frame order"); _lastSequence = frame.Sequence;
        }
        if (frame.Prompt is null) return;
        string text = string.Join("\n", frame.Rows.Select(x => x.Text));
        _events.Add(new { cycle = _cycles, step = _step, sequence = frame.Sequence,
            kind = frame.Prompt.Kind, lines = frame.Rows.Length, function = frame.Source?.Function });
        GD.Print($"NEXT_STEP reference={Reference} cycle={_cycles} step={_step} request={frame.Prompt.Ticket.RequestId}");
        switch (_step)
        {
            case 0:
                Check(text.Contains("NEXT_READY") && text.Contains("UNICODE=早安，幻想乡。"), "Title/UTF-8 literal mismatch: " + text);
                Send(frame, "1", duplicate: true); _step++; break;
            case 1:
                Check(text.Contains("NUMBER_INPUT"), "Number input not reached: " + text);
                if (!Reference && _invalidCommand is null)
                {
                    _invalidCommand = Send(frame, "not-a-number");
                    return;
                }
                if (!Reference)
                {
                    Check(frame.Prompt.Ticket == _invalidCommand.Ticket, "Invalid numeric input advanced the VM");
                    Check(LegacyBridge.Submit(_invalidCommand) != SubmitResult.Queued, "Rejected command replayed");
                }
                Send(frame, "7"); _step++; break;
            case 2:
                Check(text.Contains("SUM=12") && text.Contains("TEXT_INPUT"), "Numeric state mismatch: " + text);
                Send(frame, "中文-hello"); _step++; break;
            case 3:
                Check(text.Contains("TEXT=中文-hello"), "String input mismatch: " + text);
                Check(text.Contains("GLOBAL=42"), "Legacy global save round trip failed: " + text);
                Check(text.Contains("DYNAMIC=6,FLAG=1"), "Dynamic call/loop/session reset mismatch: " + text);
                Check(text.Contains("HTML_COMPAT"), "Legacy HTML path not executed: " + text);
                Send(frame, "2"); _step++; break;
            case 4:
                Check(text.Contains("NEXT_DONE"), "Scenario incomplete: " + text);
                _markers.Add(frame.Rows.Select(x => x.Text.Trim()).Where(x =>
                    new[] { "UNICODE=", "SUM=", "TEXT=", "GLOBAL=", "DYNAMIC=", "HTML_COMPAT", "NEXT_DONE" }
                        .Any(prefix => x.StartsWith(prefix, StringComparison.Ordinal))).ToArray());
                if (!Reference) _oldCommand = Session.CreateCommand(frame.Prompt.Ticket, "1");
                _cycles++;
                if (!Reference && _cycles < 3)
                {
                    _step = 0; _invalidCommand = null; StopGame(restart: true);
                }
                else { _completed = true; StopGame(); }
                break;
        }
    }

    private InputCommand Send(RuntimeFrame frame, string value, bool duplicate = false)
    {
        if (Reference) { EmueraThread.instance.Input(value, true); return null; }
        var command = Session.CreateCommand(frame.Prompt.Ticket, value);
        Check(LegacyBridge.Submit(command) == SubmitResult.Queued, "Input was not queued");
        if (duplicate) Check(LegacyBridge.Submit(command) != SubmitResult.Queued, "Duplicate input accepted");
        return command;
    }

    protected override void OnSessionStopped()
    {
        if (_failed) { GetTree().Quit(1); return; }
        if (!_completed) return;
        var report = new { result = "passed", scope = "real-legacy-synthetic-runtime", reference = Reference,
            cycles = _cycles, elapsedMs = _time.Elapsed.TotalMilliseconds, managedBytes = GC.GetTotalMemory(false),
            events = _events, markers = _markers,
            uncovered = new[] { "full EraTW playthrough", "full game save interchange", "pixel rendering", "Android" } };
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
