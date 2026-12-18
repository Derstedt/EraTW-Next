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

    // Target is detached and was parsed from the same content. Static private
    // token names can repeat, so restore by declaration order, not a name map.
    internal void NextRestoreStaticDeclarations(NativeBuiltinWorld.DeclaredValue[] saved)
    {
        var tokens = NextMutableStaticDeclarations();
        if (tokens.Length != saved.Length)
            throw new InvalidDataException("The prepared world has different static declarations.");
        for (int index = 0; index < tokens.Length; index++)
        {
            var token = tokens[index];
            if (!string.Equals(token.Name, saved[index].Name, StringComparison.Ordinal))
                throw new InvalidDataException("The prepared world has a different static declaration.");
            saved[index].Values.RestoreInto((Array)token.GetArray());
        }
    }
}
