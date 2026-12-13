#nullable enable
using System;
using Godot;

public partial class NextWorkbench
{
    private void CheckWorkbenchSurfaceStates(Button person, Button selectedPerson, Button flatNavigation)
    {
        var savedPalette = _previewPalette;
        var savedAccent = _appliedAccent;

        static Color Fill(Button button, string style) => ((StyleBoxFlat)button.GetThemeStylebox(style)).BgColor;
        double minimum = double.PositiveInfinity;
        void Pair(Button button, string ink, Color background)
        {
            double measured = AccentContrast(button.GetThemeColor(ink), background);
            minimum = Math.Min(minimum, measured);
            AssertNative(measured >= 4.5, $"{button.Name} has unreadable {ink} on its actual surface.");
        }

        void Check(Button button, Color normal)
        {
            Pair(button, "font_color", normal);
            Pair(button, "font_hover_color", Fill(button, "hover"));
            Pair(button, "font_pressed_color", Fill(button, "pressed"));
            Pair(button, "font_hover_pressed_color", Fill(button, "hover_pressed"));
            Pair(button, "font_focus_color", normal);
            Pair(button, "font_focus_color", Fill(button, "hover"));
            Pair(button, "font_disabled_color", button.Flat ? normal : Fill(button, "disabled"));
            var focus = ((StyleBoxFlat)button.GetThemeStylebox("focus")).BorderColor;
            AssertNative(AccentContrast(focus, normal) >= 3 &&
                AccentContrast(focus, Fill(button, "pressed")) >= 3,
                $"{button.Name} focus ring is not legible on this surface.");
        }

        try
        {
            foreach (var profile in new[] { (WarmPaper, (Color?)null), (BlueHour, (Color?)null),
                         (WarmPaper, (Color?)new Color("#172120")), (BlueHour, (Color?)new Color("#98E5C2")) })
            {
                _previewPalette = profile.Item1; _appliedAccent = profile.Item2;
                ApplyPalette();
                Check(person, Fill(person, "normal"));
                Check(selectedPerson, Fill(selectedPerson, "normal"));
                Check(flatNavigation, ((StyleBoxFlat)_toolbarShell.GetThemeStylebox("panel")).BgColor);
                Check(_worldBack, Fill(_worldBack, "normal"));
                var passive = Fill(_cancelDeparture, "normal");
                foreach (var primary in new[] { _depart, _confirmTarget, _confirmConversation })
                {
                    var normal = Fill(primary, "normal");
                    Check(primary, normal);
                    AssertNative(AccentContrast(normal, passive) >= 3 &&
                        AccentContrast(normal, Fill(primary, "disabled")) >= 3,
                        $"{primary.Name} looks like a read-only or disabled action.");
                }
                AssertNative(Fill(_worldBack, "normal") == passive &&
                    Fill(_conversationHistory, "normal") == passive,
                    "Return, cancel and read-only history should not appear as primary commits.");
                AssertNative(AccentContrast(_departureStatus.GetThemeColor("font_color"),
                    ((StyleBoxFlat)_worldShell.GetThemeStylebox("panel")).BgColor) >= 4.5,
                    "The shared action prompt lost contrast after changing palette.");
            }
            GD.Print($"ERATW_W1_SURFACES:PASS minButtonRatio={minimum:F2} themes=4 actionHierarchy=true");
        }
        finally
        {
            _previewPalette = savedPalette; _appliedAccent = savedAccent;
            ApplyPalette();
        }
    }
}
