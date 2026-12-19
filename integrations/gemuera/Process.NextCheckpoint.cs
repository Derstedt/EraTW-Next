#nullable enable
using System;
using MinorShift.Emuera.GameData.Function;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.Runtime.Utils.PluginSystem;

namespace MinorShift.Emuera.GameProc;

internal sealed record NativeVmCheckpoint(NativeExecutionCheckpoint Execution, NativeBuiltinWorld World)
{
    internal sealed record Prepared(InputRequest Request, Action CommitVm);
}

internal sealed partial class Process
{
    // Owner thread only. Other state stores and alternate RNGs are not
    // represented in this checkpoint, so those sessions cannot publish one.
    internal bool NextUsesEagerCheckpointContent =>
        LazyCurrentLazyStatus is LazyStatus.Disabled or LazyStatus.NoLazy;

    private bool NextSupportsCheckpoint() =>
        NextUsesEagerCheckpointContent &&
        state is not null && ReferenceEquals(state, originalState) && !initialiing &&
        vEvaluator is not null && labelDic is not null && !Config.UseNewRandom &&
        RuntimeDataStore.Maps.Count == 0 && RuntimeDataStore.XmlDocuments.Count == 0 &&
        RuntimeDataStore.DataTables.Count == 0 && RuntimeDataStore.NextDataTableRowId == 1;

    internal NativeVmCheckpoint? NextCaptureVmCheckpoint() =>
        NextSupportsCheckpoint() && NativeExecutionCheckpoint.CaptureAtWait(state, console) is { } execution
            ? new(execution, NativeBuiltinWorld.Capture(vEvaluator.VariableData, vEvaluator.Rand))
            : null;

    // The caller must prepare the display, retire the old input mailbox, then
    // commit and install the returned request at the same VM-owner safe point.
    internal NativeVmCheckpoint.Prepared? NextPrepareVmCheckpoint(NativeVmCheckpoint saved)
    {
        if (!NextSupportsCheckpoint() || !console.IsWaitingInput ||
            saved.Execution.Restore(console, labelDic) is not { } execution) return null;
        var world = saved.World.PrepareInto(vEvaluator.VariableData);
        return new(execution.Request, () =>
        {
            world.Commit();
            vEvaluator.NextInstallCheckpointRandom(world.Random);
            state = originalState = execution.State;
            if (exm is not null) PluginManager.GetInstance().SetParent(this, state, exm);
        });
    }
}
