#nullable enable
using System;
using System.Collections.Generic;
using System.Collections.Immutable;
using System.Globalization;
using System.Linq;
using EraTW.Next.GEmuera;

namespace MinorShift.Emuera.GameView;

// Compiled alongside the pinned upstream source; no reflection or mutable global
// enumeration by the UI. This is the deliberately narrow private adapter seam.
internal sealed partial class EmueraConsole
{
    internal (long RequestId, string State) NextIdentity() =>
        (IsWaitInputState && inputReq is not null ? inputReq.ID : -1, state.ToString());

    internal bool NextAccepts(long request) =>
        IsWaitInputState && inputReq is not null && inputReq.ID == request;

    internal NativeFrame NextCapture(Guid session, long revision)
    {
        var identity = NextIdentity();
        var lines = GetDisplayLinesSnapshotForuEmuera();
        var text = ImmutableArray.CreateBuilder<string>();
        var choices = ImmutableArray.CreateBuilder<NativeChoice>();
        bool legacy = InputType == GameProc.InputType.PrimitiveMouseKey;
        foreach (var line in lines)
        {
            if (line?.Buttons is null) continue;
            text.Add(string.Concat(line.Buttons.SelectMany(b => b.StrArray).Select(p => p.Str ?? "")));
            foreach (var button in line.Buttons)
            {
                // Unmapped layout/images stay available in the actual native view,
                // not rewritten into guessed semantic commands.
                if (button.StrArray.Any(p => p is not ConsoleStyledString)) legacy = true;
                if (!button.IsButton || (button.Generation != 0 && button.Generation != LastButtonGeneration))
                    continue;
                string value = button.IsInteger
                    ? button.Input.ToString(CultureInfo.InvariantCulture) : button.Inputs;
                choices.Add(new NativeChoice(string.Concat(button.StrArray.Select(p => p.Str ?? "")), value));
            }
        }
        var code = GlobalStatic.Process?.getCurrentLine;
        return new NativeFrame(session, revision, identity.RequestId, InputType.ToString(),
            inputReq?.Timelimit ?? -1, identity.State, text.ToImmutable(), choices.ToImmutable(),
            legacy, code?.Position?.Filename ?? "", code?.Position?.LineNo ?? 0,
            code?.ParentLabelLine?.LabelName ?? "");
    }
}
