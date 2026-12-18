#nullable enable
using System.IO;
using MinorShift._Library;

namespace MinorShift.Emuera.GameData.Variable;

// Use the native generator's state directly; DUMPRAND would write RANDDATA.
internal sealed record NativeRandomCheckpoint(long[] State)
{
    internal static NativeRandomCheckpoint Capture(MTRandom active)
    {
        var state = new long[MTRandom.N32 + 1];
        active.GetRand(state);
        return new(state);
    }

    internal MTRandom Restore()
    {
        if (State.Length != MTRandom.N32 + 1 || State[^1] < 0 || State[^1] > MTRandom.N32)
            throw new InvalidDataException("Invalid native random cursor.");
        var restored = new MTRandom(0L);
        restored.SetRand(State);
        return restored;
    }
}
