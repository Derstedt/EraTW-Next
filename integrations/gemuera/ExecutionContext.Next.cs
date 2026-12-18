#nullable enable
using System;
using System.Linq;
using MinorShift.Emuera.GameData;

namespace MinorShift.Emuera.GameProc;

internal sealed partial class ExecutionContext
{
    internal sealed record NextFrameValues(long[]? LocalIntegers, string[]? LocalStrings,
        long[]? LocalFloatBits, long[]? ArgIntegers, string[]? ArgStrings, long[]? ArgFloatBits);

    // The VM owns this frame. Keep untouched variables lazy and retain the actual
    // ARG array lengths, which can exceed their declarations for variadic calls.
    internal NextFrameValues CaptureNextFrameValues() => new(
        Copy(localIntegers), Copy(localStrings), CaptureFloats(localFloats),
        Copy(argIntegers), Copy(argStrings), CaptureFloats(argFloats));

    // Creates a frame before it is pushed; no call dispatch or argument evaluation.
    // The continuation supplies the resolved label and the rebuilt parent.
    internal static ExecutionContext RestoreNextFrameValues(FunctionLabelLine label, ExecutionContext? parent,
        NextFrameValues values) => new(label, parent)
    {
        localIntegers = Copy(values.LocalIntegers),
        localStrings = Copy(values.LocalStrings),
        localFloats = RestoreFloats(values.LocalFloatBits),
        argIntegers = Copy(values.ArgIntegers),
        argStrings = Copy(values.ArgStrings),
        argFloats = RestoreFloats(values.ArgFloatBits)
    };

    private static long[]? CaptureFloats(double[]? values) => values?.Select(BitConverter.DoubleToInt64Bits).ToArray();
    private static double[]? RestoreFloats(long[]? values) => values?.Select(BitConverter.Int64BitsToDouble).ToArray();

    private static T[]? Copy<T>(T[]? values) => values is null ? null : (T[])values.Clone();
}
