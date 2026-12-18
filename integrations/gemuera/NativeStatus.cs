#nullable enable
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace EraTW.Next.GEmuera;

internal static class NativeStatus
{
    internal static string Describe(NativeFrame frame)
    {
        if (frame.Ended || frame.Error is not null || frame.World is not { } world) return "";
        var parts = new List<string>();
        foreach (var (key, label) in new[] {
            ("day", "\u65e5"), ("time", "\u65f6\u95f4"), ("area", "\u533a\u57df"),
            ("room", "\u623f\u95f4"), ("target", "\u76ee\u6807") })
        {
            var value = world.Values.FirstOrDefault(v => v.Key == key && v.Available)?.Value;
            if (value is long number && number >= 0)
                parts.Add(label + " " + number.ToString(CultureInfo.InvariantCulture));
        }
        return string.Join(" \u00b7 ", parts);
    }
}
