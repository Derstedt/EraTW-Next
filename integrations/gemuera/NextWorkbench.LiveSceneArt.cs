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
    private Label _inlinePlaceTitle = null!;
    private readonly NextPortraitStage.OriginalAssets _originalPortraitAssets = new();
    private NextPortraitStage? _inlineSpeakingPortrait;
    private (System.Guid Session, long Request, long Line)? _speakingWait;
    private long _speakingThrough;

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
        var shown = _shown;
        var latest = EraTW.Next.GEmuera.NextBridge.Latest;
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
        var size = new Vector2(0, stageHeight);
        if (_inlinePlaceStrip.CustomMinimumSize != size) _inlinePlaceStrip.CustomMinimumSize = size;
    }
}
