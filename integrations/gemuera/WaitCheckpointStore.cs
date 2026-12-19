#nullable enable
using System;
using System.Globalization;
using System.IO;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

// Identity and payload come from the VM resume adapter, not the displayed request.
internal sealed record CheckpointNode(Guid Branch, long Ordinal, string ContentRevision, string Continuation);
internal sealed record WaitCheckpoint(int Version, CheckpointNode Node, byte[] Payload);

internal sealed class WaitCheckpointStore(string folder)
{
    private CheckpointNode? _lastAutomatic;

    internal bool SaveAutomatic(CheckpointNode node, Func<byte[]> capture)
    {
        if (_lastAutomatic == node) return false;
        Write(PathFor(null), node, capture(), keepPrevious: false);
        _lastAutomatic = node;
        return true;
    }

    internal void SaveManual(int slot, CheckpointNode node, byte[] payload) =>
        Write(PathFor(slot), node, payload, keepPrevious: true);

    internal WaitCheckpoint Read(int? slot, string contentRevision) =>
        ReadVersion(PathFor(slot), contentRevision);

    internal WaitCheckpoint ReadPreviousManual(int slot, string contentRevision) =>
        ReadVersion(PathFor(slot) + ".previous", contentRevision);

    private static WaitCheckpoint ReadVersion(string path, string contentRevision)
    {
        using var stream = File.OpenRead(path);
        var result = JsonSerializer.Deserialize<WaitCheckpoint>(stream);
        if (result is not { Version: 1, Node: { } node, Payload.Length: > 0 } ||
            node.ContentRevision != contentRevision)
            throw new InvalidDataException("The checkpoint is incomplete or belongs to another content revision.");
        return result;
    }

    private string PathFor(int? slot)
    {
        if (slot is < 0) throw new ArgumentOutOfRangeException(nameof(slot));
        return Path.Combine(folder, slot is null ? "automatic.checkpoint" :
            "manual-" + slot.Value.ToString(CultureInfo.InvariantCulture) + ".checkpoint");
    }

    private static void Write(string target, CheckpointNode node, byte[] payload, bool keepPrevious)
    {
        if (node.Branch == Guid.Empty || node.Ordinal < 0 || string.IsNullOrWhiteSpace(node.ContentRevision) ||
            string.IsNullOrWhiteSpace(node.Continuation) || payload.Length == 0)
            throw new ArgumentException("A VM-provided continuation and payload are required.");
        Directory.CreateDirectory(Path.GetDirectoryName(target)!);
        var temporary = target + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            using (var stream = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                JsonSerializer.Serialize(stream, new WaitCheckpoint(1, node, payload));
                stream.Flush(flushToDisk: true);
            }
            if (keepPrevious && File.Exists(target))
                File.Replace(temporary, target, target + ".previous");
            else
                File.Move(temporary, target, overwrite: !keepPrevious);
        }
        finally { File.Delete(temporary); }
    }
}
