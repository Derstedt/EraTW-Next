#nullable enable

namespace MinorShift.Emuera.GameProc;

// A request's semantics, not its lifetime. The console owns remaining timer
// time; the input mailbox owns pending input. Neither belongs in this value.
internal sealed record NativeWaitRequest(InputType Type, bool OneInput, bool NoFocus, bool StopMesskip,
    bool IsSystemInput, bool EnablePointerInputMetadata, bool HasDefault, long DefaultNumber,
    string? DefaultText, bool MouseInput, long Timelimit, bool DisplayTime, string? TimeUpMessage)
{
    internal static NativeWaitRequest Capture(InputRequest input) => new(input.InputType, input.OneInput,
        input.NoFocus, input.StopMesskip, input.IsSystemInput, input.EnablePointerInputMetadata,
        input.HasDefValue, input.DefIntValue, input.DefStrValue, input.MouseInput, input.Timelimit,
        input.DisplayTime, input.TimeUpMes);

    internal InputRequest Restore() => new()
    {
        InputType = Type, OneInput = OneInput, NoFocus = NoFocus, StopMesskip = StopMesskip,
        IsSystemInput = IsSystemInput, EnablePointerInputMetadata = EnablePointerInputMetadata,
        HasDefValue = HasDefault, DefIntValue = DefaultNumber, DefStrValue = DefaultText,
        MouseInput = MouseInput, Timelimit = Timelimit, DisplayTime = DisplayTime, TimeUpMes = TimeUpMessage
    };
}
