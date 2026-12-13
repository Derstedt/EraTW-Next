#nullable enable
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using Godot;

public partial class NextWorkbench
{
    private const int AppearanceVersion = 3;
    private const int AppearanceByteLimit = 512;
    private const string WarmId = "warm-paper", NightId = "blue-hour";
    private string? _appearancePath;
    private string? _appearanceNotice;
    private const string SansId = "cjk-sans", SerifId = "cjk-serif";
    private sealed record AppearancePreference(ReadingPalette Palette, Color? Accent, BodyTypeface Typeface,
        bool ReducedMotion = false);
    private AppearancePreference? _savedAppearance;

    private void ConfigureAppearance()
    {
        const string fixture = "--next-appearance-test-file=";
        _appearancePath = _test
            ? OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(fixture, StringComparison.Ordinal))?[fixture.Length..]
            : ProjectSettings.GlobalizePath("user://next/appearance.json");
        if (_appearancePath is null) return;
        try
        {
            _savedAppearance = ReadDefaultAppearance(_appearancePath);
            if (_savedAppearance is { } saved)
            {
                _appliedPalette = saved.Palette;
                _appliedAccent = saved.Accent;
                _appliedTypeface = saved.Typeface;
                _appliedReducedMotion = saved.ReducedMotion;
            }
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

    private static AppearancePreference? ReadDefaultAppearance(string path)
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
        string? id = null, typeface = null;
        bool hasAccent = false;
        bool? reducedMotion = null;
        Color? accent = null;
        foreach (var property in document.RootElement.EnumerateObject())
        {
            if (property.NameEquals("version") && version is null &&
                property.Value.ValueKind == JsonValueKind.Number && property.Value.TryGetInt32(out int v))
                version = v;
            else if (property.NameEquals("palette") && id is null && property.Value.ValueKind == JsonValueKind.String)
                id = property.Value.GetString();
            else if (property.NameEquals("typeface") && typeface is null &&
                property.Value.ValueKind == JsonValueKind.String)
                typeface = property.Value.GetString();
            else if (property.NameEquals("reducedMotion") && reducedMotion is null &&
                property.Value.ValueKind is JsonValueKind.True or JsonValueKind.False)
                reducedMotion = property.Value.GetBoolean();
            else if (property.NameEquals("accent") && !hasAccent)
            {
                hasAccent = true;
                if (property.Value.ValueKind != JsonValueKind.Null)
                {
                    if (property.Value.ValueKind != JsonValueKind.String ||
                        !TryParseAccent(property.Value.GetString(), out Color custom))
                        throw new InvalidDataException("Invalid appearance accent.");
                    accent = custom;
                }
            }
            else throw new InvalidDataException("Unsupported appearance preference fields.");
        }
        var palette = id switch
        {
            WarmId => WarmPaper,
            NightId => BlueHour,
            _ => throw new InvalidDataException("Unknown appearance preset.")
        };
        if (version == 1 && !hasAccent && typeface is null && reducedMotion is null)
            return new(palette, null, BodyTypeface.Sans);
        if (!hasAccent || !(version == 2 && reducedMotion is null ||
            version == AppearanceVersion && reducedMotion is not null))
            throw new InvalidDataException("Unsupported appearance preference version or fields.");
        var readingTypeface = typeface switch
        {
            SansId => BodyTypeface.Sans,
            SerifId => BodyTypeface.Serif,
            _ => throw new InvalidDataException("Unknown reading typeface.")
        };
        return new(palette, accent, readingTypeface, reducedMotion ?? false);
    }

    private void SaveDefaultAppearance()
    {
        if (!EditingPalette || !_accentValid || _appearancePath is null || _previewPalette is not { } palette)
            return;
        var choice = new AppearancePreference(palette, _draftAccent, _draftTypeface, _draftReducedMotion);
        try
        {
            PublishDefaultAppearance(_appearancePath, choice);
            _savedAppearance = choice;
            _appearanceNotice = null;
            ClosePalette(true);
        }
        catch (Exception failure) when (IsAppearanceFailure(failure))
        {
            _appearanceNotice = "默认外观未保存；原文件未改。仍可仅应用本次。";
            RefreshPaletteStatus();
        }
    }

    private static void PublishDefaultAppearance(string path, AppearancePreference choice)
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
                    palette = choice.Palette == BlueHour ? NightId : WarmId,
                    accent = choice.Accent is { } custom ? FormatAccent(custom) : null,
                    typeface = choice.Typeface == BodyTypeface.Serif ? SerifId : SansId,
                    reducedMotion = choice.ReducedMotion
                });
                writer.Flush(flushToDisk: true);
            }
            // Validate the latest observed file close to replacement, even
            // after a successful startup. Never knowingly replace unknown data.
            _ = ReadDefaultAppearance(absolute);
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
        string saved = "";
        if (_savedAppearance is { } choice)
        {
            string font = choice.Typeface == BodyTypeface.Serif ? "宋体" : "黑体";
            string accent = choice.Accent is { } custom ? $" / {FormatAccent(custom)}" : "";
            saved = $" · 默认：{choice.Palette.Name} / {font}{accent}";
        }
        string notice = _appearanceNotice is null ? "" : $"\n{_appearanceNotice}";
        _themeStatus.Text = $"外观预览 · {CurrentPalette.Name}{saved}{notice}";
    }
}
