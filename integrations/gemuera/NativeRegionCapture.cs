#nullable enable
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Globalization;
using System.Linq;
using MinorShift.Emuera;
using MinorShift.Emuera.GameProc;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.Sub;

namespace EraTW.Next.GEmuera;

internal static partial class NativeRegion
{
    private static object? Read(VariableToken? token, long[] indices, bool activePrivate = false)
    {
        if (token is null || token.IsCalc || token.IsLocal || token.IsReference ||
            token.IsPrivate && !activePrivate ||
            indices.Length != token.Dimension + (token.IsCharacterData ? 1 : 0) ||
            indices.Any(i => i < 0)) return null;
        try
        {
            token.CheckElement(indices);
            return token.IsInteger ? token.GetIntValue(null, indices) :
                token.IsFloat ? token.GetFloatValue(null, indices) : token.GetStrValue(null, indices);
        }
        catch (Exception error) when (error is CodeEE or IndexOutOfRangeException or ArgumentOutOfRangeException)
        { return null; }
    }

    private static object? Read(string variable, params long[] indices) =>
        Read(GlobalStatic.IdentifierDictionary?.GetVariableToken(variable, null, false), indices);
    internal static object? ReadValue(string variable, params long[] indices) => Read(variable, indices);
    private static long? Number(string variable, params long[] indices) => Read(variable, indices) as long?;
    private static string? Text(string variable, params long[] indices) => Read(variable, indices) as string;
    private static long? PrivateNumber(CalledFunction call, string name) =>
        Read(call.CurrentLabel.GetPrivateVariable(name), [0], true) as long?;
    private static ImmutableArray<string> PrivateStrings(CalledFunction call, string name)
    {
        var token = call.CurrentLabel.GetPrivateVariable(name);
        if (token is null || !token.IsString || token.IsReference || token.IsCalc || token.Dimension != 1)
            return [];
        // Active private arrays were allocated by the original function entry.
        return Enumerable.Range(0, token.GetLength()).Select(i => Read(token, [i], true) as string ?? "")
            .TakeWhile(s => s != "NULL").ToImmutableArray();
    }
    private static long? Location()
    {
        long master = GlobalStatic.VEvaluator?.MASTER ?? -1;
        return master < 0 ? null : Number("CFLAG", master, 300);
    }
    private static RegionPosition Position()
    {
        long? room = Location();
        return new(Number("MAIN_MAP", 0), room, room is null ? null : Text("STR", 8000 + room.Value),
            Number("DAY", 0), Number("TIME", 0));
    }
    private static RegionSample Sample(string phase, RegionSource source)
    {
        long master = GlobalStatic.VEvaluator?.MASTER ?? -1;
        return new(Position(), Number("BASE", master, 0), Number("BASE", master, 1)) {
            Observation = ObserveFields(phase, source)
        };
    }
    private static RegionField Field(string variable, long[] indices, string unit, RegionSource source)
    {
        object? value = Read(variable, indices);
        return new(variable, indices.ToImmutableArray(), value, unit, source,
            value is null ? "not-readable-at-this-safe-point" : null);
    }
    private static RegionObservation? ObserveFields(string phase, RegionSource? source)
    {
        if (_bindings.Length == 0) return null; // absent means unknown, never zero
        var fields = ImmutableArray.CreateBuilder<RegionField>();
        var unavailable = ImmutableDictionary.CreateBuilder<string, string>(StringComparer.Ordinal);
        foreach (var item in _bindings)
        {
            string? unknown = !item.Phases.Contains(phase) ? "phase-not-approved" :
                source is null || source.File != item.File || !item.Functions.Contains(source.Function)
                    ? "source-not-active-at-this-boundary" : null;
            if (unknown is not null || source is null)
            {
                unavailable[item.Key] = unknown ?? "source-not-active-at-this-boundary";
                continue; // Do not invent an executed Source for an inactive mapping.
            }
            long? value = null;
            try
            {
                var token = GlobalStatic.IdentifierDictionary?.GetVariableToken(item.Variable, null, false);
                // Read rejects computed/local/private/reference variables and
                // checks exact rank and bounds. No getters of other types.
                if (token?.IsInteger == true) value = Read(token, item.Indices) as long?;
            }
            catch (CodeEE) { /* Unknown names stay unknown, not fabricated zeros. */ }
            if (value is null) unknown = "not-readable-at-this-safe-point";
            fields.Add(new(item.Variable, item.Indices.ToImmutableArray(), value, item.Unit,
                source, unknown) { Key = item.Key });
        }
        return new(phase, _generation, fields.ToImmutable(), unavailable.ToImmutable());
    }

    private static string PersonId(long index) =>
        $"{_session:N}/character/{index}/no/{Number("NO", index)?.ToString(CultureInfo.InvariantCulture) ?? "unknown"}";

    internal static NativeRegionFrame? Capture(NativeFrame frame)
    {
        if (_profilePath is null) return null;
        if (!NextBridge.IsOwnerThread) throw new InvalidOperationException("Region capture requires VM ownership.");
        if (!_enabled) return new("unavailable", _profile, _error, null, [], [], [], [], [], [], null, null);
        var current = Position();
        // COM returns before SOURCE_CHECK / EVENTCOMEND in the real native loop.
        // Record the first authoritative training input after those stages, not
        // an intermediate WAIT or a guessed "success" inferred from return code.
        if (_action is { After: not null, FollowingTrainWait: null } action &&
            ReferenceEquals(action, _trainReturned) &&
            GlobalStatic.Process.State.SystemState == SystemStateCode.Train_WaitInput &&
            frame.RequestId >= 0 && frame.RequestId > action.RequestId)
        {
            _action = action with { FollowingTrainWait = Sample("following-train-wait", action.Source),
                FollowingRequestId = frame.RequestId };
            _trainReturned = null;
        }
        var candidates = ImmutableArray.CreateBuilder<RegionCandidate>();
        var visible = new HashSet<long>();
        var targetMenu = new Dictionary<long, RegionSource>();
        var counts = frame.Choices.GroupBy(c => c.Value).ToDictionary(g => g.Key, g => g.Count());
        for (int i = 0; i < frame.Choices.Length; ++i)
        {
            var choice = frame.Choices[i];
            var source = Resolve(choice.Source);
            if (source is null || !long.TryParse(choice.Value, NumberStyles.Integer,
                CultureInfo.InvariantCulture, out long value)) continue;
            string kind, availability, unknown;
            long? area = null, room = null, character = null;
            if (frame.FunctionName == "COM400" && _mapMode == "LOCAL" &&
                _mapArea == current.Area && _mapFrom == current.Room &&
                Tiles.Any(t => t.Value == choice.Value) &&
                source.Function is "GETMAP" or "DRAW_MAP" or "DRAW_COLOREDMAP")
            {
                // Same input can appear at several cells; preserve every actual
                // menu occurrence. Destination is NEVER an input credential.
                var rooms = Tiles.Where(t => t.Value == choice.Value).Select(t => t.Room).Distinct().ToArray();
                area = current.Area; room = rooms.Length == 1 ? rooms[0] : null;
                kind = "exit"; availability = "not-evaluated"; unknown = "full-route-and-cost-not-advertised";
                var gate = Gates.Values.LastOrDefault(g => g.Kind == "MAP_CAN_MOVE" &&
                    g.Area == area && g.From == current.Room && g.To == room &&
                    g.Actor == GlobalStatic.VEvaluator.MASTER);
                if (gate?.Result is { } result) availability = result == 0 ? "gate-denied" : "gate-accepted-at-sample";
            }
            else if (source.Function == "TARGET_CHANGE" && value > 0)
            {
                kind = "target"; character = value; availability = "advertised";
                unknown = "selection-is-not-an-interaction";
                visible.Add(value); targetMenu[value] = source;
            }
            else if (source.Function == "INFO_TARGET_BUTTON" && value > 1000)
            {
                kind = "target"; character = value - 1000; availability = "advertised";
                unknown = "selection-is-not-an-interaction"; visible.Add(character.Value);
            }
            else if (source.Function == "SHOW_USERCOM" && value >= 0 && value < 800)
            {
                kind = "command"; availability = Commands.TryGetValue(value, out var gate) && gate.Item1 is not null
                    ? gate.Item1 == 0 ? "gate-denied" : "advertised" : "not-evaluated";
                unknown = "cost-and-outcome-require-native-execution";
            }
            else continue;
            candidates.Add(new("choice:" + i, i, choice.Value, choice.Label, kind, area, room, character,
                counts[choice.Value] == 1, availability, source, counts[choice.Value] == 1 ? unknown :
                "duplicate-native-value-use-original-menu"));
        }
        long target = GlobalStatic.VEvaluator?.TARGET ?? -1;
        long master = GlobalStatic.VEvaluator?.MASTER ?? -1;
        if (master >= 0 && GlobalStatic.VariableData?.CharacterList.Count > master) visible.Add(master);
        if (Relations.ContainsKey(target) && Number("CFLAG", target, 300) == current.Room) visible.Add(target);
        var people = ImmutableArray.CreateBuilder<RegionPerson>();
        foreach (long index in visible.Order())
        {
            if (index < 0 || index >= (GlobalStatic.VariableData?.CharacterList.Count ?? 0)) continue;
            var fields = ImmutableArray.CreateBuilder<RegionField>();
            if (Vitals.TryGetValue(index, out var vitals)) fields.AddRange(vitals);
            if (Relations.TryGetValue(index, out var relation)) fields.AddRange(relation);
            else if (targetMenu.TryGetValue(index, out var displayed))
                fields.Add(Field("CFLAG", [index, 2], "native-affection-unit", displayed));
            people.Add(new(PersonId(index), index, Number("NO", index), Text("CALLNAME", index),
                index == target, fields.ToImmutable()));
        }
        bool sameMap = _mapArea == current.Area && _mapFrom == current.Room;
        var waitingSource = Resolve(new(frame.SourceFile, frame.SourceLine, frame.FunctionName));
        // The engine's training wait has no CurrentLine after SHOW_USERCOM
        // returns. Retain that actual call's source, not a guessed menu label.
        if (waitingSource is null && frame.SourceFile.Length == 0 && frame.FunctionName.Length == 0 &&
            GlobalStatic.Process.State.SystemState == SystemStateCode.Train_WaitInput)
            waitingSource = _trainMenuSource;
        return new("observed", _profile, null, current, sameMap ? _layout : [],
            sameMap ? Tiles.ToImmutableArray() : [],
            Gates.Values.Where(g => g.Area == current.Area && g.From == current.Room &&
                (g.Actor is null || g.Actor == master) &&
                (sameMap && Tiles.Any(t => t.Room == g.To) || _movement?.Destination == g.To)).ToImmutableArray(),
            candidates.ToImmutable(), people.ToImmutable(),
            Presentations.Values.Where(p => p.PersonId is null || people.Any(c => c.Id == p.PersonId)).ToImmutableArray(),
            _movement, _action) {
                Observation = frame.RequestId < 0 || frame.Ended || frame.Error is not null ? null :
                    ObserveFields("waiting", waitingSource),
                MapPage = sameMap ? Number("TFLAG", 232) : null,
                MapTitle = sameMap && Number("TFLAG", 232) is { } page ? Text("MAPNAME", page) : null,
                MapMode = sameMap ? _mapMode : null
            };
    }
}
