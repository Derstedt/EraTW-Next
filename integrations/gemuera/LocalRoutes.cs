#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

// A private local map annotates native options; it never offers new options or performs movement.
internal sealed record LocalRoute(long Area, long Room, string SourceFile, int SourceLine,
    string Function, string Value, string Label, long ToArea, long ToRoom);

internal sealed class LocalRoutes(LocalRoute[] routes)
{
    internal static LocalRoutes Load(string path)
    {
        using var input = File.OpenRead(path);
        if (input.Length > 64 * 1024) throw new InvalidDataException("Route map exceeds 64 KiB.");
        var rows = JsonSerializer.Deserialize<LocalRoute[]>(input) ?? throw new InvalidDataException("Expected route entries.");
        if (rows.Any(r => r is null || r.Area < 0 || r.Room < 0 || r.ToArea < 0 || r.ToRoom < 0 ||
            r.SourceLine <= 0 || string.IsNullOrEmpty(r.SourceFile) ||
            string.IsNullOrEmpty(r.Function) || string.IsNullOrEmpty(r.Value) || string.IsNullOrWhiteSpace(r.Label)))
            throw new InvalidDataException("Every route needs exact origin, wait, input and destination.");
        return new(rows);
    }

    internal (NativeChoice Choice, LocalRoute Route)[] Exits(NativeFrame frame) =>
        frame.Choices.Select(choice => (Choice: choice, Route: Match(frame, choice)))
            .Where(exit => exit.Route is not null).Select(exit => (exit.Choice, exit.Route!)).ToArray();

    internal static (NativeChoice Choice, long Area, long Room)[] NativeExits(NativeFrame frame)
    {
        if (frame is not { Ended: false, Error: null, RequestId: >= 0, Region.Status: "observed" })
            return [];
        return frame.Region.Candidates
            .Where(exit => exit is { Kind: "exit", Unambiguous: true, Area: not null, Room: not null } &&
                exit.Availability != "gate-denied" && exit.ChoiceIndex >= 0 && exit.ChoiceIndex < frame.Choices.Length &&
                frame.Choices[exit.ChoiceIndex] is { } choice && choice.Value == exit.Value && choice.Label == exit.Label &&
                frame.Choices.Count(option => option.Value == exit.Value) == 1)
            .Select(exit => (frame.Choices[exit.ChoiceIndex], exit.Area!.Value, exit.Room!.Value)).ToArray();
    }

    internal LocalRoute? Match(NativeFrame frame, NativeChoice choice)
    {
        if (frame is not { Ended: false, Error: null, RequestId: >= 0 } ||
            frame.InputType is not ("IntValue" or "StrValue") || string.IsNullOrWhiteSpace(choice.Label) ||
            frame.Choices.Count(c => c.Value == choice.Value) != 1 ||
            !frame.Choices.Contains(choice) ||
            NativeStatus.ReadNumber(frame, "area") is not long area ||
            NativeStatus.ReadNumber(frame, "room") is not long room)
            return null;
        LocalRoute? match = null;
        foreach (var route in routes)
        {
            if (route.Area != area || route.Room != room || route.SourceLine != frame.SourceLine ||
                route.SourceFile != frame.SourceFile || route.Function != frame.FunctionName ||
                route.Value != choice.Value || route.Label != choice.Label)
                continue;
            if (match is not null) return null;
            match = route;
        }
        return match;
    }
}
