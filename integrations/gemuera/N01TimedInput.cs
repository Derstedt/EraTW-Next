using System.Text.Json;
using MinorShift.Emuera.GameProc.Function;
using J = System.Text.Json.JsonElement;

namespace MinorShift.Emuera.GameProc;

internal sealed partial class ErbLoader
{
    private (string, SpTInputsArgument) BindTimedInput(string kind, J value)
    {
        Require(orderedWriters != null && value.ValueKind == JsonValueKind.Array, "ordered timed input");
        var (command, textDefault) = kind switch
        {
            "timed-int" => ("TINPUT", false),
            "timed-text" => ("TINPUTS", true),
            "timed-one-text" => ("TONEINPUTS", true),
            _ => throw Reject("timed input kind")
        };
        var args = Items(value, 4, 2);
        foreach (var arg in args)
            Require(arg.ValueKind is JsonValueKind.Number or JsonValueKind.Object, "timed input operand");

        // Bind live terms only. Native input owns truncation, defaults and WaitInput.
        var time = Integer(args[0]);
        var fallback = textDefault ? Operand(args[1]) : Integer(args[1]);
        Require(!textDefault || fallback.IsString, "timed input text default");
        var display = args.Length >= 3 ? Integer(args[2]) : null;
        var timeout = args.Length == 4 ? Operand(args[3]) : null;
        Require(timeout == null || timeout.IsString, "timed input timeout");
        return (command, new SpTInputsArgument(time, fallback, display, timeout));
    }
}
