#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private sealed partial class ScrollView : Control
    {
        internal ScrollPaper Paper = null!;
        internal RichTextLabel Passage = null!;
        internal Label Speaker = null!;
        internal TextureRect Lead = null!;
        private TextureRect _sky = null!, _listener = null!;
        private Control _atmosphere = null!;
        private Panel _locPanel = null!, _topPanel = null!, _left = null!, _right = null!;
        private Control _locDeco = null!, _topDeco = null!, _leftDeco = null!, _rightDeco = null!;
        private Button _leftTab = null!, _rightTab = null!;
        private Label _locNameLabel = null!, _locTagLabel = null!;

        private readonly List<ColorRect> _rules = [];
        private readonly List<Label> _inkLabels = [];
        private readonly List<Label> _accentLabels = [];
        private readonly List<Label> _mutedLabels = [];
        private ColorRect _locBar = null!;

        private readonly SystemFont _song = new()
        {
            FontNames = ["Noto Serif SC", "Source Han Serif SC", "STZhongsong", "Songti SC", "SimSun"],
            FontWeight = 500
        };
        private readonly SystemFont _roman = new()
        {
            FontNames = ["Georgia", "Palatino Linotype", "Times New Roman"],
            FontWeight = 500
        };

        private TouhouLocale _locale = TouhouLocale.Shrine;
        private TouhouEmblem _emblem = TouhouEmblem.YinYang;
        private bool _night, _still;
        private int _type = 22;
        private float _alpha = 1f;

        private readonly record struct Palette(
            Color ChromeBg, Color ChromeBorder, Color ChromeInner, Color ChromeShadow,
            Color AccentBar, Color Rule, Color TrackBg,
            Color Ink, Color Muted, Color AccentText, Color ActiveText,
            Color PrimaryBtnBg, Color PrimaryBtnBorder, Color SecondaryBtnBg, Color SecondaryBtnBorder,
            Color HoverBg, Color PressedBg, Color FocusBorder,
            Color ActiveSealBg, Color TabBg, Color TabBorder,
            Color PassageInk, Color SpeakerInk, Color NextInk, Color NextHoverBg,
            Color InputBg, Color InputBorder, Color InputPlaceholder,
            Color SkyTint, Color ListenerTint, Color LeadTint);

        private static Palette ResolvePalette(TouhouLocale locale, bool night) => (locale, night) switch
        {
            (TouhouLocale.Scarlet, false) => new(
                new("#F5E7E0EB"), new("#B68248B8"), new("#FFF3E888"), new("#280D123E"),
                new("#8E1E2B"), new("#B5844C66"), new("#E6D0C6B8"),
                new("#2E1216"), new("#6C484C"), new("#8E1E2B"), new("#FFF5EE"),
                new("#EED8CECC"), new("#B8844A88"), new("#F5E7E066"), new("#B5844C58"),
                new("#8E1E2B22"), new("#8E1E2B44"), new("#8E1E2B"),
                new("#8A1C29EB"), new("#F3E2DAEB"), new("#B68248C8"),
                new("#2E1216"), new("#FFF4EC"), new("#8A1C29"), new("#8E1E2B1E"),
                new("#E8D3C97A"), new("#B6824852"), new("#7D585C9E"),
                new("#FFF3EE"), new("#E6D5D4"), new("#FFFFFF")),
            (TouhouLocale.Scarlet, true) => new(
                new("#200D17EB"), new("#D9A86C9E"), new("#FFE6C233"), new("#09030764"),
                new("#C83E4D"), new("#D9A86C52"), new("#13070EC8"),
                new("#FCEEEF"), new("#CFAAB2"), new("#FFD7A8"), new("#FFF8F2"),
                new("#311523D9"), new("#D9A86C78"), new("#230E1966"), new("#B888564C"),
                new("#C83E4D38"), new("#8E1E2B88"), new("#FFD7A8"),
                new("#8C1E2FEB"), new("#240F1AEB"), new("#D9A86CBA"),
                new("#FCEEEF"), new("#FFF6F0"), new("#FFD7A8"), new("#C83E4D28"),
                new("#16081088"), new("#D9A86C44"), new("#C29CA4A0"),
                new("#B8A2BE"), new("#AE96AE"), new("#F7E8F0")),

            (TouhouLocale.Bamboo, false) => new(
                new("#EEF3E9EB"), new("#6E8F72B8"), new("#F8FCF588"), new("#10201838"),
                new("#3B6E5C"), new("#6E8F7266"), new("#DCE6D6B8"),
                new("#1B2922"), new("#4E6659"), new("#2E5D4E"), new("#F5FCF6"),
                new("#E0ECDBCC"), new("#6E8F7288"), new("#EEF3E966"), new("#6E8F7258"),
                new("#3B6E5C22"), new("#3B6E5C42"), new("#2E5D4E"),
                new("#346353EB"), new("#E9F0E3EB"), new("#6E8F72C8"),
                new("#1B2922"), new("#F4FCF7"), new("#2C5B4C"), new("#3B6E5C1F"),
                new("#DFEADB7A"), new("#6E8F7252"), new("#5B74669E"),
                new("#F7FCF5"), new("#DDE5DF"), new("#FFFFFF")),
            (TouhouLocale.Bamboo, true) => new(
                new("#0D1E28EB"), new("#9AD2DA9E"), new("#E3FAFF33"), new("#040B105C"),
                new("#7EC6D6"), new("#9AD2DA52"), new("#07131BC8"),
                new("#EBF7F8"), new("#9AC0C8"), new("#C9F3FA"), new("#F2FCFD"),
                new("#15303FD9"), new("#8CC2CC78"), new("#0F222E66"), new("#77AAB64C"),
                new("#6FB6C736"), new("#2B5C6E88"), new("#C9F3FA"),
                new("#24576BEB"), new("#0E212CEB"), new("#9AD2DABA"),
                new("#EBF7F8"), new("#F0FCFD"), new("#C9F3FA"), new("#7EC6D626"),
                new("#09161F88"), new("#9AD2DA44"), new("#8EB5BFA0"),
                new("#A8C8D8"), new("#9CB8C8"), new("#E8F8FC")),

            (TouhouLocale.Netherworld, false) => new(
                new("#F3ECF4EB"), new("#9A75A8B8"), new("#FBF6FC88"), new("#1E122638"),
                new("#A84E7E"), new("#9A75A866"), new("#E4D8E8B8"),
                new("#271C2E"), new("#614E6E"), new("#873C6A"), new("#FFF5FA"),
                new("#EAE0EECC"), new("#9A75A888"), new("#F3ECF466"), new("#9A75A858"),
                new("#A84E7E22"), new("#A84E7E42"), new("#873C6A"),
                new("#8E3F6DEB"), new("#EFE6F2EB"), new("#9A75A8C8"),
                new("#271C2E"), new("#FDF5FA"), new("#823865"), new("#A84E7E1F"),
                new("#E6DAE97A"), new("#9A75A852"), new("#735E809E"),
                new("#FCF5FC"), new("#E4DCE8"), new("#FFFFFF")),
            (TouhouLocale.Netherworld, true) => new(
                new("#19152BEB"), new("#C9B2E69E"), new("#F2E6FF33"), new("#0806125C"),
                new("#D88BB3"), new("#C9B2E652"), new("#100D1EC8"),
                new("#F3ECFF"), new("#B4A4CC"), new("#F4C6DF"), new("#FBF6FF"),
                new("#262040D9"), new("#BA9FD978"), new("#1D183366"), new("#9D85BE4C"),
                new("#C99AD436"), new("#563A7388"), new("#F4C6DF"),
                new("#5B356EEB"), new("#1C1730EB"), new("#C9B2E6BA"),
                new("#F3ECFF"), new("#FAF4FF"), new("#F4C6DF"), new("#D88BB326"),
                new("#120F2288"), new("#C9B2E644"), new("#A796C2A0"),
                new("#B8B2D8"), new("#A8A2C6"), new("#F2ECFF")),

            (TouhouLocale.Forest, false) => new(
                new("#F2EEE0EB"), new("#A6873BB8"), new("#FCF9EE88"), new("#1A1C1038"),
                new("#3E6B48"), new("#A6873B66"), new("#E2DCC6B8"),
                new("#222418"), new("#5C5B46"), new("#365E3F"), new("#FFFBE8"),
                new("#E8E1CCCD"), new("#A6873B88"), new("#F2EEE066"), new("#A6873B58"),
                new("#3E6B4822"), new("#3E6B4842"), new("#365E3F"),
                new("#386141EB"), new("#EEE9D8EB"), new("#A6873BC8"),
                new("#222418"), new("#FFFBE8"), new("#32583B"), new("#3E6B481F"),
                new("#E5DEC87A"), new("#A6873B52"), new("#6E6C549E"),
                new("#FCF9EE"), new("#E2E0D6"), new("#FFFFFF")),
            (TouhouLocale.Forest, true) => new(
                new("#111F1DEB"), new("#D9BE6C9E"), new("#FFF0BC33"), new("#050B0A5C"),
                new("#D9BE6C"), new("#D9BE6C52"), new("#0A1413C8"),
                new("#EEF8F0"), new("#9EC0AE"), new("#FFE699"), new("#FFFDF2"),
                new("#1B312DD9"), new("#C9AE5E78"), new("#14252266"), new("#A8904C4C"),
                new("#D9BE6C34"), new("#3B634E88"), new("#FFE699"),
                new("#2D5944EB"), new("#132320EB"), new("#D9BE6CBA"),
                new("#EEF8F0"), new("#FFFBEF"), new("#FFE699"), new("#D9BE6C24"),
                new("#0C171588"), new("#D9BE6C44"), new("#90B09FA0"),
                new("#A8C4BC"), new("#9AB4AC"), new("#EEF8F2")),

            (TouhouLocale.Mountain, false) => new(
                new("#ECF2ECEB"), new("#628B72B8"), new("#F7FBF788"), new("#0E1F1638"),
                new("#2F7A5A"), new("#628B7266"), new("#D8E6DCB8"),
                new("#192820"), new("#4B6658"), new("#266B4E"), new("#F4FCF7"),
                new("#DDEBE1CC"), new("#628B7288"), new("#ECF2EC66"), new("#628B7258"),
                new("#2F7A5A22"), new("#2F7A5A42"), new("#266B4E"),
                new("#2A6E51EB"), new("#E6EFE8EB"), new("#628B72C8"),
                new("#192820"), new("#F3FCF6"), new("#24664A"), new("#2F7A5A1F"),
                new("#DCE9E07A"), new("#628B7252"), new("#5773649E"),
                new("#F5FCF7"), new("#DCE5DF"), new("#FFFFFF")),
            (TouhouLocale.Mountain, true) => new(
                new("#0E2020EB"), new("#90D1BE9E"), new("#DDFCF233"), new("#040C0C5C"),
                new("#5DBFA2"), new("#90D1BE52"), new("#081414C8"),
                new("#E9F8F2"), new("#94BFA8"), new("#B8F5E0"), new("#F2FCF8"),
                new("#163332D9"), new("#80BFA978"), new("#10252566"), new("#6BA3904C"),
                new("#5DBFA236"), new("#265E5288"), new("#B8F5E0"),
                new("#215C4EEB"), new("#102424EB"), new("#90D1BEBA"),
                new("#E9F8F2"), new("#F0FCF7"), new("#B8F5E0"), new("#5DBFA226"),
                new("#0A171788"), new("#90D1BE44"), new("#86B09FA0"),
                new("#A6C8C4"), new("#98B8B4"), new("#E8FAF5")),

            (TouhouLocale.Underground, false) => new(
                new("#F3E8E2EB"), new("#B5744AB8"), new("#FCF3EE88"), new("#26100E38"),
                new("#A83832"), new("#B5744A66"), new("#E4D2C8B8"),
                new("#2D1614"), new("#6B4C46"), new("#982E29"), new("#FFF5EE"),
                new("#ECD9CECC"), new("#B5744A88"), new("#F3E8E266"), new("#B5744A58"),
                new("#A8383222"), new("#A8383242"), new("#982E29"),
                new("#99302BEB"), new("#F0E2DAEB"), new("#B5744AC8"),
                new("#2D1614"), new("#FFF4EC"), new("#942C27"), new("#A838321F"),
                new("#E6D4CA7A"), new("#B5744A52"), new("#7A5A549E"),
                new("#FFF5F0"), new("#E5D8D5"), new("#FFFFFF")),
            (TouhouLocale.Underground, true) => new(
                new("#1F111AEB"), new("#E09C729E"), new("#FFE2CC33"), new("#0A04085C"),
                new("#D95B66"), new("#E09C7252"), new("#130910C8"),
                new("#FDEEE8"), new("#CCA49E"), new("#FFCCA8"), new("#FFF7F2"),
                new("#311B29D9"), new("#CF8E6778"), new("#24131E66"), new("#B076554C"),
                new("#D95B6636"), new("#80283588"), new("#FFCCA8"),
                new("#852836EB"), new("#22121CEB"), new("#E09C72BA"),
                new("#FDEEE8"), new("#FFF5F0"), new("#FFCCA8"), new("#D95B6626"),
                new("#160B1288"), new("#E09C7244"), new("#BF9690A0"),
                new("#C2A6B6"), new("#B298A6"), new("#FAECF0")),

            // Default: Hakurei Shrine (Day: warm sunlit vermilion silk | Night: Imperishable Night moon-indigo)
            (_, false) => new(
                new("#F6ECD8EB"), new("#B68240B8"), new("#FFF7E488"), new("#23120B38"),
                new("#A62E24"), new("#B8894B66"), new("#E7D6B8B8"),
                new("#2B1B14"), new("#664E3E"), new("#8E2B20"), new("#FFF7E8"),
                new("#EFE0C4CC"), new("#BA894B88"), new("#F6ECD866"), new("#B8894B58"),
                new("#A62E2424"), new("#A62E2444"), new("#A62E24"),
                new("#9B2F26EB"), new("#F4E7CEEB"), new("#B68240C8"),
                new("#2B1B14"), new("#FFF6E6"), new("#8A2B20"), new("#A62E241F"),
                new("#E9DAC07A"), new("#B6824052"), new("#7A614F9E"),
                new("#FFF8F0"), new("#E8DFDC"), new("#FFFFFF")),
            (_, true) => new(
                new("#101E34EB"), new("#9EC5E39E"), new("#E3F5FF33"), new("#0409125C"),
                new("#8CC0E3"), new("#9EC5E352"), new("#091324C8"),
                new("#EFF5FF"), new("#A4BDD8"), new("#CBE7FF"), new("#F4F9FF"),
                new("#182C48D9"), new("#8BB5D678"), new("#12223866"), new("#7DA6C84C"),
                new("#6FA6D436"), new("#345B8488"), new("#CBE7FF"),
                new("#2B507AEB"), new("#101F36EB"), new("#9EC5E3BA"),
                new("#EFF5FF"), new("#F2F8FF"), new("#CBE7FF"), new("#8AC2E826"),
                new("#0B162888"), new("#9EC5E344"), new("#95B1CFA0"),
                new("#B4C6E6"), new("#A6B5D2"), new("#EBF2FF"))
        };

        private Palette CurrentLook => ResolvePalette(_locale, _night);
        private Color ScaleAlpha(Color c) => new(c.R, c.G, c.B, c.A * _alpha);

        private static T At<T>(Control parent, T child, float x, float y, float w, float h) where T : Control
        {
            parent.AddChild(child);
            child.Position = new Vector2(x, y);
            child.Size = new Vector2(w, h);
            return child;
        }

        private Panel CreateChrome(Control parent, float x, float y, float w, float h, out Control deco, bool cornerTicks = true)
        {
            var panel = At(parent, new Panel { MouseFilter = MouseFilterEnum.Stop }, x, y, w, h);
            deco = At(panel, new Control { MouseFilter = MouseFilterEnum.Ignore, FocusMode = FocusModeEnum.None }, 0, 0, w, h);
            var canvas = deco;
            deco.Draw += () => DrawChromeDeco(canvas, cornerTicks);
            return panel;
        }

        private void DrawChromeDeco(Control canvas, bool cornerTicks)
        {
            var p = CurrentLook;
            float w = canvas.Size.X, h = canvas.Size.Y;
            canvas.DrawRect(new Rect2(3, 3, w - 6, h - 6), ScaleAlpha(p.ChromeInner), false, 1f);
            if (!cornerTicks) return;

            var tick = new Color(p.ChromeBorder, .88f * _alpha);
            var gem = new Color(p.AccentBar, .90f * _alpha);
            float t = 10f;

            if (_locale == TouhouLocale.Scarlet)
            {
                // Gothic beveled diamond corners
                canvas.DrawLine(new(6, 6 + t), new(6 + t, 6), tick, 1.4f);
                canvas.DrawLine(new(w - 6 - t, 6), new(w - 6, 6 + t), tick, 1.4f);
                canvas.DrawLine(new(6, h - 6 - t), new(6 + t, h - 6), tick, 1.4f);
                canvas.DrawLine(new(w - 6 - t, h - 6), new(w - 6, h - 6 - t), tick, 1.4f);
                canvas.DrawCircle(new(9, 9), 2.2f, gem);
                canvas.DrawCircle(new(w - 9, 9), 2.2f, gem);
            }
            else if (_locale == TouhouLocale.Forest)
            {
                // Arcane star corner pips
                foreach (var pt in new Vector2[] { new(10, 10), new(w - 10, 10), new(10, h - 10), new(w - 10, h - 10) })
                {
                    canvas.DrawLine(pt - new Vector2(4, 0), pt + new Vector2(4, 0), gem, 1.2f);
                    canvas.DrawLine(pt - new Vector2(0, 4), pt + new Vector2(0, 4), gem, 1.2f);
                }
            }
            else if (_locale == TouhouLocale.Shrine && _night)
            {
                // Imperishable Night silver lunar ticks
                canvas.DrawPolyline([new(6, 6 + t), new(6, 6), new(6 + t, 6)], tick, 1.2f, true);
                canvas.DrawPolyline([new(w - 6 - t, 6), new(w - 6, 6), new(w - 6, 6 + t)], tick, 1.2f, true);
                canvas.DrawCircle(new(11, 11), 2.4f, gem);
                canvas.DrawCircle(new(w - 11, 11), 2.4f, gem);
            }
            else
            {
                // East-Asian scroll corner brackets
                canvas.DrawPolyline([new(6, 6 + t), new(6, 6), new(6 + t, 6)], tick, 1.2f, true);
                canvas.DrawPolyline([new(w - 6 - t, 6), new(w - 6, 6), new(w - 6, 6 + t)], tick, 1.2f, true);
                canvas.DrawPolyline([new(6, h - 6 - t), new(6, h - 6), new(6 + t, h - 6)], tick, 1.2f, true);
                canvas.DrawPolyline([new(w - 6 - t, h - 6), new(w - 6, h - 6), new(w - 6, h - 6 - t)], tick, 1.2f, true);
            }
        }

        private void DrawStageAtmosphere()
        {
            // Subtle edge-only optical grounding; upper center sky stays completely open and luminous.
            var haze = _night ? new Color("#071122") : new Color("#26150E");
            for (int i = 0; i < 18; i++)
            {
                float t = i / 18f;
                float y = 690 + i * 22f;
                float a = t * t * (_night ? .34f : .16f);
                _atmosphere.DrawRect(new Rect2(0, y, 1920, 23), new Color(haze, a));
            }
            for (int i = 0; i < 6; i++)
            {
                float a = (6 - i) * (_night ? .022f : .010f);
                _atmosphere.DrawRect(new Rect2(0, 0, 440 - i * 28, 122 - i * 8), new Color(haze, a));
                _atmosphere.DrawRect(new Rect2(1310 + i * 28, 0, 610 - i * 28, 108 - i * 8), new Color(haze, a));
            }
        }

        private ColorRect AddRule(Control parent, float x, float y, float w, float h = 1f)
        {
            var r = At(parent, new ColorRect { MouseFilter = MouseFilterEnum.Ignore }, x, y, w, h);
            _rules.Add(r);
            return r;
        }

        private Label AddLabel(Control parent, string text, float x, float y, float w, float h, int size,
            List<Label> group, bool latin = false, HorizontalAlignment align = HorizontalAlignment.Left)
        {
            var l = At(parent, new Label
            {
                Text = text,
                MouseFilter = MouseFilterEnum.Ignore,
                HorizontalAlignment = align,
                VerticalAlignment = VerticalAlignment.Center,
                ClipText = true,
                TextOverrunBehavior = TextServer.OverrunBehavior.TrimEllipsis
            }, x, y, w, h);
            l.AddThemeFontOverride("font", latin ? _roman : _song);
            l.AddThemeFontSizeOverride("font_size", Math.Max(15, size - 2));
            group.Add(l);
            return l;
        }

        private Button AddButton(Control parent, string label, float x, float y, float w, float h,
            Action action, int size = 20, HorizontalAlignment align = HorizontalAlignment.Center, string? tooltip = null)
        {
            var b = At(parent, new Button
            {
                Text = label,
                Alignment = align,
                MouseDefaultCursorShape = CursorShape.PointingHand,
                TooltipText = tooltip ?? ""
            }, x, y, w, h);
            b.AddThemeFontOverride("font", _song);
            b.AddThemeFontSizeOverride("font_size", Math.Max(15, size - 2));
            b.Pressed += action;
            return b;
        }

        private static StyleBoxFlat Box(Color bg, Color? border = null, int borderWidth = 0,
            int radius = 3, int padX = 10, int padY = 4, Color? shadow = null, int shadowSize = 0)
        {
            var s = Surface(bg, padX, padY);
            s.SetCornerRadiusAll(radius);
            if (border.HasValue && borderWidth > 0)
            {
                s.SetBorderWidthAll(borderWidth);
                s.BorderColor = border.Value;
            }
            if (shadow.HasValue && shadowSize > 0)
            {
                s.ShadowColor = shadow.Value;
                s.ShadowSize = shadowSize;
                s.ShadowOffset = new Vector2(0, 2);
            }
            return s;
        }
        private void ChangeSize(int change)
        {
            _type = Math.Clamp(_type + change, 16, 42);
            Refresh();
        }

        private void ApplyStageLight()
        {
            var p = CurrentLook;
            _sky.Modulate = p.SkyTint;
            _listener.Modulate = p.ListenerTint;
            Lead.Modulate = p.LeadTint;
        }

        private void SetLight(bool night)
        {
            _night = night;
            ApplyStageLight();
            Refresh();
        }

        private void StyleButton(Button b, Color bg, Color? border, Color textColor, Color hoverText,
            int borderWidth = 1, int radius = 3, bool underlineReset = false)
        {
            var p = CurrentLook;
            var normal = Box(bg, border, borderWidth, radius, padX: 8, padY: 4);
            if (underlineReset)
            {
                normal.BorderWidthBottom = 2;
                normal.BorderColor = p.AccentBar;
            }
            var hover = Box(p.HoverBg, p.FocusBorder, 1, radius, padX: 8, padY: 4);
            var pressed = Box(p.PressedBg, p.FocusBorder, 1, radius, padX: 8, padY: 4);
            var focus = Box(Colors.Transparent, p.FocusBorder, 2, radius, padX: 8, padY: 4);

            b.AddThemeStyleboxOverride("normal", normal);
            b.AddThemeStyleboxOverride("disabled", Box(p.InputBg, p.InputBorder, 1, radius, 8, 4));
            b.AddThemeColorOverride("font_disabled_color", p.Muted);
            b.AddThemeStyleboxOverride("hover", hover);
            b.AddThemeStyleboxOverride("pressed", pressed);
            b.AddThemeStyleboxOverride("focus", focus);
            b.AddThemeColorOverride("font_color", textColor);
            b.AddThemeColorOverride("font_hover_color", hoverText);
            b.AddThemeColorOverride("font_pressed_color", hoverText);
            b.AddThemeColorOverride("font_focus_color", hoverText);
        }
    }
}
