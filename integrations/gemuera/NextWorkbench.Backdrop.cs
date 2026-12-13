#nullable enable
using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private const int MaxBackdropProfile = 32 * 1024;
    private const int MaxBackdropBytes = 12 * 1024 * 1024;
    private const int MaxBackdropPixels = 8_400_000;
    private const float MinimumCoveredBackdropFraction = .45f;
    private TextureRect _fallbackBackdrop = null!, _localBackdrop = null!;
    private Texture2D? _regularFallback, _panoramicFallback;
    private Label _backdropNotice = null!;
    private PanelContainer _stageStatus = null!;
    private BackdropProfile? _backdropProfile;
    private Guid _backdropSession;
    private string? _backdropValue;
    private long _backdropGeneration, _backdropRevealStart;
    private bool _backdropArrival;
    private (Guid Session, long Request)? _seenBackdropArrival;
    private float _backdropOpacity = 1;
    private const double BackdropRevealSeconds = .22;
    private BackdropJob? _pendingBackdrop;
    private Task<BackdropResult>? _runningBackdrop;

    private sealed record BackdropProfile(string Folder, string Observation, Dictionary<string, string> Scenes);
    private sealed record BackdropJob(long Generation, string Path);
    private sealed record BackdropResult(long Generation, byte[]? Bytes);

    private void ConfigureBackdrop(string? path)
    {
        if (path is null) return;
        try
        {
            string fullPath = Path.GetFullPath(path);
            using var document = JsonDocument.Parse(ReadBackdropFile(fullPath, MaxBackdropProfile));
            if (document.RootElement.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException("Expected a backdrop profile object.");
            string? watch = null;
            Dictionary<string, string>? scenes = null;
            foreach (var property in document.RootElement.EnumerateObject())
            {
                if (property.NameEquals("observation") && watch is null && property.Value.ValueKind == JsonValueKind.String)
                    watch = property.Value.GetString();
                else if (property.NameEquals("scenes") && scenes is null && property.Value.ValueKind == JsonValueKind.Object)
                {
                    scenes = new(StringComparer.Ordinal);
                    foreach (var scene in property.Value.EnumerateObject())
                    {
                        if (scene.Value.ValueKind != JsonValueKind.String || scene.Name.Length is < 1 or > 80 ||
                            scene.Name.Any(char.IsControl) || scenes.Count >= 128 ||
                            scene.Value.GetString() is not string filename || !IsBackdropFilename(filename) ||
                            !scenes.TryAdd(scene.Name, filename))
                            throw new InvalidDataException("Invalid, duplicated or excessive scene mappings.");
                    }
                }
                else throw new InvalidDataException("Unexpected or duplicated backdrop profile field.");
            }
            if (watch is null || watch.Length is < 1 or > 64 ||
                !watch.All(c => char.IsAsciiLetterOrDigit(c) || c is '_' or '-') ||
                scenes is null || scenes.Count == 0)
                throw new InvalidDataException("A named observation and scene mappings are required.");
            _backdropProfile = new(Path.GetDirectoryName(fullPath)!, watch, scenes);
            SetBackdropNotice("默认背景", "正在等待游戏提供场景信息，暂用默认背景。");
        }
        catch (Exception error) when (IsExpectedBackdropFailure(error) || error is JsonException)
        {
            SetBackdropNotice("背景设置无效", "背景配置无效，正在使用默认背景。");
        }
    }

    private static bool IsBackdropFilename(string filename)
    {
        if (filename.Length is < 5 or > 120 || !char.IsLetterOrDigit(filename[0]) ||
            !filename.EndsWith(".png", StringComparison.OrdinalIgnoreCase) ||
            filename.Any(c => !char.IsLetterOrDigit(c) && c is not ('.' or '-' or '_' or ' ')))
            return false;
        // DOS aliases are special even with extensions; reject them on all platforms.
        string stem = filename.Split('.')[0].TrimEnd().ToUpperInvariant();
        return stem is not ("CON" or "PRN" or "AUX" or "NUL") &&
            !(stem.Length == 4 && (stem.StartsWith("COM", StringComparison.Ordinal) ||
                stem.StartsWith("LPT", StringComparison.Ordinal)) && char.IsDigit(stem[3]));
    }

    private static bool IsExpectedBackdropFailure(Exception error) =>
        error is IOException or InvalidDataException or UnauthorizedAccessException or ArgumentException or NotSupportedException;

    private static byte[] ReadBackdropFile(string path, int limit)
    {
        if ((File.GetAttributes(path) & (FileAttributes.ReparsePoint | FileAttributes.Directory)) != 0)
            throw new InvalidDataException("Backdrop files must be regular local files.");
        using var stream = new FileStream(path, FileMode.Open, System.IO.FileAccess.Read, FileShare.Read);
        if (stream.Length < 1 || stream.Length > limit)
            throw new InvalidDataException("Backdrop file size is outside the limit.");
        var bytes = new byte[(int)stream.Length];
        stream.ReadExactly(bytes);
        if (stream.ReadByte() != -1) throw new InvalidDataException("Backdrop file changed while reading.");
        return bytes;
    }

    private static string? BackdropScalar(object? value) => value switch
    {
        string s when s.Length is > 0 and <= 80 => s,
        int n => n.ToString(CultureInfo.InvariantCulture),
        long n => n.ToString(CultureInfo.InvariantCulture),
        JsonElement j when j.ValueKind == JsonValueKind.Number && j.TryGetInt64(out long n) =>
            n.ToString(CultureInfo.InvariantCulture),
        JsonElement j when j.ValueKind == JsonValueKind.String && j.GetString() is { Length: > 0 and <= 80 } s => s,
        _ => null
    };

    private static string? ReadBackdropValue(NativeFrame? frame, BackdropProfile profile) =>
        BackdropScalar(frame?.World?.Values.FirstOrDefault(v =>
            v.Key == profile.Observation && v.Available)?.Value);

    private void ObserveBackdrop(NativeFrame? frame)
    {
        if (_backdropProfile is not { } profile) return;
        string? value = ReadBackdropValue(frame, profile);
        var session = frame?.SessionId ?? Guid.Empty;
        bool newArrival = false;
        if (frame is { Ended: false, RequestId: >= 0 } && ObservedCurrentArrival(frame.Region) is { } arrival)
        {
            var stamp = (session, arrival.RequestId);
            newArrival = _seenBackdropArrival != stamp;
            // Consume the observation even if the author reuses the same
            // image. A future scene change must not replay this arrival.
            _seenBackdropArrival = stamp;
        }
        if (_backdropSession == session && _backdropValue == value) return;
        _backdropArrival = session == _backdropSession && _backdropValue is not null && newArrival;
        _backdropSession = session;
        _backdropValue = value;
        _backdropGeneration++;
        _pendingBackdrop = null;
        _localBackdrop.Texture = null;
        FinishBackdropReveal();
        ComposeBackdrop();
        if (value is not null && profile.Scenes.TryGetValue(value, out string? file))
        {
            _pendingBackdrop = new(_backdropGeneration, Path.Combine(profile.Folder, file));
            SetBackdropNotice("载入背景中", "正在读取场景背景，暂用默认背景。");
        }
        else SetBackdropNotice("默认背景", value is null
            ? "无法取得当前场景信息，正在使用默认背景。"
            : "未配置此场景背景，正在使用默认背景。");
    }

    private static BackdropResult ReadBackdrop(BackdropJob job)
    {
        try
        {
            byte[] bytes = ReadBackdropFile(job.Path, MaxBackdropBytes);
            ReadOnlySpan<byte> png = bytes;
            if (png.Length < 33 || !png[..8].SequenceEqual(new byte[] {137, 80, 78, 71, 13, 10, 26, 10}) ||
                BinaryPrimitives.ReadUInt32BigEndian(png[8..]) != 13 || !png[12..16].SequenceEqual("IHDR"u8))
                return new(job.Generation, null);
            uint width = BinaryPrimitives.ReadUInt32BigEndian(png[16..]);
            uint height = BinaryPrimitives.ReadUInt32BigEndian(png[20..]);
            if (width is 0 or > 4096 || height is 0 or > 4096 || (ulong)width * height > MaxBackdropPixels)
                return new(job.Generation, null);
            return new(job.Generation, bytes);
        }
        catch (Exception error) when (IsExpectedBackdropFailure(error))
        {
            return new(job.Generation, null);
        }
    }

    private void PumpBackdrop()
    {
        if (_closing) return;
        if (_backdropRevealStart != 0 && _backdropProfile is { } profile &&
            BackdropMatchesLatest(profile))
        {
            var elapsed = System.Diagnostics.Stopwatch.GetElapsedTime(_backdropRevealStart).TotalSeconds;
            if (elapsed >= BackdropRevealSeconds || ReduceMotion) FinishBackdropReveal();
            else
            {
                var remainder = (float)(1 - elapsed / BackdropRevealSeconds);
                SetBackdropOpacity(1 - .64f * remainder * remainder);
            }
        }
        if (_runningBackdrop is { IsCompleted: true } finished)
        {
            _runningBackdrop = null;
            ApplyBackdropResult(finished.GetAwaiter().GetResult());
        }
        if (_runningBackdrop is null && _pendingBackdrop is { } job)
        {
            _pendingBackdrop = null;
            _runningBackdrop = Task.Run(() => ReadBackdrop(job));
        }
    }

    private void SetBackdropNotice(string? text, string? detail = null)
    {
        string explanation = detail ?? text ?? "";
        _backdropNotice.Text = text ?? "";
        _backdropNotice.AccessibilityName = explanation;
        _backdropNotice.Visible = text is not null;
        _stageStatus.TooltipText = explanation;
        LayoutBackdropNotice();
    }

    private void LayoutBackdropNotice()
    {
        if (!_backdropNotice.Visible)
        {
            _stageStatus.Hide();
            return;
        }
        var size = _sceneStage.Size;
        const float margin = 10, gap = 8;
        bool besideTitle = _sceneLayout.Vertical || size.Y < 160;
        float titleRight = _stageCaption.Position.X +
            Math.Max(_stageCaption.GetCombinedMinimumSize().X, _stageCaption.Size.X);
        float available = size.X - margin - (besideTitle ? titleRight + gap : margin);
        var statusMin = _stageStatus.GetCombinedMinimumSize();
        if (available < statusMin.X + 16 || size.Y < statusMin.Y + margin)
        {
            _stageStatus.Hide();
            return;
        }
        float textWidth = _backdropNotice.GetThemeFont("font").GetStringSize(_backdropNotice.Text,
            HorizontalAlignment.Left, -1, _backdropNotice.GetThemeFontSize("font_size")).X;
        float width = Math.Min(available, Mathf.Ceil(textWidth + statusMin.X + 2));
        _stageStatus.Size = new Vector2(width, statusMin.Y);
        _stageStatus.Position = new Vector2(besideTitle ? size.X - margin - width : margin,
            size.Y - margin - statusMin.Y);
        _stageStatus.Show();
    }

    private void ComposeBackdrop()
    {
        var texture = _localBackdrop.Texture;
        ShareExplorationBackdrop(texture);
        SyncInlinePlaceStrip();
        _fallbackBackdrop.Visible = texture is null;
        LayoutBackdropNotice();
        var size = _sceneStage.Size;
        if (size.X <= 0 || size.Y <= 0) return;
        float stageAspect = size.X / size.Y;
        if (texture is null)
        {
            // A narrow scene strip gets its own composition rather than
            // center-cropping the regular, near-square illustration.
            var fallback = stageAspect >= 4 ? _panoramicFallback ?? _regularFallback : _regularFallback;
            if (!ReferenceEquals(_fallbackBackdrop.Texture, fallback)) _fallbackBackdrop.Texture = fallback;
            return;
        }

        float artAspect = texture.GetWidth() / (float)texture.GetHeight();
        // Aspect-cover clips one dimension. Reframe on the palette matte
        // rather than showing a sliver when most of the source gets cropped.
        float retained = Math.Min(artAspect / stageAspect, stageAspect / artAspect);
        var mode = retained < MinimumCoveredBackdropFraction
            ? TextureRect.StretchModeEnum.KeepAspectCentered
            : TextureRect.StretchModeEnum.KeepAspectCovered;
        if (_localBackdrop.StretchMode != mode) _localBackdrop.StretchMode = mode;
    }

    private bool BackdropMatchesLatest(BackdropProfile profile)
    {
        var latest = NextBridge.Latest;
        return latest?.SessionId == _backdropSession && ReadBackdropValue(latest, profile) == _backdropValue;
    }

    private void SetBackdropOpacity(float opacity)
    {
        if (_backdropOpacity == opacity) return;
        _backdropOpacity = opacity;
        var tint = new Color(1, 1, 1, opacity);
        _localBackdrop.SelfModulate = tint;
        if (_inlinePlaceArtwork is not null) _inlinePlaceArtwork.SelfModulate = tint;
        ShareExplorationBackdrop(_localBackdrop.Texture);
    }

    private void FinishBackdropReveal()
    {
        _backdropRevealStart = 0;
        SetBackdropOpacity(1);
    }

    private void ApplyBackdropResult(BackdropResult result)
    {
        // A read can outlive a resize, a newer location, an unmapped location,
        // or a VM restart. No stale result can decode or replace the stage.
        if (result.Generation != _backdropGeneration || _closing || _backdropProfile is not { } profile)
            return;
        // The VM can already have published its newer frame while the UI
        // journal is still processing earlier events within its frame budget.
        if (!BackdropMatchesLatest(profile)) return;
        if (result.Bytes is { } bytes)
        {
            using var image = new Image();
            if (image.LoadPngFromBuffer(bytes) == Error.Ok &&
                image.GetWidth() > 0 && image.GetHeight() > 0)
            {
                _localBackdrop.Texture = ImageTexture.CreateFromImage(image);
                if (_backdropArrival && !ReduceMotion)
                {
                    _backdropRevealStart = System.Diagnostics.Stopwatch.GetTimestamp();
                    SetBackdropOpacity(.36f);
                }
                ComposeBackdrop();
                SetBackdropNotice(null);
                return;
            }
        }
        SetBackdropNotice("背景载入失败", "背景图片缺失或格式不受支持，正在使用默认背景。");
    }
}
