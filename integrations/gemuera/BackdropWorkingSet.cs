#nullable enable
using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using Godot;

namespace EraTW.Next.GEmuera;

/// <summary>
/// One background reader/decoder; the scene thread owns scheduling and GPU resources.
/// Disk is authoritative. Every demand re-reads bytes; a digest hit only skips decode/upload.
/// Predictions warm CPU images only and never evict a demanded image to make room.
/// </summary>
internal sealed class BackdropWorkingSet
{
    internal const int MaxFileBytes = 12 * 1024 * 1024;
    internal const int MaxPixels = 8_400_000;
    internal sealed record Work(long Generation, string Path, bool Prediction = false);
    internal sealed record Prepared(long Generation, string? Digest, Image? Image, bool OwnsImage,
        bool Prediction = false) : IDisposable
    {
        public void Dispose() { if (OwnsImage) Image?.Dispose(); }
    }

    // These are retained decoded/texture payload budgets, not a promise about total process RSS/VRAM.
    private readonly ByteCache<Image> _warm;
    private readonly ByteCache<ImageTexture> _hot;
    private Task<Prepared>? _running;
    private CancellationTokenSource? _cancel;
    private Work? _demand, _prediction;
    private Task? _shutdown;
    private ImageTexture? _uncachedTexture;
    private bool _stopped;
    private long _reads, _readBytes, _decodes, _warmHits, _hotHits, _uploads, _predictions, _cancelled;
    private double _maxDecodeMs, _maxUploadMs;

    internal BackdropWorkingSet(long warmBytes = 64 * 1024 * 1024, long textureBytes = 64 * 1024 * 1024)
    {
        if (warmBytes < 0 || textureBytes < 0) throw new ArgumentOutOfRangeException(nameof(warmBytes));
        _warm = new(warmBytes);
        _hot = new(textureBytes);
    }

    internal object Stats => new {
        reads = Interlocked.Read(ref _reads), bytesRead = Interlocked.Read(ref _readBytes),
        decodes = Interlocked.Read(ref _decodes), warmHits = Interlocked.Read(ref _warmHits),
        hotHits = _hotHits, uploads = _uploads, predictions = Interlocked.Read(ref _predictions),
        cancelled = Interlocked.Read(ref _cancelled), warmPayloadBytes = _warm.Bytes,
        texturePayloadBytes = _hot.Bytes, warmBudget = _warm.Limit, textureBudget = _hot.Limit,
        maxWorkerDecodeMs = _maxDecodeMs, maxMainUploadMs = _maxUploadMs
    };
    internal long Decodes => Interlocked.Read(ref _decodes);
    internal long Uploads => _uploads;
    internal long WarmHits => Interlocked.Read(ref _warmHits);
    internal long HotHits => _hotHits;
    internal bool Idle => _running is null && _demand is null && _prediction is null;
    internal long WarmBytes => _warm.Bytes;
    internal long TextureBytes => _hot.Bytes;

    internal void Request(Work work)
    {
        if (_stopped) return;
        _cancel?.Cancel();
        _demand = work with { Prediction = false };
        _prediction = null;
    }

    internal void Prefetch(long generation, string path)
    {
        if (!_stopped) _prediction = new(generation, path, true);
    }

    internal void Invalidate()
    {
        _demand = _prediction = null;
        _cancel?.Cancel();
    }

    // Called only after every scene surface has detached the old texture.
    internal void ReleaseCurrent()
    {
        _uncachedTexture?.Dispose();
        _uncachedTexture = null;
    }

    /// <summary>No Wait/Result on an unfinished task; at most one upload can occur per pump.</summary>
    internal void Pump(Action<Prepared> apply)
    {
        if (_stopped) return;
        if (_running is { IsCompleted: true } finished)
        {
            _running = null;
            _cancel?.Dispose();
            _cancel = null;
            using var result = finished.GetAwaiter().GetResult();
            if (!result.Prediction) apply(result);
        }
        if (_running is not null) return;
        var work = _demand ?? _prediction;
        if (work is null) return;
        if (_demand is not null) _demand = null;
        else _prediction = null;
        // No GPU object is accessed on the worker, including queries of texture dimensions.
        var hotDigests = _hot.KeysSnapshot();
        _cancel = new();
        var token = _cancel.Token;
        _running = Task.Run(() => Read(work, hotDigests, token));
    }

    /// <summary>Scene thread only. The caller must validate generation and actual current place first.</summary>
    internal ImageTexture? Texture(Prepared result)
    {
        if (_stopped || result.Digest is null) return null;
        if (_hot.TryGet(result.Digest, out var found)) { _hotHits++; return found; }
        if (result.Image is not { } image) return null;
        ReleaseCurrent();
        long start = Stopwatch.GetTimestamp();
        var texture = ImageTexture.CreateFromImage(image);
        _maxUploadMs = Math.Max(_maxUploadMs, Stopwatch.GetElapsedTime(start).TotalMilliseconds);
        _uploads++;
        if (!_hot.Put(result.Digest, texture, image.GetDataSize(), evict: true))
            _uncachedTexture = texture; // Oversized demand still works; not retained after leaving.
        return texture;
    }

    internal Prepared Read(Work work, HashSet<string> hotDigests, CancellationToken token)
    {
        Image? image = null;
        try
        {
            token.ThrowIfCancellationRequested();
            var bytes = ReadFile(work.Path, MaxFileBytes, token);
            Interlocked.Increment(ref _reads);
            Interlocked.Add(ref _readBytes, bytes.Length);
            if (work.Prediction) Interlocked.Increment(ref _predictions);
            ReadOnlySpan<byte> png = bytes;
            if (png.Length < 33 || !png[..8].SequenceEqual(new byte[] {137,80,78,71,13,10,26,10}) ||
                BinaryPrimitives.ReadUInt32BigEndian(png[8..]) != 13 || !png[12..16].SequenceEqual("IHDR"u8))
                return new(work.Generation, null, null, false, work.Prediction);
            uint width = BinaryPrimitives.ReadUInt32BigEndian(png[16..]);
            uint height = BinaryPrimitives.ReadUInt32BigEndian(png[20..]);
            if (width is 0 or > 4096 || height is 0 or > 4096 || (ulong)width * height > MaxPixels)
                return new(work.Generation, null, null, false, work.Prediction);
            string digest = Convert.ToHexString(SHA256.HashData(bytes));
            token.ThrowIfCancellationRequested();
            // #32 names the selected export by content. Check before either cache:
            // a valid PNG from the last scene is not necessarily the requested one.
            var name = Path.GetFileName(work.Path).AsSpan();
            if (name.Length == 3 + digest.Length + 4 && name.StartsWith("bg-", StringComparison.OrdinalIgnoreCase) &&
                name.EndsWith(".png", StringComparison.OrdinalIgnoreCase))
            {
                var expected = name[3..^4];
                // Ordinary user filenames remain replaceable, including non-hex labels.
                if (!expected.ContainsAnyExcept("0123456789abcdefABCDEF") &&
                    !expected.Equals(digest, StringComparison.OrdinalIgnoreCase))
                    return new(work.Generation, null, null, false, work.Prediction);
            }
            if (hotDigests.Contains(digest))
                return new(work.Generation, digest, null, false, work.Prediction);
            if (_warm.TryGet(digest, out var cached))
            {
                Interlocked.Increment(ref _warmHits);
                return new(work.Generation, digest, cached, false, work.Prediction);
            }
            long start = Stopwatch.GetTimestamp();
            image = new Image();
            var error = image.LoadPngFromBuffer(bytes);
            _maxDecodeMs = Math.Max(_maxDecodeMs, Stopwatch.GetElapsedTime(start).TotalMilliseconds);
            Interlocked.Increment(ref _decodes);
            token.ThrowIfCancellationRequested();
            if (error != Error.Ok || image.IsEmpty()) return new(work.Generation, null, null, false, work.Prediction);
            bool retained = _warm.Put(digest, image, image.GetDataSize(), evict: !work.Prediction);
            var result = new Prepared(work.Generation, digest, image, !retained, work.Prediction);
            image = null; // Cache or result now owns it.
            return result;
        }
        catch (OperationCanceledException)
        {
            Interlocked.Increment(ref _cancelled);
            // A cancelled demand is stale; use an impossible generation, never publish a failure over a newer view.
            return new(long.MinValue, null, null, false, work.Prediction);
        }
        catch (Exception error) when (ExpectedFailure(error))
        {
            return new(work.Generation, null, null, false, work.Prediction);
        }
        finally { image?.Dispose(); }
    }

    internal static bool ExpectedFailure(Exception error) =>
        error is IOException or InvalidDataException or UnauthorizedAccessException or ArgumentException or NotSupportedException;

    internal static byte[] ReadFile(string path, int limit, CancellationToken token = default)
    {
        if ((File.GetAttributes(path) & (FileAttributes.ReparsePoint | FileAttributes.Directory)) != 0)
            throw new InvalidDataException("Backdrop files must be regular local files.");
        using var stream = new FileStream(path, FileMode.Open, System.IO.FileAccess.Read, FileShare.Read);
        if (stream.Length < 1 || stream.Length > limit)
            throw new InvalidDataException("Backdrop file size is outside the limit.");
        var bytes = new byte[(int)stream.Length];
        int offset = 0;
        while (offset < bytes.Length)
        {
            token.ThrowIfCancellationRequested();
            int read = stream.Read(bytes, offset, Math.Min(65536, bytes.Length - offset));
            if (read == 0) throw new EndOfStreamException();
            offset += read;
        }
        if (stream.ReadByte() != -1) throw new InvalidDataException("Backdrop file changed while reading.");
        return bytes;
    }

    internal Task StopAsync()
    {
        if (_shutdown is not null) return _shutdown;
        _stopped = true;
        Invalidate();
        // GPU cleanup stays on the scene thread, even if no synchronization context survives exit.
        ReleaseCurrent();
        _hot.Clear();
        return _shutdown = DrainAsync();
    }

    private async Task DrainAsync()
    {
        try { if (_running is { } work) { using var result = await work.ConfigureAwait(false); } }
        finally
        {
            _running = null;
            _cancel?.Dispose(); _cancel = null;
            _warm.Clear();
        }
    }

    // Cache ownership is serial: warm on one worker; hot on scene thread.
    // A Prepared image is consumed before the next worker is started.
    private sealed class ByteCache<T>(long limit) where T : IDisposable
    {
        private sealed record Entry(string Key, T Value, long Bytes);
        private readonly Dictionary<string, LinkedListNode<Entry>> _entries = new(StringComparer.Ordinal);
        private readonly LinkedList<Entry> _lru = new();
        internal long Bytes { get; private set; }
        internal long Limit => limit;
        internal HashSet<string> KeysSnapshot() => new(_entries.Keys, StringComparer.Ordinal);
        internal bool TryGet(string key, out T value)
        {
            if (!_entries.TryGetValue(key, out var node)) { value = default!; return false; }
            _lru.Remove(node); _lru.AddLast(node); value = node.Value.Value; return true;
        }
        internal bool Put(string key, T value, long bytes, bool evict)
        {
            if (bytes > limit || (!evict && (bytes > limit - Bytes || _entries.Count >= 256))) return false;
            while ((bytes > limit - Bytes || _entries.Count >= 256) && _lru.First is { } first)
            {
                _lru.RemoveFirst(); _entries.Remove(first.Value.Key);
                Bytes -= first.Value.Bytes; first.Value.Value.Dispose();
            }
            _entries.Add(key, _lru.AddLast(new Entry(key, value, bytes)));
            Bytes += bytes; return true;
        }
        internal void Clear()
        {
            foreach (var item in _lru) item.Value.Dispose();
            _entries.Clear(); _lru.Clear(); Bytes = 0;
        }
    }
}

/// <summary>One-step prediction from observed transitions only, reset at every VM session.</summary>
internal sealed class BackdropPrediction
{
    private readonly Dictionary<string, string> _next = new(StringComparer.Ordinal);
    private Guid _session;
    private long _epoch;
    private string? _last;
    internal string? Observe(Guid session, string? place, long epoch = 0)
    {
        if (session != _session || epoch != _epoch)
        {
            _next.Clear(); _last = null; _session = session; _epoch = epoch;
        }
        if (place is null) { _last = null; return null; }
        if (_last is { } previous && previous != place)
        {
            // The existing profile has at most 128 scene keys; keep this bound independent of callers.
            if (_next.Count < 128 || _next.ContainsKey(previous)) _next[previous] = place;
        }
        _last = place;
        return _next.GetValueOrDefault(place);
    }
}
