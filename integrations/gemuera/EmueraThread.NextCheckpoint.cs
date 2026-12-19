#nullable enable
using System.Linq;
using EraTW.Next.GEmuera;
using MinorShift.Emuera.GameProc;
using MinorShift.Emuera.GameView;

public partial class EmueraThread
{
    internal sealed record NextTextCheckpoint(NativeVmCheckpoint Vm, EmueraConsole.NextTextScreen Screen);

    internal NextTextCheckpoint? NextCaptureTextCheckpoint(Process process, EmueraConsole console)
    {
        if (!NextBridge.IsRecording || !NextBridge.IsOwnerThread) return null;
        lock (inputGate)
            return pendingInput is null && console.NextCaptureTextScreen() is { } screen &&
                process.NextCaptureVmCheckpoint() is { } vm ? new(vm, screen) : null;
    }

    internal bool NextRestoreTextCheckpoint(Process process, EmueraConsole console, NextTextCheckpoint checkpoint, int? slot)
    {
        if (!NextBridge.IsRecording || !NextBridge.IsOwnerThread ||
            process.NextPrepareVmCheckpoint(checkpoint.Vm) is not { } vm ||
            console.NextPrepareTextScreen(checkpoint.Screen) is not { } screen) return false;
        lock (inputGate)
        {
            pendingInput = null;
            NextBridge.CheckpointLoaded(slot);
            vm.CommitVm();
            screen();
            console.NextInstallCheckpointWait(vm.Request);
        }

        // Workbench consumes the journal, not the native display-line list.
        NextBridge.Record("clear");
        NextBridge.Record("background", unchecked((uint)checkpoint.Screen.Background).ToString("X8"));
        foreach (var line in checkpoint.Screen.Display.Lines)
            NextBridge.Record("append", string.Concat(line.Buttons.SelectMany(b => b.Spans).Select(p => p.Value)));
        NextBridge.Publish(console, force: true);
        return true;
    }
}
