#nullable enable
using System;
using MinorShift.Emuera.GameView;
using EraTW.Next.GEmuera;

public partial class EmueraThread
{
    private readonly NativeInputAuthority _nextAuthority = new();
    private bool NextMailboxBusy => pendingInput is not null || nextPendingCheckpoint is not null;

    internal void ResetNextAuthority() { lock (inputGate) _nextAuthority.Reset(); }
    internal void PublishNextInput(NativeFrame? frame)
    {
        lock (inputGate)
        {
            _nextAuthority.Observe(frame);
            NextBridge.StoreLatest(frame);
        }
    }
    internal bool CanSubmitNextPlayer(NativeFrame displayed)
    {
        lock (inputGate)
            return !NextMailboxBusy &&
                NextBridge.Matches(displayed.SessionId, displayed.RequestId, displayed.Revision) &&
                _nextAuthority.PlayerMaySubmit(NextBridge.Latest);
    }
    internal NativeFrame? ObserveNextInput()
    {
        lock (inputGate)
        {
            var frame = NextBridge.Latest;
            return frame is null ? null : frame with { InputControl = _nextAuthority.Access(frame, NextMailboxBusy) };
        }
    }
    internal NativeAgentPermit? GrantNextAgent(string context, string role)
    {
        lock (inputGate)
        {
            var frame = NextBridge.Latest;
            return NextMailboxBusy || frame is null || !NextBridge.Matches(frame.SessionId, frame.RequestId, frame.Revision) ||
                !NativeInputRoles.IsCurrent(frame) ? null : _nextAuthority.Grant(frame, context, role);
        }
    }
    internal bool RevokeNextAgent(Guid session, Guid permit)
    {
        lock (inputGate) return _nextAuthority.Revoke(session, permit);
    }

    // Reuse the real mailbox and its lifetime. Manual control remains manual;
    // an Agent cannot acquire control by winning an arrival race.
    internal bool TrySubmitNext(Guid session, long request, long revision, string value)
    {
        lock (inputGate)
        {
            var frame = NextBridge.Latest;
            if (NextMailboxBusy || !NextBridge.Matches(session, request, revision) ||
                !_nextAuthority.PlayerMaySubmit(frame)) return false;
            pendingInput = BindNextInput(new PendingInput(value, false, 0, true), frame!, "external");
        }
        SignalInputEvent();
        return true;
    }

    internal bool TrySubmitNextAgent(string context, string value, Guid permit)
    {
        lock (inputGate)
        {
            var frame = NextBridge.Latest;
            if (NextMailboxBusy || !NativeDecision.Allows(frame, context, value) ||
                !NextBridge.Matches(frame!.SessionId, frame.RequestId, frame.Revision) ||
                !NativeInputRoles.IsCurrent(frame)) return false;
            var permission = _nextAuthority.Submit(frame, permit);
            if (permission is null) return false;
            pendingInput = BindNextInput(new PendingInput(value, false, 0, true), frame, "agent-" + permission.Actor.Kind);
            pendingInput.NextIntent = permission.Id; // Reconcile even when the transport reply is lost.
            pendingInput.NextPermit = permission.Id;
            pendingInput.NextEpoch = permission.Epoch;
        }
        SignalInputEvent();
        return true;
    }

    internal bool TrySubmitNextButton(string value, long generation, bool skip, int mouseButton)
    {
        lock (inputGate)
        {
            var frame = NextBridge.Latest;
            if (NextMailboxBusy || frame is null || generation != frame.ButtonGeneration ||
                !NextPlayerMaySubmit()) return false;
            pendingInput = BindNextInput(new PendingInput(value, skip, mouseButton, true), frame, "native-ui");
        }
        SignalInputEvent();
        return true;
    }

    // These two hooks are called inside the existing inputGate in native Input().
    private bool NextPlayerMaySubmit() => !NextBridge.Enabled || nextPendingCheckpoint is null && _nextAuthority.PlayerMaySubmit(NextBridge.Latest);
    private void NextBindPlayerInput(PendingInput input)
    {
        if (NextBridge.Enabled && NextBridge.Latest is { } frame)
            BindNextInput(input, frame, "native-ui");
    }
    private static PendingInput BindNextInput(PendingInput input, NativeFrame frame, string origin)
    {
        input.NextFrame = frame;
        input.NextOrigin = origin;
        input.NextIntent = Guid.NewGuid();
        return input;
    }

    private bool NextInputMatches(PendingInput input, EmueraConsole console)
    {
        lock (inputGate)
        {
            if (!NextBridge.Enabled) return true;
            if (!ReferenceEquals(pendingInput, input) || input.NextFrame is not { } frame ||
                !NextBridge.Matches(frame.SessionId, frame.RequestId, frame.Revision) ||
                !console.NextAccepts(frame.RequestId)) return false;
            // This is the final authorization point, on the VM owner thread.
            // After it returns true the operation has begun; revocation cannot
            // retroactively roll back game rules or authorize a resend.
            return input.NextPermit is { } permit
                ? NativeInputRoles.IsCurrent(frame) && _nextAuthority.BeginConsume(NextBridge.Latest, permit, input.NextEpoch)
                : _nextAuthority.PlayerMaySubmit(NextBridge.Latest);
        }
    }

    private static void NextCompleteInput(PendingInput input, string outcome)
    {
        if (input.NextFrame is { } frame)
            NextBridge.InputCompleted(frame, input.NextIntent, input.Value, input.NextOrigin, outcome);
    }

    sealed partial class PendingInput
    {
        internal NativeFrame? NextFrame;
        internal Guid NextIntent;
        internal string NextOrigin = "native-ui";
        internal Guid? NextPermit;
        internal long NextEpoch;
    }
}
