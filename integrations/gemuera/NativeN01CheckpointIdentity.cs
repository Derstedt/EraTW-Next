#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using MinorShift.Emuera;
using MinorShift.Emuera.GameProc;

namespace EraTW.Next.GEmuera;

internal static class NativeN01CheckpointIdentity
{
    // The N01 loader validates the pack bytes against the launcher digest before
    // registering this synthetic title. Do not bind based on an option alone.
    internal static bool Loaded() =>
        ErbLoader.N01Selected &&
        GlobalStatic.LabelDictionary?.GetNonEventLabel("SYSTEM_TITLE")?.Position?.Filename is { } file &&
        file.StartsWith("N01-", StringComparison.Ordinal) && file.EndsWith(".ir39", StringComparison.Ordinal);

    internal static string? Read(string root, string slots)
    {
        var pack = Environment.GetEnvironmentVariable("ERATW_N01_PACK");
        var digest = Environment.GetEnvironmentVariable("ERATW_N01_SHA256");
        if (pack is null || digest is not { Length: 64 } ||
            digest.Any(c => !(c is >= '0' and <= '9' or >= 'a' and <= 'f')) ||
            !Path.IsPathFullyQualified(pack) || !Path.IsPathFullyQualified(slots)) return null;
        try
        {
            // The verified mount uses one disposable directory for game, pack
            // and Godot profiles. Checkpoints must outlive it, outside that tree.
            var session = Path.GetDirectoryName(Path.GetFullPath(pack))!;
            if (Path.GetDirectoryName(Path.TrimEndingDirectorySeparator(Path.GetFullPath(root))) is not { } parent ||
                !Path.TrimEndingDirectorySeparator(Path.GetFullPath(parent)).Equals(session,
                    OperatingSystem.IsWindows() ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal) ||
                Contains(session, slots) || Contains(slots, session)) return null;
            for (DirectoryInfo? dir = new(Path.GetFullPath(slots)); dir is not null; dir = dir.Parent)
                if (dir.Attributes != (FileAttributes)(-1) && (dir.Attributes & FileAttributes.ReparsePoint) != 0)
                    return null;

            var tables = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            var csv = Path.Combine(root, "CSV");
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0 ||
                (File.GetAttributes(csv) & FileAttributes.ReparsePoint) != 0) return null;
            foreach (string entry in Directory.EnumerateFileSystemEntries(csv))
            {
                var attributes = File.GetAttributes(entry);
                if ((attributes & FileAttributes.ReparsePoint) != 0) return null;
                if ((attributes & FileAttributes.Directory) != 0)
                {
                    if (!Path.GetFileName(entry).Equals("Chara", StringComparison.OrdinalIgnoreCase)) return null;
                    foreach (string character in Directory.EnumerateFileSystemEntries(entry))
                        if (!Add(character)) return null;
                }
                else if (!Add(entry)) return null;
            }
            return tables.ContainsKey("GAMEBASE.CSV") ? JsonSerializer.Serialize(new { digest, tables }) : null;

            bool Add(string file)
            {
                if ((File.GetAttributes(file) & (FileAttributes.ReparsePoint | FileAttributes.Directory)) != 0 ||
                    !Path.GetExtension(file).Equals(".csv", StringComparison.OrdinalIgnoreCase)) return false;
                using var stream = File.OpenRead(file);
                return tables.TryAdd(Path.GetRelativePath(csv, file).Replace('\\', '/'),
                    Convert.ToHexString(SHA256.HashData(stream)));
            }
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return null;
        }
    }

    private static bool Contains(string folder, string path)
    {
        string relative = Path.GetRelativePath(folder, path);
        return !Path.IsPathRooted(relative) && relative != ".." &&
            !relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal);
    }
}
