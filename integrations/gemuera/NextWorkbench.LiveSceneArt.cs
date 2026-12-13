#nullable enable
using System;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private static readonly Color InlinePlaceMatte = new("#182828");
    private Control? _inlinePlaceStrip;
    private TextureRect _inlinePlaceArtwork = null!;
    private Label _inlinePlaceTitle = null!;
    private NextPortraitStage? _inlineSpeakingPortrait;
    private (System.Guid Session, long Request, long Line)? _speakingWait;
    private long _speakingThrough;

    private void BuildInlinePlaceStrip(VBoxContainer column)
    {
        _inlinePlaceStrip = new Control
        {
            Name = "InlinePlaceStrip", Visible = false, ClipContents = true,
            CustomMinimumSize = new Vector2(0, 72), MouseFilter = MouseFilterEnum.Ignore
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
                Name = "InlineSpeakingPortrait", Visible = false, MouseFilter = MouseFilterEnum.Ignore,
            };
            _inlinePlaceStrip.AddChild(_inlineSpeakingPortrait);
            _inlineSpeakingPortrait.SetAnchorsAndOffsetsPreset(LayoutPreset.RightWide);
            _inlineSpeakingPortrait.OffsetLeft = -126;
            _inlineSpeakingPortrait.OffsetRight = -9;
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
        caption.OffsetRight = 242;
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
        if (_inlineSpeakingPortrait is null) return;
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

    private bool CanStageOriginalSpeaker(NativeFrame frame)
    {
        if (!_showLiveRoles || ReadingHistory || EditingPalette ||
            _speakingWait is not { Line: > 0 } wait || wait.Session != frame.SessionId || wait.Request != frame.RequestId ||
            _screen.Last?.Value is not { } line || line.Sequence != wait.Line ||
            line.Voice is not { } voice || frame.Kojo?.Epoch != voice.Epoch ||
            frame.Region is not { } region || region.Action?.RequestId != voice.Command ||
            OriginalW1PortraitActor(frame, region) is not { } bound)
            return false;
        // The neutral package belongs to the observed unique NO1. Speech is
        // joined by explicitly attested NO, never by selection, text or TARGET.
        return region.People.Where(person => person.Number == voice.Number).Take(2).ToArray() is [var actual] &&
            actual.Id == bound;
    }

    private void SyncInlinePlaceStrip()
    {
        if (_inlinePlaceStrip is null) return;
        var shown = _shown;
        var latest = EraTW.Next.GEmuera.NextBridge.Latest;
        var title = shown?.Region?.Current?.Name?.Trim();
        // This decorative strip shares the decoder's already validated image.
        // Never hold onto an old place across a redraw, transit, or restart.
        bool hasArt = _surfaceMode == SurfaceMode.InlineNative && !_sceneLayout.Vertical &&
            _modern.Size.Y >= 480 && shown is { Ended: false, RequestId: >= 0,
                Region: { Status: "observed", Current: { Room: not null, Area: not null } } } &&
            latest?.SessionId == shown.SessionId && latest.RequestId == shown.RequestId &&
            _backdropProfile is { } profile && _backdropSession == shown.SessionId && _backdropValue is not null &&
            ReadBackdropValue(shown, profile) == _backdropValue && _localBackdrop.Texture is not null &&
            !string.IsNullOrWhiteSpace(title) && !title.Any(char.IsControl);
        _inlinePlaceArtwork.Texture = hasArt ? _localBackdrop.Texture : null;
        _inlinePlaceTitle.Text = hasArt ? title! : "";
        _inlinePlaceStrip.Visible = hasArt;
        if (_inlineSpeakingPortrait is not { } portrait) return;
        portrait.SetReducedMotion(ReduceMotion);
        bool speaking = portrait.ShowOriginal(hasArt && _inlinePlaceStrip.Size.X >= 378 &&
            _modern.Size.Y >= 560 && latest?.Revision == shown?.Revision && CanStageOriginalSpeaker(shown!));
        var size = new Vector2(0, speaking ? 128 : 72);
        if (_inlinePlaceStrip.CustomMinimumSize != size) _inlinePlaceStrip.CustomMinimumSize = size;
    }
}
