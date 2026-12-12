#nullable enable
using System;
using MinorShift.Emuera.GameView;
using EraTW.Next.GEmuera;

public partial class EmueraThread
{
    // Reuse the real mailbox and its lifetime. No second input queue or timer.
    internal bool TrySubmitNext(Guid session, long request, long revision, string value)
    {
        lock (inputGate)
        {
            if (pendingInput is not null || !NextBridge.Matches(session, request, revision)) return false;
            pendingInput = new PendingInput(value, false, 0, true)
            {
                NextSession = session,
                NextRequest = request,
                NextRevision = revision
            };
        }
        SignalInputEvent();
        return true;
    }

    private static bool NextInputMatches(PendingInput input, EmueraConsole console) =>
        input.NextRequest is null ||
        (input.NextSession is { } session && input.NextRevision is { } revision &&
         NextBridge.Matches(session, input.NextRequest.Value, revision) &&
         console.NextAccepts(input.NextRequest.Value));

    private static void NextCompleteInput(PendingInput input, string outcome)
    {
        if (input.NextSession is { } session && input.NextRequest is { } request &&
            input.NextRevision is { } revision)
            NextBridge.InputCompleted(session, request, revision, outcome);
        else if (NextBridge.Latest is { } frame)
            NextBridge.InputCompleted(frame.SessionId, frame.RequestId, frame.Revision, outcome, "native-ui");
    }

    sealed partial class PendingInput
    {
        internal Guid? NextSession;
        internal long? NextRequest;
        internal long? NextRevision;
    }
}
