#nullable enable
using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace EraTW.Next.GEmuera;

/// <summary>
/// Explicitly enabled local diagnostic/AI transport. One JSON request per TCP
/// connection; all world reads come from immutable VM snapshots. No expression
/// evaluator, content execution, or network-thread access to Godot objects.
/// </summary>
internal sealed class NativeControl : IDisposable
{
    private readonly TcpListener _listener = new(IPAddress.Loopback, 0);
    private readonly CancellationTokenSource _stop = new();
    private readonly Func<string, Task<bool>> _lifecycle;
    private readonly Func<JsonElement, Task<object>>? _trialAcceptance;
    private readonly string _token = Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
    private readonly string _endpointFile;
    private readonly Task _loop;
    private int _disposed;
    private Exception? _failure;
    public Exception? Failure => Volatile.Read(ref _failure);

    public NativeControl(string endpointFile, Func<string, Task<bool>> lifecycle,
        Func<JsonElement, Task<object>>? trialAcceptance = null)
    {
        var pointsArg = Godot.OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith("--next-npc-points="));
        NativeInputRoles.Configure(pointsArg is null ? null : pointsArg["--next-npc-points=".Length..], FirstWindow.SelectedGamePath);
        _endpointFile = Path.GetFullPath(endpointFile);
        _lifecycle = lifecycle;
        _trialAcceptance = trialAcceptance;
        _listener.Start();
        string staging = Path.Combine(Path.GetDirectoryName(_endpointFile)!, "." + Guid.NewGuid().ToString("N") + ".endpoint.tmp");
        try
        {
            var options = new FileStreamOptions { Mode = FileMode.CreateNew, Access = FileAccess.Write };
            if (!OperatingSystem.IsWindows())
                options.UnixCreateMode = UnixFileMode.UserRead | UnixFileMode.UserWrite;
            using (var file = new FileStream(staging, options))
            {
                JsonSerializer.Serialize(file, new {
                    protocol = "eratw-native-local/1-experimental",
                    host = "127.0.0.1", port = ((IPEndPoint)_listener.LocalEndpoint).Port, token = _token
                });
                file.Flush(true);
            }
            // Readers must see a complete endpoint, not a half-written JSON file.
            // Same-directory move is atomic and must not overwrite another owner.
            File.Move(staging, _endpointFile, overwrite: false);
        }
        catch { _listener.Stop(); _stop.Dispose(); throw; }
        finally { if (File.Exists(staging)) File.Delete(staging); }
        _loop = RunAsync();
    }

    private async Task RunAsync()
    {
        try
        {
            while (!_stop.IsCancellationRequested)
            {
                using var client = await _listener.AcceptTcpClientAsync(_stop.Token);
                // JSON and its framing newline must not wait on delayed ACKs.
                // This matters for native timed menus; do not weaken their identities.
                client.NoDelay = true;
                try
                {
                    using var timeout = CancellationTokenSource.CreateLinkedTokenSource(_stop.Token);
                    timeout.CancelAfter(TimeSpan.FromSeconds(10));
                    var stream = client.GetStream();
                    // Request limit bounds unauthenticated transport allocation, not
                    // script length, dialogue, choice count or observation responses.
                    using var buffer = new MemoryStream();
                    byte[] block = new byte[4096];
                    bool complete = false;
                    while (!complete)
                    {
                        int n = await stream.ReadAsync(block, timeout.Token);
                        if (n == 0) break;
                        int end = Array.IndexOf(block, (byte)'\n', 0, n);
                        buffer.Write(block, 0, end < 0 ? n : end);
                        if (buffer.Length > 1024 * 1024) throw new InvalidDataException("Control request exceeds 1 MiB.");
                        complete = end >= 0;
                    }
                    object response;
                    try
                    {
                        if (!complete) throw new InvalidDataException("A newline-terminated JSON request is required.");
                        using var request = JsonDocument.Parse(buffer.ToArray());
                        response = await DispatchAsync(request.RootElement);
                    }
                    catch (Exception error) when (error is JsonException or IOException
                        or FormatException or InvalidOperationException or KeyNotFoundException)
                    {
                        response = new { ok = false, error = error.Message };
                    }
                    byte[] result = JsonSerializer.SerializeToUtf8Bytes(response);
                    await stream.WriteAsync(result, timeout.Token);
                    await stream.WriteAsync(new byte[] { (byte)'\n' }, timeout.Token);
                }
                catch (Exception error) when (error is IOException or SocketException or OperationCanceledException or InvalidDataException)
                { /* A disconnected client does not cancel a queued native input. */ }
            }
        }
        catch (OperationCanceledException) when (_stop.IsCancellationRequested) { }
        catch (SocketException) when (_stop.IsCancellationRequested) { }
        catch (Exception error) { Volatile.Write(ref _failure, error); }
    }

    private async Task<object> DispatchAsync(JsonElement request)
    {
        if (request.ValueKind != JsonValueKind.Object ||
            !request.TryGetProperty("token", out var token) || token.ValueKind != JsonValueKind.String ||
            !CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(token.GetString()!), Encoding.UTF8.GetBytes(_token)))
            return new { ok = false, error = "Unauthorized local control request." };
        string operation = request.GetProperty("operation").GetString()
            ?? throw new InvalidDataException("operation must be a string.");
        switch (operation)
        {
            case "observe":
                var frame = NextBridge.Observe();
                return new { ok = true, frame, receipt = frame?.Receipt,
                    journalCount = NextBridge.Journal?.Count ?? 0 };
            case "history":
                long first = request.TryGetProperty("first", out var from) ? from.GetInt64() : 0;
                int limit = request.TryGetProperty("limit", out var pageSize) ? pageSize.GetInt32() : 64;
                if (first < 0 || limit is < 1 or > 256)
                    throw new InvalidDataException("history requires first >= 0 and 1..256 records per page.");
                var journal = NextBridge.Journal;
                // Keep menu offsets in the private presentation journal, not in local history replies.
                var records = journal?.ReadPage(first, limit)
                    .Select(entry => entry.MenuBreaks is null ? entry : entry with { MenuBreaks = null }).ToArray();
                return new { ok = true, session = journal?.SessionId,
                    records, total = journal?.Count ?? 0 };
            case "input":
                var session = request.GetProperty("session").GetGuid();
                long requestId = request.GetProperty("request").GetInt64();
                long revision = request.GetProperty("revision").GetInt64();
                string value = request.GetProperty("value").GetString()
                    ?? throw new InvalidDataException("value must be a string.");
                bool queued = NextBridge.Submit(session, requestId, revision, value);
                return new { ok = true, queued, execution = queued ? "pending" : "not-submitted" };
            case "choose":
                string context = request.GetProperty("context").GetString()
                    ?? throw new InvalidDataException("context must be a string.");
                string choice = request.GetProperty("value").GetString()
                    ?? throw new InvalidDataException("value must be a string.");
                bool choiceQueued = NextBridge.Choose(context, choice);
                return new { ok = true, queued = choiceQueued,
                    execution = choiceQueued ? "pending" : "not-submitted" };
            case "grant_agent":
                // Trusted local controller operation, deliberately not exposed
                // by the AI JSONL service or the model's tool vocabulary.
                var grant = NextBridge.GrantAgent(request.GetProperty("context").GetString()!,
                    request.GetProperty("role").GetString()!);
                return new { ok = true, granted = grant is not null, permit = grant };
            case "revoke_agent":
                bool revoked = NextBridge.RevokeAgent(request.GetProperty("session").GetGuid(),
                    request.GetProperty("permit").GetGuid());
                return new { ok = true, revoked };
            case "agent_choose":
                bool agentQueued = NextBridge.ChooseAgent(request.GetProperty("context").GetString()!,
                    request.GetProperty("value").GetString()!, request.GetProperty("permit").GetGuid());
                return new { ok = true, queued = agentQueued,
                    execution = agentQueued ? "pending" : "not-submitted",
                    intent = agentQueued ? request.GetProperty("permit").GetGuid() : (Guid?)null };
            case "trial_acceptance" when _trialAcceptance is not null:
                return await _trialAcceptance(request);
            case "close":
                bool scheduled = await _lifecycle(operation);
                return new { ok = scheduled, operation, execution = "scheduled" };
            case "stop":
            case "restart":
                bool completed = await _lifecycle(operation);
                return new { ok = completed, operation, completed };
            default:
                return new { ok = false, error = "Unknown operation." };
        }
    }

    public void Dispose()
    {
        if (Interlocked.Exchange(ref _disposed, 1) != 0) return;
        _stop.Cancel();
        _listener.Stop();
        // Do not synchronously join a task that may be awaiting a main-thread
        // lifecycle callback. Cancellation closes its accept/read operation.
        _ = _loop.ContinueWith(_ => _stop.Dispose(), TaskScheduler.Default);
        File.Delete(_endpointFile);
    }
}
