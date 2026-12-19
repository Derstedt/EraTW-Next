#nullable enable

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private static readonly (string Name, TouhouLocale Locale, bool Night, string Accent, string Id, string Secondary, string Panel, string Border, string Ink, string Muted, int Radius, int Width)[] BetaThemes =
        [
            ("博丽神社", TouhouLocale.Shrine, false, "#C84B31", "hakurei_shrine", "#D9A760", "#1E1714B8", "#D9A76055", "#F5EFE6", "#B8AA99", 2, 1),
            ("红魔馆", TouhouLocale.Scarlet, true, "#A8283B", "scarlet_mansion", "#C9A45C", "#1A1216C7", "#C9A45C52", "#F4ECEE", "#B5A0A6", 0, 1),
            ("永远亭", TouhouLocale.Bamboo, false, "#4BA3A3", "eientei", "#CFE6E0", "#121C1EB3", "#8FD1CA4D", "#EDF5F3", "#9CB5B0", 4, 1),
            ("地灵殿", TouhouLocale.Underground, true, "#9B6BFF", "chireiden", "#5EC2E6", "#161224C2", "#9B6BFF59", "#F0ECFA", "#A9A0C4", 6, 1)
        ];

        private static string? BetaDecoration(string label)
        {
            if (string.IsNullOrWhiteSpace(label)) return null;
            string text = label.Trim();
            int i = 0;

            // 全文必须以折叠箭头开头。
            if (text[i] is '▼' or '▽') i++;
            else return null;

            // PRINTBUTTON_EX uses full-width signs and may pad before the rule.
            if (i + 2 >= text.Length || text[i] != '[' || text[i + 1] is not ('+' or '-' or '＋' or '－') || text[i + 2] != ']')
                return null;
            i += 3;
            if (i >= text.Length || text[i] != '[') return null;
            int tagEnd = text.IndexOf(']', i + 1);
            if (tagEnd < 0) return null;
            string tag = text.Substring(i + 1, tagEnd - i - 1);
            i = tagEnd + 1;
            while (i < text.Length && text[i] is ' ' or '　') i++;

            // 尾部至少两个同类 '-' 或 '='，且不能有其它残留字符。
            if (text.Length - i < 2 || text[i] is not ('-' or '=')) return null;
            char fill = text[i];
            int run = 0;
            while (i < text.Length && text[i] == fill)
            {
                run++;
                i++;
            }
            if (run < 2 || i != text.Length) return null;

            return tag switch
            {
                "Status" => "切换状态栏",
                "Palam" => "切换参数栏",
                "Look" => "切换观察栏",
                "Ex_COM" => "切换扩展指令",
                _ => null
            };
        }
    }
}
