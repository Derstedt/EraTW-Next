#nullable enable
using System;
using MinorShift.Emuera.GameView;
using EraTW.Next.GEmuera;

public partial class EmueraThread
{
    // Reuse the real mailbox and its lifetime. No second input queue or timer.
    internal bool TrySubmitNext(Guid session, long request, string value)
    {
        lock (inputGate)
        {
            if (pendingInput is not null || session != NextBridge.SessionId) return false;
            pendingInput = new PendingInput(value, false, 0, true)
            {
                NextSession = session,
                NextRequest = request
            };
        }
        SignalInputEvent();
        return true;
    }

    private static bool NextInputMatches(PendingInput input, EmueraConsole console) =>
        input.NextRequest is null ||
        (input.NextSession == NextBridge.SessionId && console.NextAccepts(input.NextRequest.Value));

    sealed partial class PendingInput
    {
        internal Guid? NextSession;
        internal long? NextRequest;
    }
}
