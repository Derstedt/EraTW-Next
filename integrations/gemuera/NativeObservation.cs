#nullable enable
using System;
using System.Collections.Immutable;
using System.IO;
using System.Linq;
using System.Text.Json;
using MinorShift.Emuera;
using MinorShift.Emuera.Sub;
using MinorShift.Emuera.GameData.Variable;

namespace EraTW.Next.GEmuera;

// Private observation profile, not a world-state store or expression language.
internal static class NativeObservation
{
    private static ImmutableArray<NativeWatch> _watches = [
        new("day", "DAY", [0]), new("time", "TIME", [0]),
        new("master", "MASTER", [0]), new("target", "TARGET", [0]),
        new("masterName", "NAME", [], "master"), new("masterCallName", "CALLNAME", [], "master"),
        new("targetName", "NAME", [], "target"), new("targetCallName", "CALLNAME", [], "target"),
        new("selectedCommand", "SELECTCOM", [0])
    ];

    public static void Configure(string path)
    {
        var watches = JsonSerializer.Deserialize<NativeWatch[]>(File.ReadAllBytes(path))
            ?? throw new InvalidDataException("Observation profile must be an array.");
        var keys = new System.Collections.Generic.HashSet<string>(StringComparer.Ordinal);
        foreach (var watch in watches)
        {
            if (watch is null || string.IsNullOrWhiteSpace(watch.Key) || !keys.Add(watch.Key) ||
                string.IsNullOrWhiteSpace(watch.Variable) || watch.Indices is null ||
                watch.Indices.Length > 4 || watch.Indices.Any(i => i < 0) ||
                watch.Character is not (null or "master" or "target"))
                throw new InvalidDataException("Invalid or duplicate observation watch.");
            // Resolving function locals can allocate a local array. This read-only
            // observer therefore admits ordinary global/character tokens only.
            string name = watch.Variable.ToUpperInvariant();
            if (name is "LOCAL" or "LOCALS" or "LOCALF" or "ARG" or "ARGS" or "ARGF" ||
                name.IndexOfAny([':', '@', '(', ')', '[', ']']) >= 0)
                throw new InvalidDataException("Watches are variable names, not expressions or locals.");
        }
        _watches = watches.ToImmutableArray();
    }

    public static NativeWorld Capture()
    {
        if (!NextBridge.IsOwnerThread)
            throw new InvalidOperationException("World observations belong to the VM safe point.");
        var data = GlobalStatic.VariableData;
        var identifiers = GlobalStatic.IdentifierDictionary;
        var evaluator = GlobalStatic.Process?.VEvaluator;
        var values = ImmutableArray.CreateBuilder<NativeWatchedValue>();
        foreach (var watch in _watches)
        {
            long[] args = watch.Character is null ? watch.Indices :
                new[] { watch.Character == "master" ? evaluator?.MASTER ?? -1 : evaluator?.TARGET ?? -1 }
                    .Concat(watch.Indices).ToArray();
            try
            {
                var token = identifiers?.GetVariableToken(watch.Variable, null, false);
                if (data is null || token is null)
                    throw new InvalidOperationException("Variable is not loaded.");
                if (token.IsCalc || token.IsLocal || token.IsPrivate || token.IsReference)
                    throw new InvalidOperationException("Only ordinary data tokens can be observed.");
                int expected = token.Dimension + (token.IsCharacterData ? 1 : 0);
                if (args.Length != expected || args.Any(i => i < 0))
                    throw new InvalidOperationException("Variable indices or character are unavailable.");
                token.CheckElement(args);
                object? value = token.IsInteger ? token.GetIntValue(null, args) :
                    token.IsFloat ? token.GetFloatValue(null, args) : token.GetStrValue(null, args);
                values.Add(new(watch.Key, watch.Variable, args.ToImmutableArray(), true, value, null));
            }
            catch (Exception error) when (error is InvalidOperationException or CodeEE
                or IndexOutOfRangeException or ArgumentOutOfRangeException)
            {
                values.Add(new(watch.Key, watch.Variable, args.ToImmutableArray(), false, null, error.Message));
            }
        }
        return new(data?.CharacterList.Count, values.ToImmutable());
    }
}
