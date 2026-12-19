#nullable enable
using System;
using Godot;

internal enum TouhouLocale
{
    Shrine,
    Scarlet,
    Bamboo,
    Netherworld,
    Forest,
    Mountain,
    Underground
}

internal enum TouhouEmblem
{
    Blossom,
    YinYang,
    Hakkero,
    ScarletWing,
    PocketWatch,
    SevenElements,
    GhostFan,
    LunarRabbit,
    WindStar
}

// Decorative sibling below the host's text and controls. Only the rotating crest is clipped.
internal partial class ScrollPaper : Control
{
    private bool _night, _named, _reduced;
    private TouhouLocale _locale = TouhouLocale.Shrine;
    private TouhouEmblem _emblem = TouhouEmblem.YinYang;
    private Control _window = null!, _seal = null!;

    internal static TouhouLocale ResolveLocale(string? locationName)
    {
        if (string.IsNullOrWhiteSpace(locationName)) return TouhouLocale.Shrine;
        string s = locationName;
        if (s.Contains("红魔") || s.Contains("雾之湖") || s.Contains("图书馆") || s.Contains("洋馆") || s.Contains("钟楼"))
            return TouhouLocale.Scarlet;
        if (s.Contains("永远亭") || s.Contains("竹林") || s.Contains("月之都") || s.Contains("月都"))
            return TouhouLocale.Bamboo;
        if (s.Contains("白玉楼") || s.Contains("冥界") || s.Contains("彼岸") || s.Contains("三途"))
            return TouhouLocale.Netherworld;
        if (s.Contains("魔法") || s.Contains("雾雨") || s.Contains("香霖") || s.Contains("人偶"))
            return TouhouLocale.Forest;
        if (s.Contains("守矢") || s.Contains("妖怪之山") || s.Contains("风神") || s.Contains("天界"))
            return TouhouLocale.Mountain;
        if (s.Contains("地灵殿") || s.Contains("地底") || s.Contains("旧都") || s.Contains("灼热"))
            return TouhouLocale.Underground;
        return TouhouLocale.Shrine;
    }

    internal static TouhouEmblem ResolveEmblem(string? speakerName)
    {
        if (string.IsNullOrWhiteSpace(speakerName)) return TouhouEmblem.Blossom;
        string s = speakerName;
        if (s.Contains("灵梦")) return TouhouEmblem.YinYang;
        if (s.Contains("魔理沙")) return TouhouEmblem.Hakkero;
        if (s.Contains("蕾米") || s.Contains("芙兰")) return TouhouEmblem.ScarletWing;
        if (s.Contains("咲夜")) return TouhouEmblem.PocketWatch;
        if (s.Contains("帕秋莉")) return TouhouEmblem.SevenElements;
        if (s.Contains("妖梦") || s.Contains("幽幽子")) return TouhouEmblem.GhostFan;
        if (s.Contains("铃仙") || s.Contains("辉夜") || s.Contains("永琳") || s.Contains("帝")) return TouhouEmblem.LunarRabbit;
        if (s.Contains("早苗") || s.Contains("神奈子") || s.Contains("诹访子")) return TouhouEmblem.WindStar;
        return TouhouEmblem.Blossom;
    }

    internal static string LocaleTag(TouhouLocale locale) => locale switch
    {
        TouhouLocale.Scarlet => "雾湖洋馆",
        TouhouLocale.Bamboo => "迷途竹林",
        TouhouLocale.Netherworld => "冥界樱庭",
        TouhouLocale.Forest => "星屑魔林",
        TouhouLocale.Mountain => "妖怪之山",
        TouhouLocale.Underground => "灼热地底",
        _ => "结界之社"
    };

    private readonly record struct PaperTheme(
        Color Paper, Color Selvedge, Color Sheen,
        Color Foil, Color Light, Color Lacquer,
        Color RodWood, Color RodCap, Color PlaqueLip, Color PlaqueInk);

    private PaperTheme CurrentPaper => (_locale, _night) switch
    {
        (TouhouLocale.Scarlet, false) => new(
            new("#F4E6DF"), new("#D9B2A8"), new("#FFF3EE"),
            new("#B38246"), new("#FFE6BA"), new("#8E1E2B"),
            new("#381118"), new("#C99652"), new("#7D1926"), new("#260C12")),
        (TouhouLocale.Scarlet, true) => new(
            new("#210E18"), new("#3C1828"), new("#4D2034"),
            new("#D9A86C"), new("#FFE4BD"), new("#C83E4D"),
            new("#14070D"), new("#B8844A"), new("#5A1624"), new("#160810")),

        (TouhouLocale.Bamboo, false) => new(
            new("#EEF3E9"), new("#C2D2BC"), new("#F8FCF5"),
            new("#6E8F72"), new("#E6F5E1"), new("#3B6E5C"),
            new("#1D3329"), new("#9AB89A"), new("#2E5D4E"), new("#132822")),
        (TouhouLocale.Bamboo, true) => new(
            new("#0D1E28"), new("#1A3948"), new("#274C5E"),
            new("#9AD2DA"), new("#E3FAFF"), new("#6FB6C7"),
            new("#07121A"), new("#82B8C4"), new("#1F4B5E"), new("#091620")),

        (TouhouLocale.Netherworld, false) => new(
            new("#F3ECF4"), new("#D4C2DC"), new("#FBF6FC"),
            new("#9A75A8"), new("#F7E6FF"), new("#B25A86"),
            new("#34203B"), new("#C99BB8"), new("#7A3A63"), new("#28172E")),
        (TouhouLocale.Netherworld, true) => new(
            new("#19152B"), new("#2E264A"), new("#3D3361"),
            new("#C9B2E6"), new("#F2E6FF"), new("#D88BB3"),
            new("#0F0C1C"), new("#B49AD4"), new("#462D5E"), new("#130E24")),

        (TouhouLocale.Forest, false) => new(
            new("#F2EEE0"), new("#D2C8A4"), new("#FCF9EE"),
            new("#A6873B"), new("#FFF0B8"), new("#3E6B48"),
            new("#26301D"), new("#C9A84F"), new("#325438"), new("#1A2417")),
        (TouhouLocale.Forest, true) => new(
            new("#111F1D"), new("#1E3833"), new("#2B4C45"),
            new("#D9BE6C"), new("#FFF0BC"), new("#6BB887"),
            new("#0A1412"), new("#C4A552"), new("#23473D"), new("#0C1816")),

        (TouhouLocale.Mountain, false) => new(
            new("#ECF2EC"), new("#BBD0C2"), new("#F7FBF7"),
            new("#628B72"), new("#DFF5E6"), new("#2F7A5A"),
            new("#1A3327"), new("#94BC9E"), new("#27684E"), new("#132820")),
        (TouhouLocale.Mountain, true) => new(
            new("#0E2020"), new("#1B3B3A"), new("#27504E"),
            new("#90D1BE"), new("#DDFCF2"), new("#5DBFA2"),
            new("#081414"), new("#7ABAA8"), new("#1E4E4A"), new("#091718")),

        (TouhouLocale.Underground, false) => new(
            new("#F3E8E2"), new("#D8B8AC"), new("#FCF3EE"),
            new("#B5744A"), new("#FFE0C2"), new("#A83832"),
            new("#381817"), new("#C98A5C"), new("#7E2726"), new("#291112")),
        (TouhouLocale.Underground, true) => new(
            new("#1F111A"), new("#3A1D2D"), new("#4D273B"),
            new("#E09C72"), new("#FFE2CC"), new("#D95B66"),
            new("#140910"), new("#C7845E"), new("#5B2032"), new("#170B13")),

        // Default: Hakurei Shrine (Day: warm sunlit vermilion-gold silk | Night: Imperishable Night moon-indigo)
        (_, false) => new(
            new("#F6ECD8"), new("#DFB985"), new("#FFF7E0"),
            new("#B57E38"), new("#FFE8B5"), new("#A62E24"),
            new("#4A211B"), new("#C8944A"), new("#8F2920"), new("#33171C")),
        (_, true) => new(
            new("#101E34"), new("#1D3859"), new("#2A4970"),
            new("#9EC5E3"), new("#E3F5FF"), new("#7CB4DC"),
            new("#091324"), new("#78A3C7"), new("#234B72"), new("#0B1629"))
    };

    private Color Foil => CurrentPaper.Foil;
    private Color Light => CurrentPaper.Light;
    private Color Lacquer => CurrentPaper.Lacquer;
    internal Color PaperColor => CurrentPaper.Paper;
    internal bool Moving => IsProcessing() && IsVisibleInTree() && _seal is not null;

    public ScrollPaper()
    {
        MouseFilter = MouseFilterEnum.Ignore;
        FocusMode = FocusModeEnum.None;
        Size = new Vector2(1460, 270);
    }

    public override void _Ready()
    {
        _window = new Control
        {
            MouseFilter = MouseFilterEnum.Ignore,
            FocusMode = FocusModeEnum.None,
            ClipContents = true
        };
        _seal = new Control
        {
            MouseFilter = MouseFilterEnum.Ignore,
            FocusMode = FocusModeEnum.None
        };
        _seal.Draw += DrawSeal;
        _window.AddChild(_seal);
        AddChild(_window);
        Resized += FitSeal;
        VisibilityChanged += SyncMotion;
        FitSeal();
        SyncMotion();
    }

    internal void SetScene(TouhouLocale locale, TouhouEmblem emblem)
    {
        if (_locale == locale && _emblem == emblem) return;
        _locale = locale;
        _emblem = emblem;
        _seal?.QueueRedraw();
        QueueRedraw();
    }

    internal void SetLook(bool night, bool reduceMotion, bool named)
    {
        if (_night != night || _named != named)
        {
            if (_night != night) _seal?.QueueRedraw();
            _night = night;
            _named = named;
            QueueRedraw();
        }
        _reduced = reduceMotion;
        SyncMotion();
    }

    private void FitSeal()
    {
        _window.Position = new Vector2(Size.X - 278, 12);
        _window.Size = new Vector2(264, Mathf.Max(0, Size.Y - 102));
        _seal.Position = new Vector2(174, _window.Size.Y * .54f);
        QueueRedraw();
    }

    private void SyncMotion() => SetProcess(!_scrim && !_reduced && IsVisibleInTree() && _seal is not null);

    // CanvasItem caches the drawing commands. No repaint or texture upload per tick.
    public override void _Process(double delta) =>
        _seal.Rotation = (_seal.Rotation + (float)delta * (Mathf.Tau / 56f)) % Mathf.Tau;

    private bool _scrim;
    private Color _line;
    internal void UseScrim(Color line)
    {
        _scrim = true;
        _line = line;
        _window.Hide();
        SyncMotion();
        QueueRedraw();
    }

    public override void _Draw()
    {
        float w = Size.X, h = Size.Y;
        if (w < 400 || h < 120) return;
        if (_scrim)
        {
            float left = w * .11f, right = w - left;
            var air = new Color(_line, 0);
            DrawPolygon([new(left,0),new(left+90,0),new(left+90,1),new(left,1)], [air,_line,_line,air]);
            DrawLine(new(left+90,.5f), new(right-90,.5f), _line, 1);
            DrawPolygon([new(right-90,0),new(right,0),new(right,1),new(right-90,1)], [_line,air,air,_line]);
            if (_named) DrawColoredPolygon([new(left,-32),new(left+198,-32),new(left+206,0),new(left,0)],
                new Color(_line.Darkened(.52f), .96f));
            return;
        }
        DrawElevation(w, h);
        DrawCloth(w, h);
        DrawScrollEnds(w, h);
        DrawFrame(w, h);
        if (_named) DrawPlaque();
    }

    private void DrawElevation(float w, float h)
    {
        var shadow = new Color(_night ? "#050912" : "#1C100B");
        for (int i = 1; i <= 9; i++)
        {
            float spread = i * 1.4f;
            float drop = i * 0.9f + 2f;
            float alpha = (10 - i) * (_night ? 0.0115f : 0.0085f);
            DrawRect(new Rect2(-spread, -spread * .35f + drop, w + spread * 2f, h + spread * 1.4f),
                new Color(shadow, alpha), false, 2.2f);
        }
    }

    private void DrawCloth(float w, float h)
    {
        var t = CurrentPaper;
        Color body = t.Paper;
        Color selvedge = new(t.Selvedge, .84f);
        Color sheen = new(t.Sheen, .92f);
        float[] x = [0, 72, w - 294, w];
        float[] y = [0, 30, h - 34, h];
        Color[,] dye =
        {
            { selvedge, sheen, sheen, selvedge },
            { selvedge, body, body, sheen },
            { sheen, body, body, selvedge },
            { selvedge, selvedge, sheen, selvedge }
        };
        for (int j = 0; j < 3; j++)
        for (int i = 0; i < 3; i++)
        {
            DrawPolygon(
                [new(x[i], y[j]), new(x[i + 1], y[j]), new(x[i + 1], y[j + 1]), new(x[i], y[j + 1])],
                [dye[j, i], dye[j, i + 1], dye[j + 1, i + 1], dye[j + 1, i]]);
        }

        DrawLine(new Vector2(12, 5), new Vector2(w - 12, 5), new Color(Light, _night ? .20f : .42f), 1.5f);
        DrawLine(new Vector2(12, h - 5), new Vector2(w - 12, h - 5),
            new Color(_night ? "#050B16" : "#8A6238", _night ? .42f : .22f), 1.5f);

        // Deterministic margin-only fibers & gold/silver flecks (center reading field remains spotless).
        var random = new System.Random(188 + (int)_locale * 17);
        Color foil = Foil, light = Light;
        for (int i = 0; i < 340; i++)
        {
            float length = random.Next(5, 36);
            float offset = random.Next(4, 22);
            var p = new Vector2(random.Next(14, (int)w - 52), i % 2 == 0 ? offset : h - offset);
            DrawLine(p, p + new Vector2(length, _night ? 0 : random.Next(-2, 3)),
                new Color(i % 3 == 0 ? foil : light, random.Next(4, 11) * .01f), 1f);
        }
        for (int i = 0; i < 42; i++)
        {
            float fx = random.Next(24, (int)w - 28);
            float fy = i % 2 == 0 ? random.Next(7, 20) : h - random.Next(7, 18);
            float r = random.Next(10, 22) * .1f;
            DrawCircle(new Vector2(fx, fy), r, new Color(i % 4 == 0 ? light : foil, random.Next(8, 18) * .01f));
        }

        DrawTapestry(w);
    }

    private void DrawTapestry(float w)
    {
        for (int i = 0; i < 6; i++)
        for (int j = 0; j < 5; j++)
        {
            var p = new Vector2(w - 38 - i * 40, 34 + j * 26);
            var thread = new Color(Foil, .13f - .017f * i);

            if (_locale == TouhouLocale.Bamboo || (_locale == TouhouLocale.Shrine && _night))
            {
                // Seigaiha moonlight waves
                for (int r = 6; r <= 18; r += 6)
                    DrawArc(p + new Vector2(0, 8), r, Mathf.Pi, Mathf.Tau, 20, thread, 1f, true);
            }
            else if (_locale == TouhouLocale.Scarlet || _locale == TouhouLocale.Underground)
            {
                // Gothic lancet / stained-glass trellis
                var a = new Vector2(18, 0);
                var b = new Vector2(0, 12);
                DrawPolyline([p - a, p - b, p + a, p + b, p - a], thread, 1.1f, true);
                DrawCircle(p, 3.2f, new Color(Lacquer, .12f - .015f * i));
            }
            else if (_locale == TouhouLocale.Forest)
            {
                // Constellation star lattice
                DrawLine(p - new Vector2(9, 0), p + new Vector2(9, 0), thread, 1f);
                DrawLine(p - new Vector2(0, 9), p + new Vector2(0, 9), thread, 1f);
                DrawCircle(p, 2.2f, new Color(Light, .18f - .022f * i));
            }
            else if (_locale == TouhouLocale.Netherworld)
            {
                // Drifting sakura petals
                float ang = (i * 0.6f + j * 0.9f);
                var dir = Vector2.Right.Rotated(ang) * 7f;
                var perp = Vector2.Up.Rotated(ang) * 3.5f;
                DrawColoredPolygon([p - dir, p + perp, p + dir, p - perp], new Color(Lacquer, .11f - .014f * i));
            }
            else if (_locale == TouhouLocale.Mountain)
            {
                // Wind chevron streams
                DrawPolyline([p + new Vector2(-14, 5), p + new Vector2(0, -5), p + new Vector2(14, 5)], thread, 1f, true);
            }
            else
            {
                // Hakurei Shrine day: woven diamond lattice
                var a = new Vector2(19, 0);
                var b = new Vector2(0, 11);
                DrawPolyline([p - a, p - b, p + a, p + b, p - a], thread, 1f, true);
                DrawLine(p - a, p + a, thread, 1f);
                DrawLine(p - b, p + b, thread, 1f);
            }
        }
    }

    private void DrawScrollEnds(float w, float h)
    {
        var t = CurrentPaper;
        foreach (float ex in new[] { -7f, w + 1f })
        {
            DrawRect(new Rect2(ex, 6, 6, h - 12), t.RodWood);
            DrawLine(new Vector2(ex + 2f, 10), new Vector2(ex + 2f, h - 10), new Color(Light, .34f), 1f);
            DrawRect(new Rect2(ex - 0.5f, 3, 7, 7), t.RodCap);
            DrawRect(new Rect2(ex - 0.5f, h - 10, 7, 7), t.RodCap);
        }
    }

    private void DrawFrame(float w, float h)
    {
        var metal = Foil;
        DrawRect(new Rect2(1, 1, w - 2, h - 2), metal, false, 1.8f);
        DrawRect(new Rect2(3.5f, 3.5f, w - 7, h - 7), new Color(Light, _night ? .54f : .72f), false, 1f);
        DrawRect(new Rect2(11, 11, w - 22, h - 22), new Color(metal, .48f), false, 1f);

        // Locale-specific corner architecture (distinct geometry per Touhou setting + Day/Night contrast).
        for (int i = 0; i < 4; i++)
        {
            bool right = i % 2 == 1, bottom = i >= 2;
            Vector2 At(float x, float y) => new(right ? w - x : x, bottom ? h - y : y);

            if (_locale == TouhouLocale.Scarlet)
            {
                // Gothic pointed corner arch & crimson jewel
                DrawPolyline([At(8, 66), At(8, 22), At(22, 8), At(112, 8)], metal, 1.8f, true);
                DrawPolyline([At(16, 48), At(16, 26), At(26, 16), At(72, 16)], new Color(metal, .8f), 1.2f, true);
                DrawColoredPolygon([At(15, 7), At(23, 15), At(15, 23), At(7, 15)], Lacquer);
                DrawCircle(At(15, 15), 2.5f, Light);
            }
            else if (_locale == TouhouLocale.Forest)
            {
                // Alchemical compass brackets & 4-point magic star
                DrawPolyline([At(8, 56), At(8, 8), At(108, 8)], metal, 1.6f, true);
                DrawLine(At(8, 28), At(28, 8), metal, 1.4f);
                DrawStar(this, At(20, 20), 8f, 3f, 4, Light, true);
                DrawCircle(At(42, 18), 2.2f, Lacquer);
            }
            else if (_locale == TouhouLocale.Bamboo)
            {
                // Slender bamboo-node corner joints
                DrawPolyline([At(8, 62), At(8, 12), At(12, 8), At(114, 8)], metal, 1.6f, true);
                DrawLine(At(5, 34), At(14, 34), Light, 1.6f);
                DrawLine(At(48, 5), At(48, 14), Light, 1.6f);
                DrawCircle(At(22, 22), 3.2f, Lacquer, true, -1, true);
            }
            else if (_locale == TouhouLocale.Netherworld)
            {
                // Folding-fan corner arc & spirit bead
                DrawPolyline([At(8, 58), At(8, 14), At(14, 8), At(106, 8)], metal, 1.5f, true);
                DrawLine(At(12, 12), At(34, 24), new Color(metal, .75f), 1.1f);
                DrawLine(At(12, 12), At(24, 34), new Color(metal, .75f), 1.1f);
                DrawCircle(At(22, 22), 3.4f, Lacquer, true, -1, true);
                DrawCircle(At(22, 22), 1.6f, Light);
            }
            else if (_locale == TouhouLocale.Shrine && _night)
            {
                // Imperishable Night: curved crescent-moon corner filigree & silver bead
                DrawPolyline([At(8, 60), At(8, 24), At(24, 8), At(116, 8)], metal, 1.7f, true);
                DrawPolyline([At(16, 44), At(16, 28), At(28, 16), At(78, 16)], new Color(Light, .72f), 1.1f, true);
                DrawCircle(At(18, 18), 5.2f, Light, true, -1, true);
                DrawCircle(At(20.5f, 16.5f), 4.4f, PaperColor, true, -1, true);
                DrawCircle(At(42, 22), 2.2f, Lacquer);
            }
            else
            {
                // Hakurei Shrine Day / Mountain / Underground: stepped East-Asian corner fret
                DrawPolyline(
                    [At(8, 60), At(8, 28), At(19, 28), At(19, 19), At(28, 19), At(28, 8), At(116, 8)],
                    metal, 1.7f, true);
                DrawPolyline([At(17, 44), At(17, 35), At(35, 17), At(76, 17)], new Color(metal, .85f), 1.2f, true);
                DrawColoredPolygon([At(13, 6), At(20, 13), At(13, 20), At(6, 13)], metal);
                DrawCircle(At(13, 13), 2.5f, Light);
                DrawCircle(At(38, 24), 2.2f, Lacquer);
                DrawLine(At(44, 24), At(68, 24), new Color(metal, .8f), 1f);
            }
        }

        // Hakurei Shrine Day signature: delicate hanging paper Shide (纸垂) beside upper right corner
        if (_locale == TouhouLocale.Shrine && !_night)
        {
            DrawShide(new Vector2(w - 30, 14), 1f);
            DrawShide(new Vector2(w - 52, 14), 0.78f);
        }

        // Left hanging seal: Wax seal (Scarlet), Moon seal (Night/Bamboo), or Carved Vermilion Hanko (Shrine)
        var stamp = new Vector2(41, h - 68);
        DrawLine(new Vector2(41, 38), stamp - new Vector2(0, 26), new Color(metal, .68f), 1.4f);
        DrawLine(new Vector2(37, 58), stamp - new Vector2(4, 46), new Color(Lacquer, .52f), 1.8f);
        var relief = new Color(PaperColor, .92f);
        if (_locale == TouhouLocale.Scarlet || _locale == TouhouLocale.Bamboo || (_locale == TouhouLocale.Shrine && _night))
        {
            DrawCircle(stamp, 18.5f, Lacquer, true, -1, true);
            DrawCircle(stamp, 15f, relief, false, 1.1f, true);
            DrawSpeakerEmblem(this, stamp, 10.5f, _emblem, relief, Lacquer);
        }
        else
        {
            DrawRect(new Rect2(stamp - new Vector2(16, 19), new Vector2(32, 38)), Lacquer);
            DrawRect(new Rect2(stamp - new Vector2(13, 16), new Vector2(26, 32)), relief, false, 1f);
            DrawSpeakerEmblem(this, stamp, 10.5f, _emblem, relief, Lacquer);
        }

        // Balanced upper center ornament (lunar phase in Night/Bamboo, diamond-blossom in Day)
        float mid = w * .54f, topRim = 19f;
        for (int side = -1; side <= 1; side += 2)
        {
            var moon = new Vector2(mid + side * 24, topRim);
            DrawCircle(moon, 4.2f, metal, true, -1, true);
            DrawCircle(moon + new Vector2(2.3f * side, -0.7f), 3.9f, PaperColor, true, -1, true);
            DrawCircle(new Vector2(mid + side * 44, topRim), 1.7f, metal);
            DrawLine(new Vector2(mid + side * 54, topRim), new Vector2(mid + side * 136, topRim),
                new Color(metal, .42f), 1f);
        }
        DrawCircle(new Vector2(mid, topRim), 4.8f, metal, true, -1, true);
        DrawCircle(new Vector2(mid, topRim), 7.5f, new Color(metal, .58f), false, 1f, true);

        // Whisper-quiet hairline separating the narrative passage from the bottom player input rail.
        float inputRuleY = h - 76;
        DrawLine(new Vector2(78, inputRuleY), new Vector2(w - 292, inputRuleY), new Color(metal, .26f), 1f);

        // Fine divider rule above the continue button pocket with centered diamond finial.
        float ruleY = h - 84;
        float ruleMid = w - 140;
        DrawLine(new Vector2(w - 264, ruleY), new Vector2(ruleMid - 10, ruleY), new Color(metal, .52f), 1f);
        DrawLine(new Vector2(ruleMid + 10, ruleY), new Vector2(w - 18, ruleY), new Color(metal, .52f), 1f);
        DrawColoredPolygon(
            [new(ruleMid, ruleY - 4), new(ruleMid + 5, ruleY), new(ruleMid, ruleY + 4), new(ruleMid - 5, ruleY)],
            new Color(Lacquer, .85f));
    }

    private void DrawShide(Vector2 top, float s)
    {
        Vector2[] zig =
        [
            top + new Vector2(-4 * s, 0), top + new Vector2(4 * s, 0),
            top + new Vector2(8 * s, 11 * s), top + new Vector2(2 * s, 11 * s),
            top + new Vector2(6 * s, 23 * s), top + new Vector2(-2 * s, 23 * s),
            top + new Vector2(-6 * s, 12 * s), top + new Vector2(0, 12 * s)
        ];
        DrawColoredPolygon(zig, new Color(Light, .75f));
        DrawPolyline([.. zig, zig[0]], new Color(Lacquer, .48f), 1f, true);
    }

    private void DrawPlaque()
    {
        var castShadow = new Color(_night ? "#050A14" : "#22100A");
        for (int i = 1; i <= 5; i++)
        {
            DrawPolygon(
                [new(44 - i, 6 + i * 1.4f), new(364 + i, 6 + i * 1.4f), new(360 + i, 10 + i * 1.8f), new(44 - i, 10 + i * 1.8f)],
                [new(castShadow, (6 - i) * .045f), new(castShadow, (6 - i) * .045f), new(castShadow, 0), new(castShadow, 0)]);
        }

        var t = CurrentPaper;
        Color lip = t.PlaqueLip, ink = t.PlaqueInk;
        DrawPolygon([new(44, -46), new(346, -46), new(364, 8), new(44, 8)], [lip, ink, ink, lip]);
        DrawPolyline([new(45, 7), new(45, -45), new(345, -45), new(363, 7), new(45, 7)], Light, 1.6f, true);
        DrawPolyline([new(50, -40), new(340, -40), new(354, 2), new(50, 2)], new Color(Light, .48f), 1f, true);
        DrawLine(new Vector2(50, -41), new Vector2(50, 3), Lacquer, 3.2f);
        DrawLine(new Vector2(110, -33), new Vector2(110, -5), new Color(Light, .52f), 1f);

        // Character-specific emblem medallion on the speaker plaque!
        var origin = new Vector2(81, -19);
        DrawCircle(origin, 18.5f, Light, false, 1.4f, true);
        DrawCircle(origin, 15.5f, new Color(ink, .72f), true, -1, true);
        DrawSpeakerEmblem(this, origin, 13.5f, _emblem, Light, lip);
    }

    private static void DrawSpeakerEmblem(CanvasItem c, Vector2 o, float r, TouhouEmblem emblem, Color fg, Color bg)
    {
        switch (emblem)
        {
            case TouhouEmblem.YinYang:
                // Hakurei Yin-Yang orb
                c.DrawCircle(o, r, fg, false, 1.4f, true);
                var fish = new Vector2[32];
                for (int i = 0; i < 16; i++) fish[i] = o + Vector2.Up.Rotated(Mathf.Pi * i / 16) * r;
                for (int i = 0; i < 8; i++)
                {
                    var arc = Vector2.Down.Rotated(Mathf.Pi * i / 8) * (r * .5f);
                    fish[16 + i] = o + Vector2.Down * (r * .5f) + arc;
                    fish[24 + i] = o + Vector2.Up * (r * .5f) + new Vector2(-arc.X, arc.Y);
                }
                c.DrawColoredPolygon(fish, fg);
                c.DrawCircle(o + Vector2.Down * (r * .5f), r * .17f, bg, true, -1, true);
                c.DrawCircle(o + Vector2.Up * (r * .5f), r * .17f, fg, true, -1, true);
                break;

            case TouhouEmblem.Hakkero:
                // Marisa 8-point Mini-Hakkero star
                DrawStar(c, o, r, r * .44f, 8, fg, true);
                c.DrawCircle(o, r * .25f, bg, true, -1, true);
                break;

            case TouhouEmblem.ScarletWing:
                // Remilia / Flandre scarlet crystal diamond + wing arcs
                c.DrawColoredPolygon([o + new Vector2(0, -r), o + new Vector2(r * .55f, 0), o + new Vector2(0, r), o + new Vector2(-r * .55f, 0)], fg);
                c.DrawPolyline([o + new Vector2(-r, -r * .3f), o + new Vector2(-r * .5f, 0), o + new Vector2(-r * .85f, r * .4f)], fg, 1.6f, true);
                c.DrawPolyline([o + new Vector2(r, -r * .3f), o + new Vector2(r * .5f, 0), o + new Vector2(r * .85f, r * .4f)], fg, 1.6f, true);
                break;

            case TouhouEmblem.PocketWatch:
                // Sakuya silver pocket watch dial & hands
                c.DrawCircle(o, r, fg, false, 1.4f, true);
                c.DrawLine(o, o + new Vector2(0, -r * .7f), fg, 1.8f, true);
                c.DrawLine(o, o + new Vector2(r * .55f, r * .25f), fg, 1.5f, true);
                c.DrawCircle(o, 2.2f, fg);
                break;

            case TouhouEmblem.SevenElements:
                // Patchouli crescent + orbiting 7 dots
                c.DrawCircle(o, r * .62f, fg, true, -1, true);
                c.DrawCircle(o + new Vector2(r * .28f, -r * .12f), r * .54f, bg, true, -1, true);
                for (int i = 0; i < 7; i++)
                    c.DrawCircle(o + Vector2.Up.Rotated(i * Mathf.Tau / 7) * (r * .92f), 1.6f, fg);
                break;

            case TouhouEmblem.GhostFan:
                // Youmu / Yuyuko folding fan silhouette
                var fan = new Vector2[9];
                fan[0] = o + new Vector2(0, r * .65f);
                for (int i = 0; i < 8; i++)
                {
                    float a = -Mathf.Pi * .85f + i * (Mathf.Pi * .70f / 7f);
                    fan[1 + i] = fan[0] + new Vector2(Mathf.Cos(a), Mathf.Sin(a)) * (r * 1.25f);
                }
                c.DrawColoredPolygon(fan, fg);
                break;

            case TouhouEmblem.LunarRabbit:
                // Eientei full moon with crescent cut
                c.DrawCircle(o, r * .88f, fg, true, -1, true);
                c.DrawCircle(o + new Vector2(r * .36f, -r * .15f), r * .72f, bg, true, -1, true);
                break;

            case TouhouEmblem.WindStar:
                // Sanae 5-point wind star
                DrawStar(c, o, r, r * .42f, 5, fg, true);
                break;

            default:
                Blossom(c, o, r, fg, true);
                c.DrawCircle(o, r * .2f, bg);
                break;
        }
    }

    private static void DrawStar(CanvasItem c, Vector2 o, float outerR, float innerR, int points, Color color, bool solid)
    {
        var pts = new Vector2[points * 2];
        for (int i = 0; i < points * 2; i++)
        {
            float rad = i % 2 == 0 ? outerR : innerR;
            pts[i] = o + Vector2.Up.Rotated(i * Mathf.Pi / points) * rad;
        }
        if (solid) c.DrawColoredPolygon(pts, color);
        else c.DrawPolyline([.. pts, pts[0]], color, 1.5f, true);
    }

    private static void Blossom(CanvasItem canvas, Vector2 center, float radius, Color color, bool solid)
    {
        for (int i = 0; i < 6; i++)
        {
            float angle = i * Mathf.Tau / 6;
            Vector2 Petal(float x, float y) => center + new Vector2(x, y).Rotated(angle) * radius;
            Vector2[] points =
            [
                Petal(0, -.2f), Petal(-.22f, -.56f), Petal(-.22f, -.82f),
                Petal(-.11f, -1), Petal(0, -.90f), Petal(.11f, -1),
                Petal(.22f, -.82f), Petal(.22f, -.56f)
            ];
            canvas.DrawColoredPolygon(points, solid ? color : new Color(color, .045f));
            if (solid) continue;
            canvas.DrawPolyline(points, color, 1.7f, true);
            canvas.DrawLine(points[^1], points[0], color, 1.7f, true);
            canvas.DrawLine(Petal(0, -.35f), Petal(0, -.76f), color, 1.2f, true);
            canvas.DrawCircle(Petal(0, -.76f), 2.8f, color);
        }
    }

    private void DrawSeal()
    {
        // Rotated as one retained CanvasItem; geometry transforms dramatically per Touhou locale & Night mode!
        Color line = new(Foil, .29f), pigment = new(Lacquer, .21f);
        var zero = Vector2.Zero;
        _seal.DrawCircle(zero, 148, line, false, 1.5f, true);
        _seal.DrawCircle(zero, 131, line, false, 1.9f, true);

        for (int i = 0; i < 60; i++)
        {
            var axis = Vector2.Up.Rotated(i * Mathf.Tau / 60);
            _seal.DrawLine(axis * 136, axis * (i % 5 == 0 ? 148 : 141), line, 1.8f, true);
            if (i % 5 == 0) _seal.DrawCircle(axis * 124, 2.7f, pigment);
        }

        if (_locale == TouhouLocale.Scarlet)
        {
            // Scarlet Devil Mansion: Ornate clockface spokes + rose cross
            for (int i = 0; i < 12; i++)
            {
                var axis = Vector2.Up.Rotated(i * Mathf.Tau / 12);
                _seal.DrawLine(axis * 52, axis * 120, line, i % 3 == 0 ? 2.2f : 1.1f, true);
            }
            DrawStar(_seal, zero, 118, 54, 8, pigment, false);
            _seal.DrawLine(zero, new Vector2(0, -96), pigment, 3.2f, true);
            _seal.DrawLine(zero, new Vector2(62, 26), pigment, 2.6f, true);
            _seal.DrawCircle(zero, 12, pigment, true, -1, true);
        }
        else if (_locale == TouhouLocale.Forest)
        {
            // Forest of Magic: Mini-Hakkero octagram magic circle
            for (int i = 0; i < 2; i++)
            {
                var a = Vector2.Up.Rotated(i * Mathf.Pi / 4) * 126;
                var b = a.Rotated(Mathf.Pi / 2);
                _seal.DrawPolyline([a, b, -a, -b, a], pigment, 1.8f, true);
            }
            DrawStar(_seal, zero, 114, 48, 8, line, false);
            _seal.DrawCircle(zero, 44, pigment, false, 2f, true);
            DrawStar(_seal, zero, 36, 16, 8, pigment, true);
        }
        else if (_locale == TouhouLocale.Bamboo || (_locale == TouhouLocale.Shrine && _night))
        {
            // Imperishable Night / Eientei: Lunar astrolabe with orbiting moon phases
            _seal.DrawCircle(zero, 96, line, false, 1.3f, true);
            for (int i = 0; i < 8; i++)
            {
                var pos = Vector2.Up.Rotated(i * Mathf.Tau / 8) * 96;
                _seal.DrawCircle(pos, 10, pigment, true, -1, true);
                if (i % 2 == 1) _seal.DrawCircle(pos + new Vector2(4, -2), 8.5f, new Color(PaperColor, .9f), true, -1, true);
            }
            DrawStar(_seal, zero, 84, 34, 8, line, false);
            _seal.DrawCircle(zero, 34, pigment, true, -1, true);
            _seal.DrawCircle(new Vector2(11, -5), 27, new Color(PaperColor, .9f), true, -1, true);
        }
        else if (_locale == TouhouLocale.Netherworld)
        {
            // Hakugyokurou: Twin-soul sakura fan mandala
            Blossom(_seal, zero, 116, pigment, false);
            for (int i = 0; i < 6; i++)
            {
                var a = Vector2.Up.Rotated(i * Mathf.Tau / 6 + Mathf.Pi / 6);
                _seal.DrawCircle(a * 78, 9, pigment, true, -1, true);
                _seal.DrawLine(a * 38, a * 116, line, 1.2f, true);
            }
            _seal.DrawCircle(zero, 34, line, false, 1.8f, true);
        }
        else if (_locale == TouhouLocale.Mountain)
        {
            // Moriya Shrine: 5-point wind star & four-blade windwheel
            DrawStar(_seal, zero, 122, 50, 5, pigment, false);
            _seal.DrawCircle(zero, 50, line, false, 1.6f, true);
            DrawStar(_seal, zero, 36, 14, 5, pigment, true);
        }
        else if (_locale == TouhouLocale.Underground)
        {
            // Chireiden: Stained-glass rose window + geometric heart-eye
            for (int i = 0; i < 12; i++)
            {
                var a = Vector2.Up.Rotated(i * Mathf.Tau / 12);
                _seal.DrawLine(a * 36, a * 130, line, 1.4f, true);
            }
            DrawStar(_seal, zero, 120, 74, 12, pigment, false);
            _seal.DrawCircle(zero, 36, pigment, false, 2.2f, true);
            _seal.DrawCircle(zero, 16, pigment, true, -1, true);
        }
        else
        {
            // Hakurei Shrine Day: Classic Yin-Yang orb + 6-petal sakura + octagonal barrier frame
            for (int i = 0; i < 2; i++)
            {
                var a = Vector2.Up.Rotated(i * Mathf.Pi / 4) * 130;
                var b = a.Rotated(Mathf.Pi / 2);
                _seal.DrawPolyline([a, b, -a, -b, a], line, 1.15f, true);
            }
            Blossom(_seal, zero, 110, pigment, false);
            _seal.DrawCircle(zero, 38, line, false, 1.4f, true);
            _seal.DrawCircle(zero, 32, pigment, false, 1.9f, true);
            var fish = new Vector2[64];
            for (int i = 0; i < 32; i++) fish[i] = Vector2.Up.Rotated(Mathf.Pi * i / 32) * 31;
            for (int i = 0; i < 16; i++)
            {
                var arc = Vector2.Down.Rotated(Mathf.Pi * i / 16) * 15.5f;
                fish[32 + i] = Vector2.Down * 15.5f + arc;
                fish[48 + i] = Vector2.Up * 15.5f + new Vector2(-arc.X, arc.Y);
            }
            _seal.DrawColoredPolygon(fish, pigment);
            _seal.DrawCircle(Vector2.Down * 15.5f, 4.8f, new Color(PaperColor, .85f), true, -1, true);
            _seal.DrawCircle(Vector2.Up * 15.5f, 4.8f, pigment, true, -1, true);
        }
    }
}