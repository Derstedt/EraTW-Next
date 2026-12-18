#nullable enable
using MinorShift._Library;
using MinorShift.Emuera.GameView;

namespace MinorShift.Emuera.GameProc;

// The execution part of a checkpoint, not sufficient on its own to restore
// play. The VM owner must supply coherent world, console and timer state.
internal sealed record NativeExecutionCheckpoint(ProcessState.NextStack Stack, NativeWaitRequest Wait)
{
    internal sealed record RestoredExecution(ProcessState State, InputRequest Request);

    internal static NativeExecutionCheckpoint? Capture(ProcessState state, InputRequest request) =>
        state.CaptureNextStack() is { } stack ? new(stack, NativeWaitRequest.Capture(request)) : null;

    internal static NativeExecutionCheckpoint? CaptureAtWait(ProcessState state, EmueraConsole console) =>
        console.NextCaptureCheckpointWait(WinmmTimer.TickCount) is { } wait &&
        state.CaptureNextStack() is { } stack ? new(stack, wait) : null;

    internal RestoredExecution? Restore(EmueraConsole? console, LabelDictionary dictionary) =>
        ProcessState.RestoreNextStack(console, dictionary, Stack) is { } state
            ? new(state, Wait.Restore()) : null;
}
