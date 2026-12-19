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
        if (frame is not { Ended: false, Error: null }) return null;
        var pos = frame.Region?.Current;
        return ReadWorldNumber(frame.World, key) ?? (key switch {
            "area" => pos?.Area, "room" => pos?.Room, "day" => pos?.Day, "time" => pos?.Time, _ => null
        });
    }

    private static long? ReadWorldNumber(NativeWorld? world, string key)
    {
        object? value = world?.Values.FirstOrDefault(v => v.Key == key && v.Available)?.Value;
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
        if (frame is { Ended: false, Error: null, LastLoadedSlot: int slot })
            parts.Add("\u5df2\u8bfb\u6863 " + slot.ToString(CultureInfo.InvariantCulture));
        foreach (var (key, label) in new[] {
            ("day", "\u65e5"), ("time", "\u65f6\u95f4"), ("area", "\u533a\u57df"),
            ("room", "\u623f\u95f4"), ("target", "\u76ee\u6807") })
        {
            if (ReadNumber(frame, key) is long number)
                parts.Add(label + " " + number.ToString(CultureInfo.InvariantCulture));
        }
        // Report the observed change, not whether a requested route succeeded.
        if (frame.RequestId >= 0 &&
            frame.Receipt is { Outcome: "handled", Progress: "next-wait" } receipt &&
            receipt.SessionId == frame.SessionId && receipt.ObservedRevision == frame.Revision &&
            receipt.FollowingRequestId == frame.RequestId &&
            ReadWorldNumber(receipt.Before, "area") is long fromArea &&
            ReadWorldNumber(receipt.Before, "room") is long fromRoom &&
            ReadNumber(frame, "area") is long toArea &&
            ReadNumber(frame, "room") is long toRoom &&
            (fromArea != toArea || fromRoom != toRoom))
            parts.Add(string.Create(CultureInfo.InvariantCulture,
                $"\u5730\u70b9\u53d8\u5316 {fromArea}/{fromRoom} \u2192 {toArea}/{toRoom}"));
        if (frame is { Ended: false, Error: null, Region.Status: "observed" })
        {
            if (frame.Region.Movement is { Progress: "arrived", After.Position: { Area: long a, Room: long r } } &&
                ReadNumber(frame, "area") == a && ReadNumber(frame, "room") == r)
                parts.Add(string.Create(CultureInfo.InvariantCulture, $"已抵达 {a}/{r}"));
            if (frame.Region.Action is { FollowingRequestId: long request, FollowingTrainWait: not null } &&
                request == frame.RequestId) parts.Add("已返回日常行动等待");
        }
        return string.Join(" \u00b7 ", parts);
    }
}
