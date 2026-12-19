#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using Godot;
using GodotFile = Godot.FileAccess;

namespace EraTW.Next.GEmuera;

/// <summary>Read-only consumer of explicit exported PNG slices, not an original-resource parser.</summary>
public partial class NextPortraitStage : Control
{
    private const string Folder = "res://Next/w1-original-portrait/";
    private static readonly string[] OriginalLayerOrder = ["coat", "head", "scarf"];
    internal sealed record SpriteFrame(Texture2D Texture, Rect2 Bounds, int DurationMs);
    internal sealed record VerifiedPortrait(Rect2 Bounds, SpriteFrame[][] Layers, int[][] Durations);

    // One lazy package per workbench. Views share verified, read-only frame
    // data and textures, never their playback or visibility state.
    internal sealed class OriginalAssets(string? packagePath = null, string[]? layerOrder = null)
    {
        private bool _attempted;
        private VerifiedPortrait? _portrait;

        internal VerifiedPortrait? LoadOnce()
        {
            if (_attempted) return _portrait;
            _attempted = true;
            try { _portrait = LoadPackage(packagePath, layerOrder ?? OriginalLayerOrder); }
            catch (Exception error) when (error is InvalidDataException or JsonException or IOException or
                InvalidOperationException or KeyNotFoundException or FormatException or OverflowException or UnauthorizedAccessException or ArgumentException)
            {
                // Missing or corrupt exported layers restore the landscape.
            }
            return _portrait;
        }
    }

    internal OriginalAssets Assets { get; init; } = new();
    private SpriteFrame[][]? _layers;
    private Rect2 _bounds;
    private int[] _shown = [];
    private int[][] _durations = [];
    private ulong _started;
    private bool _reducedMotion;

    public override void _Ready()
    {
        Resized += QueueRedraw;
        VisibilityChanged += () =>
        {
            SetProcess(IsVisibleInTree() && _layers is not null && !_reducedMotion);
            if (IsVisibleInTree()) _started = Time.GetTicksMsec();
        };
        SetProcess(false);
    }

    internal void SetReducedMotion(bool reduced)
    {
        if (_reducedMotion == reduced) return;
        _reducedMotion = reduced;
        _started = Time.GetTicksMsec();
        Array.Clear(_shown);
        SetProcess(IsVisibleInTree() && _layers is not null && !reduced);
        QueueRedraw();
    }

    internal bool ShowOriginal(bool bound)
    {
        if (bound && _layers is null && Assets.LoadOnce() is { } portrait)
        {
            _layers = portrait.Layers;
            _bounds = portrait.Bounds;
            _durations = portrait.Durations;
            _shown = new int[_layers.Length];
        }

        bool playing = bound && _layers is not null;
        if (Visible != playing)
        {
            _started = Time.GetTicksMsec();
            Array.Clear(_shown);
            Visible = playing;
            QueueRedraw();
        }
        return playing;
    }

    private static byte[] ReadAsset(string? directory, string name, ulong maximum)
    {
        if (directory is not null)
        {
            using var stream = new FileStream(Path.Combine(directory, name), FileMode.Open, System.IO.FileAccess.Read);
            if (stream.Length <= 0 || (ulong)stream.Length > maximum)
                throw new InvalidDataException("Missing or oversized portrait export.");
            var bytes = new byte[(int)stream.Length];
            stream.ReadExactly(bytes);
            return bytes;
        }
        using var file = GodotFile.Open(Folder + name, GodotFile.ModeFlags.Read);
        if (file is null || file.GetLength() is 0 || file.GetLength() > maximum)
            throw new InvalidDataException("Missing or oversized portrait export.");
        return file.GetBuffer((long)file.GetLength());
    }

    private static Vector2 ReadPair(JsonElement array, int minimum, int maximum)
    {
        if (array.GetArrayLength() != 2) throw new InvalidDataException("Invalid portrait coordinates.");
        int x = array[0].GetInt32(), y = array[1].GetInt32();
        if (x < minimum || x > maximum || y < minimum || y > maximum)
            throw new InvalidDataException("Portrait coordinates outside the stage budget.");
        return new(x, y);
    }

    private static VerifiedPortrait LoadPackage(string? path, string[] layerOrder)
    {
        string? directory = path is null ? null : Path.GetDirectoryName(Path.GetFullPath(path));
        var export = ReadAsset(directory, path is null ? "sprites.json" : Path.GetFileName(path), 256 * 1024);
        // Only the built-in W1 export is pinned. Local portraits bind their own manifest and layers.
        const string manifestSha256 = "C9E7E9DD0AD737CF30CB2627EFD61054A98F9B0513E591089058F32400A8B982";
        if (path is null && Convert.ToHexString(SHA256.HashData(export)) != manifestSha256)
            throw new InvalidDataException("Unexpected W1 portrait set revision.");
        using var manifest = JsonDocument.Parse(export);
        var root = manifest.RootElement;
        if (root.GetProperty("format").GetString() != "eratw-local-sprites-experimental-1")
            throw new InvalidDataException("Unsupported sprite export.");
        var sprites = root.GetProperty("sprites");
        var textures = new Dictionary<string, Texture2D>(StringComparer.Ordinal);
        var result = new List<SpriteFrame[]>();
        Rect2? bounds = null;
        foreach (var alias in layerOrder)
        {
            var definition = sprites.GetProperty(alias);
            bool animated = definition.GetProperty("animated").GetBoolean();
            if (animated)
            {
                // Keep transparent margins stable across frames. Signed offsets may
                // extend beyond this canvas, so union rather than clip the slices.
                var canvas = new Rect2(Vector2.Zero, ReadPair(definition.GetProperty("canvas"), 1, 4096));
                bounds = bounds is { } prior ? prior.Merge(canvas) : canvas;
            }
            var frames = definition.GetProperty("frames");
            if (frames.GetArrayLength() is < 1 or > 8 || (!animated && frames.GetArrayLength() != 1))
                throw new InvalidDataException("Unsupported frame count.");
            var track = new List<SpriteFrame>();
            foreach (var frame in frames.EnumerateArray())
            {
                string hash = frame.GetProperty("png_sha256").GetString() ?? "";
                string file = frame.GetProperty("file").GetString() ?? "";
                if (hash.Length != 64 || !hash.All(Uri.IsHexDigit) || file != $"sprite-{hash}.png")
                    throw new InvalidDataException("Unexpected exported sprite basename.");
                if (!textures.TryGetValue(file, out var texture))
                {
                    var bytes = ReadAsset(directory, file, 2 * 1024 * 1024);
                    if (!string.Equals(Convert.ToHexString(SHA256.HashData(bytes)), hash, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("Portrait slice digest mismatch.");
                    using var image = new Image();
                    if (image.LoadPngFromBuffer(bytes) != Error.Ok || image.IsEmpty())
                        throw new InvalidDataException("Invalid exported PNG.");
                    textures.Add(file, texture = ImageTexture.CreateFromImage(image));
                }
                var position = ReadPair(frame.GetProperty("offset"), -4096, 4096);
                var size = ReadPair(frame.GetProperty("destination_size"), 1, 4096);
                var area = new Rect2(position, size);
                int duration = animated ? frame.GetProperty("duration_ms").GetInt32() : 1;
                if (duration is < 1 or > 60_000) throw new InvalidDataException("Invalid frame duration.");
                track.Add(new(texture, area, duration));
                bounds = bounds is { } previous ? previous.Merge(area) : area;
            }
            result.Add(track.ToArray());
        }
        var layers = result.ToArray();
        return new(bounds ?? throw new InvalidDataException("Empty portrait composition."), layers,
            layers.Select(track => track.Select(frame => frame.DurationMs).ToArray()).ToArray());
    }

    internal Rect2 CompositionBounds => _bounds;

    internal bool SharesLoadedOriginalWith(NextPortraitStage other) =>
        _layers is not null && ReferenceEquals(_layers, other._layers);

    internal int FrameAt(int layer, ulong milliseconds)
    {
        var durations = _durations[layer];
        if (durations.Length == 1) return 0;
        ulong phase = milliseconds % (ulong)durations.Sum();
        for (int i = 0; i < durations.Length; i++)
        {
            if (phase < (ulong)durations[i]) return i;
            phase -= (ulong)durations[i];
        }
        return 0;
    }

    public override void _Process(double delta)
    {
        if (_layers is null || _reducedMotion || !IsVisibleInTree()) return;
        bool dirty = false;
        for (int i = 0; i < _layers.Length; i++)
        {
            var track = _layers[i];
            if (track.Length < 2) continue;
            // Only the bounded, explicitly exported frames contribute to the clock.
            int index = FrameAt(i, Time.GetTicksMsec() - _started);
            if (_shown[i] == index) continue;
            _shown[i] = index;
            dirty = true;
        }
        if (dirty) QueueRedraw();
    }

    public override void _Draw()
    {
        if (_layers is null || Size.X <= 20 || Size.Y <= 16) return;
        var interior = Size - new Vector2(20, 16);
        float scale = Math.Min(interior.X / _bounds.Size.X, interior.Y / _bounds.Size.Y);
        var anchor = (Size - _bounds.Size * scale) * .5f - _bounds.Position * scale;
        for (int i = 0; i < _layers.Length; i++)
        {
            var frame = _layers[i][_shown[i]];
            DrawTextureRect(frame.Texture, new Rect2(anchor + frame.Bounds.Position * scale, frame.Bounds.Size * scale), false);
        }
    }
}
