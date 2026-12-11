#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;

// Reuse upstream's canary lifecycle and cleanup; do not copy its reset list.
public partial class EmueraMain
{
    internal async Task NextStopAsync()
    {
        NextBridge.SuspendInput();
        // Keep the scene tree processing GPU/UI work while the native worker exits.
        // If End times out, no facade/resource ownership below is released.
        await Task.Run(() => EmueraThread.instance.End());
        if (legacySessionFacade is not null)
        {
            await legacySessionFacade.DisposeAsync();
            legacySessionFacade = null;
        }
        else if (legacySessionBackend is not null)
            await legacySessionBackend.StopLegacyBaselineAsync();
        legacySessionBackend = null;
        working = false;
    }

    internal async Task NextRestartAsync()
    {
        await NextStopAsync();
        if (!await StartLegacySessionAsync())
            throw new InvalidOperationException("Native restart failed; inspect the upstream startup error.");
        working = true;
    }
}
