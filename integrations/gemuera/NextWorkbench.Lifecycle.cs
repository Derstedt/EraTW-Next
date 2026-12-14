#nullable enable
using System;
using System.Threading;
using System.Threading.Tasks;
using Godot;

public partial class NextWorkbench
{
    private readonly SemaphoreSlim _lifecycle = new(1, 1);
    private bool _transitioning, _closing;

    private async Task<bool> TransitionAsync(bool restart)
    {
        // Repeated UI restart clicks are one operation, not queued resets.
        if (_transitioning || _closing) return false;
        await _lifecycle.WaitAsync();
        _transitioning = true;
        ApplyNativeInputOwner();
        RenderChoices(); RenderInput();
        try
        {
            if (restart) await _nativeMain.NextRestartAsync();
            else await _nativeMain.NextStopAsync();
            return true;
        }
        catch (Exception error)
        {
            _state.Text = "会话切换未完成，保留原宿主：" + error.Message;
            _diagnostics.Show();
            GD.PushError(error.ToString());
            return false;
        }
        finally
        {
            _transitioning = false;
            ApplyNativeInputOwner();
            RenderChoices(); RenderInput();
            _lifecycle.Release();
        }
    }

    private Task<bool> RestartAsync() => TransitionAsync(true);
    private Task<bool> StopAsync() => TransitionAsync(false);

    public override void _Notification(int what)
    {
        if (what != NotificationWMCloseRequest) return;
        if (_startupRecovery is not null) GetTree().Quit(2);
        else _ = CloseAsync(0);
    }

    private async Task CloseAsync(int code)
    {
        if (_closing) return;
        _closing = true;
        await _lifecycle.WaitAsync();
        _transitioning = true;
        ApplyNativeInputOwner();
        try
        {
            await _nativeMain.NextStopAsync();
            // Quit is deferred until the iteration ends. Stop the owner before
            // releasing its cursor; _ExitTree may safely run afterward.
            SetProcess(false);
            await _backdropWorkingSet.StopAsync();
            _reader?.Dispose();
            _reader = null;
            if ((_test || _control is not null) && code == 0)
            {
                // Exercise the real scene tree after disposal, not just Stop().
                await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
                AssertNative(!EmueraThread.instance.IsSessionActive, "Worker survived shutdown.");
                AssertNative(!IsProcessing() && _reader is null, "Presentation owner survived shutdown.");
                AssertNative(_presentationFailure is null, "Presentation failed during shutdown.");
                GD.Print("ERATW_NATIVE_SHUTDOWN:PASS " +
                    System.Text.Json.JsonSerializer.Serialize(new
                    {
                        nativeStopped = true, processingStopped = true, readerReleased = true
                    }));
            }
            GetTree().Quit(code);
        }
        catch (Exception error)
        {
            _closing = false;
            _state.Text = "退出未完成，原运行时仍需处理：" + error.Message;
            _diagnostics.Show();
            GD.PushError(error.ToString());
            if (_test) GetTree().Quit(3);
        }
        finally { _transitioning = false; _lifecycle.Release(); }
    }
}
