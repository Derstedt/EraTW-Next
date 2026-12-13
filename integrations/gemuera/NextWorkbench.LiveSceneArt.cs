#nullable enable
using System;
using System.Linq;
using Godot;

public partial class NextWorkbench
{
    private static readonly Color InlinePlaceMatte = new("#182828");
    private Control? _inlinePlaceStrip;
    private TextureRect _inlinePlaceArtwork = null!;
    private Label _inlinePlaceTitle = null!;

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
    }
}
