#nullable enable
using System;
using System.Threading;
using System.Threading.Tasks;

public partial class EmueraThread
{
    // Exercise the ACTUAL End()/SignalInputEvent() pair with a controlled worker.
    // This is a lifecycle regression, separate from the real-ERB integration.
    internal static async Task AssertNextStopDoesNotHoldLifecycleGateAsync()
    {
        var probe = new EmueraThread
        {
            running = true,
            inputEvent = new ManualResetEventSlim(false)
        };
        using var release = new ManualResetEventSlim(false);
        probe.thread = new Thread(() =>
        {
            release.Wait();
            probe.SignalInputEvent();
        });
        probe.thread.Start();
        Task stopping = Task.Run(probe.End);
        try
        {
            bool signalled = await Task.Run(() => SpinWait.SpinUntil(() => !probe.running, 3000));
            if (!signalled) throw new TimeoutException("Stop did not signal the worker.");
            release.Set();
            await stopping.WaitAsync(TimeSpan.FromSeconds(5));
            if (probe.IsSessionActive) throw new InvalidOperationException("Worker still owns the session.");
        }
        finally
        {
            release.Set();
            // Observe the original failure; never replace it with a passing retry.
            if (!stopping.IsCompleted)
            {
                try { await stopping.WaitAsync(TimeSpan.FromSeconds(5)); }
                catch { /* Original assertion/exception remains the test result. */ }
            }
            probe.thread?.Join(1000);
            if (probe.thread is null || !probe.thread.IsAlive) probe.inputEvent?.Dispose();
        }
    }
}
