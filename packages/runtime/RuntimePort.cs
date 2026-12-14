namespace EraTW.Next.Runtime;

/// <summary>Engine-side API. It exposes no UI and no second copy of game variables.</summary>
public sealed class RuntimePort
{
    private readonly RuntimeSession _session;
    internal RuntimePort(RuntimeSession session) => _session = session;
    public ValueTask WriteTextAsync(string text, string? speaker = null, CancellationToken token = default) =>
        _session.WriteTextAsync(text, speaker, token);
    public ValueTask SceneAsync(string sceneId, string? speaker = null, string? expression = null,
        CancellationToken token = default) =>
        _session.EmitAsync(new SceneOutput(sceneId, speaker, expression), token);
    public ValueTask<InputAnswer> RequestAsync(Prompt prompt, CancellationToken token = default) =>
        _session.RequestAsync(prompt, token);
    public ValueTask WaitAsync(TimeSpan duration, CancellationToken token = default) =>
        _session.WaitAsync(duration, token);
}

/// <summary>
/// Adapter for an existing synchronous execution loop. Delegates must be called
/// by the engine's owner thread, never by polling mutable engine structures.
/// This is the integration port, not a claim that gEmuera has been connected.
/// </summary>
public sealed class SynchronousRuntimeDriver(Action<SynchronousRuntimePort, CancellationToken> run) : IRuntimeDriver
{
    public Task RunAsync(RuntimePort port, CancellationToken cancellationToken)
    {
        run(new SynchronousRuntimePort(port, cancellationToken), cancellationToken);
        return Task.CompletedTask;
    }
}

public sealed class SynchronousRuntimePort(RuntimePort port, CancellationToken token)
{
    public void Text(string text, string? speaker = null) =>
        port.WriteTextAsync(text, speaker, token).AsTask().GetAwaiter().GetResult();
    public InputAnswer Input(Prompt prompt) =>
        port.RequestAsync(prompt, token).AsTask().GetAwaiter().GetResult();
    public void Wait(TimeSpan duration) =>
        port.WaitAsync(duration, token).AsTask().GetAwaiter().GetResult();
    public void Scene(string id, string? speaker = null, string? expression = null) =>
        port.SceneAsync(id, speaker, expression, token).AsTask().GetAwaiter().GetResult();
}
