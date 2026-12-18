#nullable enable
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

internal static class NativeStatus
{
    internal static long? ReadNumber(NativeFrame? frame, string key)
    {
        if (frame is not { Ended: false, Error: null, World: { } world }) return null;
        object? value = world.Values.FirstOrDefault(v => v.Key == key && v.Available)?.Value;
        return value switch {
            long number when number >= 0 => number,
            JsonElement json when json.ValueKind == JsonValueKind.Number &&
                json.TryGetInt64(out long number) && number >= 0 => number,
            _ => null
        };
    }

    internal static string Describe(NativeFrame frame)
    {
        var parts = new List<string>();
        foreach (var (key, label) in new[] {
            ("day", "\u65e5"), ("time", "\u65f6\u95f4"), ("area", "\u533a\u57df"),
            ("room", "\u623f\u95f4"), ("target", "\u76ee\u6807") })
        {
            if (ReadNumber(frame, key) is long number)
                parts.Add(label + " " + number.ToString(CultureInfo.InvariantCulture));
        }
        return string.Join(" \u00b7 ", parts);
    }
}
