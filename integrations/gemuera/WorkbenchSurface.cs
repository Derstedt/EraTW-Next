#nullable enable
using System;
using Godot;

namespace EraTW.Next.GEmuera;

/// <summary>State colors are chosen for the surface underneath a control, not its ancestor's theme.</summary>
internal static class WorkbenchSurface
{
    internal static readonly Color World = new("#111F23"), WorldInk = new("#F1E5CA"),
        WorldMuted = new("#ABBfBC"), WorldAccent = new("#E6B87C"), WorldBorder = new("#3C5659");

    internal static double Contrast(Color a, Color b)
    {
        static double Channel(double v) => v <= .04045 ? v / 12.92 : Math.Pow((v + .055) / 1.055, 2.4);
        static double L(Color c) => .2126 * Channel(c.R) + .7152 * Channel(c.G) + .0722 * Channel(c.B);
        double x = L(a), y = L(b);
        return (Math.Max(x, y) + .05) / (Math.Min(x, y) + .05);
    }

    internal static Color Legible(Color requested, Color surface, double threshold = 4.5) =>
        Contrast(requested, surface) >= threshold ? requested :
        Contrast(Colors.White, surface) > Contrast(Colors.Black, surface) ? Colors.White : Colors.Black;

    internal static void Label(Label label, Color ink, Color surface) =>
        label.AddThemeColorOverride("font_color", Legible(ink, surface));

    internal sealed class ButtonSkin
    {
        private readonly Color _ink, _focusInk, _hoverInk, _pressedInk, _disabledInk;
        private readonly StyleBoxFlat _normal, _selected, _hover, _pressed, _disabled, _focus;

        internal ButtonSkin(Color background, Color ink, Color muted, Color accent, Color edge,
            int horizontal = 10, int vertical = 5, Color? disabledSurface = null)
        {
            var hover = background.Lerp(ink, .09f);
            var pressed = background.Lerp(ink, .16f);
            var disabled = disabledSurface ?? background.Lerp(ink, .035f);
            var ring = Contrast(accent, background) >= 3 && Contrast(accent, pressed) >= 3
                ? accent : Legible(ink, pressed, 3);
            _normal = Box(background, edge);
            _selected = Box(background, ring);
            _hover = Box(hover, edge);
            _pressed = Box(pressed, ring);
            _disabled = Box(disabled, edge);
            _focus = Box(Colors.Transparent, ring, 2);
            _ink = Legible(ink, background);
            _focusInk = Contrast(_ink, hover) >= 4.5 && Contrast(_ink, pressed) >= 4.5
                ? _ink : Legible(ink, pressed);
            _hoverInk = Legible(ink, hover);
            _pressedInk = Legible(ink, pressed);
            _disabledInk = Legible(muted, disabled);

            StyleBoxFlat Box(Color fill, Color stroke, int width = 1)
            {
                var style = new StyleBoxFlat { BgColor = fill, BorderColor = stroke,
                    ContentMarginLeft = horizontal, ContentMarginRight = horizontal,
                    ContentMarginTop = vertical, ContentMarginBottom = vertical };
                style.SetBorderWidthAll(width);
                style.SetCornerRadiusAll(7);
                return style;
            }
        }

        internal void Apply(Button button, bool selected = false)
        {
            button.AddThemeStyleboxOverride("normal", selected ? _selected : _normal);
            button.AddThemeStyleboxOverride("hover", _hover);
            button.AddThemeStyleboxOverride("pressed", _pressed);
            button.AddThemeStyleboxOverride("hover_pressed", _pressed);
            button.AddThemeStyleboxOverride("disabled", _disabled);
            button.AddThemeStyleboxOverride("focus", _focus);
            button.AddThemeColorOverride("font_color", _ink);
            button.AddThemeColorOverride("font_focus_color", _focusInk);
            button.AddThemeColorOverride("font_hover_color", _hoverInk);
            button.AddThemeColorOverride("font_pressed_color", _pressedInk);
            button.AddThemeColorOverride("font_hover_pressed_color", _pressedInk);
            button.AddThemeColorOverride("font_disabled_color", _disabledInk);
        }
    }
}
