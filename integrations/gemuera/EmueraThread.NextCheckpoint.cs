#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using MinorShift.Emuera.GameProc;
using MinorShift.Emuera.GameView;

public partial class EmueraThread
{
    internal sealed record NextTextCheckpoint(NativeVmCheckpoint Vm, EmueraConsole.NextTextScreen Screen);

    private WaitCheckpointStore? nextCheckpointStore;
    internal bool NextHasCheckpointProfile => nextCheckpointStore is not null;
    private string nextCheckpointContent = "";
    private Guid nextCheckpointBranch;
    private long nextCheckpointOrdinal;
    private long nextObservedWait = -1;
    private long nextCheckpointRequest = -1;
    private CheckpointNode? nextCheckpointNode;

    private sealed record PendingCheckpoint(NativeFrame Frame, int? Slot, bool Load)
    {
        public TaskCompletionSource<bool> Result { get; } = new(TaskCreationOptions.RunContinuationsAsynchronously);
    }
    private PendingCheckpoint? nextPendingCheckpoint;

    internal Task<bool> NextRequestCheckpoint(NativeFrame frame, int? slot, bool load)
    {
        PendingCheckpoint request;
        lock (inputGate)
        {
            if (!running || nextCheckpointStore is null || slot is < 0 || (!load && slot is null) ||
                NextMailboxBusy || !NextBridge.Matches(frame.SessionId, frame.RequestId, frame.Revision) ||
                !_nextAuthority.PlayerMaySubmit(NextBridge.Latest))
                return Task.FromResult(false);
            nextPendingCheckpoint = request = new(frame, slot, load);
        }
        SignalInputEvent();
        return request.Result.Task;
    }

    private void NextServiceCheckpoint(EmueraConsole? console)
    {
        PendingCheckpoint? request;
        lock (inputGate) request = nextPendingCheckpoint;
        if (request is null) return;
        bool success = false;
        try
        {
            var frame = request.Frame;
            lock (inputGate)
                if (!running || !NextBridge.Matches(frame.SessionId, frame.RequestId, frame.Revision) ||
                    !_nextAuthority.PlayerMaySubmit(NextBridge.Latest)) return;
            if (console is null || !console.NextAccepts(frame.RequestId) ||
                MinorShift.Emuera.GlobalStatic.Process is not { } process) return;
            success = request.Load
                ? NextReadTextCheckpoint(process, console, request.Slot)
                : NextSaveManualCheckpoint(process, console, request.Slot!.Value);
        }
        finally { NextFinishCheckpoint(success); }
    }

    private void NextFinishCheckpoint(bool success)
    {
        lock (inputGate)
        {
            nextPendingCheckpoint?.Result.TrySetResult(success);
            nextPendingCheckpoint = null;
        }
    }

    private (string? Project, string Root, string Slots, bool N01)? nextLocalCheckpointProfile;

    internal void NextConfigureFixtureCheckpoints(string project, string root, string slots) =>
        nextLocalCheckpointProfile = (project, root, slots, false);

    internal void NextConfigureContentCheckpoints(string root, string slots) =>
        nextLocalCheckpointProfile = (null, root, slots, false);

    internal void NextConfigureN01Checkpoints(string root, string slots) =>
        nextLocalCheckpointProfile = (null, root, slots, true);

    private string? NextCheckFixtureBeforeStart(bool debug) =>
        !debug && nextLocalCheckpointProfile is { } profile
            ? ReadCheckpointContent(profile.Project, profile.Root, profile.Slots, profile.N01) : null;

    private static string? ReadCheckpointContent(string? project, string root, string slots, bool n01) =>
        n01 ? NativeN01CheckpointIdentity.Read(root, slots) :
        project is null ? NativeContentCheckpointIdentity.Read(root) :
            NativeFixtureCheckpointIdentity.ReadStatic(project, root);

    private void NextCheckFixtureAfterStart(string? before)
    {
        if (nextLocalCheckpointProfile is not { } profile) return;
        nextCheckpointStore = null;
        if (before is null || MinorShift.Emuera.Program.ExeDir is not { } actualRoot ||
            !string.Equals(Path.TrimEndingDirectorySeparator(Path.GetFullPath(profile.Root)),
                Path.TrimEndingDirectorySeparator(Path.GetFullPath(actualRoot)),
                OperatingSystem.IsWindows() ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal) ||
            MinorShift.Emuera.GlobalStatic.Process is not { } process ||
            !process.NextUsesEagerCheckpointContent ||
            (profile.N01 && !NativeN01CheckpointIdentity.Loaded()) ||
            ReadCheckpointContent(profile.Project, actualRoot, profile.Slots, profile.N01) != before)
        {
            if (profile.Project is null)
                Godot.GD.PushWarning("H05 unavailable: the selected content is not a stable full-load game root.");
            return;
        }
        nextCheckpointContent = NativeFixtureCheckpointIdentity.Complete(
            profile.N01 ? "n01-mounted-1:" + before : profile.Project is null ? "local-game-1:" + before : before,
            MinorShift.Emuera.Program.CoreProfile.ToString(), MinorShift.Emuera.JSONConfig.Data,
            typeof(EmueraThread).Module.ModuleVersionId,
            typeof(GEmuera.Core.Compatibility.BuiltInDialectCatalog).Module.ModuleVersionId);
        nextCheckpointStore = new WaitCheckpointStore(profile.Project is null
            ? Path.Combine(profile.Slots, nextCheckpointContent) : profile.Slots);
    }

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
        nextObservedWait = nextCheckpointRequest = -1;
        nextCheckpointNode = null;
    }

    private CheckpointNode? NextNodeFor(long request, NextTextCheckpoint saved)
    {
        if (nextCheckpointRequest == request) return nextCheckpointNode;
        if (saved.Vm.ContinuationKey() is not { } continuation) return null;
        var node = new CheckpointNode(nextCheckpointBranch, ++nextCheckpointOrdinal,
            nextCheckpointContent, continuation);
        nextCheckpointRequest = request;
        return nextCheckpointNode = node;
    }

    internal bool NextObserveCheckpointWait(EmueraConsole? console)
    {
        if (nextCheckpointStore is not { } store || console is null ||
            !NextBridge.IsRecording || !NextBridge.IsOwnerThread ||
            MinorShift.Emuera.GlobalStatic.Process is not { } process) return false;
        NextTextCheckpoint? saved;
        long id;
        lock (inputGate)
        {
            id = console.NextIdentity().RequestId;
            if (id < 0 || id == nextObservedWait || pendingInput is not null) return false;
            nextObservedWait = id; // process-local dedupe only; never persisted as progress
            saved = NextCaptureTextCheckpoint(process, console);
        }
        if (saved is null || NextNodeFor(id, saved) is not { } node) return false;
        try
        {
            return store.SaveAutomatic(node, () => JsonSerializer.SerializeToUtf8Bytes(saved));
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            // A failed rolling write leaves the preceding checkpoint usable and
            // must not stall play or retry on every timer tick at this same wait.
            Godot.GD.PushWarning("Automatic checkpoint could not be written; previous slot retained.");
            return false;
        }
    }

    internal bool NextSaveManualCheckpoint(Process process, EmueraConsole console, int slot)
    {
        if (slot < 0 || nextCheckpointStore is not { } store) return false;
        if (NextCaptureTextCheckpoint(process, console) is not { } saved)
        {
            Godot.GD.PushWarning("H05 capture refused: " + console.NextDescribeCheckpointDisplay());
            return false;
        }
        if (NextNodeFor(console.NextIdentity().RequestId, saved) is not { } node)
        {
            Godot.GD.PushWarning("H05 capture has no resumable native source line.");
            return false;
        }
        try
        {
            store.SaveManual(slot, node, JsonSerializer.SerializeToUtf8Bytes(saved));
            return true;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    internal bool NextReadTextCheckpoint(Process process, EmueraConsole console, int? slot)
    {
        if (slot is < 0 || nextCheckpointStore is not { } store ||
            !NextBridge.IsRecording || !NextBridge.IsOwnerThread) return false;
        WaitCheckpoint record;
        NextTextCheckpoint? saved;
        try
        {
            record = store.Read(slot, nextCheckpointContent);
            saved = JsonSerializer.Deserialize<NextTextCheckpoint>(record.Payload);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or InvalidDataException or JsonException)
        {
            return false;
        }
        if (saved is not { Vm.Execution.Stack: not null, Screen: not null } || saved.Vm.ContinuationKey() is not { } continuation ||
            continuation != record.Node.Continuation ||
            !NextRestoreTextCheckpoint(process, console, saved, slot)) return false;
        nextCheckpointRequest = nextObservedWait;
        nextCheckpointNode = record.Node; // manual copy of the restored node retains its identity
        return true;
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
        if (!NextBridge.IsRecording || !NextBridge.IsOwnerThread) return false;
        NativeVmCheckpoint.Prepared? vm;
        Action? screen;
        try
        {
            vm = process.NextPrepareVmCheckpoint(checkpoint.Vm);
            screen = vm is null ? null : console.NextPrepareTextScreen(checkpoint.Screen);
        }
        catch (InvalidDataException) { return false; }
        if (vm is null || screen is null) return false;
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
            NextBridge.Record("append", string.Concat(line.Buttons.SelectMany(NativeTextDisplay.NativeText)));
        NextBridge.Publish(console, force: true);
        return true;
    }
}
