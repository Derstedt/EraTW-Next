using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using Godot;

namespace EraTW.Next.Player;

// Optional, internal prototype sidecar. It neither rewrites ERB nor freezes issue #2's public format.
public sealed class StageCue
{
    public string Speaker { get; set; } = "旁白";
    public string Background { get; set; }
    public string Portrait { get; set; }
    public string Music { get; set; }
    public double FadeSeconds { get; set; } = 0.2;
}

public sealed class PresentationDirector
{
    private readonly string _root;
    private readonly TextureRect _background;
    private readonly TextureRect _portrait;
    private readonly AudioStreamPlayer _audio;
    private readonly Node _owner;
    private readonly Dictionary<string, StageCue> _cues;
    private string _current;
    private Tween _transition;
    public string LoadError { get; }

    public PresentationDirector(string root, TextureRect background, TextureRect portrait, AudioStreamPlayer audio, Node owner)
    {
        _root = Path.GetFullPath(root); _background = background; _portrait = portrait; _audio = audio; _owner = owner;
        string path = Path.Combine(root, "next.presentation.json");
        try
        {
            _cues = File.Exists(path) ? JsonSerializer.Deserialize<Dictionary<string, StageCue>>(File.ReadAllText(path),
                new JsonSerializerOptions { PropertyNameCaseInsensitive = true }) ?? new() : new();
        }
        catch (JsonException error) { _cues = new(); LoadError = "演出侧车文件无效：" + error.Message; }
    }

    public string Apply(string function)
    {
        function ??= "";
        if (!_cues.TryGetValue(function, out var cue)) return "旁白";
        if (_current == function) return cue.Speaker;
        _current = function;
        if (!double.IsFinite(cue.FadeSeconds) || cue.FadeSeconds < 0 || cue.FadeSeconds > 10)
            throw new InvalidDataException("FadeSeconds must be between 0 and 10.");
        _transition?.Kill();
        _background.Texture = LoadTexture(cue.Background);
        _portrait.Texture = LoadTexture(cue.Portrait);
        if (!string.IsNullOrEmpty(cue.Music))
        {
            string path = ResolveAsset(cue.Music);
            _audio.Stream = Path.GetExtension(path).ToLowerInvariant() switch
            {
                ".ogg" => AudioStreamOggVorbis.LoadFromFile(path),
                ".mp3" => AudioStreamMP3.LoadFromFile(path),
                ".wav" => AudioStreamWav.LoadFromFile(path),
                _ => throw new InvalidDataException("Supported music: .ogg, .mp3, .wav")
            };
            if (_audio.Stream is null) throw new InvalidDataException("Cannot decode music: " + cue.Music);
            _audio.Play();
        }
        _portrait.Modulate = new Color(1, 1, 1, 0);
        _transition = _owner.CreateTween();
        _transition.TweenProperty(_portrait, "modulate:a", 1.0, cue.FadeSeconds);
        return cue.Speaker;
    }

    private Texture2D LoadTexture(string relative)
    {
        if (string.IsNullOrEmpty(relative)) return null;
        using var image = new Image();
        var result = image.Load(ResolveAsset(relative));
        if (result != Error.Ok) throw new InvalidDataException("Cannot load image: " + relative + " / " + result);
        return ImageTexture.CreateFromImage(image);
    }

    private string ResolveAsset(string relative)
    {
        if (Path.IsPathRooted(relative)) throw new InvalidDataException("Sidecar assets must use game-relative paths.");
        string full = Path.GetFullPath(relative, _root);
        var comparison = OperatingSystem.IsWindows() ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (!full.StartsWith(_root.TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar, comparison))
            throw new InvalidDataException("Sidecar asset leaves the selected game directory.");
        if (!File.Exists(full)) throw new FileNotFoundException("Sidecar asset is missing.", relative);
        return full;
    }
}
