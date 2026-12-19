#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

// Opt-in local game root, never the legacy save folder or an arbitrary installed pack.
internal static class NativeContentCheckpointIdentity
{
    internal static string? Read(string root)
    {
        try
        {
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0) return null;
            var files = new SortedDictionary<string, string>(StringComparer.Ordinal);
            var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var directories = new Stack<string>();
            foreach (string path in Directory.EnumerateFileSystemEntries(root))
            {
                string name = Path.GetFileName(path).ToUpperInvariant();
                var attributes = File.GetAttributes(path);
                if ((attributes & FileAttributes.ReparsePoint) != 0 || !paths.Add(name)) return null;
                if ((attributes & FileAttributes.Directory) != 0)
                {
                    if (name is "ERB" or "CSV" or "RESOURCES" or "LANG") directories.Push(path);
                    else if (name == "DEBUG")
                    {
                        // Process.cs appends startup timings here. This log is
                        // neither game input nor part of the checkpoint world.
                        foreach (string debugFile in Directory.EnumerateFileSystemEntries(path))
                            if (!Path.GetFileName(debugFile).Equals("load_times.log", StringComparison.OrdinalIgnoreCase) ||
                                (File.GetAttributes(debugFile) & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
                                return null;
                    }
                    else if (name == "SAV")
                    {
                        foreach (var save in Directory.EnumerateFileSystemEntries(path))
                            if ((File.GetAttributes(save) & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0 ||
                                !Path.GetExtension(save).Equals(".sav", StringComparison.OrdinalIgnoreCase)) return null;
                    }
                    else return null;
                }
                else if (name is "EMUERA.CONFIG" or "SETTING.JSON") AddFile(path);
                else if (name is not ("EMUERA.LOG" or "EMUERA_STARTUP_ERRORS.LOG")) return null;
            }
            bool hasScript = false, hasGameBase = false;
            while (directories.TryPop(out string? folder))
                foreach (string path in Directory.EnumerateFileSystemEntries(folder))
                {
                    string relative = Relative(path);
                    var attributes = File.GetAttributes(path);
                    if ((attributes & FileAttributes.ReparsePoint) != 0 || !paths.Add(relative)) return null;
                    if ((attributes & FileAttributes.Directory) != 0) { directories.Push(path); continue; }
                    if (relative.StartsWith("ERB/", StringComparison.OrdinalIgnoreCase) &&
                        Path.GetExtension(path).Equals(".erb", StringComparison.OrdinalIgnoreCase)) hasScript = true;
                    if (relative.Equals("CSV/GAMEBASE.CSV", StringComparison.OrdinalIgnoreCase)) hasGameBase = true;
                    AddFile(path);
                }
            return hasScript && hasGameBase ? JsonSerializer.Serialize(files) : null;

            string Relative(string file) => Path.GetRelativePath(root, file).Replace(Path.DirectorySeparatorChar, '/');
            void AddFile(string file)
            {
                using var stream = File.OpenRead(file);
                files.Add(Relative(file), Convert.ToHexString(SHA256.HashData(stream)));
            }
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return null;
        }
    }
}
