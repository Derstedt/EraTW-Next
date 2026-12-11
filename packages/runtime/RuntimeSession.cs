using System.Threading.Channels;

namespace EraTW.Next.Runtime;

/// <summary>
/// Owns one execution lifetime. Completion is out-of-band so a full output queue
/// cannot hide termination or prevent cancellation. The channel is lossless.
/// </summary>
public sealed class RuntimeSession
{
    private readonly SessionOptions _options;
    private readonly Channel<Frame> _frames;
    private readonly CancellationTokenSource _lifetime = new();
    private readonly SemaphoreSlim _outputGate = new(1, 1);
    private readonly object _inputGate = new();
    private Pending? _pending;
    private Guid? _consumed;
    private long _sequence;
    private bool _stopped;

    public RuntimeSession(IRuntimeDriver driver, SessionOptions? options = null)
    {
        ArgumentNullException.ThrowIfNull(driver);
        _options = options ?? new();
        _options.Validate();
        _frames = Channel.CreateBounded<Frame>(new BoundedChannelOptions(_options.Capacity)
        {
            FullMode = BoundedChannelFullMode.Wait,
            SingleReader = true,
            SingleWriter = true,
            AllowSynchronousContinuations = false
        });
        Completion = Task.Run(() => RunAsync(driver));
    }

    public Guid Id { get; } = Guid.NewGuid();
    public Task<SessionExit> Completion { get; }
    public ChannelReader<Frame> Frames => _frames.Reader;

    public SubmitStatus Submit(InputSubmission submission)
    {
        lock (_inputGate)
        {
            if (submission.SessionId != Id) return SubmitStatus.WrongSession;
            if (_stopped) return SubmitStatus.Stopped;
            if (_consumed == submission.RequestId) return SubmitStatus.Duplicate;
            if (_pending is not { } pending || pending.Id != submission.RequestId)
                return SubmitStatus.Expired;
            if (!InputRules.Resolve(pending.Prompt, submission.Value, out var value))
                return SubmitStatus.Invalid;
            _pending = null;
            _consumed = pending.Id;
            // Continuations are asynchronous, so none of the engine runs under our lock.
            pending.Result.TrySetResult(new InputAnswer(value, false));
            return SubmitStatus.Accepted;
        }
    }

    public async Task<bool> StopAsync(TimeSpan timeout)
    {
        if (timeout <= TimeSpan.Zero) throw new ArgumentOutOfRangeException(nameof(timeout));
        lock (_inputGate) _stopped = true;
        // Never cancel while holding _inputGate: cancellation callbacks acquire it.
        _lifetime.Cancel();
        try
        {
            await Completion.WaitAsync(timeout).ConfigureAwait(false);
            return true;
        }
        catch (TimeoutException)
        {
            // A non-cooperative driver is still alive. Host must retain ownership.
            return false;
        }
    }

    private async Task<SessionExit> RunAsync(IRuntimeDriver driver)
    {
        try
        {
            await driver.RunAsync(new RuntimePort(this), _lifetime.Token).ConfigureAwait(false);
            return new(_lifetime.IsCancellationRequested ? ExitKind.Cancelled : ExitKind.Completed);
        }
        catch (OperationCanceledException) when (_lifetime.IsCancellationRequested)
        {
            return new(ExitKind.Cancelled);
        }
        catch (Exception error)
        {
            return new(ExitKind.Failed, error);
        }
        finally
        {
            lock (_inputGate)
            {
                _stopped = true;
                _pending?.Result.TrySetCanceled();
                _pending = null;
            }
            _frames.Writer.TryComplete();
        }
    }

    internal async ValueTask EmitAsync(Output output, CancellationToken cancellationToken)
    {
        using var linked = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken, _lifetime.Token);
        await _outputGate.WaitAsync(linked.Token).ConfigureAwait(false);
        try { await PublishAsync(output, linked.Token).ConfigureAwait(false); }
        finally { _outputGate.Release(); }
    }

    // Caller owns _outputGate. Keeping publication here avoids re-entering the
    // semaphore when a single logical text block needs several channel frames.
    private async ValueTask PublishAsync(Output output, CancellationToken token)
    {
        var size = output switch
        {
            TextOutput text => (long)text.Text.Length + (text.Speaker?.Length ?? 0),
            SceneOutput scene => (long)scene.SceneId.Length + (scene.Speaker?.Length ?? 0) +
                                 (scene.Expression?.Length ?? 0),
            InputOutput input => input.Prompt.Choices.Aggregate((long)input.Prompt.Label.Length,
                (total, c) => total + c.Id.Length + c.Label.Length + c.EngineValue.Length),
            WaitOutput => 0L,
            _ => throw new ArgumentException("Unknown required output type.", nameof(output))
        };
        if (size > _options.MaxEventCharacters)
            throw new InvalidOperationException("Event exceeds the configured character budget; not dropped.");
        var next = checked(_sequence + 1);
        await _frames.Writer.WriteAsync(new Frame(Id, next, output), token).ConfigureAwait(false);
        _sequence = next;
    }

    internal async ValueTask WriteTextAsync(string text, string? speaker, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(text);
        int limit = _options.MaxEventCharacters - (speaker?.Length ?? 0);
        if (limit < 2) throw new ArgumentException("Speaker exceeds event character budget.", nameof(speaker));
        using var linked = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken, _lifetime.Token);
        await _outputGate.WaitAsync(linked.Token).ConfigureAwait(false);
        try
        {
            if (text.Length == 0)
            {
                await PublishAsync(new TextOutput("", speaker), linked.Token).ConfigureAwait(false);
                return;
            }
            for (int start = 0; start < text.Length;)
            {
                int count = Math.Min(limit, text.Length - start);
                if (start + count < text.Length && char.IsHighSurrogate(text[start + count - 1]) &&
                    char.IsLowSurrogate(text[start + count])) count--;
                await PublishAsync(new TextOutput(text.Substring(start, count), speaker,
                    start + count == text.Length), linked.Token).ConfigureAwait(false);
                start += count;
            }
        }
        finally { _outputGate.Release(); }
    }

    internal async ValueTask<InputAnswer> RequestAsync(Prompt prompt, CancellationToken cancellationToken)
    {
        InputRules.Validate(prompt);
        using var linked = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken, _lifetime.Token);
        var pending = new Pending(prompt);
        lock (_inputGate)
        {
            linked.Token.ThrowIfCancellationRequested();
            if (_stopped) throw new OperationCanceledException(_lifetime.Token);
            if (_pending is not null) throw new InvalidOperationException("Overlapping engine input requests.");
            _pending = pending;
        }
        using var cancellation = linked.Token.Register(() => Cancel(pending, linked.Token));
        // Timer starts when the request is published, not while blocked behind output.
        // A native engine adapter must give us timer ownership OR handle timeout natively, never both.
        try
        {
            await EmitAsync(new InputOutput(pending.Id, prompt), linked.Token).ConfigureAwait(false);
            using var timer = prompt.Timeout is { } timeout
                ? new Timer(_ => Expire(pending), null, timeout, Timeout.InfiniteTimeSpan)
                : null;
            return await pending.Result.Task.ConfigureAwait(false);
        }
        finally
        {
            lock (_inputGate)
                if (ReferenceEquals(_pending, pending)) _pending = null;
        }
    }

    internal async ValueTask WaitAsync(TimeSpan duration, CancellationToken cancellationToken)
    {
        if (duration < TimeSpan.Zero) throw new ArgumentOutOfRangeException(nameof(duration));
        using var linked = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken, _lifetime.Token);
        await EmitAsync(new WaitOutput(duration), linked.Token).ConfigureAwait(false);
        await Task.Delay(duration, linked.Token).ConfigureAwait(false);
    }

    private void Cancel(Pending pending, CancellationToken token)
    {
        lock (_inputGate)
        {
            if (!ReferenceEquals(_pending, pending)) return;
            _pending = null;
            pending.Result.TrySetCanceled(token);
        }
    }

    private void Expire(Pending pending)
    {
        lock (_inputGate)
        {
            if (!ReferenceEquals(_pending, pending)) return;
            _pending = null;
            pending.Result.TrySetResult(new InputAnswer(null, true));
        }
    }

    private sealed class Pending(Prompt prompt)
    {
        internal Guid Id { get; } = Guid.NewGuid();
        internal Prompt Prompt { get; } = prompt;
        internal TaskCompletionSource<InputAnswer> Result { get; } =
            new(TaskCreationOptions.RunContinuationsAsynchronously);
    }
}
