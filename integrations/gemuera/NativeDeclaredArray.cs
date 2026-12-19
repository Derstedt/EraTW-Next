#nullable enable
using System;
using System.IO;
using System.Linq;

namespace MinorShift.Emuera.GameData.Variable;

// Script-declared arrays already belong to an engine definition. Snapshot
// their values, not a replacement token or an executable declaration.
internal sealed record NativeDeclaredArray(int[] Shape, long[]? Integers, long[]? FloatBits, string?[]? Text)
{
    internal static NativeDeclaredArray Capture(Array array)
    {
        int[] shape = Enumerable.Range(0, array.Rank).Select(array.GetLength).ToArray();
        var type = array.GetType().GetElementType();
        if (type == typeof(long)) return new(shape, array.Cast<long>().ToArray(), null, null);
        if (type == typeof(double))
            return new(shape, null, array.Cast<double>().Select(BitConverter.DoubleToInt64Bits).ToArray(), null);
        if (type == typeof(string)) return new(shape, null, null, array.Cast<string?>().ToArray());
        throw new InvalidDataException("Unsupported script-declared variable type.");
    }

    internal void Validate(Array target)
    {
        var type = target.GetType().GetElementType();
        if (Shape.Length != target.Rank || !Shape.SequenceEqual(Enumerable.Range(0, target.Rank).Select(target.GetLength)) ||
            (type == typeof(long) ? Integers?.Length : type == typeof(double) ? FloatBits?.Length :
                type == typeof(string) ? Text?.Length : null) != target.Length)
            throw new InvalidDataException("The script declaration does not match the checkpoint.");
    }

    internal void RestoreInto(Array target)
    {
        var type = target.GetType().GetElementType();

        var indices = new int[target.Rank];
        for (int cell = 0; cell < target.Length; cell++)
        {
            object? value = type == typeof(long) ? (object)Integers![cell] :
                type == typeof(double) ? (object)BitConverter.Int64BitsToDouble(FloatBits![cell]) : Text![cell];
            target.SetValue(value, indices);
            for (int rank = target.Rank - 1; rank >= 0; rank--)
            {
                if (++indices[rank] < Shape[rank]) break;
                indices[rank] = 0;
            }
        }
    }
}
