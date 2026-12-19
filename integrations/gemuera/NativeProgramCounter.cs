#nullable enable
using System.Collections.Generic;
using EraTW.Next.GEmuera;

namespace MinorShift.Emuera.GameProc;

// Used only after the outer checkpoint verifies the content revision.
internal sealed record NativeProgramCounter(NativeSource Owner, NativeSource Address)
{
    internal static NativeProgramCounter? Capture(LogicalLine line)
    {
        var owner = line as FunctionLabelLine ?? line.ParentLabelLine;
        if (owner is null || Source(owner, owner.LabelName) is not { } definition
                          || Source(line, owner.LabelName) is not { } address) return null;
        return new(definition, address);
    }

    internal LogicalLine? Resolve(IEnumerable<FunctionLabelLine> labels)
    {
        FunctionLabelLine? owner = null;
        foreach (var candidate in labels)
        {
            if (Source(candidate, candidate.LabelName) != Owner) continue;
            if (owner is not null) return null;
            owner = candidate;
        }
        if (owner is null || Address == Owner) return owner;
        LogicalLine? result = null;
        for (var line = owner.NextLine; line is not null && line is not FunctionLabelLine &&
             line.ParentLabelLine == owner; line = line.NextLine)
        {
            if (Source(line, owner.LabelName) != Address) continue;
            if (result is not null) return null;
            result = line;
        }
        return result;
    }

    private static NativeSource? Source(LogicalLine line, string function) =>
        line.Position is { LineNo: > 0, Filename: { Length: > 0 } file } position
            ? new(file, position.LineNo, function) : null;
}
