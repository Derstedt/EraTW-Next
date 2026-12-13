namespace EraTW.Next.Runtime;

/// <summary>Exactly one live driver per host, including a stop-timed-out driver.</summary>
public sealed class SessionHost
{
    private readonly object _gate = new();
    private RuntimeSession? _current;
    public RuntimeSession? Current { get { lock (_gate) return _current; } }

    public RuntimeSession Start(IRuntimeDriver driver, SessionOptions? options = null)
    {
        lock (_gate)
        {
            if (_current is not null && !_current.Completion.IsCompleted)
                throw new InvalidOperationException("Previous runtime has not exited; restart refused.");
            _current = new RuntimeSession(driver, options);
            return _current;
        }
    }

    public async Task<bool> StopAsync(TimeSpan timeout)
    {
        RuntimeSession? current;
        lock (_gate) current = _current;
        return current is null || await current.StopAsync(timeout).ConfigureAwait(false);
    }
}
