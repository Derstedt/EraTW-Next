#nullable enable
using System;

namespace EraTW.Next.GEmuera;

// Called only under the real mailbox's inputGate. This is one permission,
// not an input queue, world state, scheduler, or a second game timer.
internal sealed class NativeInputAuthority
{
    private Guid _session;
    private long _epoch;
    private NativeAgentPermit? _permit;

    public void Reset()
    {
        _session = Guid.Empty;
        _permit = null;
        _epoch++;
    }

    public void Observe(NativeFrame? frame)
    {
        if (frame is null || frame.Ended || frame.Error is not null || frame.RequestId < 0 ||
            frame.SessionId != _session || (_permit is not null &&
                (frame.DecisionId != _permit.DecisionId || frame.InputActor != _permit.Actor)))
        {
            if (_permit is not null || frame?.SessionId != _session) _epoch++;
            _permit = null;
        }
        _session = frame?.SessionId ?? Guid.Empty;
    }

    public NativeInputAccess Access(NativeFrame? frame, bool pending)
    {
        Observe(frame);
        var actor = frame?.InputActor ?? new NativeInputActor("unavailable");
        return new(actor, _permit is null ? (actor.Kind == "player" ? "player" : "native") : "agent",
            _epoch, _permit, pending);
    }

    public NativeAgentPermit? Grant(NativeFrame frame, string context, string role)
    {
        Observe(frame);
        if (frame.Ended || frame.Error is not null || frame.RequestId < 0 ||
            frame.InputType is not ("IntValue" or "StrValue") || frame.Choices.IsEmpty ||
            string.IsNullOrEmpty(frame.DecisionId) || context != frame.DecisionId ||
            role is not ("player" or "npc") || role != frame.InputActor.Kind)
            return null;
        // Repeating an unconsumed grant is idempotent; it cannot unlock a
        // submitted intent. Only a confirmed following native wait can do that.
        if (_permit is not null) return _permit.Submitted ? null : _permit;
        return _permit = new(Guid.NewGuid(), ++_epoch, frame.SessionId, context, frame.InputActor);
    }

    public bool Revoke(Guid session, Guid permit)
    {
        if (_permit is null || _permit.SessionId != session || _permit.Id != permit || _permit.Started) return false;
        _permit = null;
        _epoch++;
        return true;
    }

    public bool PlayerMaySubmit(NativeFrame? frame)
    {
        Observe(frame);
        return frame is { Ended: false, Error: null, RequestId: >= 0 } &&
            frame.InputActor.Kind == "player" && _permit is null;
    }

    public NativeAgentPermit? Submit(NativeFrame frame, Guid permit)
    {
        Observe(frame);
        if (_permit is null || _permit.Id != permit || _permit.Submitted) return null;
        return _permit = _permit with { Submitted = true };
    }

    public bool BeginConsume(NativeFrame? frame, Guid permit, long epoch)
    {
        Observe(frame);
        if (_permit is not { Submitted: true, Started: false } || _permit.Id != permit || _permit.Epoch != epoch)
            return false;
        _permit = _permit with { Started = true };
        return true;
    }
}
