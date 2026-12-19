using System.Collections.Immutable;
using System.Globalization;

namespace EraTW.Next.Runtime;

// Internal draft contract, NOT the frozen cross-process v1 schema in issue #2.
public enum InputKind { Choice, Integer, Text, EnterKey, AnyKey }
public enum SubmitStatus { Accepted, WrongSession, Expired, Duplicate, Invalid, Stopped }
public enum ExitKind { Completed, Cancelled, Failed }
public sealed record Choice(string Id, string Label, string EngineValue);
public sealed record Prompt(
    InputKind Kind,
    string Label,
    ImmutableArray<Choice> Choices,
    TimeSpan? Timeout = null)
{
    public static Prompt Text(string label) =>
        new(InputKind.Text, label, ImmutableArray<Choice>.Empty);
}
public sealed record InputAnswer(string? Value, bool TimedOut);
public sealed record InputSubmission(Guid SessionId, Guid RequestId, string Value);
public sealed record SessionExit(ExitKind Kind, Exception? Error = null);
public abstract record Output;
public sealed record TextOutput(string Text, string? Speaker, bool EndOfBlock = true) : Output;
public sealed record SceneOutput(string SceneId, string? Speaker, string? Expression) : Output;
public sealed record InputOutput(Guid RequestId, Prompt Prompt) : Output;
public sealed record WaitOutput(TimeSpan Duration) : Output;
public sealed record Frame(Guid SessionId, long Sequence, Output Output);

// MaxEventCharacters is the text-fragment limit; it is not a cap on menu
// content or metadata. Capacity bounds queued event envelopes, not world state.
public sealed record SessionOptions(int Capacity = 64, int MaxEventCharacters = 131072)
{
    internal void Validate()
    {
        if (Capacity <= 0 || MaxEventCharacters < 2)
            throw new ArgumentOutOfRangeException(nameof(SessionOptions));
    }
}

/// <summary>
/// One invocation owns all game state and emits in execution order. No Godot types.
/// An adapter must integrate at its engine's actual safe points; it must NOT replay
/// scripts to redraw, and must NOT run a second timer beside a native engine timer.
/// </summary>
public interface IRuntimeDriver
{
    Task RunAsync(RuntimePort port, CancellationToken cancellationToken);
}

internal static class InputRules
{
    internal static void Validate(Prompt prompt)
    {
        if (!Enum.IsDefined(prompt.Kind)) throw new ArgumentOutOfRangeException(nameof(prompt));
        if (prompt.Choices.IsDefault) throw new ArgumentException("Choices must be initialized.");
        if (prompt.Timeout is { } timeout && timeout < TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(prompt), "Negative input timeout.");
        if (prompt.Kind == InputKind.Choice)
        {
            if (prompt.Choices.Length == 0 ||
                prompt.Choices.Any(c => string.IsNullOrEmpty(c.Id)) ||
                prompt.Choices.Select(c => c.Id).Distinct(StringComparer.Ordinal).Count() != prompt.Choices.Length)
                throw new ArgumentException("Choice IDs must be nonempty and unique.");
        }
        else if (prompt.Choices.Length != 0)
            throw new ArgumentException("Non-choice prompts cannot carry choices.");
    }

    internal static bool Resolve(Prompt prompt, string value, out string? engineValue)
    {
        engineValue = value;
        switch (prompt.Kind)
        {
            case InputKind.Choice:
                var choice = prompt.Choices.FirstOrDefault(c => c.Id == value);
                engineValue = choice?.EngineValue;
                return choice is not null;
            case InputKind.Integer:
                return long.TryParse(value, NumberStyles.Integer, CultureInfo.InvariantCulture, out _);
            case InputKind.EnterKey:
                return value.Length == 0;
            case InputKind.Text:
            case InputKind.AnyKey:
                return true;
            default:
                return false;
        }
    }
}
