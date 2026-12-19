using System.Collections.Generic;
using System.Text.Json;
using System.Text.RegularExpressions;
using MinorShift.Emuera.GameData;
using MinorShift.Emuera.GameData.Expression;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.GameProc.Function;
using MinorShift.Emuera.Sub;
using J = System.Text.Json.JsonElement;

namespace MinorShift.Emuera.GameProc;

internal sealed partial class ErbLoader
{
    // The host appends the name directly to DatDir + "chara_". TOSTR uses
    // the current culture, so check its result at the original read site.
    private sealed class CharacterStem(IOperandTerm source) : IOperandTerm(EraType.String)
    {
        public override string GetStrValue(ExpressionMediator exm)
        {
            string name = source.GetStrValue(exm);
            if (!Regex.IsMatch(name, @"\A[A-Za-z0-9_-]+\z"))
                throw new CodeEE("N01: invalid character file name");
            return name;
        }
    }

    private IOperandTerm BindCharacterStem(J raw)
    {
        if (NodeType(raw) == "Literal")
        {
            Require(Regex.IsMatch(Text(raw.GetProperty("text")), @"\A[A-Za-z0-9_-]+\z"), "character file name");
            return Literal(raw);
        }
        Require(NodeType(raw) == "Builtin" && raw.GetProperty("name").ValueEquals("TOSTR")
                && raw.GetProperty("args").GetArrayLength() == 1, "character file number");
        var term = Builtin(raw);
        Require(term.IsString, "character file type");
        return new CharacterStem(term);
    }

    private (string, Argument) BindCoreAction(string kind, J value)
    {
        Require(orderedWriters != null, "ordered core action");
        // Emit the native FLOW_CONTROL instructions, not BEGIN or a file call.
        // The host checks __CAN_SAVE__, backs up the current state and starts its UI.
        string command = kind switch
        {
            "save-scene" => "SAVEGAME",
            "load-scene" => "LOADGAME",
            "save-global" => "SAVEGLOBAL",
            "load-global" => "LOADGLOBAL",
            "reset-data" => "RESETDATA",
            "init-rand" => "INITRAND",
            _ => null
        };
        if (command != null)
        {
            Require(Nil(value), "void core action");
            return (command, new VoidArgument());
        }
        int arity = kind switch
        {
            "add-copy-character" or "pick-up-character" or "do-train" or "load-character" or "load-text-index" or "check-character" => 1,
            "save-count" or "load-live" or "check-save" or "delete-save" => 1,
            "save-live" or "save-text-index" or "swap-characters" => 2,
            "graphics-clear" or "html-tag-split" => 2,
            "save-character" or "sprite-anime-create" => 3,
            "sprite-anime-add-frame" => 9,
            _ => throw Reject("core action kind")
        };
        Require(value.ValueKind == JsonValueKind.Array, "core action operands");
        var args = Items(value, arity, arity);
        foreach (var arg in args)
            Require(arg.ValueKind is JsonValueKind.Number or JsonValueKind.Object, "core action operand");
        switch (kind)
        {
            case "graphics-clear":
                return ("GCLEAR", MethodInstruction("GCLEAR", new[] { Integer(args[0]), Integer(args[1]) }, EraType.Integer));
            case "sprite-anime-create":
            case "sprite-anime-add-frame":
            {
                string method = kind == "sprite-anime-create" ? "SPRITEANIMECREATE" : "SPRITEANIMEADDFRAME";
                var operands = new IOperandTerm[arity];
                operands[0] = Operand(args[0]);
                Require(operands[0].IsString, "animation name");
                for (int i = 1; i < arity; i++) operands[i] = Integer(args[i]);
                return (method, MethodInstruction(method, operands, EraType.Integer));
            }
            case "html-tag-split":
            {
                var source = Operand(args[0]);
                var dest = Slot(args[1], textDestination: true);
                string bank = Text(args[1].GetProperty("bank"));
                Number(Items(args[1].GetProperty("indices"), 1, 1)[0], 0);
                Require(source.IsString && (bank is "RESULTS" or "LOCALS")
                        && !sharedNames.Contains(bank) && !privateNames.Contains(bank)
                        && dest.Identifier is { IsArray1D: true, IsCharacterData: false, IsReference: false,
                            IsPrivate: false, IsForbid: false }, "html split vector");
                // Native SP_HTMLSPLIT always uses the system RESULT:0 when count is omitted.
                var count = new VariableTerm(GlobalStatic.VariableData.GetSystemVariableToken("RESULT"),
                    new IOperandTerm[] { new SingleTerm(0) });
                return ("HTML_TAGSPLIT", new SpHtmlSplitArgument(source, dest.Identifier, count));
            }
            case "check-save":
                // CheckdataMethod sets RESULTS; METHOD_Instruction stores the returned state in RESULT.
                return ("CHKDATA", MethodInstruction("CHKDATA", new[] { Integer(args[0]) }, EraType.Integer));
            case "delete-save":
            {
                var selected = Slot(args[0]);
                Number(Items(args[0].GetProperty("indices"), 1, 1)[0], 0);
                Require(selected.Identifier is { IsPrivate: true, IsInteger: true, IsArray1D: true,
                    IsCharacterData: false, IsReference: false, IsConst: false, IsCalc: false, IsForbid: false },
                    "private save slot");
                return ("DELDATA", new ExpressionArgument(selected));
            }
            case "save-count":
            case "load-live":
            {
                // Only fixed-index integer cells cross this boundary. Slot binds the
                // current label's private token, without reading the selected file number.
                bool write = kind == "save-count";
                var cell = Slot(args[0], write: write);
                Number(Items(args[0].GetProperty("indices"), 1, 1)[0], int.MaxValue);
                Require(cell.Identifier is { IsInteger: true, IsArray1D: true, IsCharacterData: false,
                    IsReference: false, IsForbid: false }, "save slot cell");
                if (write) return ("SAVENOS", new SpGetIntArgument(cell));
                return ("LOADDATA", new ExpressionArgument(cell));
            }
            case "swap-characters":
                return ("SWAPCHARA", new SpSwapCharaArgument(Integer(args[0]), Integer(args[1])));
            case "save-text-index":
            {
                var text = Operand(args[0]);
                Require(text.IsString, "numbered text content");
                return ("SAVETEXT", MethodInstruction("SAVETEXT", new[] { text, Integer(args[1]) }, EraType.Integer));
            }
            case "check-character":
            {
                Require(NodeType(args[0]) == "Slot" && args[0].GetProperty("bank").ValueEquals("RESULTS")
                        && !privateNames.Contains("RESULTS") && !sharedNames.Contains("RESULTS"), "character check source");
                var file = new CharacterStem(Slot(args[0]));
                return ("CHKCHARADATA", MethodInstruction("CHKCHARADATA", new IOperandTerm[] { file }, EraType.Integer));
            }
            case "add-copy-character":
            case "pick-up-character":
                // PICKUPCHARA distinguishes MASTER/ASSI/TARGET VariableTerms from numbers.
                return (kind == "add-copy-character" ? "ADDCOPYCHARA" : "PICKUPCHARA",
                    new ExpressionArrayArgument(new List<IOperandTerm> { Integer(args[0]) }));
            case "do-train":
                return ("DOTRAIN", new ExpressionArgument(Integer(args[0])));
            case "load-text-index":
                // Only the numbered native save-directory overload, never a path or directory override.
                return ("LOADTEXT", MethodInstruction("LOADTEXT", new[] { Integer(args[0]) }, EraType.String));
            case "load-character":
                return ("LOADCHARA", new ExpressionArgument(BindCharacterStem(args[0])));
            case "save-character":
            {
                var name = BindCharacterStem(args[0]);
                var note = Operand(args[1]);
                Require(note.IsString, "character save note");
                if (args[2].ValueKind == JsonValueKind.Number) Number(args[2], int.MaxValue);
                else Require(NodeType(args[2]) == "Slot", "character save index");
                return ("SAVECHARA", new ExpressionArrayArgument(new List<IOperandTerm> { name, note, Integer(args[2]) }));
            }
            case "save-live":
            {
                var slot = Integer(args[0]);
                var note = Operand(args[1]);
                Require(note.IsString, "save note");
                if (NodeType(args[1]) == "Literal")
                {
                    Require(Text(args[1].GetProperty("text")).IndexOfAny(new[] { '\r', '\n' }) < 0, "save note");
                    Require(args[0].ValueKind != JsonValueKind.Number || args[0].GetInt64() is < 0 or > 9, "legacy save");
                }
                return ("SAVEDATA", new SpSaveDataArgument(slot, note));
            }
            default: throw Reject("core action kind");
        }
    }
}
