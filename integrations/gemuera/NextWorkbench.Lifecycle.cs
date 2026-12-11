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
        SetLegacy(_legacy);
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
            GD.PushError(error.ToString());
            return false;
        }
        finally
        {
            _transitioning = false;
            SetLegacy(_legacy);
            RenderChoices(); RenderInput();
            _lifecycle.Release();
        }
    }

    private Task<bool> RestartAsync() => TransitionAsync(true);
    private Task<bool> StopAsync() => TransitionAsync(false);

    public override void _Notification(int what)
    {
        if (what == NotificationWMCloseRequest) _ = CloseAsync(0);
    }

    private async Task CloseAsync(int code)
    {
        if (_closing) return;
        _closing = true;
        await _lifecycle.WaitAsync();
        _transitioning = true;
        SetLegacy(_legacy);
        try
        {
            await _nativeMain.NextStopAsync();
            _reader?.Dispose();
            GetTree().Quit(code);
        }
        catch (Exception error)
        {
            _closing = false;
            _state.Text = "退出未完成，原运行时仍需处理：" + error.Message;
            GD.PushError(error.ToString());
            if (_test) GetTree().Quit(3);
        }
        finally { _transitioning = false; _lifecycle.Release(); }
    }
}
