#nullable enable
using System;
using System.Collections.Generic;
using System.Buffers.Binary;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Threading;

namespace EraTW.Next.GEmuera;

/// <summary>
/// A local presentation history, NOT world state or a save format.
/// Append never waits for Godot, calls observers, or enters an engine lock.
/// Slow readers use disk, not an unbounded in-memory queue. One sparse offset
/// per 256 records supports bounded-page replay without retaining payloads.
/// </summary>
internal sealed class PresentationJournal : IDisposable
{
    private const int Stride = 256;
    private static readonly byte[] Magic = Encoding.ASCII.GetBytes("ETNLOG01");
    private readonly object _gate = new();
    private readonly List<long> _index = new();
    private FileStream? _writer;
    private long _count;
    private Exception? _fault;

    public string Path { get; }
    public Guid SessionId { get; }
    public long Count => Volatile.Read(ref _count);
    internal int IndexEntries { get { lock (_gate) return _index.Count; } }

    public PresentationJournal(string path, Guid session)
    {
        Path = System.IO.Path.GetFullPath(path);
        SessionId = session;
        _writer = new FileStream(Path, FileMode.CreateNew, FileAccess.Write,
            FileShare.Read, 65536, FileOptions.SequentialScan);
        try
        {
            _writer.Write(Magic);
            _writer.Write(session.ToByteArray());
            _writer.Flush();
        }
        catch { _writer.Dispose(); _writer = null; throw; }
    }

    private PresentationJournal(string path)
    {
        Path = System.IO.Path.GetFullPath(path);
        using var file = OpenReader();
        using var reader = new BinaryReader(file, Encoding.UTF8, leaveOpen: true);
        if (!reader.ReadBytes(Magic.Length).AsSpan().SequenceEqual(Magic))
            throw new InvalidDataException("Not an EraTW presentation journal.");
        var id = reader.ReadBytes(16);
        if (id.Length != 16) throw new InvalidDataException("Truncated journal identity.");
        SessionId = new Guid(id);
        while (file.Position < file.Length)
        {
            long offset = file.Position;
            int size = ReadSize(reader);
            if (_count % Stride == 0) _index.Add(offset);
            file.Seek(size, SeekOrigin.Current);
            _count++;
        }
    }

    public static PresentationJournal OpenReadOnly(string path) => new(path);

    public NativeEvent Append(string kind, string text = "", int count = 0,
        NativeSource? source = null, NativeFrame? state = null, KojoTrace? kojo = null,
        System.Collections.Immutable.ImmutableArray<KojoSpan>? spans = null, NativeLineShape? line = null,
        System.Collections.Immutable.ImmutableArray<int>? menuBreaks = null)
    {
        lock (_gate)
        {
            if (_fault is not null) throw new IOException("Journal previously failed.", _fault);
            var writer = _writer ?? throw new InvalidOperationException("Journal is closed for writing.");
            var entry = new NativeEvent(SessionId, checked(_count + 1), kind, text, count, source, state)
                { Kojo = kojo, KojoSpans = spans, Line = line, MenuBreaks = menuBreaks };
            byte[] payload = JsonSerializer.SerializeToUtf8Bytes(entry);
            long offset = writer.Position;
            try
            {
                Span<byte> header = stackalloc byte[4];
                BinaryPrimitives.WriteInt32LittleEndian(header, payload.Length);
                writer.Write(header);
                writer.Write(payload);
                if (_count % Stride == 0) _index.Add(offset);
                Volatile.Write(ref _count, _count + 1);
                return entry;
            }
            catch (Exception error) { _fault = error; throw; }
        }
    }

    /// <param name="first">Zero-based event offset, not an engine line number.</param>
    public IReadOnlyList<NativeEvent> ReadPage(long first, int limit = 64)
    {
        if (first < 0 || limit <= 0) throw new ArgumentOutOfRangeException(nameof(first));
        long available, offset, indexed;
        lock (_gate)
        {
            if (first >= _count) return Array.Empty<NativeEvent>();
            // Publish buffered bytes before advertising the committed read window.
            _writer?.Flush();
            available = Math.Min((long)limit, _count - first);
            indexed = first / Stride * Stride;
            offset = _index[checked((int)(first / Stride))];
        }
        using var file = OpenReader();
        using var reader = new BinaryReader(file, Encoding.UTF8, leaveOpen: true);
        file.Position = offset;
        for (long i = indexed; i < first; i++) file.Seek(ReadSize(reader), SeekOrigin.Current);
        var result = new List<NativeEvent>(checked((int)available));
        for (long i = 0; i < available; i++)
        {
            var entry = JsonSerializer.Deserialize<NativeEvent>(reader.ReadBytes(ReadSize(reader)))
                ?? throw new InvalidDataException("Null presentation record.");
            if (entry.SessionId != SessionId || entry.Sequence != first + i + 1)
                throw new InvalidDataException("Presentation session or sequence mismatch.");
            result.Add(entry);
        }
        return result;
    }

    private FileStream OpenReader() => new(Path, FileMode.Open, FileAccess.Read,
        FileShare.ReadWrite, 65536, FileOptions.SequentialScan);

    private static int ReadSize(BinaryReader reader)
    {
        if (reader.BaseStream.Length - reader.BaseStream.Position < sizeof(int))
            throw new InvalidDataException("Truncated presentation record header.");
        int size = reader.ReadInt32();
        if (size <= 0 || size > reader.BaseStream.Length - reader.BaseStream.Position)
            throw new InvalidDataException("Truncated or invalid presentation record.");
        return size;
    }

    public void Dispose()
    {
        lock (_gate)
        {
            // ReadPage remains usable after close, including for the previous session.
            var writer = _writer;
            _writer = null;
            if (writer is not null)
            {
                try { writer.Flush(); }
                finally { writer.Dispose(); }
            }
        }
    }
}
