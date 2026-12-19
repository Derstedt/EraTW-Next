#nullable enable
using System;
using System.Collections.Immutable;
using System.Globalization;
using System.Linq;
using EraTW.Next.GEmuera;

namespace MinorShift.Emuera.GameView;

internal sealed partial class EmueraConsole
{
    internal (long RequestId, string State) NextIdentity() =>
        (IsWaitInputState && inputReq is not null ? inputReq.ID : -1, state.ToString());

    internal bool NextAccepts(long request) =>
        IsWaitInputState && inputReq is not null && inputReq.ID == request;

    // Called on the VM owner. The saved interval is relative, never the old
    // process deadline. An expired or superseded timer cannot yield a checkpoint.
    internal GameProc.NativeWaitRequest? NextCaptureCheckpointWait(uint now)
    {
        var request = inputReq;
        if (!IsWaitInputState || request is null) return null;
        var saved = GameProc.NativeWaitRequest.Capture(request);
        if (request.Timelimit <= 0 || need_settimer) return saved;
        if (isTimeout || wait_timeout || timerID != request.ID || timer is not { Enabled: true }) return null;
        long remaining = timer_endTime - timer_startTime - unchecked(now - (uint)timer_startTime);
        return remaining > 0 ? saved with { Timelimit = remaining } : null;
    }

    // Only during VM-owner commit, after restoring the display and retiring the
    // old mailbox. WaitInput would consume a pending SEQUENCEINPUT and redraw.
    internal void NextInstallCheckpointWait(GameProc.InputRequest restored)
    {
        if (timer is not null) stopTimer();
        timerID = -1;
        isTimeout = wait_timeout = false;
        inputReq = restored;
        state = restored.NoFocus ? ConsoleState.WaitInputNoFocus : ConsoleState.WaitInput;
        need_settimer = restored.Timelimit > 0;
    }

    // Hooks capture values only. Journal append cannot call Godot or wait for a
    // consumer, including when deleteLine is nested under addDisplayLine's lock.
    private void NextRecord(string kind, string text = "", int count = 0)
    {
        if (!NextBridge.IsRecording) return;
        // Boot-time clear happens before Process.State exists. Preserve that
        // display event without a script location. Main-thread cleanup must not
        // inspect a moving VM program counter either.
        var code = NextBridge.IsOwnerThread ? GlobalStatic.Process?.State?.CurrentLine : null;
        NextBridge.Record(kind, text, count, new NativeSource(
            code?.Position?.Filename ?? "", code?.Position?.LineNo ?? 0,
            code?.ParentLabelLine?.LabelName ?? ""));
    }

    private void NextRecordLine(ConsoleDisplayLine line)
    {
        if (NextBridge.IsRecording)
        {
            string text = LineText(line);
            NextRecord("append", text);
            NativeRegion.Printed(text);
        }
    }

    private static string LineText(ConsoleDisplayLine line) =>
        string.Concat(line.Buttons.SelectMany(b => b.StrArray).Select(p => p.Str ?? ""));

    internal NativeFrame NextCapture(Guid session, long revision)
    {
        var identity = NextIdentity();
        var lines = GetDisplayLinesSnapshotForuEmuera();
        var text = ImmutableArray.CreateBuilder<string>();
        var choices = ImmutableArray.CreateBuilder<NativeChoice>();
        bool legacy = InputType == GameProc.InputType.PrimitiveMouseKey;
        foreach (var line in lines)
        {
            if (line?.Buttons is null) continue;
            text.Add(LineText(line));
            foreach (var button in line.Buttons)
            {
                if (button.StrArray.Any(p => p is not ConsoleStyledString)) legacy = true;
                if (identity.RequestId < 0 || InputType is GameProc.InputType.EnterKey or GameProc.InputType.AnyKey ||
                    !button.IsButton || button.Generation != LastButtonGeneration) continue;
                string value = button.IsInteger
                    ? button.Input.ToString(CultureInfo.InvariantCulture) : button.Inputs;
                choices.Add(new NativeChoice(string.Concat(button.StrArray.Select(p => p.Str ?? "")), value) { Source = button.NextOrigin });
            }
        }
        var process = GlobalStatic.Process?.State;
        var code = process?.CurrentLine;
        return new NativeFrame(session, revision, identity.RequestId, InputType.ToString(),
            inputReq?.Timelimit ?? -1, identity.State, text.ToImmutable(), choices.ToImmutable(),
            legacy, code?.Position?.Filename ?? "", code?.Position?.LineNo ?? 0,
            code?.ParentLabelLine?.LabelName ?? "",
            Error: identity.State == "Error" ? string.Join("\n", text.TakeLast(20)) : null,
            World: NativeObservation.Capture())
        {
            ButtonGeneration = LastButtonGeneration,
            AtBuiltInTitle = process?.SystemState == GameProc.SystemStateCode.Openning &&
                identity.RequestId >= 0 && InputType == GameProc.InputType.IntValue,
            WaitCallPath = identity.RequestId >= 0 && NativeCallTrace.Enabled ? process?.CaptureNextWaitCallPath() : null
        };
    }
}
