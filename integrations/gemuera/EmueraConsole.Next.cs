#nullable enable
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Globalization;
using System.Linq;
using System.Text;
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
    private void NextRecord(string kind, string text = "", int count = 0, ImmutableArray<KojoSpan>? spans = null,
        NativeLineShape? line = null, ImmutableArray<int>? menuBreaks = null)
    {
        if (!NextBridge.IsRecording) return;
        // Boot-time clear happens before Process.State exists. Preserve that
        // display event without a script location. Main-thread cleanup must not
        // inspect a moving VM program counter either.
        var code = NextBridge.IsOwnerThread ? GlobalStatic.Process?.State?.CurrentLine : null;
        NextBridge.Record(kind, text, count, new NativeSource(
            code?.Position?.Filename ?? "", code?.Position?.LineNo ?? 0,
            code?.ParentLabelLine?.LabelName ?? ""), kojo: NativeKojo.Mutation(kind), spans: spans, line: line, menuBreaks: menuBreaks);
    }

    private void NextRecordLine(ConsoleDisplayLine line)
    {
        if (NextBridge.IsRecording)
        {
            string text = LineText(line);
            var spans = NativeKojo.Enabled ? NextKojoSpans(line) : null;
            NextRecord("append", text, spans: spans, line: NativeKojo.Enabled || spans is not null
                ? new(line.LineNo, line.IsLogicalLine, line.IsLineEnd) : null,
                menuBreaks: NextMenuBreaks(line));
            NativeRegion.Printed(text);
        }
    }

    private static string LineText(ConsoleDisplayLine line) =>
        string.Concat(line.Buttons.SelectMany(b => b.StrArray).Select(p => p.Str ?? ""));

    private static ImmutableArray<int>? NextMenuBreaks(ConsoleDisplayLine line)
    {
        if (line.Buttons.Length < 2) return null;
        ImmutableArray<int>.Builder? breaks = null;
        int offset = 0;
        foreach (var button in line.Buttons)
        {
            int length = 0;
            foreach (var part in button.StrArray)
            {
                if (part is not ConsoleStyledString) return null;
                length += part.Str?.Length ?? 0;
            }
            if (length == 0) continue;
            // A mixed line or a wrapped button is authored layout, not a menu row we may split.
            if (!button.IsButton || button.NextFragmentGroup is not null) return null;
            if (offset > 0) (breaks ??= ImmutableArray.CreateBuilder<int>()).Add(offset);
            offset += length;
        }
        return breaks?.ToImmutable();
    }

    internal NativeFrame NextCapture(Guid session, long revision)
    {
        var identity = NextIdentity();
        var lines = GetDisplayLinesSnapshotForuEmuera();
        var text = ImmutableArray.CreateBuilder<string>();
        var choices = ImmutableArray.CreateBuilder<NativeChoice>();
        Dictionary<object, (int Index, StringBuilder Label)>? continuations = null;
        bool legacy = InputType == GameProc.InputType.PrimitiveMouseKey;
        bool mounted = GameProc.ErbLoader.N01Selected;
        bool visualTarget = false;
        // A nested target is not in the flat Choices projection. Only an active
        // generation can own a click; decorative images on older lines cannot.
        bool NestedTarget(ConsoleDivPart box) => box.Children.Any(row => row.Buttons.Any(child =>
            child.IsButton && child.Generation == LastButtonGeneration ||
            child.StrArray.OfType<ConsoleDivPart>().Any(NestedTarget)));
        foreach (var line in lines)
        {
            if (line?.Buttons is null) continue;
            text.Add(LineText(line));
            foreach (var button in line.Buttons)
            {
                if (button.StrArray.Any(p => p is not ConsoleStyledString))
                {
                    legacy = true;
                    if (mounted && (button.StrArray.OfType<ConsoleDivPart>().Any(NestedTarget) ||
                        button.IsButton && button.Generation == LastButtonGeneration &&
                        button.StrArray.Any(p => p is ConsoleImagePart or ConsoleDivPart)))
                        visualTarget = true;
                }
                if (identity.RequestId < 0 || InputType is GameProc.InputType.EnterKey or GameProc.InputType.AnyKey ||
                    !button.IsButton || button.Generation != LastButtonGeneration) continue;
                string value = button.IsInteger
                    ? button.Input.ToString(CultureInfo.InvariantCulture) : button.Inputs;
                string label = string.Concat(button.StrArray.Select(p => p.Str ?? ""));
                if (button.NextFragmentGroup is { } group)
                {
                    continuations ??= new();
                    if (continuations.TryGetValue(group, out var earlier))
                    {
                        earlier.Label.Append(label);
                        continue;
                    }
                    continuations.Add(group, (choices.Count, new StringBuilder(label)));
                }
                choices.Add(new NativeChoice(label, value) { Source = button.NextOrigin });
            }
        }
        // Only the choice presentation joins actual continuations. Transcript
        // lines, native hit targets, and independently authored equal values stay intact.
        if (continuations is not null)
            foreach (var piece in continuations.Values)
                choices[piece.Index] = choices[piece.Index] with { Label = piece.Label.ToString() };
        bool graphicalInput;
        lock (cbgLock) graphicalInput = cbgButtonMap is not null || cbgList.Any(layer => layer.isButton);
        // Layout/history graphics alone are not input. Keep the native surface
        // for any current graphical target or a choice the reading UI cannot label.
        bool textInputComplete = identity.RequestId >= 0 && !graphicalInput &&
            (InputType is GameProc.InputType.EnterKey or GameProc.InputType.AnyKey ||
                (InputType is GameProc.InputType.IntValue or GameProc.InputType.StrValue) &&
                choices.Count > 0 && choices.All(choice => !string.IsNullOrWhiteSpace(choice.Label)));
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
            TrialTextInputComplete = textInputComplete,
            TrialScrollInput = mounted && identity.RequestId >= 0 && !visualTarget && !graphicalInput &&
                inputReq is { EnablePointerInputMetadata: false, MouseInput: false } &&
                (InputType is GameProc.InputType.EnterKey or GameProc.InputType.AnyKey or
                    GameProc.InputType.IntValue or GameProc.InputType.StrValue or GameProc.InputType.AnyValue ||
                 (InputType is GameProc.InputType.IntButton or GameProc.InputType.StrButton) && choices.Count > 0) &&
                choices.All(c => !string.IsNullOrWhiteSpace(c.Label)),
            AtBuiltInTitle = process?.SystemState == GameProc.SystemStateCode.Openning &&
                identity.RequestId >= 0 && InputType == GameProc.InputType.IntValue,
            WaitCallPath = identity.RequestId >= 0 && NativeCallTrace.Enabled ? process?.CaptureNextWaitCallPath() : null,
            AuthorShowsTimer = identity.RequestId >= 0 && inputReq is { Timelimit: > 0, DisplayTime: true }
        };
    }
}
