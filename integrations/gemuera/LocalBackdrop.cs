#nullable enable
using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

// Consumer of tools/content/backdrops.py's content-addressed local export, not a map authority.
internal sealed class LocalBackdrop(string folder, string observation, Dictionary<string, string> scenes)
{
    internal static LocalBackdrop Load(string profile)
    {
        using var stream = File.OpenRead(profile);
        if (stream.Length > 32 * 1024) throw new InvalidDataException("Backdrop profile exceeds 32 KiB.");
        using var json = JsonDocument.Parse(stream);
        var root = json.RootElement;
        string observation = root.GetProperty("observation").GetString()!;
        var scenes = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var item in root.GetProperty("scenes").EnumerateObject())
        {
            string? name = item.Value.GetString();
            if (name is null || name.Length != 71 || !name.StartsWith("bg-", StringComparison.Ordinal) ||
                !name.EndsWith(".png", StringComparison.Ordinal) || !name.AsSpan(3, 64).ToString().All(Uri.IsHexDigit) ||
                !scenes.TryAdd(item.Name, name))
                throw new InvalidDataException("Backdrop must be a unique content-addressed PNG export.");
        }
        if (string.IsNullOrEmpty(observation) || scenes.Count == 0)
            throw new InvalidDataException("Backdrop observation and scenes are required.");
        return new(Path.GetDirectoryName(Path.GetFullPath(profile))!, observation, scenes);
    }

    internal string? Select(NativeFrame? frame)
    {
        if (frame is not { Ended: false, Error: null, RequestId: >= 0, World: { } world }) return null;
        object? value = world.Values.FirstOrDefault(v => v.Key == observation && v.Available)?.Value;
        string? key = value switch
        {
            long n => n.ToString(CultureInfo.InvariantCulture),
            string s => s,
            JsonElement j when j.ValueKind == JsonValueKind.Number && j.TryGetInt64(out long n) =>
                n.ToString(CultureInfo.InvariantCulture),
            JsonElement j when j.ValueKind == JsonValueKind.String => j.GetString(),
            _ => null
        };
        return key is not null && scenes.TryGetValue(key, out var name) ? name : null;
    }

    internal byte[] Read(string name)
    {
        if (!scenes.ContainsValue(name)) throw new InvalidDataException("Unknown backdrop.");
        using var file = File.OpenRead(Path.Combine(folder, name));
        if (file.Length is < 33 or > 12 * 1024 * 1024) throw new InvalidDataException("Invalid backdrop size.");
        var data = new byte[file.Length];
        file.ReadExactly(data);
        if (!Convert.ToHexString(SHA256.HashData(data)).AsSpan().Equals(name.AsSpan(3, 64), StringComparison.OrdinalIgnoreCase) ||
            !data.AsSpan(0, 8).SequenceEqual(new byte[] {137, 80, 78, 71, 13, 10, 26, 10}) ||
            !data.AsSpan(12, 4).SequenceEqual("IHDR"u8))
            throw new InvalidDataException("Backdrop no longer matches the exported PNG.");
        uint w = BinaryPrimitives.ReadUInt32BigEndian(data.AsSpan(16, 4));
        uint h = BinaryPrimitives.ReadUInt32BigEndian(data.AsSpan(20, 4));
        if (w is 0 or > 4096 || h is 0 or > 4096 || (ulong)w * h > 8_400_000)
            throw new InvalidDataException("Invalid backdrop dimensions.");
        return data;
    }
}
