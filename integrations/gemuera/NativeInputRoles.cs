#nullable enable
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

// Explicit local integration declarations, NOT a guess from a function name
// or an AI's slot. Future gameplay hooks can provide the same native actor.
internal static class NativeInputRoles
{
    private sealed record Point(string File, string Function, string Revision, string ActorKey);
    private sealed record BoundPoint(Point Point, string FullPath, string Basename);
    private static ImmutableArray<BoundPoint> _points = [];

    public static void Configure(string? profile, string gameRoot)
    {
        if (profile is null) { _points = []; return; }
        Point[] points;
        try { points = JsonSerializer.Deserialize<Point[]>(System.IO.File.ReadAllBytes(profile))
            ?? throw new InvalidDataException("NPC points must be an array."); }
        catch (JsonException error) { throw new InvalidDataException("Invalid NPC point configuration.", error); }
        string root = Path.GetFullPath(gameRoot);
        var bound = ImmutableArray.CreateBuilder<BoundPoint>();
        var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var basenameCounts = points.Length == 0 ? new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase) :
            Directory.EnumerateFiles(NativePaths.Resolve(Path.Combine(root, "ERB"), true), "*", SearchOption.AllDirectories)
                .GroupBy(p => Path.GetFileName(p), StringComparer.OrdinalIgnoreCase)
                .ToDictionary(g => g.Key, g => g.Count(), StringComparer.OrdinalIgnoreCase);
        foreach (var point in points)
        {
            if (point is null || string.IsNullOrWhiteSpace(point.File) ||
                string.IsNullOrWhiteSpace(point.Function) || string.IsNullOrWhiteSpace(point.ActorKey) ||
                point.Revision is null || point.Revision.Length != 64 || !point.Revision.All(Uri.IsHexDigit) ||
                point.File.Contains('\\') || Path.IsPathRooted(point.File) ||
                point.File.Split('/').Any(p => p is "" or "." or "..") ||
                !point.File.StartsWith("ERB/", StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("NPC points require an exact ERB path, function, revision and actor observation.");
            string file = NativePaths.Resolve(Path.GetFullPath(Path.Combine(root, point.File)));
            string basename = Path.GetFileName(file);
            // The pinned VM may report a basename. Only accept that spelling
            // when it identifies one source, never whichever variant is first.
            if (!basenameCounts.TryGetValue(basename, out int count) || count != 1 ||
                !names.Add(basename + "\0" + point.Function) || !RevisionMatches(file, point.Revision))
                throw new InvalidDataException("NPC point source is changed, ambiguous, or duplicated.");
            bound.Add(new(point, file, basename));
        }
        _points = bound.ToImmutable();
    }

    private static BoundPoint? Find(NativeFrame frame) => _points.FirstOrDefault(p =>
        frame.FunctionName.Equals(p.Point.Function, StringComparison.OrdinalIgnoreCase) &&
        (frame.SourceFile.Equals(p.Basename, StringComparison.OrdinalIgnoreCase) ||
         frame.SourceFile.Replace('\\', '/').Equals(p.Point.File, StringComparison.OrdinalIgnoreCase) ||
         frame.SourceFile.Replace('\\', '/').Equals(p.FullPath.Replace('\\', '/'), StringComparison.OrdinalIgnoreCase)));

    public static NativeInputActor Capture(NativeFrame frame)
    {
        var bound = Find(frame);
        if (bound is null) return new("player");
        var values = frame.World?.Values.Where(v => v.Key == bound.Point.ActorKey && v.Available).ToArray();
        if (values is not { Length: 1 } || values[0].Value is null)
            return new("unavailable", bound.Point.ActorKey, Error: "NPC identity is unavailable.");
        return new("npc", bound.Point.ActorKey, JsonSerializer.Serialize(values[0].Value));
    }

    public static bool IsCurrent(NativeFrame frame)
    {
        if (frame.InputActor.Kind == "player") return true;
        var bound = Find(frame);
        return frame.InputActor.Kind == "npc" && bound is not null &&
            RevisionMatches(bound.FullPath, bound.Point.Revision);
    }

    private static bool RevisionMatches(string file, string revision)
    {
        try
        {
            using var stream = System.IO.File.OpenRead(file);
            return Convert.ToHexString(SHA256.HashData(stream)).Equals(revision, StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return false; }
    }
}
