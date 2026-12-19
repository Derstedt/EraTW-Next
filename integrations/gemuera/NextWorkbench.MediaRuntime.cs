#nullable enable
using System;
using System.Buffers.Binary;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    // Main-thread projection only. No VM references, source text, resource loader or audio ownership.
    private sealed record MediaPicture(string File, string Label, bool External = false);
    private sealed record MediaPlace(string Label, string Day, string Dusk, string Night);
    private sealed record MediaPerson(string Label, List<MediaPicture> Variants);
    private enum MediaLight { Day, Dusk, Night }
    private const int MediaPreferenceLimit = 512 * 1024;
    private string? _mediaRoot, _mediaPreferencePath;
    private byte[]? _mediaPreferenceSnapshot;
    private Dictionary<string, string> _mediaPreferences = new(StringComparer.Ordinal);
    private readonly Dictionary<string, MediaPlace> _mediaPlaces = new(StringComparer.Ordinal);
    private readonly Dictionary<string, MediaPerson> _mediaPeople = new(StringComparer.Ordinal);
    private readonly List<MediaPicture> _mediaChoices = new();
    private TextureRect? _mediaBackground, _mediaPortrait;
    private MediaPicture? _mediaBackdropChoice, _mediaPortraitChoice;
    private MediaPerson? _mediaPerson;
    private MediaLight _mediaLight;
    private Guid _mediaSession;
    private long _mediaEpoch;

    private bool MediaEnabled => _mediaRoot is not null;
    private string MediaSceneKey { get; set; } = "";
    private string MediaActorKey { get; set; } = "";
    private string MediaSceneLabel { get; set; } = "等待场景";
    private string MediaActorLabel => _mediaPerson?.Label ?? "无可确认角色";
    private string MediaMusicLabel => _stagePlaying.ContainsKey(StageTrack.Music) ? "演出配乐中" : "暂无场景配乐";
    private string MediaBackgroundLabel => _mediaBackdropChoice?.Label ?? "原生背景";
    private string MediaPortraitLabel => _mediaPortraitChoice?.Label ?? "无立绘";
    private int MediaPortraitCount => _mediaPerson?.Variants.Count ?? 0;
    private int MediaBackgroundCount => _mediaChoices.Count;
    private string MediaBackgroundName(int index) => (uint)index < (uint)MediaBackgroundCount ? _mediaChoices[index].Label : "";

    private static bool MediaFileFailure(Exception error) => BackdropWorkingSet.ExpectedFailure(error) ||
        error is JsonException or InvalidOperationException or System.Security.SecurityException;

    private void ConfigureMedia(string root)
    {
        if (MediaEnabled || string.IsNullOrWhiteSpace(root)) return;
        try
        {
            if (!Path.IsPathFullyQualified(root)) return;
            string full = Path.GetFullPath(root);
            if (!MediaLocalPath(full) || !Directory.Exists(full)) return;
            _mediaRoot = full;
        }
        catch (Exception error) when (MediaFileFailure(error)) { return; }

        ReadMediaIndex("scenes");
        ReadMediaIndex("actors");
        try
        {
            string path = Path.GetFullPath(ProjectSettings.GlobalizePath("user://next/media-v1.json"));
            if (!MediaLocalPath(Path.GetDirectoryName(path)!)) return;
            if (File.Exists(path))
            {
                if (!MediaLocalPath(path)) return;
                byte[] bytes = ReadBackdropFile(path, MediaPreferenceLimit);
                var values = JsonSerializer.Deserialize<Dictionary<string, string>>(bytes);
                if (values is null || values.Values.Any(string.IsNullOrWhiteSpace)) return;
                _mediaPreferences = values;
                _mediaPreferenceSnapshot = bytes;
            }
            _mediaPreferencePath = path;
        }
        // Preserve unreadable or unknown preferences rather than overwriting them on the next edit.
        catch (Exception error) when (MediaFileFailure(error)) { }
    }

    private static string MediaText(JsonElement item, string name) =>
        item.ValueKind == JsonValueKind.Object && item.TryGetProperty(name, out var property) &&
        property.ValueKind == JsonValueKind.String && property.GetString() is { Length: > 0 and <= 1024 } text &&
        !text.Any(char.IsControl) ? text : "";

    private static bool MediaRelative(string file, string folder) =>
        file.StartsWith(folder + "/", StringComparison.Ordinal) && !file.Contains('\\') && !file.Contains(':') &&
        file.Split('/').All(part => part.Length > 0 && !part.EndsWith('.') && !part.EndsWith(' ')) &&
        Path.GetExtension(file).ToLowerInvariant() is ".png" or ".jpg" or ".jpeg" or ".webp";

    private static List<MediaPicture> MediaPictures(JsonElement parent, string key, string folder)
    {
        var results = new List<MediaPicture>();
        if (parent.ValueKind != JsonValueKind.Object || !parent.TryGetProperty(key, out var list) ||
            list.ValueKind != JsonValueKind.Array) return results;
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var item in list.EnumerateArray())
        {
            string file = MediaText(item, "file"), label = MediaText(item, "label");
            if (label.Length > 0 && MediaRelative(file, folder) && seen.Add(file)) results.Add(new(file, label));
        }
        return results;
    }

    private void ReadMediaIndex(string folder)
    {
        try
        {
            string path = Path.Combine(_mediaRoot!, folder, "index.json");
            if (!MediaLocalPath(path)) return;
            using var document = JsonDocument.Parse(ReadBackdropFile(path, 8 * 1024 * 1024));
            var root = document.RootElement;
            if (folder == "scenes") _mediaChoices.AddRange(MediaPictures(root, "backgrounds", folder));
            if (!root.TryGetProperty(folder, out var entries) || entries.ValueKind != JsonValueKind.Object) return;
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var entry in entries.EnumerateObject())
            {
                string key = entry.Name;
                if (!seen.Add(key))
                {
                    // Never resolve ambiguous identities by JSON ordering.
                    if (folder == "actors") _mediaPeople.Remove(key); else _mediaPlaces.Remove(key);
                    continue;
                }
                var item = entry.Value;
                string label = MediaText(item, "label");
                if (label.Length == 0) continue;
                if (folder == "actors")
                {
                    // The reviewed manifest orders sandbox first, then proven same-NO alternatives.
                    var variants = MediaPictures(item, "variants", folder);
                    if (variants.Count > 0) _mediaPeople.Add(key, new(label, variants));
                }
                else _mediaPlaces.Add(key, new(label, MediaText(item, "background"),
                    MediaText(item, "dusk"), MediaText(item, "night")));
            }
        }
        catch (Exception error) when (MediaFileFailure(error))
        {
            if (folder == "actors") _mediaPeople.Clear();
            else { _mediaPlaces.Clear(); _mediaChoices.Clear(); }
        }
    }

    private void AttachMedia()
    {
        if (!MediaEnabled || _mediaBackground is not null) return;
        var canvas = _fallbackBackdrop.GetParent();
        TextureRect Layer(string name, TextureRect.StretchModeEnum stretch)
        {
            var layer = new TextureRect
            {
                Name = name, MouseFilter = MouseFilterEnum.Ignore, Visible = false,
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize, StretchMode = stretch
            };
            canvas.AddChild(layer);
            canvas.MoveChild(layer, _stageCaption.GetIndex());
            layer.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
            return layer;
        }
        _mediaBackground = Layer("MediaBackground", TextureRect.StretchModeEnum.KeepAspectCovered);
        _mediaPortrait = Layer("MediaPortrait", TextureRect.StretchModeEnum.KeepAspectCentered);
        _mediaPortrait.AnchorLeft = .40f;
        _mediaPortrait.OffsetLeft = 0;
        RefreshMedia(_shown);
    }

    private static long MediaValue(NativeWorld world, string key)
    {
        // Live snapshots have Int64; the presentation journal can deserialize boxed JsonElements.
        foreach (var watch in world.Values)
            if (watch.Key == key && watch.Available)
                return watch.Value switch
                {
                    long n => n,
                    int n => n,
                    JsonElement j when j.ValueKind == JsonValueKind.Number && j.TryGetInt64(out long n) => n,
                    _ => -1
                };
        return -1;
    }

    private void RefreshMedia(NativeFrame? frame)
    {
        if (_mediaBackground is null || _mediaPortrait is null) return;
        // Unknown observations can show the default image, but never share an editable scene slot.
        string scene = "", actor = "";
        var light = MediaLight.Day;
        if (frame is { Ended: false, FunctionName: "SYSTEM_TITLE" }) scene = "title";
        else if (frame is { Ended: false, World: { Values.IsDefaultOrEmpty: false } world })
        {
            long map = MediaValue(world, "mainMap"), room = MediaValue(world, "masterLocation");
            long master = MediaValue(world, "master"), target = MediaValue(world, "target");
            long masterNo = MediaValue(world, "masterNo"), targetNo = MediaValue(world, "targetNo");
            long minutes = MediaValue(world, "time") % 1440;
            if (minutes >= 0)
                light = minutes < 360 || minutes >= 1140 ? MediaLight.Night : minutes >= 1020 ? MediaLight.Dusk : MediaLight.Day;
            if (map >= 0 && room >= 0)
            {
                scene = FormattableString.Invariant($"{map}:{room}");
                // Runtime slots only disprove identity. They never index the picture catalogue.
                if (room > 0 && MediaValue(world, "targetLocation") == room &&
                    world.CharacterCount is int count && master >= 0 && master < count &&
                    target >= 0 && target < count && target != master && masterNo >= 0 &&
                    targetNo > 0 && targetNo != masterNo)
                {
                    string key = targetNo.ToString(CultureInfo.InvariantCulture);
                    if (_mediaPeople.ContainsKey(key)) actor = key;
                }
            }
        }

        Guid session = frame?.SessionId ?? Guid.Empty;
        long epoch = frame?.ContentEpoch ?? 0;
        bool reload = _mediaSession != session || _mediaEpoch != epoch;
        _mediaSession = session;
        _mediaEpoch = epoch;
        if (reload || actor != MediaActorKey)
        {
            MediaActorKey = actor;
            _mediaPerson = actor.Length == 0 ? null : _mediaPeople.GetValueOrDefault(actor);
            ApplyMediaDefault(portrait: true, usePreference: true);
        }
        if (reload || scene != MediaSceneKey || light != _mediaLight)
        {
            MediaSceneKey = scene;
            _mediaLight = light;
            MediaSceneLabel = scene.Length == 0 ? "等待场景" : _mediaPlaces.GetValueOrDefault(scene)?.Label ??
                (scene == "title" ? "标题" : "未映射地点 · " + scene);
            ApplyMediaDefault(portrait: false, usePreference: true);
        }
    }

    private string MediaSlot(bool portrait) => portrait ? "actor:" + MediaActorKey : "scene:" + MediaSceneKey;

    private IEnumerable<MediaPicture> MediaCandidates(bool portrait, bool usePreference)
    {
        string? selected = usePreference && (portrait || MediaSceneKey.Length > 0)
            ? _mediaPreferences.GetValueOrDefault(MediaSlot(portrait)) : null;
        if (portrait)
        {
            if (_mediaPerson is null) yield break;
            var variants = _mediaPerson.Variants;
            if (selected is not null && variants.Find(v => v.File == selected) is { } chosen) yield return chosen;
            foreach (var variant in variants) yield return variant;
            yield break;
        }
        if (selected is not null)
        {
            if (Path.IsPathFullyQualified(selected)) yield return new(selected, "自选背景", true);
            else if (_mediaChoices.Find(v => v.File == selected) is { } chosen) yield return chosen;
        }
        int split = MediaSceneKey.IndexOf(':');
        // Region keys use the literal prefix "map:". Room zero remains a distinct exact location.
        string area = split > 0 ? "map:" + MediaSceneKey[..split] : "";
        foreach (string key in new[] { MediaSceneKey, area, "default" })
        {
            if (key.Length == 0 || !_mediaPlaces.TryGetValue(key, out var place)) continue;
            string prefix = key == MediaSceneKey ? "" : key == area ? "区域 · " : "默认 · ";
            string timed = _mediaLight == MediaLight.Night ? place.Night : _mediaLight == MediaLight.Dusk ? place.Dusk : "";
            if (MediaRelative(timed, "scenes")) yield return new(timed, prefix + place.Label +
                (_mediaLight == MediaLight.Night ? " · 夜间" : " · 黄昏"));
            if (MediaRelative(place.Day, "scenes")) yield return new(place.Day, prefix + place.Label);
        }
    }

    private string ApplyMediaDefault(bool portrait, bool usePreference)
    {
        var tried = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var picture in MediaCandidates(portrait, usePreference))
        {
            if (!tried.Add(picture.File)) continue;
            if (LoadMediaPicture(picture) is { } texture)
                return PresentMedia(portrait, picture, texture, reset: !usePreference, save: !usePreference);
        }
        if (!usePreference && tried.Count > 0) return "默认图片不可用，已保留原选择。";
        return PresentMedia(portrait, null, null, reset: !usePreference, save: !usePreference);
    }

    private string MediaSelectBackground(int index) => (uint)index < (uint)MediaBackgroundCount
        ? ChooseMediaPicture(false, _mediaChoices[index]) : "背景选项无效。";

    private string MediaChooseFile(string path, bool music)
    {
        if (music) return "配乐未启用。";
        if (!OperatingSystem.IsWindows() || string.IsNullOrWhiteSpace(path) || !Path.IsPathFullyQualified(path))
            return "请选择本机图片。";
        return ChooseMediaPicture(false, new(path, "自选背景", true));
    }

    private string MediaCyclePortrait(int delta)
    {
        if (_mediaPerson is null || MediaActorKey.Length == 0) return "当前没有可切换的立绘。";
        var variants = _mediaPerson.Variants;
        int current = variants.FindIndex(v => v == _mediaPortraitChoice);
        int index = (int)(((long)Math.Max(current, 0) + delta % variants.Count + variants.Count) % variants.Count);
        return ChooseMediaPicture(true, variants[index]);
    }

    private string MediaReset(string kind)
    {
        if (kind == "music") return "配乐未启用。";
        if (kind is not ("background" or "portrait") || _mediaBackground is null) return "媒体未启用。";
        if (kind == "background" && MediaSceneKey.Length == 0) return "尚未确认场景。";
        if (kind == "portrait" && MediaActorKey.Length == 0) return "当前没有立绘。";
        return ApplyMediaDefault(kind == "portrait", usePreference: false);
    }

    private string ChooseMediaPicture(bool portrait, MediaPicture picture)
    {
        if (_mediaBackground is null || MediaSceneKey.Length == 0) return "媒体未启用。";
        if (LoadMediaPicture(picture) is not { } texture) return "图片不可用，请选择本机静态 PNG、JPG 或 WebP。";
        return PresentMedia(portrait, picture, texture, reset: false, save: true);
    }

    private string PresentMedia(bool portrait, MediaPicture? picture, ImageTexture? texture, bool reset, bool save)
    {
        if (save && !SaveMediaPreference(MediaSlot(portrait), reset ? null : picture?.File))
        {
            texture?.Dispose();
            return "偏好未保存，已保留原选择。";
        }
        TextureRect layer = portrait ? _mediaPortrait! : _mediaBackground!;
        var previous = layer.Texture;
        if (portrait) _mediaPortraitChoice = picture; else _mediaBackdropChoice = picture;
        layer.Texture = texture;
        layer.Visible = texture is not null;
        // VM updates already sync both layers together. A panel edit may have no following VM frame.
        if (save) SyncInlinePlaceStrip();
        _scroll?.BindMedia(_mediaBackground?.Texture, _mediaPortrait?.Texture);
        previous?.Dispose();
        return "";
    }

    private bool SaveMediaPreference(string slot, string? value)
    {
        if (_mediaPreferencePath is not { } path) return false;
        var next = new Dictionary<string, string>(_mediaPreferences, StringComparer.Ordinal);
        if (value is null) next.Remove(slot); else next[slot] = value;
        string staging = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        bool staged = false;
        try
        {
            byte[] bytes = JsonSerializer.SerializeToUtf8Bytes(next);
            if (bytes.Length > MediaPreferenceLimit) return false;
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            if (!MediaLocalPath(path)) return false;
            using (var stream = new FileStream(staging, FileMode.CreateNew, System.IO.FileAccess.Write, FileShare.None))
            {
                staged = true;
                stream.Write(bytes);
                stream.Flush(flushToDisk: true);
            }
            if (_mediaPreferenceSnapshot is { } old && !ReadBackdropFile(path, MediaPreferenceLimit).AsSpan().SequenceEqual(old))
                return false;
            File.Move(staging, path, overwrite: _mediaPreferenceSnapshot is not null);
            staged = false;
            _mediaPreferenceSnapshot = bytes;
            _mediaPreferences = next;
            return true;
        }
        catch (Exception error) when (MediaFileFailure(error)) { return false; }
        finally
        {
            try { if (staged) File.Delete(staging); }
            catch (Exception error) when (MediaFileFailure(error)) { }
        }
    }

    // Reject UNC/device paths, mapped network drives, alternate streams and directory links.
    // ReadBackdropFile additionally checks the final file and caps bytes before allocating.
    private static bool MediaLocalPath(string path)
    {
        if (!OperatingSystem.IsWindows() || path.Length < 3 || !char.IsAsciiLetter(path[0]) || path[1] != ':' ||
            path[2] is not ('/' or '\\') || path.AsSpan(2).Contains(':') ||
            new DriveInfo(path[..3]).DriveType is not (DriveType.Fixed or DriveType.Removable)) return false;
        for (var parent = Path.GetDirectoryName(path); parent != null; parent = Path.GetDirectoryName(parent))
            if ((File.GetAttributes(parent) & FileAttributes.ReparsePoint) != 0) return false;
        return true;
    }

    private ImageTexture? LoadMediaPicture(MediaPicture picture)
    {
        try
        {
            string path = Path.GetFullPath(picture.External ? picture.File : Path.Combine(_mediaRoot!, picture.File));
            string type = Path.GetExtension(path).ToLowerInvariant();
            if (type is not (".png" or ".jpg" or ".jpeg" or ".webp") || !MediaLocalPath(path)) return null;
            byte[] bytes = ReadBackdropFile(path, BackdropWorkingSet.MaxFileBytes);
            if (!MediaImageHeader(bytes, type, out int width, out int height)) return null;
            using var image = new Image();
            var status = type switch
            {
                ".png" => image.LoadPngFromBuffer(bytes),
                ".webp" => image.LoadWebpFromBuffer(bytes),
                _ => image.LoadJpgFromBuffer(bytes)
            };
            if (status != Error.Ok || image.IsEmpty() || image.GetWidth() != width || image.GetHeight() != height) return null;
            return ImageTexture.CreateFromImage(image);
        }
        catch (Exception error) when (MediaFileFailure(error)) { return null; }
    }

    // Bound the decoder before allocating pixels. Accept only still images, not APNG/animated WebP.
    private static bool MediaImageHeader(ReadOnlySpan<byte> data, string type, out int width, out int height)
    {
        width = height = 0;
        if (type == ".png")
        {
            if (data.Length < 33 || !data[..8].SequenceEqual(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }) ||
                BinaryPrimitives.ReadInt32BigEndian(data[8..]) != 13 || !data[12..16].SequenceEqual("IHDR"u8)) return false;
            width = BinaryPrimitives.ReadInt32BigEndian(data[16..]);
            height = BinaryPrimitives.ReadInt32BigEndian(data[20..]);
            data = data[33..];
            while (data.Length >= 12)
            {
                int size = BinaryPrimitives.ReadInt32BigEndian(data);
                if (size < 0 || size > data.Length - 12 || data[4..8].SequenceEqual("acTL"u8)) return false;
                if (data[4..8].SequenceEqual("IDAT"u8)) break;
                data = data[(12 + size)..];
            }
            if (data.Length < 12) return false;
        }
        else if (type == ".webp")
        {
            if (data.Length < 20 || !data[..4].SequenceEqual("RIFF"u8) || !data[8..12].SequenceEqual("WEBP"u8)) return false;
            data = data[12..];
            int canvasWidth = 0, canvasHeight = 0;
            while (data.Length >= 8)
            {
                int size = BinaryPrimitives.ReadInt32LittleEndian(data[4..]);
                if (size < 0 || size + (long)(size & 1) > data.Length - 8) return false;
                var tag = data[..4];
                var chunk = data.Slice(8, size);
                if (tag.SequenceEqual("VP8X"u8))
                {
                    if (size != 10 || (chunk[0] & 2) != 0) return false;
                    canvasWidth = 1 + chunk[4] + (chunk[5] << 8) + (chunk[6] << 16);
                    canvasHeight = 1 + chunk[7] + (chunk[8] << 8) + (chunk[9] << 16);
                }
                else if (tag.SequenceEqual("VP8 "u8) && size >= 10)
                {
                    width = BinaryPrimitives.ReadUInt16LittleEndian(chunk[6..]) & 0x3fff;
                    height = BinaryPrimitives.ReadUInt16LittleEndian(chunk[8..]) & 0x3fff;
                    break;
                }
                else if (tag.SequenceEqual("VP8L"u8) && size >= 5 && chunk[0] == 0x2f)
                {
                    int bits = BinaryPrimitives.ReadInt32LittleEndian(chunk[1..]);
                    width = 1 + (bits & 0x3fff);
                    height = 1 + ((bits >> 14) & 0x3fff);
                    break;
                }
                else if (tag.SequenceEqual("ANIM"u8) || tag.SequenceEqual("ANMF"u8)) return false;
                data = data[(8 + size + (size & 1))..];
            }
            if (canvasWidth != 0 && (canvasWidth != width || canvasHeight != height)) return false;
        }
        else
        {
            if (data.Length < 4 || data[0] != 0xff || data[1] != 0xd8) return false;
            data = data[2..];
            while (data.Length >= 4 && data[0] == 0xff)
            {
                if (data[1] == 0xff) { data = data[1..]; continue; }
                int size = BinaryPrimitives.ReadUInt16BigEndian(data[2..]);
                if (size < 2 || size > data.Length - 2) return false;
                if (data[1] is 0xc0 or 0xc1 or 0xc2)
                {
                    if (size < 8) return false;
                    height = BinaryPrimitives.ReadUInt16BigEndian(data[5..]);
                    width = BinaryPrimitives.ReadUInt16BigEndian(data[7..]);
                    break;
                }
                if (data[1] is 0xda or 0xd9) return false;
                data = data[(2 + size)..];
            }
        }
        return width is > 0 and <= 4096 && height is > 0 and <= 4096 && width * height <= BackdropWorkingSet.MaxPixels;
    }

    private void DisposeMedia()
    {
        if (!MediaEnabled) return;
        _mediaRoot = _mediaPreferencePath = null;
        _mediaPreferenceSnapshot = null;
        _mediaPreferences.Clear();
        _mediaPlaces.Clear();
        _mediaPeople.Clear();
        _mediaChoices.Clear();
        _mediaPerson = null;
        _mediaBackdropChoice = _mediaPortraitChoice = null;
        MediaActorKey = MediaSceneKey = "";
        foreach (var layer in new[] { _mediaPortrait, _mediaBackground })
        {
            if (layer is null || !GodotObject.IsInstanceValid(layer)) continue;
            var texture = layer.Texture;
            layer.Texture = null;
            texture?.Dispose();
        }
        _mediaPortrait = _mediaBackground = null;
    }
}
