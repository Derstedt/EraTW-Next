#nullable enable
using System;
using System.Linq;
using System.Text.Json;
using MinorShift.Emuera.GameData.Function;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.Runtime.Utils.PluginSystem;

namespace MinorShift.Emuera.GameProc;

internal sealed record NativeTrainMenu(int[] Commands, int LastCalled, int LastAdded, int Printed,
    long SystemResult, long DefaultNumber, string DefaultText, bool Flow, bool FlowString, bool CanSkip, bool ForceSkip);

internal sealed record NativeVmCheckpoint(NativeExecutionCheckpoint Execution, NativeBuiltinWorld World,
    NativeTrainMenu? TrainMenu = null)
{
    internal sealed record Prepared(InputRequest Request, Action CommitVm);

    internal string? ContinuationKey() =>
        Execution.Stack.Line is { } line ? JsonSerializer.Serialize(line) :
        IsRootTrainMenu(Execution) && TrainMenu is not null ? "native-train-menu-v1" : null;

    internal static bool IsRootTrainMenu(NativeExecutionCheckpoint execution) =>
        execution.Stack is { Line: null, SystemState: SystemStateCode.Train_WaitInput,
            Begin: BeginType.NULL, Frames.Length: 0 } &&
        execution.Wait is { IsSystemInput: true, Type: InputType.IntValue or InputType.StrValue };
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
        vEvaluator is not null && labelDic is not null && !Config.UseNewRandom && !HasSequenceInput &&
        RuntimeDataStore.Maps.Count == 0 && RuntimeDataStore.XmlDocuments.Count == 0 &&
        RuntimeDataStore.DataTables.Count == 0 && RuntimeDataStore.NextDataTableRowId == 1;

    internal NativeVmCheckpoint? NextCaptureVmCheckpoint()
    {
        if (!NextSupportsCheckpoint() || NativeExecutionCheckpoint.CaptureAtWait(state, console) is not { } execution)
            return null;
        NativeTrainMenu? menu = null;
        if (NativeVmCheckpoint.IsRootTrainMenu(execution))
        {
            if (isCTrain || comAble is null) return null;
            menu = new(comAble.ToArray(), lastCalledComable, lastAddCom, printComCount, systemResult,
                flowinputDef, flowinputDefString, flowinput, flowinputString, flowinputCanSkip, flowinputForceSkip);
        }
        return new(execution, NativeBuiltinWorld.Capture(vEvaluator.VariableData, vEvaluator.Rand), menu);
    }

    // The caller must prepare the display, retire the old input mailbox, then
    // commit and install the returned request at the same VM-owner safe point.
    internal NativeVmCheckpoint.Prepared? NextPrepareVmCheckpoint(NativeVmCheckpoint saved)
    {
        if (!NextSupportsCheckpoint() || !console.IsWaitingInput ||
            saved.Execution.Restore(console, labelDic) is not { } execution) return null;
        var menu = saved.TrainMenu;
        if (NativeVmCheckpoint.IsRootTrainMenu(saved.Execution))
        {
            if (menu is null || isCTrain || comAble is null || menu.Commands.Length != comAble.Length ||
                menu.Commands.Any(command => command < -1 || command >= TrainName.Length)) return null;
        }
        else if (menu is not null) return null;
        var commands = menu?.Commands.ToArray();
        var world = saved.World.PrepareInto(vEvaluator.VariableData);
        return new(execution.Request, () =>
        {
            world.Commit();
            if (menu is not null)
            {
                comAble = commands!;
                lastCalledComable = menu.LastCalled;
                lastAddCom = menu.LastAdded;
                printComCount = menu.Printed;
                systemResult = menu.SystemResult;
                flowinputDef = menu.DefaultNumber;
                flowinputDefString = menu.DefaultText;
                flowinput = menu.Flow;
                flowinputString = menu.FlowString;
                flowinputCanSkip = menu.CanSkip;
                flowinputForceSkip = menu.ForceSkip;
            }
            vEvaluator.NextInstallCheckpointRandom(world.Random);
            state = originalState = execution.State;
            if (exm is not null) PluginManager.GetInstance().SetParent(this, state, exm);
        });
    }
}
