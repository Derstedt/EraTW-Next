#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

// Only the repository's composed, neutral integration fixture; not a general
// installation or patch manifest. Private slots are outside this verified root.
internal static class NativeFixtureCheckpointIdentity
{
    private const string Fixture = "Next/fixture/";
    private const string PinnedHost = "ff3ce7e090f33c8f935878765e345e9cf1b8904c";

    internal static string? ReadStatic(string projectRoot, string selectedRoot)
    {
        string root = Path.TrimEndingDirectorySeparator(Path.GetFullPath(Path.Combine(projectRoot, Fixture)));
        if (!string.Equals(root, Path.TrimEndingDirectorySeparator(Path.GetFullPath(selectedRoot)),
                OperatingSystem.IsWindows() ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal))
            return null;
        try
        {
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0) return null;
            using var marker = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(projectRoot, ".next-overlay.json")));
            if (marker.RootElement.GetProperty("upstream").GetString() != PinnedHost) return null;
            var files = new SortedDictionary<string, string>(StringComparer.Ordinal);
            foreach (var entry in marker.RootElement.GetProperty("files").EnumerateObject())
            {
                if (!entry.Name.StartsWith(Fixture, StringComparison.Ordinal)) continue;
                var relative = entry.Name[Fixture.Length..];
                var parts = relative.Split('/');
                if (parts.Length < 2 || parts[0] is not ("ERB" or "CSV" or "resources") ||
                    relative.Contains('\\') || relative.Contains(':') ||
                    parts.Any(part => part is "" or "." or "..")) return null;
                files.Add(relative, entry.Value.GetString()!);
            }
            if (!files.ContainsKey("ERB/MAIN.ERB") || !files.ContainsKey("CSV/GAMEBASE.CSV")) return null;

            // Managed fixture files are exact. Do not let an unlisted ERB,
            // CSV config, resource or plugin enter the checkpoint identity.
            var options = new EnumerationOptions { RecurseSubdirectories = true, AttributesToSkip = 0 };
            foreach (var item in Directory.EnumerateFileSystemEntries(root))
            {
                var name = Path.GetFileName(item);
                if ((File.GetAttributes(item) & FileAttributes.ReparsePoint) != 0) return null;
                if (name is "ERB" or "CSV" or "resources")
                {
                    foreach (var child in Directory.EnumerateFileSystemEntries(item, "*", options))
                    {
                        var attr = File.GetAttributes(child);
                        if ((attr & FileAttributes.ReparsePoint) != 0) return null;
                        if ((attr & FileAttributes.Directory) != 0) continue;
                        string relative = Path.GetRelativePath(root, child).Replace('\\', '/');
                        if (files.TryGetValue(relative, out var expected))
                        {
                            if (Hash(child) != expected) return null;
                        }
                        else if (!(relative.EndsWith(".import", StringComparison.Ordinal) && files.ContainsKey(relative[..^7])) &&
                            relative != "CSV/GAMEBASE.986430.translation") return null;
                        else files.Add(relative, Hash(child));
                    }
                }
                else if (name == "emuera.config" && File.Exists(item)) files.Add(name, Hash(item));
                else if (name is "setting.json" or "emuera.log" or "emuera_startup_errors.log" && File.Exists(item)) continue;
                else return null;
            }
            if (files.Keys.Any(file => !File.Exists(Path.Combine(root, file)))) return null;
            return JsonSerializer.Serialize(files);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException
                                 or ArgumentException or KeyNotFoundException or InvalidOperationException)
        {
            return null;
        }
    }

    internal static string Complete(string staticInputs, string coreProfile, object effectiveSettings, Guid host, Guid core) =>
        Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(
            new { Format = "next-fixture-1", staticInputs, coreProfile, effectiveSettings, host, core })));

    private static string Hash(string file)
    {
        using var input = File.OpenRead(file);
        return Convert.ToHexString(SHA256.HashData(input)).ToLowerInvariant();
    }
}
