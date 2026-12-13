#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private PanelContainer? _startupRecovery;
    private FileDialog? _startupPicker;

    private bool TryConfigureGameDirectory(string requested, out string reason)
    {
        try
        {
            string path = Path.GetFullPath(requested);
            if (!FirstWindow.ConfigureLegacyRunnerSession(path, "snake", out reason)) return false;
            _gameRoot = path;
            return true;
        }
        catch (Exception error) when (error is ArgumentException or IOException or UnauthorizedAccessException
            or NotSupportedException)
        {
            reason = "invalid_era_game_directory";
            return false;
        }
    }

    private void ShowStartupRecovery(string reason)
    {
        const string probePrefix = "--next-startup-recovery-test=";
        string[] args = OS.GetCmdlineUserArgs();
        bool headless = DisplayServer.GetName() == "headless";
        string? probe = headless ? args.FirstOrDefault(a => a.StartsWith(probePrefix, StringComparison.Ordinal)) : null;
        SetProcess(false);
        SetProcessInput(false);
        if (headless && probe is null)
        {
            GD.PushError(reason);
            GetTree().Quit(2);
            return;
        }

        // Do not let local control or game-bound profiles migrate to the
        // selected replacement. Unknown options default to a scoped launch.
        bool canReselect = reason == "invalid_era_game_directory" && args.All(a =>
            a.StartsWith("--game-root=", StringComparison.Ordinal) ||
            a.StartsWith("--next-window-size=", StringComparison.Ordinal) || a == probe);
        GD.PushWarning("Native startup blocked: " + reason);
        GetTree().AutoAcceptQuit = false;
        var recovery = _startupRecovery = new PanelContainer { Name = "StartupRecovery" };
        recovery.AddThemeStyleboxOverride("panel", Surface(WarmPaper.Frame, 24, 20));
        AddChild(recovery);
        recovery.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        var contents = new VBoxContainer { Alignment = BoxContainer.AlignmentMode.Center };
        contents.AddThemeConstantOverride("separation", 10);
        recovery.AddChild(contents);
        var heading = StartupLabel("未能启动游戏", 28, WarmPaper.FrameText);
        heading.Name = "StartupRecoveryTitle";
        contents.AddChild(heading);
        var detail = StartupLabel(reason == "invalid_era_game_directory"
            ? "请选择直接包含 ERB，以及 CSV、DAT 或 resources 的可信本地游戏目录。"
            : "当前原生启动配置无法使用。请检查启动方式后重试。", 17, WarmPaper.FrameText);
        contents.AddChild(detail);
        if (!canReselect)
            contents.AddChild(StartupLabel("此启动附带额外选项。请重新启动，并核对游戏目录和与之匹配的配置。",
                15, WarmPaper.FrameText));

        var actions = new HBoxContainer { Alignment = BoxContainer.AlignmentMode.Center };
        contents.AddChild(actions);
        var skin = new WorkbenchSurface.ButtonSkin(WarmPaper.Frame, WarmPaper.FrameText,
            WorkbenchSurface.WorldMuted, WarmPaper.FrameAccent, WorkbenchSurface.WorldBorder);
        Button? pick = null;
        if (canReselect)
        {
            var dialog = _startupPicker = new FileDialog
            {
                Title = "选择可信本地游戏目录", FileMode = FileDialog.FileModeEnum.OpenDir,
                Access = FileDialog.AccessEnum.Filesystem,
            };
            recovery.AddChild(dialog);
            dialog.DirSelected += candidate =>
            {
                if (_startupRecovery != recovery) return;
                if (!TryConfigureGameDirectory(candidate, out _))
                {
                    detail.Text = "这个目录也未通过原生验证。请选择实际的游戏根目录，而不是其中的 ERB 或 CSV 子目录。";
                    return;
                }
                _startupRecovery = null;
                _startupPicker = null;
                recovery.Hide();
                recovery.QueueFree();
                StartWorkbench(explicitGameRoot: true);
                SetProcess(true);
                SetProcessInput(true);
            };
            pick = new Button { Name = "StartupChooseGame", Text = "选择游戏目录…" };
            pick.Pressed += () => dialog.PopupCenteredRatio(.72f);
            skin.Apply(pick);
            actions.AddChild(pick);
        }
        var quit = new Button { Name = "StartupQuit", Text = "退出" };
        quit.Pressed += () => GetTree().Quit(2);
        skin.Apply(quit);
        actions.AddChild(quit);
        (pick ?? quit).GrabFocus();
        ApplyRequestedWindowSize();
        if (probe is not null) _ = ProbeStartupRecoveryAsync(probe[probePrefix.Length..], canReselect);
    }

    private static Label StartupLabel(string text, int size, Color ink)
    {
        var label = new Label { Text = text, HorizontalAlignment = HorizontalAlignment.Center,
            AutowrapMode = TextServer.AutowrapMode.WordSmart };
        label.AddThemeFontSizeOverride("font_size", size);
        WorkbenchSurface.Label(label, ink, WarmPaper.Frame);
        return label;
    }

    private async Task ProbeStartupRecoveryAsync(string fixture, bool canReselect)
    {
        try
        {
            await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
            AssertNative(_startupRecovery is { Visible: true } && _nativeMain is null && NextBridge.Journal is null,
                "A rejected startup reached the native host.");
            if (!canReselect)
            {
                AssertNative(_startupPicker is null && _startupRecovery!.FindChild("StartupChooseGame", true, false) is null,
                    "The scoped startup retained a directory picker.");
                GD.Print("ERATW_STARTUP_SCOPED:PASS noReselect=true noHost=true");
                GetTree().Quit(2);
                return;
            }

            var picker = _startupPicker ?? throw new InvalidOperationException("No original directory recovery picker.");
            picker.EmitSignal(FileDialog.SignalName.DirSelected, Path.Combine(fixture, "ERB"));
            AssertNative(_startupRecovery is not null && _nativeMain is null && NextBridge.Journal is null,
                "An invalid second selection reached the native host.");
            picker.EmitSignal(FileDialog.SignalName.DirSelected, fixture);
            var ready = await WaitFor(frame => frame.RequestId >= 0 && frame.FunctionName == "NEXT_MENU");
            await WaitForPresentationAsync(ready);
            AssertNative(_startupRecovery is null && _nativeMain is not null && _transcript.Text.Contains("NEXT_READY",
                StringComparison.Ordinal) && ready.Receipt is null, "The valid selected fixture did not reach its native opening.");
            GD.Print("ERATW_STARTUP_RECOVERY:PASS invalidStillBlocked=true originalStarted=true");
            await CloseAsync(0);
        }
        catch (Exception error)
        {
            GD.PushError(error.Message);
            if (_nativeMain is null) GetTree().Quit(3);
            else await CloseAsync(3);
        }
    }
}
