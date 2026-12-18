#nullable enable
using System.Collections.Generic;
using System.IO;
using System.Linq;
using MinorShift._Library;

namespace MinorShift.Emuera.GameData.Variable;

// Checkpoint slice for engine-owned integer vectors, including temporary
// state the traditional slot intentionally does not save. The caller owns
// construction of the detached world's roster and remaining state.
internal sealed record NativeIntegerWorld(NativeIntegerWorld.Vector?[] World,
    NativeIntegerWorld.Vector[][] Characters, NativeRandomCheckpoint Random)
{
    private const int GlobalVector = (int)(VariableCode.GLOBAL & VariableCode.__LOWERCASE__);
    internal sealed record Vector(int Length, KeyValuePair<long, long>[] Entries)
    {
        internal static Vector Capture(SparseArray<long> array) => new(array.Length, array.Entries.ToArray());

        internal void RestoreInto(SparseArray<long> array)
        {
            array.Clear();
            array.Length = Length;
            foreach (var entry in Entries) array[entry.Key] = entry.Value;
        }
    }

    internal static NativeIntegerWorld Capture(VariableData variables, MTRandom random) => new(
        variables.DataIntegerArray.Select((array, index) => index == GlobalVector ? null : Vector.Capture(array)).ToArray(),
        variables.CharacterList.Select(chara => chara.DataIntegerArray.Select(Vector.Capture).ToArray()).ToArray(),
        NativeRandomCheckpoint.Capture(random));

    // Only for a detached target whose characters are already in checkpoint order.
    internal MTRandom RestoreInto(VariableData target)
    {
        if (target.DataIntegerArray.Length != World.Length || target.CharacterList.Count != Characters.Length)
            throw new InvalidDataException("The prepared world does not match the integer checkpoint.");
        for (int index = 0; index < Characters.Length; index++)
            if (target.CharacterList[index].DataIntegerArray.Length != Characters[index].Length)
                throw new InvalidDataException("The prepared character does not match the integer checkpoint.");
        var random = Random.Restore();
        for (int index = 0; index < World.Length; index++)
            if (index != GlobalVector) World[index]!.RestoreInto(target.DataIntegerArray[index]);
        for (int index = 0; index < Characters.Length; index++)
            for (int slot = 0; slot < Characters[index].Length; slot++)
                Characters[index][slot].RestoreInto(target.CharacterList[index].DataIntegerArray[slot]);
        return random;
    }
}
