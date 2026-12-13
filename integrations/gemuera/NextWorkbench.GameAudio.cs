#nullable enable
using Godot;

public partial class NextWorkbench
{
    private Button _gameMute = null!;
    private bool? _entryGameMute, _beforeAudioPreview, _lastGameMuteWrite;
    private bool _changedAudioPreview;

    private void BuildGameAudioControl(HBoxContainer row)
    {
        bool? current = ReadGameMute();
        _gameMute = new Button
        {
            Name = "PaletteGameMute", Text = "静音", ToggleMode = true, Disabled = current is null,
            AccessibilityName = "游戏静音，仅本次运行",
            TooltipText = "预览游戏总静音。应用仅保留到本次运行；不写入外观默认值，也不改原生音量。"
        };
        _gameMute.SetPressedNoSignal(current ?? false);
        _gameMute.Toggled += muted =>
        {
            if (EditingPalette && _beforeAudioPreview is not null)
                _changedAudioPreview |= TrySetGameMute(muted);
        };
        row.AddChild(_gameMute);
    }

    private static bool? ReadGameMute()
    {
        int bus = AudioServer.GetBusIndex("Master");
        return bus >= 0 ? AudioServer.IsBusMute(bus) : null;
    }

    private bool TrySetGameMute(bool muted)
    {
        int bus = AudioServer.GetBusIndex("Master");
        if (bus < 0) return false;
        bool before = AudioServer.IsBusMute(bus);
        if (before == muted) return false;
        _entryGameMute ??= before;
        // Never rewrite script volume, stop/replay streams, or touch the VM.
        AudioServer.SetBusMute(bus, muted);
        _lastGameMuteWrite = muted;
        return true;
    }

    private void BeginGameAudioPreview()
    {
        _beforeAudioPreview = ReadGameMute();
        _changedAudioPreview = false;
        _gameMute.Disabled = _beforeAudioPreview is null;
        _gameMute.SetPressedNoSignal(_beforeAudioPreview ?? false);
    }

    private void FinishGameAudioPreview(bool apply)
    {
        if (!apply && _changedAudioPreview && _beforeAudioPreview is { } before &&
            ReadGameMute() == _lastGameMuteWrite)
            TrySetGameMute(before);
        _beforeAudioPreview = null;
        _changedAudioPreview = false;
    }

    private void RestoreGameAudioOnExit()
    {
        if (_entryGameMute is { } before && _lastGameMuteWrite is { } last && ReadGameMute() == last)
            TrySetGameMute(before);
    }
}
