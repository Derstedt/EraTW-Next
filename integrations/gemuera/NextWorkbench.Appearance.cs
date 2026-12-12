#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using Godot;

public partial class NextWorkbench
{
    private const int AppearanceVersion = 1;
    private const int AppearanceByteLimit = 512;
    private const string WarmId = "warm-paper", NightId = "blue-hour";
    private string? _appearancePath;
    private string? _appearanceNotice;
    private ReadingPalette? _savedPalette;

    private void ConfigureAppearance()
    {
        const string fixture = "--next-appearance-test-file=";
        _appearancePath = _test
            ? OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(fixture, StringComparison.Ordinal))?[fixture.Length..]
            : ProjectSettings.GlobalizePath("user://next/appearance.json");
        if (_appearancePath is null) return;
        try
        {
            _savedPalette = ReadDefaultPalette(_appearancePath);
            if (_savedPalette is not null) _appliedPalette = _savedPalette;
        }
        catch (Exception failure) when (IsAppearanceFailure(failure))
        {
            // Keep the original on disk intact, including a future format.
            _appearanceNotice = "设置无法读取；本次用暖纸，原文件未改。";
        }
    }

    private static bool IsAppearanceFailure(Exception failure) =>
        failure is IOException or UnauthorizedAccessException or InvalidDataException or JsonException or
            ArgumentException or NotSupportedException;

    private static ReadingPalette? ReadDefaultPalette(string path)
    {
        FileAttributes attributes;
        try { attributes = System.IO.File.GetAttributes(path); }
        catch (FileNotFoundException) { return null; }
        catch (DirectoryNotFoundException) { return null; }
        if ((attributes & (FileAttributes.ReparsePoint | FileAttributes.Directory)) != 0)
            throw new InvalidDataException("Appearance preference is not a regular file.");

        using var read = new FileStream(path, FileMode.Open, System.IO.FileAccess.Read, FileShare.Read);
        long length = read.Length;
        if (length is < 1 or > AppearanceByteLimit)
            throw new InvalidDataException("Appearance preference is outside the allowed size.");
        byte[] bytes = new byte[(int)length];
        read.ReadExactly(bytes);
        if (read.ReadByte() != -1) throw new InvalidDataException("Appearance preference changed while reading.");
        using var document = JsonDocument.Parse(bytes);
        if (document.RootElement.ValueKind != JsonValueKind.Object)
            throw new InvalidDataException("Invalid appearance preference.");
        int? version = null;
        string? id = null;
        foreach (var property in document.RootElement.EnumerateObject())
        {
            if (property.NameEquals("version") && version is null &&
                property.Value.ValueKind == JsonValueKind.Number && property.Value.TryGetInt32(out int v))
                version = v;
            else if (property.NameEquals("palette") && id is null && property.Value.ValueKind == JsonValueKind.String)
                id = property.Value.GetString();
            else throw new InvalidDataException("Unsupported appearance preference fields.");
        }
        if (version != AppearanceVersion)
            throw new InvalidDataException("Unsupported appearance preference version.");
        return id switch
        {
            WarmId => WarmPaper,
            NightId => BlueHour,
            _ => throw new InvalidDataException("Unknown appearance preset.")
        };
    }

    private void SaveDefaultPalette()
    {
        if (!EditingPalette || !_accentValid || _draftAccent is not null || _draftTypeface != BodyTypeface.Sans ||
            _appearancePath is null || _previewPalette is not { } palette) return;
        try
        {
            // Re-read even after a successful startup: another instance may
            // have written a newer format, which this one must not replace.
            _ = ReadDefaultPalette(_appearancePath);
            PublishDefaultPalette(_appearancePath, palette);
            _savedPalette = palette;
            _appearanceNotice = null;
            ClosePalette(true);
        }
        catch (Exception failure) when (IsAppearanceFailure(failure))
        {
            _appearanceNotice = "默认外观未保存；原文件未改。仍可仅应用本次。";
            RefreshPaletteStatus();
        }
    }

    private static void PublishDefaultPalette(string path, ReadingPalette palette)
    {
        string absolute = Path.GetFullPath(path);
        string parent = Path.GetDirectoryName(absolute)!;
        Directory.CreateDirectory(parent);
        string temporary = Path.Combine(parent, $".appearance-{Guid.NewGuid():N}.tmp");
        try
        {
            using (var writer = new FileStream(temporary, FileMode.CreateNew, System.IO.FileAccess.Write, FileShare.None))
            {
                JsonSerializer.Serialize(writer, new
                {
                    version = AppearanceVersion,
                    palette = palette == BlueHour ? NightId : WarmId
                });
                writer.Flush(flushToDisk: true);
            }
            System.IO.File.Move(temporary, absolute, overwrite: true);
        }
        finally
        {
            // A failed cleanup must not obscure a publication error; never
            // touch an existing preference in this cleanup path.
            try { System.IO.File.Delete(temporary); }
            catch (Exception failure) when (failure is IOException or UnauthorizedAccessException) { }
        }
    }

    private void RefreshPaletteStatus()
    {
        string saved = _savedPalette is null ? "" : $" · 默认：{_savedPalette.Name}";
        string notice = _appearanceNotice is null ? "" : $"\n{_appearanceNotice}";
        _themeStatus.Text = $"外观预览 · {CurrentPalette.Name}{saved}{notice}";
    }
}
