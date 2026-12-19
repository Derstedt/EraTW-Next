#nullable enable
using System.Collections.Generic;

namespace MinorShift.Emuera.GameProc;

internal sealed partial class CalledFunction
{
    internal sealed record NextCall(string Name, NativeProgramCounter Top, NativeProgramCounter Current,
        NativeProgramCounter? Return, bool IsEvent, bool IsJump, bool Finished, int Group, int Counter,
        int VariadicCount, EraFlQuestStartLookupContext? QuestLookup);

    internal NextCall? CaptureNextCall()
    {
        if (TopLabel is null || CurrentLabel is null || NativeProgramCounter.Capture(TopLabel) is not { } top ||
            NativeProgramCounter.Capture(CurrentLabel) is not { } current) return null;
        var continuation = returnAddress is null ? null : NativeProgramCounter.Capture(returnAddress);
        if (returnAddress is not null && continuation is null) return null;
        return new(FunctionName, top, current, continuation, IsEvent, IsJump, Finished, group, counter,
            VariadicArgCount, EraFlQuestStartLookup.IsCaptured ? EraFlQuestStartLookup : null);
    }

    internal static CalledFunction? RestoreNextCall(LabelDictionary dictionary, NextCall saved,
        IReadOnlyList<FunctionLabelLine>? labels = null)
    {
        labels ??= dictionary.GetAllLabels(false);
        if (saved.Top.Resolve(labels) is not FunctionLabelLine top ||
            saved.Current.Resolve(labels) is not FunctionLabelLine current) return null;
        var continuation = saved.Return?.Resolve(labels);
        if (saved.Return is not null && continuation is null) return null;
        List<FunctionLabelLine>[]? events = null;
        if (saved.IsEvent)
        {
            events = dictionary.GetEventLabels(saved.Name);
            if (events is null || (uint)saved.Group >= (uint)events.Length ||
                (uint)saved.Counter >= (uint)events[saved.Group].Count ||
                events[saved.Group][saved.Counter] != current) return null;
        }
        return new(saved.Name)
        {
            TopLabel = top, CurrentLabel = current, returnAddress = continuation, eventLabelList = events,
            IsEvent = saved.IsEvent, IsJump = saved.IsJump, Finished = saved.Finished,
            group = saved.Group, counter = saved.Counter, VariadicArgCount = saved.VariadicCount,
            EraFlQuestStartLookup = saved.QuestLookup.GetValueOrDefault()
        };
    }
}
