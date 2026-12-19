#nullable enable
using System;
using System.IO;
using System.Linq;

namespace MinorShift.Emuera.GameData.Variable;

internal sealed partial class VariableData
{
    private UserDefinedVariableToken[] NextMutableStaticDeclarations() =>
        userDefinedStaticVarList.Where(token => !token.IsReference && !token.IsConst).ToArray();

    internal NativeBuiltinWorld.DeclaredValue[] NextCaptureStaticDeclarations() =>
        NextMutableStaticDeclarations().Select(token =>
            new NativeBuiltinWorld.DeclaredValue(token.Name, NativeDeclaredArray.Capture((Array)token.GetArray()))).ToArray();

    // Target was parsed from the same content. Static private
    // token names can repeat, so restore by declaration order, not a name map.
    internal Action NextPrepareStaticDeclarations(NativeBuiltinWorld.DeclaredValue[] saved)
    {
        var tokens = NextMutableStaticDeclarations();
        if (tokens.Length != saved.Length)
            throw new InvalidDataException("The prepared world has different static declarations.");
        var arrays = new Array[tokens.Length];
        for (int index = 0; index < tokens.Length; index++)
        {
            var token = tokens[index];
            if (!string.Equals(token.Name, saved[index].Name, StringComparison.Ordinal))
                throw new InvalidDataException("The prepared world has a different static declaration.");
            arrays[index] = (Array)token.GetArray();
            saved[index].Values.Validate(arrays[index]);
        }
        return () =>
        {
            for (int index = 0; index < arrays.Length; index++)
                saved[index].Values.RestoreInto(arrays[index]);
        };
    }
}
