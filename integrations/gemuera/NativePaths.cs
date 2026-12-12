#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace EraTW.Next.GEmuera;

/// <summary>Resolve legacy case-insensitive file references on case-sensitive hosts.</summary>
internal static class NativePaths
{
    public static string Resolve(string path, bool directory = false)
    {
        if (string.IsNullOrEmpty(path) || (directory ? Directory.Exists(path) : File.Exists(path)))
            return path;
        string original = path, current = Path.GetFullPath(path);
        var remaining = new Stack<string>();
        while (!Directory.Exists(current))
        {
            var parent = Path.GetDirectoryName(current);
            if (string.IsNullOrEmpty(parent) || parent == current) return original;
            remaining.Push(Path.GetFileName(current));
            current = parent;
        }
        while (remaining.Count > 0)
        {
            string part = remaining.Pop();
            string exact = Path.Combine(current, part);
            if (File.Exists(exact) || Directory.Exists(exact))
            {
                current = exact;
                continue;
            }
            if (!Directory.Exists(current)) return original;
            var matches = Directory.EnumerateFileSystemEntries(current)
                .Where(entry => string.Equals(Path.GetFileName(entry), part, StringComparison.OrdinalIgnoreCase))
                .Take(2).ToArray();
            if (matches.Length == 0) return original;
            if (matches.Length > 1) throw new IOException("Ambiguous legacy path: " + original);
            current = matches[0];
        }
        if (!(directory ? Directory.Exists(current) : File.Exists(current))) return original;
        // Upstream concatenates CSV/ERB roots with leaf names. Preserve the
        // caller's trailing separator as well as the resolved physical spelling.
        return directory && Path.EndsInDirectorySeparator(original)
            ? Path.TrimEndingDirectorySeparator(current) + Path.DirectorySeparatorChar : current;
    }
}
