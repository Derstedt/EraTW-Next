#nullable enable
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;

namespace EraTW.Next.GEmuera;

/// <summary>
/// Single-consumer cursor. At most one page is prefetched; disk IO and JSON
/// decoding never run on the caller's UI thread. The journal retains the rest.
/// Disposing a cursor does not close or delete its session's history.
/// </summary>
internal sealed class PresentationCursor : IDisposable
{
    private const int PageSize = 64;
    private readonly PresentationJournal _journal;
    private readonly Action<NativeEvent>? _observeKojo;
    private readonly CancellationTokenSource _stop = new();
    private Task<IReadOnlyList<NativeEvent>>? _loading;
    private IReadOnlyList<NativeEvent>? _page;
    private int _pageIndex;
    private bool _disposed;
    private double _maximumReadMs;
    private int _lastReadThreadId;
    public long Position { get; private set; }
    public double MaximumReadMs => Volatile.Read(ref _maximumReadMs);
    internal int LastReadThreadId => Volatile.Read(ref _lastReadThreadId);

    public PresentationCursor(PresentationJournal journal, Action<NativeEvent>? observeKojo = null)
    {
        _journal = journal;
        _observeKojo = observeKojo;
    }

    public bool TryTake(out NativeEvent entry)
    {
        ObjectDisposedException.ThrowIf(_disposed, this);
        entry = null!;
        if (_page is not null && _pageIndex < _page.Count)
        {
            entry = _page[_pageIndex++];
            if (entry.SessionId != _journal.SessionId || entry.Sequence != Position + 1)
                throw new InvalidOperationException("Presentation cursor encountered an identity or sequence gap.");
            Position++;
            // Semantic records share the ordered journal but do not mutate the old screen.
            // Full-history readers retain them; unknown operations are still NOT ignored.
            if (entry.Kind == "kojo")
            {
                if (entry.Kojo is null) throw new InvalidOperationException("Missing kojo trace.");
                _observeKojo?.Invoke(entry);
                return TryTake(out entry); // At most one bounded page before the next async read.
            }
            return true;
        }
        _page = null;
        if (_loading is not null)
        {
            if (!_loading.IsCompleted) return false;
            var loading = _loading;
            _loading = null;
            _page = loading.GetAwaiter().GetResult(); // Completed task only; cannot wait on IO.
            _pageIndex = 0;
            if (_page.Count != 0) return TryTake(out entry);
        }
        if (Position < _journal.Count)
        {
            long first = Position;
            _loading = Task.Run(() =>
            {
                Volatile.Write(ref _lastReadThreadId, Environment.CurrentManagedThreadId);
                long start = Stopwatch.GetTimestamp();
                try { return _journal.ReadPage(first, PageSize); }
                finally
                {
                    Volatile.Write(ref _maximumReadMs, Math.Max(_maximumReadMs,
                        Stopwatch.GetElapsedTime(start).TotalMilliseconds));
                }
            }, _stop.Token);
        }
        return false;
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        _stop.Cancel();
        _page = null;
        if (_loading is { } loading)
        {
            // A bounded read already executing may finish after a session switch.
            // Observe its failure without delivering it into the new session.
            _ = loading.ContinueWith(t => { _ = t.Exception; },
                CancellationToken.None, TaskContinuationOptions.OnlyOnFaulted |
                TaskContinuationOptions.ExecuteSynchronously, TaskScheduler.Default);
        }
        _stop.Dispose();
    }
}
