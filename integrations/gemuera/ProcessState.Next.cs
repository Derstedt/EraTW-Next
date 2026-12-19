#nullable enable
using System.Linq;
using MinorShift.Emuera.GameView;

namespace MinorShift.Emuera.GameProc;

internal sealed partial class ProcessState
{
    internal sealed record NextStackFrame(CalledFunction.NextCall Call, NativeProgramCounter Function,
        ExecutionContext.NextFrameValues Values);
    internal sealed record NextStack(NativeProgramCounter? Line, SystemStateCode SystemState, BeginType Begin,
        int LineCount, bool CalledWhenNormal, bool SkipBeforeError, NextStackFrame[] Frames);

    internal NextStack? CaptureNextStack()
    {
        // These transient states or reference-backed variables need a separate binding.
        // Do not let a partial snapshot be mistaken for a resumable state.
        if (isClone || currentMin != 0 || inBeforeError || inBeforeThrow ||
            pendingThrowMessage is not null || pendingErrorException is not null ||
            functionList.Count != contextStack.Count) return null;
        var line = currentLine is null ? null : NativeProgramCounter.Capture(currentLine);
        if (currentLine is not null && line is null) return null;
        var contexts = contextStack.ToArray();
        var frames = new NextStackFrame[contexts.Length];
        for (int i = 0; i < frames.Length; i++)
        {
            var call = functionList[i];
            var frame = contexts[^(i + 1)];
            if (!HasOnlyFrameValues(frame.Function) || !HasOnlyFrameValues(call.TopLabel) ||
                !HasOnlyFrameValues(call.CurrentLabel) || call.CaptureNextCall() is not { } saved ||
                NativeProgramCounter.Capture(frame.Function) is not { } function) return null;
            frames[i] = new(saved, function, frame.CaptureNextFrameValues());
        }
        return new(line, sysStateCode, begintype, lineCount, calledWhenNormal, skipBeforeError, frames);
    }

    internal static ProcessState? RestoreNextStack(EmueraConsole? console, LabelDictionary dictionary, NextStack saved)
    {
        // Construct off to the side. Commit of the entire VM checkpoint will swap
        // the state and invalidate the context cache only after all pieces resolve.
        var labels = dictionary.GetAllLabels(false);
        var line = saved.Line?.Resolve(labels);
        if (saved.Line is not null && line is null) return null;
        var result = new ProcessState(console)
        {
            currentLine = line, sysStateCode = saved.SystemState, begintype = saved.Begin,
            lineCount = saved.LineCount, calledWhenNormal = saved.CalledWhenNormal,
            skipBeforeError = saved.SkipBeforeError
        };
        foreach (var frame in saved.Frames)
        {
            var call = CalledFunction.RestoreNextCall(dictionary, frame.Call, labels);
            if (call is null || frame.Function.Resolve(labels) is not FunctionLabelLine function ||
                !HasOnlyFrameValues(function) || !HasOnlyFrameValues(call.TopLabel) ||
                !HasOnlyFrameValues(call.CurrentLabel)) return null;
            result.functionList.Add(call);
            result.contextStack.Push(ExecutionContext.RestoreNextFrameValues(function, result.CurrentContext, frame.Values));
        }
        return result;
    }

    private static bool HasOnlyFrameValues(FunctionLabelLine? function) =>
        function is { hasPrivDynamicVar: false } && function.Arg?.Any(arg => arg.Identifier.IsReference) != true;
}
