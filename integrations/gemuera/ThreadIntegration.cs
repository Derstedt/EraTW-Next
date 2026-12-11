using System;
using EraTW.Next.GEmuera;
using EraTW.Next.Runtime;
using MinorShift.Emuera;

public partial class EmueraThread
{
    private void Work()
    {
        string fault = null;
        try { WorkLegacy(); }
        catch (OperationCanceledException) when (LegacyBridge.Current?.IsStopping == true) { }
        catch (Exception error)
        {
            fault = error.ToString();
            Godot.GD.PrintErr("EraTW-Next worker failed: " + fault);
        }
        finally
        {
            running = false;
            LegacyBridge.Finish(fault);
        }
    }

    // Signal only. Main-thread rendering must keep servicing outstanding worker
    // graphics requests until IsSessionActive becomes false. End() then cleans up.
    internal void RequestNextStop()
    {
        running = false;
        SignalInputEvent();
    }

    private bool NextInputMatches(PendingInput input)
    {
        if (input.NextCommand is null) return true;
        var session = LegacyBridge.Current;
        var console = GlobalStatic.Console;
        return session is not null && !session.IsStopping && console?.IsWaitingInput == true
            && input.NextCommand.Ticket.SessionId == session.Id
            && input.NextCommand.Ticket.RequestId == console.NextRequestId;
    }

    private void TryTakeNextInput()
    {
        if (pendingInput is not null) return;
        var command = LegacyBridge.Current?.TakeInput();
        if (command is not null)
            pendingInput = new PendingInput(command.Value, command.Skip, command.MouseButton,
                command.FromButton) { NextCommand = command };
    }
}
