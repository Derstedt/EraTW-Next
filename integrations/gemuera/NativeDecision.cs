#nullable enable
using System;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;

namespace EraTW.Next.GEmuera;

/// <summary>
/// Guard a human-visible choice, not a claim of complete VM-state equality.
/// Request/revision changes caused solely by redisplay do not expire the intent.
/// Consumption receipts do: a repeated effect must require a fresh observation.
/// </summary>
internal static class NativeDecision
{
    public static string Fingerprint(NativeFrame frame) => Convert.ToHexString(
        SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(new {
            frame.SessionId, frame.InputType, frame.TimeoutMs, frame.EngineState,
            frame.Lines, frame.Choices, frame.RequiresLegacy,
            frame.SourceFile, frame.SourceLine, frame.FunctionName,
            frame.Ended, frame.Error, frame.AtBuiltInTitle, frame.World, frame.Region, frame.InputActor, frame.Receipt, frame.LoadEpoch
        })));

    // A transport-only redisplay must not send a reader back to page one.
    internal static bool KeepsChoicePage(NativeFrame? previous, NativeFrame next) =>
        previous is { DecisionId: not null } && !next.Ended &&
        previous.SessionId == next.SessionId && previous.DecisionId == next.DecisionId;

    internal static bool KeepsTextDraft(NativeFrame? previous, NativeFrame next) =>
        previous is not null && !next.Ended && next.RequestId >= 0 &&
        previous.SessionId == next.SessionId && previous.RequestId == next.RequestId &&
        previous.InputType == next.InputType && previous.LoadEpoch == next.LoadEpoch;

    // Values are the engine's Process.endOpenning contract, never a guess
    // about values in the script-owned SYSTEM_TITLE menu.
    internal static string? BuiltInTitleInput(NativeFrame? frame, bool load) =>
        frame is { AtBuiltInTitle: true, Ended: false, Error: null, RequestId: >= 0, InputType: "IntValue" }
            ? (load ? "1" : "0") : null;

    // A character's ID is a label, not a VM input. Only forward a unique
    // TARGET_CHANGE option the source-bound adapter observed in this wait.
    internal static NativeChoice? TargetChoice(NativeFrame? frame, long character)
    {
        if (frame is not { Ended: false, Error: null, RequestId: >= 0, Region.Status: "observed" } ||
            frame.InputType is not ("IntValue" or "StrValue") ||
            !frame.Region.People.Any(person => person.Index == character && !person.IsTarget))
            return null;
        NativeChoice? match = null;
        foreach (var candidate in frame.Region.Candidates)
        {
            if (candidate.Kind != "target" || candidate.Character != character ||
                candidate.Source.Function != "TARGET_CHANGE" || candidate.Availability != "advertised" ||
                !candidate.Unambiguous || candidate.ChoiceIndex < 0 || candidate.ChoiceIndex >= frame.Choices.Length)
                continue;
            var choice = frame.Choices[candidate.ChoiceIndex];
            if (choice.Value != candidate.Value || choice.Label != candidate.Label ||
                frame.Choices.Count(option => option.Value == choice.Value) != 1) continue;
            if (match is not null) return null;
            match = choice;
        }
        return match;
    }

    public static bool Allows(NativeFrame? frame, string context, string value) =>
        frame is { Ended: false, Error: null } && frame.RequestId >= 0 &&
        frame.InputType is "IntValue" or "StrValue" &&
        frame.DecisionId == context &&
        frame.Choices.Any(choice => choice.Value == value && !string.IsNullOrWhiteSpace(choice.Label));
}
