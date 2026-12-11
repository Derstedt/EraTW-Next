using System.Collections.Immutable;
using System.Threading.Channels;

namespace EraTW.Next.Runtime;

/// <summary>
/// One legacy worker, one presentation reader, and one outstanding input.
/// This owns transport/lifecycle state, never ERB variables or game rules.
/// Publish only outside engine/renderer locks: bounded backpressure must not
/// hold a resource the Godot consumer needs. Stop cancels a blocked publisher.
/// </summary>
public sealed class RuntimeSession
{
    private readonly object _inputGate = new();
    private readonly CancellationTokenSource _stop = new();
    private readonly Channel<RuntimeFrame> _frames;
    private InputPrompt? _prompt;
    private InputCommand? _reserved;
    private bool _taken;
    private long _issuedSerial;
    private long _lastQueuedSerial;
    private long _sequence;
    private SessionTermination? _termination;

    public RuntimeSession(int frameCapacity = 8)
    {
        if (frameCapacity <= 0) throw new ArgumentOutOfRangeException(nameof(frameCapacity));
        Id = Guid.NewGuid();
        _frames = Channel.CreateBounded<RuntimeFrame>(new BoundedChannelOptions(frameCapacity)
        {
            FullMode = BoundedChannelFullMode.Wait,
            SingleReader = true,
            SingleWriter = true,
            AllowSynchronousContinuations = false
        });
    }

    public Guid Id { get; }
    public CancellationToken StopToken => _stop.Token;
    public bool IsStopping => _stop.IsCancellationRequested;
    public ChannelReader<RuntimeFrame> Frames => _frames.Reader;
    public SessionTermination? Termination => Volatile.Read(ref _termination);
    public InputPrompt? CurrentPrompt { get { lock (_inputGate) return _prompt; } }

    public InputCommand CreateCommand(InputTicket ticket, string value,
        bool fromButton = true, bool skip = false, int mouseButton = 0)
    {
        ArgumentNullException.ThrowIfNull(value);
        return new InputCommand(Interlocked.Increment(ref _issuedSerial), ticket,
            value, fromButton, skip, mouseButton);
    }

    public SubmitResult Submit(InputCommand command)
    {
        ArgumentNullException.ThrowIfNull(command);
        lock (_inputGate)
        {
            if (IsStopping || Termination is not null) return SubmitResult.Stopped;
            if (command.Ticket.SessionId != Id || _prompt?.Ticket != command.Ticket)
                return SubmitResult.Stale;
            if (command.Serial <= _lastQueuedSerial) return SubmitResult.Duplicate;
            if (_reserved is not null) return SubmitResult.Busy;
            _lastQueuedSerial = command.Serial;
            _reserved = command;
            _taken = false;
            return SubmitResult.Queued;
        }
    }

    /// <summary>Worker-only. Reservation remains occupied through execution.</summary>
    public InputCommand? TakeInput()
    {
        lock (_inputGate)
        {
            if (_reserved is null || _taken || IsStopping) return null;
            _taken = true;
            _prompt = null;
            return _reserved;
        }
    }

    public void CompleteInput(InputCommand command)
    {
        lock (_inputGate)
        {
            if (!ReferenceEquals(_reserved, command))
                throw new InvalidOperationException("Completing an input not owned by this session.");
            _reserved = null;
            _taken = false;
        }
    }

    /// <summary>
    /// Re-arm only from the real worker after observing its current request.
    /// A rejected value may keep the same request ID; a new command may retry.
    /// </summary>
    public void ObservePrompt(InputPrompt? prompt)
    {
        if (prompt is not null && prompt.Ticket.SessionId != Id)
            throw new ArgumentException("Prompt belongs to a different session.", nameof(prompt));
        lock (_inputGate) _prompt = IsStopping ? null : prompt;
    }

    public ValueTask PublishAsync(ImmutableArray<DisplayRow> rows, InputPrompt? prompt,
        SourceAnchor? source = null, string? inputOutcome = null)
    {
        StopToken.ThrowIfCancellationRequested();
        ObservePrompt(prompt);
        var frame = new RuntimeFrame(Id, ++_sequence, rows, prompt, source, inputOutcome);
        return _frames.Writer.WriteAsync(frame, StopToken);
    }

    public void RequestStop()
    {
        _stop.Cancel();
        lock (_inputGate) _prompt = null;
    }

    /// <summary>Worker-only terminal record is observable even when the frame queue is full.</summary>
    public void Finish(string? error = null)
    {
        var terminal = new SessionTermination(IsStopping, error);
        if (Interlocked.CompareExchange(ref _termination, terminal, null) is not null) return;
        RequestStop();
        _frames.Writer.TryComplete();
    }
}
