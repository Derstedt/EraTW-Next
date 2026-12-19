#nullable enable
using System;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private static readonly Color InlinePlaceMatte = new("#182828");
    private const float InlinePlaceCaptionEnd = 242;
    private const float InlinePortraitRightInset = 9;
    private const float InlinePortraitCaptionGap = 9;
    private const float InlineLandscapeHeight = 72;
    private const float CompactLandscapeHeight = 42;
    private const float CompactLandscapeMinimumBody = 520;
    private const float InlinePortraitMinimumHeight = 128;
    private const float InlinePortraitMaximumHeight = 240;
    private const float InlinePortraitMinimumWindowHeight = 560;
    private Control? _inlinePlaceStrip;
    private TextureRect _inlinePlaceArtwork = null!;
    private TextureRect? _inlineTargetArt;
    private Label _inlinePlaceTitle = null!;
    private PanelContainer _dialoguePaper = null!, _speakerSeal = null!;
    private TextureRect _dialogueImprint = null!;
    private ColorRect _dialogueVellum = null!;
    private Label _speakerSealText = null!;
    private readonly NextPortraitStage.OriginalAssets _originalPortraitAssets = new();
    private NextPortraitStage? _inlineSpeakingPortrait;
    private (System.Guid Session, long Request, long Line)? _speakingWait;
    private long _speakingThrough;

    private void BuildDialoguePaper(VBoxContainer column)
    {
        _dialoguePaper = new PanelContainer
        {
            Name = "DialoguePaper", SizeFlagsVertical = SizeFlags.ExpandFill,
            MouseFilter = MouseFilterEnum.Pass
        };
        _dialogueImprint = new TextureRect
        {
            Name = "DialogueSceneImprint", Visible = false, MouseFilter = MouseFilterEnum.Ignore,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered
        };
        _dialogueVellum = new ColorRect { Visible = false, MouseFilter = MouseFilterEnum.Ignore };
        _dialoguePaper.AddChild(_dialogueImprint);
        _dialoguePaper.AddChild(_dialogueVellum);
        _readingMargins = new MarginContainer { MouseFilter = MouseFilterEnum.Pass };
        _readingMargins.AddChild(_transcript);
        _dialoguePaper.AddChild(_readingMargins);
        column.AddChild(_dialoguePaper);
    }

    private void PaintDialoguePaper()
    {
        if (_dialoguePaper is null) return;
        var palette = CurrentPalette;
        bool darkPaper = WorkbenchSurface.Contrast(palette.Text, Colors.White) < 4.5;
        var paperColor = darkPaper ? palette.Rail.Darkened(.08f) : palette.Rail.Lerp(new Color("#fff3db"), .65f);
        var edge = paperColor.Lerp(palette.Accent, darkPaper ? .38f : .44f);
        int xPad = _sceneLayout.Vertical ? 9 : 12;
        int yPad = ShortModernReading ? 2 : _sceneLayout.Vertical ? 5 : 9;
        var glaze = paperColor;
        glaze.A = .95f; // The scene is a faint imprint, never the text's contrast surface.
        _dialogueVellum.Color = glaze;
        if (_dialoguePaper.GetThemeStylebox("panel") is StyleBoxFlat current &&
            current.BgColor == paperColor && current.BorderColor == edge && current.ContentMarginTop == yPad &&
            current.ContentMarginLeft == xPad)
            return;
        var paper = Surface(paperColor, xPad, yPad);
        paper.BorderColor = edge;
        paper.SetBorderWidthAll(1);
        paper.BorderWidthLeft = 2;
        paper.SetCornerRadiusAll(ShortModernReading ? 6 : 11);
        _dialoguePaper.AddThemeStyleboxOverride("panel", paper);
    }

    private void BuildInlinePlaceStrip(VBoxContainer column)
    {
        _inlinePlaceStrip = new Control
        {
            Name = "InlinePlaceStrip", Visible = false, ClipContents = true,
            CustomMinimumSize = new Vector2(0, InlineLandscapeHeight), MouseFilter = MouseFilterEnum.Ignore
        };
        column.AddChild(_inlinePlaceStrip);
        _inlinePlaceArtwork = new TextureRect
        {
            Name = "InlinePlaceArtwork", MouseFilter = MouseFilterEnum.Ignore,
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCovered
        };
        _inlinePlaceStrip.AddChild(_inlinePlaceArtwork);
        _inlinePlaceArtwork.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
        if (MediaEnabled)
        {
            // A legacy input surface owns the stage. Show art in the reading rail
            // rather than obscuring the native controls or stealing their focus.
            _inlineTargetArt = new TextureRect
            {
                Name = "InlineTargetArt", Visible = false, MouseFilter = MouseFilterEnum.Ignore,
                ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
                StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered
            };
            _inlinePlaceStrip.AddChild(_inlineTargetArt);
            _inlineTargetArt.SetAnchorsAndOffsetsPreset(LayoutPreset.FullRect);
            _inlineTargetArt.AnchorLeft = .55f;
            _inlineTargetArt.OffsetLeft = 0;
        }
        if (_previewOriginalW1Portrait)
        {
            _inlineSpeakingPortrait = new NextPortraitStage
            {
                Name = "InlineSpeakingPortrait", Assets = _originalPortraitAssets,
                Visible = false, MouseFilter = MouseFilterEnum.Ignore,
            };
            _inlinePlaceStrip.AddChild(_inlineSpeakingPortrait);
            _inlineSpeakingPortrait.SetAnchorsAndOffsetsPreset(LayoutPreset.RightWide);
            _inlineSpeakingPortrait.OffsetRight = -InlinePortraitRightInset;
            _inlineSpeakingPortrait.OffsetTop = 3;
            _inlineSpeakingPortrait.OffsetBottom = -3;
            _inlinePlaceStrip.Resized += SyncInlinePlaceStrip;
        }

        var caption = new PanelContainer { MouseFilter = MouseFilterEnum.Ignore };
        var backing = Surface(InlinePlaceMatte, 10, 3);
        backing.SetCornerRadiusAll(4);
        caption.AddThemeStyleboxOverride("panel", backing);
        _inlinePlaceStrip.AddChild(caption);
        caption.SetAnchorsAndOffsetsPreset(LayoutPreset.BottomLeft);
        caption.OffsetLeft = 8;
        caption.OffsetRight = InlinePlaceCaptionEnd;
        caption.OffsetTop = -34;
        caption.OffsetBottom = -6;
        _inlinePlaceTitle = new Label
        {
            Name = "InlinePlaceTitle", ClipText = true, MouseFilter = MouseFilterEnum.Ignore,
            TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis,
            VerticalAlignment = VerticalAlignment.Center
        };
        _inlinePlaceTitle.AddThemeColorOverride("font_color", new Color("#f1e5ca"));
        _inlinePlaceTitle.AddThemeFontSizeOverride("font_size", 17);
        _frameTextLabels.Add(_inlinePlaceTitle);
        caption.AddChild(_inlinePlaceTitle);

        _speakerSeal = new PanelContainer { Visible = false, MouseFilter = MouseFilterEnum.Ignore };
        var sealPaper = Surface(new Color("#7c362d"), 8, 3);
        sealPaper.SetCornerRadiusAll(6);
        sealPaper.SetBorderWidthAll(1);
        sealPaper.BorderColor = new Color("#c59e69");
        _speakerSeal.AddThemeStyleboxOverride("panel", sealPaper);
        _inlinePlaceStrip.AddChild(_speakerSeal);
        _speakerSeal.SetAnchorsAndOffsetsPreset(LayoutPreset.BottomLeft);
        _speakerSeal.OffsetLeft = 8;
        _speakerSeal.OffsetRight = 189;
        _speakerSeal.OffsetTop = -66;
        _speakerSeal.OffsetBottom = -39;
        _speakerSealText = new Label
        {
            Name = "DialogueSpeakerSeal", Visible = false, ClipText = true,
            TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis, MouseFilter = MouseFilterEnum.Ignore
        };
        _speakerSealText.AddThemeColorOverride("font_color", new Color("#fff4da"));
        _speakerSealText.AddThemeFontSizeOverride("font_size", 15);
        _speakerSeal.AddChild(_speakerSealText);
    }

    private void ObserveSpeakingWait(NativeFrame frame)
    {
        if (frame is not { Ended: false, FunctionName: "COM300", InputType: "EnterKey", RequestId: >= 0,
                Kojo.Status: "observed", Region.Action.Function: "COM300" })
        {
            _speakingWait = null;
            return;
        }
        if (_speakingWait is { } previous && previous.Session == frame.SessionId && previous.Request == frame.RequestId)
            return;
        // Each native WAIT may only adopt a newly printed logical line.
        var line = _screen.Last?.Value.Sequence ?? 0;
        long fresh = line > _speakingThrough ? line : 0;
        _speakingThrough = System.Math.Max(_speakingThrough, line);
        _speakingWait = (frame.SessionId, frame.RequestId, fresh);
    }

    private RegionPerson? ObservedLiveSpeaker(NativeFrame frame, ScreenLine line)
    {
        if (_speakingWait is not { Line: > 0 } wait || wait.Session != frame.SessionId ||
            wait.Request != frame.RequestId || line.Sequence != wait.Line ||
            line.Voice is not { } voice ||
            frame.Kojo is not { Status: "observed" } kojo || kojo.Epoch != voice.Epoch ||
            kojo.LastRootId != voice.Root ||
            frame.Region is not { Status: "observed" } region || region.Action?.RequestId != voice.Command)
            return null;

        // Neither today's selection nor TARGET can identify an authored speaker.
        return region.People.Where(person => person.Number == voice.Number).Take(2).ToArray()
            is [var actual] ? actual : null;
    }

    private bool CanStageOriginalSpeaker(NativeFrame frame) =>
        _showLiveRoles && !ReadingHistory && !EditingPalette &&
        _screen.Last?.Value is { } line && frame.Region is { } region &&
        OriginalW1PortraitActor(frame, region) is { } bound &&
        ObservedLiveSpeaker(frame, line)?.Id == bound;

    private string? LiveSpeakerName(ScreenLine line)
    {
        if (_shown is not { } frame || NextBridge.Latest is not { } latest ||
            latest.SessionId != frame.SessionId || latest.RequestId != frame.RequestId ||
            latest.Revision != frame.Revision)
            return null;

        string? name = ObservedLiveSpeaker(frame, line)?.Name?.Trim();
        return name is { Length: > 0 and <= 64 } &&
            !name.Any(character => char.IsControl(character) || character is '〔' or '〕' or '\u2028' or '\u2029' ||
                char.GetUnicodeCategory(character) == System.Globalization.UnicodeCategory.Format) ? name : null;
    }

    private void SyncInlinePlaceStrip()
    {
        if (_inlinePlaceStrip is null) return;
        PresentArtFirstSpeaker();
        var shown = _shown;
        var latest = EraTW.Next.GEmuera.NextBridge.Latest;
        if (_inlineTargetArt is not null)
        {
            bool current = shown is { Ended: false, RequestId: >= 0 } && latest is not null &&
                latest.SessionId == shown.SessionId && latest.ContentEpoch == shown.ContentEpoch &&
                latest.RequestId == shown.RequestId;
            bool narrow = _sceneLayout.Vertical;
            bool display = current && _surfaceMode == SurfaceMode.InlineNative &&
                _modern.Size.Y >= (narrow ? 510 : 400) && _mediaBackground?.Texture is not null;
            _inlinePlaceArtwork.Texture = display ? _mediaBackground!.Texture : null;
            _inlineTargetArt.Texture = display ? _mediaPortrait?.Texture : null;
            _inlineTargetArt.Visible = _inlineTargetArt.Texture is not null;
            _inlinePlaceTitle.Text = display ? MediaSceneLabel : "";
            float height = narrow ? 72 : Mathf.Clamp(_modern.Size.Y * .34f, 116, 248);
            var desired = new Vector2(0, height);
            if (_inlinePlaceStrip.CustomMinimumSize != desired) _inlinePlaceStrip.CustomMinimumSize = desired;
            _inlinePlaceStrip.Visible = display;
            return;
        }
        var title = shown?.Region?.Current?.Name?.Trim();
        // This decorative strip shares the decoder's already validated image.
        // Never hold onto an old place across a redraw, transit, or restart.
        bool compact = _sceneLayout.Vertical;
        // Narrow layouts keep most of the open space for reading. A shallow
        // band belongs only to an attested authored reading pause, not a menu,
        // and is the first thing to disappear for short windows or larger text.
        bool compactDialogue = compact && _modern.Size.Y >= CompactLandscapeMinimumBody &&
            _readingType <= NormalType && !ReadingHistory && !EditingPalette &&
            shown is { FunctionName: "COM300", InputType: "EnterKey", Kojo.Status: "observed",
                Region.Action.Function: "COM300" } && latest?.Revision == shown.Revision;
        bool hasArt = _surfaceMode == SurfaceMode.InlineNative &&
            (compact ? compactDialogue : _modern.Size.Y >= 480) &&
            shown is { Ended: false, RequestId: >= 0,
                Region: { Status: "observed", Current: { Room: not null, Area: not null } } } &&
            latest?.SessionId == shown.SessionId && latest.RequestId == shown.RequestId &&
            _backdropProfile is { } profile && _backdropSession == shown.SessionId && _backdropValue is not null &&
            ReadBackdropValue(shown, profile) == _backdropValue && _localBackdrop.Texture is not null &&
            !string.IsNullOrWhiteSpace(title) && !title.Any(char.IsControl);
        _inlinePlaceArtwork.Texture = hasArt ? _localBackdrop.Texture : null;
        _inlinePlaceTitle.Text = hasArt ? title! : "";
        _inlinePlaceStrip.Visible = hasArt;
        if (_dialogueImprint is not null)
        {
            var ink = hasArt && !compact && !ReadingHistory && !EditingPalette ? _localBackdrop.Texture : null;
            if (!ReferenceEquals(_dialogueImprint.Texture, ink)) _dialogueImprint.Texture = ink;
            _dialogueImprint.Visible = _dialogueVellum.Visible = ink is not null;
        }
        float stageHeight = compact ? CompactLandscapeHeight : InlineLandscapeHeight;
        if (_inlineSpeakingPortrait is { } portrait)
        {
            portrait.SetReducedMotion(ReduceMotion);
            float portraitWidthBudget = _inlinePlaceStrip.Size.X - InlinePlaceCaptionEnd -
                InlinePortraitRightInset - InlinePortraitCaptionGap;
            bool speaking = portrait.ShowOriginal(hasArt && !compact && portraitWidthBudget >= 118 &&
                _modern.Size.Y >= InlinePortraitMinimumWindowHeight && latest?.Revision == shown?.Revision &&
                CanStageOriginalSpeaker(shown!));
            if (speaking)
            {
                // Share the added room with the passage instead of filling the
                // rail. Larger type releases some of this decorative allocation.
                float extra = (_modern.Size.Y - InlinePortraitMinimumWindowHeight) * .56f -
                    Math.Max(0, _readingType - NormalType) * 6f;
                stageHeight = Mathf.Round(Mathf.Clamp(InlinePortraitMinimumHeight + extra,
                    InlinePortraitMinimumHeight, Math.Min(InlinePortraitMaximumHeight, portraitWidthBudget + 20)));
                float portraitWidth = Math.Min(portraitWidthBudget, stageHeight * 1.1f);
                portrait.OffsetLeft = -InlinePortraitRightInset - portraitWidth;
            }
        }
        string? name = hasArt && !compact && _showLiveRoles && stageHeight >= 128 &&
            _screen.Last?.Value is { } latestLine ? LiveSpeakerName(latestLine) : null;
        _speakerSeal.Visible = _speakerSealText.Visible = name is not null;
        _speakerSealText.Text = name ?? "";
        var size = new Vector2(0, stageHeight);
        if (_inlinePlaceStrip.CustomMinimumSize != size) _inlinePlaceStrip.CustomMinimumSize = size;
    }
}
