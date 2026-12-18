#nullable enable
using System.Collections.Generic;
using System.IO;
using System.Linq;
using MinorShift._Library;

namespace MinorShift.Emuera.GameData.Variable;

// Checkpoint slice for engine-owned integer vectors, including temporary
// state the traditional slot intentionally does not save. It also preserves
// character order and scalar identity; it does not own the remaining state.
internal sealed record NativeIntegerWorld(NativeIntegerWorld.Vector?[] World,
    NativeIntegerWorld.Character[] Characters, NativeRandomCheckpoint Random)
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

    internal sealed record Character(long[] Numbers, string?[] Text, Vector[] Vectors)
    {
        internal static Character Capture(CharacterData chara) =>
            new(chara.DataInteger.ToArray(), chara.DataString.ToArray(),
                chara.DataIntegerArray.Select(Vector.Capture).ToArray());

        internal CharacterData Restore(VariableData target)
        {
            var chara = new CharacterData(target.Constant, target);
            if (chara.DataInteger.Length != Numbers.Length || chara.DataString.Length != Text.Length ||
                chara.DataIntegerArray.Length != Vectors.Length)
                throw new InvalidDataException("The character definition does not match the integer checkpoint.");
            Numbers.CopyTo(chara.DataInteger, 0);
            Text.CopyTo(chara.DataString, 0);
            for (int slot = 0; slot < Vectors.Length; slot++) Vectors[slot].RestoreInto(chara.DataIntegerArray[slot]);
            return chara;
        }
    }

    internal static NativeIntegerWorld Capture(VariableData variables, MTRandom random) => new(
        variables.DataIntegerArray.Select((array, index) => index == GlobalVector ? null : Vector.Capture(array)).ToArray(),
        variables.CharacterList.Select(Character.Capture).ToArray(),
        NativeRandomCheckpoint.Capture(random));

    // The caller supplies a detached world prepared with the same definitions.
    internal MTRandom RestoreInto(VariableData target)
    {
        if (target.DataIntegerArray.Length != World.Length || target.CharacterList.Count != 0)
            throw new InvalidDataException("The prepared world does not match the integer checkpoint.");
        var random = Random.Restore();
        var roster = Characters.Select(chara => chara.Restore(target)).ToArray();
        for (int index = 0; index < World.Length; index++)
            if (index != GlobalVector) World[index]!.RestoreInto(target.DataIntegerArray[index]);
        target.CharacterList.AddRange(roster);
        return random;
    }
}
