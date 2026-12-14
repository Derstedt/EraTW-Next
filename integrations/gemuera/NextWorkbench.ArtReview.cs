#nullable enable
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private NextPortraitStage? _artFirstSpeaker;
    private PanelContainer _artFirstName = null!;
    private Label _artFirstNameText = null!;
    private ColorRect _artFirstMotif = null!;
    private ShaderMaterial _artFirstMotifInk = null!;

    private void BuildArtFirstSpeaker(Control scene)
    {
        if (!_previewOriginalW1Portrait) return;
        _artFirstSpeaker = new NextPortraitStage
        {
            Name = "ArtFirstSpeaker", Visible = false, MouseFilter = MouseFilterEnum.Ignore
        };
        scene.AddChild(_artFirstSpeaker);
        _artFirstSpeaker.SetAnchorsAndOffsetsPreset(LayoutPreset.CenterBottom);
        _artFirstSpeaker.OffsetLeft = -230;
        _artFirstSpeaker.OffsetRight = 530;
        _artFirstSpeaker.OffsetTop = -910;
        _artFirstSpeaker.OffsetBottom = -190;
    }

    private void BuildArtFirstTrim()
    {
        _artFirstName = new PanelContainer { Name = "ArtFirstName", Visible = false,
            MouseFilter = MouseFilterEnum.Ignore };
        _artFirstPlane.AddChild(_artFirstName);
        _artFirstName.SetAnchorsAndOffsetsPreset(LayoutPreset.CenterBottom);
        _artFirstName.OffsetLeft = -572;
        _artFirstName.OffsetRight = -360;
        _artFirstName.OffsetTop = -437;
        _artFirstName.OffsetBottom = -400;
        _artFirstNameText = new Label { MouseFilter = MouseFilterEnum.Ignore, ClipText = true,
            VerticalAlignment = VerticalAlignment.Center, TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis };
        _artFirstNameText.AddThemeFontSizeOverride("font_size", 23);
        _artFirstName.AddChild(_artFirstNameText);

        _artFirstMotifInk = new ShaderMaterial
        {
            Shader = new Shader { Code = """
                shader_type canvas_item;
                render_mode unshaded;
                uniform vec4 ink : source_color = vec4(.6,.35,.2,.5);
                uniform bool moving = true;
                uniform bool moon = false;
                void fragment() {
                    vec2 paper = vec2(UV.x * 5.0, UV.y);
                    float phase = moving ? TIME * .042 : 0.0;
                    vec2 cell = vec2(fract(paper.x + phase) - .5, paper.y - .5);
                    float petal = abs(length(vec2(cell.x, cell.y * .80)) - .25);
                    float fold = abs(abs(cell.x) + abs(cell.y) * .65 - .30);
                    float d = moon ? petal : fold;
                    float line_alpha = (1.0 - smoothstep(.012, .050, d)) *
                        smoothstep(.0,.12,UV.x) * smoothstep(.0,.12,1.0-UV.x);
                    COLOR = vec4(ink.rgb, ink.a * line_alpha);
                }
                """ }
        };
        _artFirstMotif = new ColorRect { Name = "ArtFirstMotif", Material = _artFirstMotifInk,
            MouseFilter = MouseFilterEnum.Ignore };
        _artFirstPlane.AddChild(_artFirstMotif);
        _artFirstMotif.SetAnchorsAndOffsetsPreset(LayoutPreset.CenterBottom);
        _artFirstMotif.OffsetLeft = 454;
        _artFirstMotif.OffsetRight = 570;
        _artFirstMotif.OffsetTop = -428;
        _artFirstMotif.OffsetBottom = -403;
    }

    private void PresentArtFirstSpeaker()
    {
        if (_artFirstName is null || _artFirstMotifInk is null) return;
        var palette = CurrentPalette;
        bool night = WorkbenchSurface.Contrast(palette.Text, Colors.White) < 4.5;
        _artFirstMotifInk.SetShaderParameter("moon", night);
        _artFirstMotifInk.SetShaderParameter("moving", !ReduceMotion);
        _artFirstMotifInk.SetShaderParameter("ink", night ? new Color("#b5d8eb94") : new Color("#965a327c"));
        var frame = _shown;
        bool speaking = ArtFirstReading && frame is not null && CanStageOriginalSpeaker(frame) &&
            NextBridge.Latest?.Revision == frame.Revision;
        if (_artFirstSpeaker is { } portrait)
        {
            portrait.SetReducedMotion(ReduceMotion);
            portrait.ShowOriginal(speaking);
        }

        string? name = ArtFirstReading && _showLiveRoles && !ReadingHistory && !EditingPalette &&
            _screen.Last?.Value is { } line ? LiveSpeakerName(line) : null;
        _artFirstName.Visible = name is not null;
        _artFirstNameText.Text = name ?? "";
        if (name is null) return;
        var fill = night ? new Color("#283d55") : new Color("#78382e");
        if (_artFirstName.GetThemeStylebox("panel") is StyleBoxFlat prior && prior.BgColor == fill) return;
        var seal = Surface(fill, 14, 3);
        seal.SetCornerRadiusAll(6);
        seal.SetBorderWidthAll(1);
        seal.BorderColor = night ? new Color("#94bcd2") : new Color("#c79c64");
        _artFirstName.AddThemeStyleboxOverride("panel", seal);
        _artFirstNameText.AddThemeColorOverride("font_color", night ? new Color("#e8f3ff") : new Color("#fff1d5"));
    }
}
