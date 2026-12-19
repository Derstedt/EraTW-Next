#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using MinorShift._Library;

namespace MinorShift.Emuera.GameData.Variable;

// World value snapshot. Active VM ownership and frame-local state are separate.
internal sealed record NativeBuiltinWorld(string?[] Text, NativeBuiltinWorld.Vector<long>?[] Integers,
    NativeBuiltinWorld.Vector<string>?[] Strings, NativeBuiltinWorld.Matrix[] Matrices,
    NativeBuiltinWorld.Matrix[] Cubes, NativeBuiltinWorld.Character[] Characters,
    NativeBuiltinWorld.DeclaredValue[] StaticDeclarations, NativeRandomCheckpoint Random)
{
    private const int GlobalInteger = (int)(VariableCode.GLOBAL & VariableCode.__LOWERCASE__);
    private const int GlobalString = (int)(VariableCode.GLOBALS & VariableCode.__LOWERCASE__);

    internal sealed record Vector<T>(int Length, KeyValuePair<long, T>[] Entries)
    {
        internal static Vector<T> Capture(SparseArray<T> array) => new(array.Length, array.Entries.ToArray());

        internal void RestoreInto(SparseArray<T> array)
        {
            array.Clear();
            array.Length = Length;
            foreach (var entry in Entries) array[entry.Key] = entry.Value;
        }
    }

    // Most cells in default TA/TB are zero. Keep row-major indices without
    // allocating a second dense array or serializing the empty cells.
    internal sealed record Matrix(int[] Shape, KeyValuePair<int, long>[] Entries)
    {
        internal static Matrix Capture(long[,] array)
        {
            var entries = new List<KeyValuePair<int, long>>();
            int index = 0;
            foreach (long cell in array)
            {
                if (cell != 0) entries.Add(new(index, cell));
                index++;
            }
            return new(new[] { array.GetLength(0), array.GetLength(1) }, entries.ToArray());
        }

        internal static Matrix Capture(long[,,] array)
        {
            var entries = new List<KeyValuePair<int, long>>();
            int index = 0;
            foreach (long cell in array)
            {
                if (cell != 0) entries.Add(new(index, cell));
                index++;
            }
            return new(new[] { array.GetLength(0), array.GetLength(1), array.GetLength(2) }, entries.ToArray());
        }

        internal static Action PrepareAll(Matrix[] saved, Array[] target)
        {
            if (saved.Length != target.Length)
                throw new InvalidDataException("The prepared world has different matrix definitions.");
            for (int slot = 0; slot < saved.Length; slot++)
                saved[slot].Validate(target[slot]);
            return () =>
            {
                for (int slot = 0; slot < saved.Length; slot++)
                    saved[slot].RestoreInto(target[slot]);
            };
        }

        private void Validate(Array array)
        {
            if (Shape.Length != array.Rank || Shape.Where((size, rank) => size != array.GetLength(rank)).Any())
                throw new InvalidDataException("The prepared world has a different matrix shape.");
            if (Entries.Any(entry => (uint)entry.Key >= (uint)array.Length))
                throw new InvalidDataException("A saved matrix entry is outside its definition.");
        }

        private void RestoreInto(Array array)
        {
            Array.Clear(array);
            int width = Shape[1];
            if (array is long[,] matrix)
            {
                foreach (var entry in Entries) matrix[entry.Key / width, entry.Key % width] = entry.Value;
            }
            else if (array is long[,,] cube && Entries.Length > 0)
            {
                int depth = Shape[2];
                foreach (var entry in Entries)
                    cube[entry.Key / depth / width, entry.Key / depth % width, entry.Key % depth] = entry.Value;
            }
        }
    }

    internal sealed record DeclaredValue(string Name, NativeDeclaredArray Values);

    internal sealed record Character(long[] Numbers, string?[] Text, Vector<long>[] Integers,
        Vector<string>[] Strings, Matrix[] Matrices, DeclaredValue[] Declared)
    {
        internal static Character Capture(CharacterData chara, VariableData variables) =>
            new(chara.DataInteger.ToArray(), chara.DataString.ToArray(),
                chara.DataIntegerArray.Select(Vector<long>.Capture).ToArray(),
                chara.DataStringArray.Select(Vector<string>.Capture).ToArray(),
                chara.DataIntegerArray2D.Select(Matrix.Capture).ToArray(),
                variables.UserDefinedCharaVarList.Select(token => new DeclaredValue(token.Name,
                    NativeDeclaredArray.Capture((Array)chara.UserDefCVarDataList[token.ArrayIndex]))).ToArray());

        internal CharacterData Restore(VariableData target)
        {
            var chara = new CharacterData(target.Constant, target);
            if (chara.DataInteger.Length != Numbers.Length || chara.DataString.Length != Text.Length ||
                chara.DataIntegerArray.Length != Integers.Length || chara.DataStringArray.Length != Strings.Length)
                throw new InvalidDataException("The character definition does not match the checkpoint.");
            Numbers.CopyTo(chara.DataInteger, 0);
            Text.CopyTo(chara.DataString, 0);
            for (int slot = 0; slot < Integers.Length; slot++) Integers[slot].RestoreInto(chara.DataIntegerArray[slot]);
            for (int slot = 0; slot < Strings.Length; slot++) Strings[slot].RestoreInto(chara.DataStringArray[slot]);
            Matrix.PrepareAll(Matrices, chara.DataIntegerArray2D)();
            if (Declared.Length != target.UserDefinedCharaVarList.Count)
                throw new InvalidDataException("The prepared world has different character declarations.");
            foreach (var token in target.UserDefinedCharaVarList)
            {
                var saved = Declared[token.ArrayIndex];
                if (!string.Equals(saved.Name, token.Name, StringComparison.Ordinal))
                    throw new InvalidDataException("The prepared world has a different character declaration.");
                var array = (Array)chara.UserDefCVarDataList[token.ArrayIndex];
                saved.Values.Validate(array);
                saved.Values.RestoreInto(array);
            }
            return chara;
        }
    }

    internal static NativeBuiltinWorld Capture(VariableData variables, MTRandom random) => new(
        variables.DataString.ToArray(),
        variables.DataIntegerArray.Select((array, index) => index == GlobalInteger ? null : Vector<long>.Capture(array)).ToArray(),
        variables.DataStringArray.Select((array, index) => index == GlobalString ? null : Vector<string>.Capture(array)).ToArray(),
        variables.DataIntegerArray2D.Select(Matrix.Capture).ToArray(),
        variables.DataIntegerArray3D.Select(Matrix.Capture).ToArray(),
        variables.CharacterList.Select(chara => Character.Capture(chara, variables)).ToArray(),
        variables.NextCaptureStaticDeclarations(),
        NativeRandomCheckpoint.Capture(random));

    internal sealed record PreparedWorld(MTRandom Random, Action Commit);

    // Called on the VM owner, using its fixed, already parsed definitions.
    // Existing variable tokens cache the original backing containers.
    internal PreparedWorld PrepareInto(VariableData target)
    {
        if (target.DataString.Length != Text.Length || target.DataIntegerArray.Length != Integers.Length ||
            target.DataStringArray.Length != Strings.Length)
            throw new InvalidDataException("The prepared world does not match the checkpoint.");
        var random = Random.Restore();
        var roster = Characters.Select(chara => chara.Restore(target)).ToArray();
        var restoreMatrices = Matrix.PrepareAll(Matrices, target.DataIntegerArray2D);
        var restoreCubes = Matrix.PrepareAll(Cubes, target.DataIntegerArray3D);
        var restoreStatics = target.NextPrepareStaticDeclarations(StaticDeclarations);
        for (int index = 0; index < Integers.Length; index++)
            if (index != GlobalInteger && (Integers[index] is not { Length: >= 0, Entries: not null }))
                throw new InvalidDataException("The checkpoint is missing an integer vector.");
        for (int index = 0; index < Strings.Length; index++)
            if (index != GlobalString && (Strings[index] is not { Length: >= 0, Entries: not null }))
                throw new InvalidDataException("The checkpoint is missing a text vector.");
        return new(random, () =>
        {
            Text.CopyTo(target.DataString, 0);
            for (int index = 0; index < Integers.Length; index++)
                if (index != GlobalInteger) Integers[index]!.RestoreInto(target.DataIntegerArray[index]);
            for (int index = 0; index < Strings.Length; index++)
                if (index != GlobalString) Strings[index]!.RestoreInto(target.DataStringArray[index]);
            restoreMatrices();
            restoreCubes();
            restoreStatics();
            target.CharacterList.Clear();
            target.CharacterList.AddRange(roster);
        });
    }
}
