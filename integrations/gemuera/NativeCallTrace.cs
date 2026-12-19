#nullable enable
using System;
using System.Collections.Generic;
using MinorShift.Emuera.GameProc;

namespace EraTW.Next.GEmuera;

// Optional read-only diagnostics; absence of a trace row is not evidence of silence.
internal static class NativeCallTrace
{
    private static readonly HashSet<string> Functions = new(StringComparer.Ordinal);

    internal static bool Enabled => Functions.Count != 0;

    internal static void Configure(IEnumerable<string> functions)
    {
        Functions.Clear();
        Functions.UnionWith(functions);
    }

    internal static void Record(CalledFunction call, bool returning, int depth)
    {
        if (!NextBridge.IsRecording || !NextBridge.IsOwnerThread || Functions.Count == 0) return;
        var label = call.CurrentLabel;
        if (label?.Position is not { LineNo: > 0 } position || !Functions.Contains(label.LabelName)) return;
        NextBridge.Record(returning ? "trace-return" : "trace-enter", count: depth,
            source: new NativeSource(position.Filename, position.LineNo, label.LabelName));
    }
}
