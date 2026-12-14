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
            frame.Ended, frame.Error, frame.World, frame.Region, frame.InputActor, frame.Receipt
        })));

    public static bool Allows(NativeFrame? frame, string context, string value) =>
        frame is { Ended: false, Error: null } && frame.RequestId >= 0 &&
        frame.InputType is "IntValue" or "StrValue" &&
        frame.DecisionId == context &&
        frame.Choices.Any(choice => choice.Value == value && !string.IsNullOrWhiteSpace(choice.Label));
}
