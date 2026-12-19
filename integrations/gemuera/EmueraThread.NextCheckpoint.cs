#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using EraTW.Next.GEmuera;
using MinorShift.Emuera.GameProc;
using MinorShift.Emuera.GameView;

public partial class EmueraThread
{
    internal sealed record NextTextCheckpoint(NativeVmCheckpoint Vm, EmueraConsole.NextTextScreen Screen);

    private WaitCheckpointStore? nextCheckpointStore;
    private string nextCheckpointContent = "";
    private Guid nextCheckpointBranch;
    private long nextCheckpointOrdinal;
    private long nextObservedWait = -1;

    // The host must supply the verified effective content/format identity and
    // a private profile directory. Until it can, the real loop leaves this off.
    internal void NextBindCheckpointProfile(string folder, string contentIdentity)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(contentIdentity);
        lock (lifecycleGate)
        {
            if (thread?.IsAlive == true) throw new InvalidOperationException("Bind checkpoint storage before starting the VM.");
            nextCheckpointStore = new WaitCheckpointStore(folder);
            nextCheckpointContent = contentIdentity;
        }
    }

    private void NextBeginCheckpointSession()
    {
        nextCheckpointBranch = Guid.NewGuid();
        nextCheckpointOrdinal = 0;
        nextObservedWait = -1;
    }

    internal bool NextObserveCheckpointWait(EmueraConsole? console)
    {
        if (nextCheckpointStore is not { } store || console is null ||
            !NextBridge.IsRecording || !NextBridge.IsOwnerThread ||
            MinorShift.Emuera.GlobalStatic.Process is not { } process) return false;
        NextTextCheckpoint? saved;
        lock (inputGate)
        {
            var id = console.NextIdentity().RequestId;
            if (id < 0 || id == nextObservedWait || pendingInput is not null) return false;
            nextObservedWait = id; // process-local dedupe only; never persisted as progress
            saved = NextCaptureTextCheckpoint(process, console);
        }
        if (saved?.Vm.Execution.Stack.Line is not { } continuation) return false;
        var node = new CheckpointNode(nextCheckpointBranch, nextCheckpointOrdinal + 1,
            nextCheckpointContent, JsonSerializer.Serialize(continuation));
        try
        {
            if (!store.SaveAutomatic(node, () => JsonSerializer.SerializeToUtf8Bytes(saved))) return false;
            nextCheckpointOrdinal = node.Ordinal;
            return true;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            // A failed rolling write leaves the preceding checkpoint usable and
            // must not stall play or retry on every timer tick at this same wait.
            NextBridge.Record("checkpoint-error", "automatic write failed");
            return false;
        }
    }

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
            NextBeginCheckpointSession();
            nextObservedWait = vm.Request.ID; // restored frame is not new progress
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
