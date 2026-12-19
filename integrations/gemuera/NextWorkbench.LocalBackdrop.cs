#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private LocalBackdrop? _backdrop;
    private TextureRect? _backdropImage;
    private (Guid Session, string? Name) _backdropSelection;
    private long _localBackdropGeneration;

    private void BuildBackdrop(VBoxContainer column)
    {
        const string prefix = "--next-background-map=";
        string? arg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(prefix, StringComparison.Ordinal));
        if (arg is null) return;
        try { _backdrop = LocalBackdrop.Load(arg[prefix.Length..]); }
        catch (Exception error) when (error is IOException or InvalidDataException or UnauthorizedAccessException or
            System.Text.Json.JsonException or ArgumentException or InvalidOperationException or
            System.Collections.Generic.KeyNotFoundException)
        {
            GD.PushWarning("Local backdrop not loaded: " + error.Message);
            return;
        }
        _backdropImage = new TextureRect {
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered,
            CustomMinimumSize = new(0, 96), MouseFilter = MouseFilterEnum.Ignore, Visible = false
        };
        column.AddChild(_backdropImage);
    }

    private async Task ObserveBackdropAsync(NativeFrame? frame)
    {
        if (_backdrop is not { } profile || _backdropImage is not { } display) return;
        var selected = (frame?.SessionId ?? Guid.Empty, profile.Select(frame));
        if (selected == _backdropSelection) return;
        _backdropSelection = selected;
        long generation = ++_localBackdropGeneration;
        display.Hide();
        var old = display.Texture;
        display.Texture = null;
        old?.Dispose();
        if (selected.Item2 is not { } name) return;
        try
        {
            var bytes = await Task.Run(() => profile.Read(name));
            if (_localBackdropGeneration != generation || !IsInsideTree()) return;
            using var image = new Image();
            if (image.LoadPngFromBuffer(bytes) != Error.Ok)
            {
                GD.PushWarning("Local backdrop PNG could not be decoded.");
                return;
            }
            display.Texture = ImageTexture.CreateFromImage(image);
            display.Show();
        }
        catch (Exception error) when (error is IOException or InvalidDataException or UnauthorizedAccessException)
        {
            if (_localBackdropGeneration == generation) GD.PushWarning("Local backdrop not loaded: " + error.Message);
        }
    }
}
