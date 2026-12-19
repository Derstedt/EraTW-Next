#nullable enable
using System;
using System.Collections.Generic;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private readonly List<Button> _categories = [];
        private string _group = "";
        private Tween? _sideFade;
        private Button _allActions = null!;
        private readonly List<Button> _catalogue = [];
        internal static string? TrialDecoration(string label) => BetaDecoration(label);

        // The complete drawer has one wired button per source index, even when the
        // visible sidebar is filtered. Never infer coverage from the submitted value.
        internal int BetaMissingChoices
        {
            get
            {
                if (_frame is null) return 0;
                var covered = new HashSet<int>();
                if (Menu && !_allActions.Disabled && _allActions.IsVisibleInTree() &&
                    _allActions.GetSignalConnectionList(BaseButton.SignalName.Pressed).Count > 0)
                    foreach (var key in _catalogue)
                        if (!key.IsQueuedForDeletion() && key.GetParent() == _cards && key.HasMeta("native_index") &&
                            key.GetSignalConnectionList(BaseButton.SignalName.Pressed).Count > 0)
                        {
                            int index = key.GetMeta("native_index").AsInt32();
                            if ((uint)index < (uint)_frame.Choices.Length && index < _options.Count &&
                                index < _catalogue.Count && ReferenceEquals(_catalogue[index], key) &&
                                ReferenceEquals(_options[index].Choice, _frame.Choices[index]) &&
                                key.GetMeta("native_value").AsString() == _frame.Choices[index].Value && !key.Disabled)
                                covered.Add(index);
                        }
                return _frame.Choices.Length - covered.Count;
            }
        }

        private void BuildSides()
        {
            _left = CreateChrome(this, 16, 76, 196, 486, out _leftDeco);
            _left.Name = "BetaPeople";
            _right = CreateChrome(this, 1624, 76, 280, 582, out _rightDeco);
            _right.Name = "BetaActions";
            _left.Hide(); _right.Hide();
            Control ListArea(Panel panel, float x, float y, float width, float height)
            {
                panel.MouseForcePassScrollEvents = false;
                var port = At(panel, new ScrollContainer { HorizontalScrollMode = ScrollContainer.ScrollMode.Disabled,
                    FollowFocus = true, MouseForcePassScrollEvents = false }, x, y, width, height);
                var body = new Control { SizeFlagsHorizontal = SizeFlags.ExpandFill };
                port.AddChild(body);
                return body;
            }
            _sceneList = ListArea(_left, 12, 12, 172, 462);
            _targetList = ListArea(_right, 12, 60, 256, 418);
            foreach (string name in new[] { "交流", "日常", "移动", "物品", "休憩" })
            {
                var tab = KeyButton(_right, name, 10 + 52 * _categories.Count, 10, 50, 36, () => {
                    _group = _group == name ? "" : name;
                    FillSides(); Refresh();
                });
                _categories.Add(tab);
            }
            AddRule(_right, 12, 51, 256);
            KeyButton(_right, "切换对象", 12, 486, 120, 36, () => OpenGroup("切换对象"));
            KeyButton(_right, "其他指令", 142, 486, 126, 36, () => OpenGroup("其他指令"));
            KeyButton(_right, "意图", 12, 532, 256, 38, () => ToggleIntent(!_intent.Visible));
        }

        private static string GroupOf(NativeFrame frame, NativeChoice choice, int index, string label, bool decoration)
        {
            if (frame.Region!.Candidates.Any(c => c.Kind == "target" && c.ChoiceIndex == index) ||
                choice.Source?.Function is "TARGET_CHANGE" or "INFO_TARGET_BUTTON") return "切换对象";
            if (decoration) return "其他指令";
            if (choice.Source?.Function == "COM400" || choice.Source?.Function == "SHOW_USERCOM" && choice.Value == "400") return "移动";
            if (choice.Source?.Function != "SHOW_USERCOM") return "其他指令";
            if (label.Contains("休息") || label.Contains("睡觉") || label.Contains("就寝") || label.Contains("休憩")) return "休憩";
            if (label.Contains("道具") || label.Contains("物品") || label.Contains("能力") || label.Contains("装备")) return "物品";
            if (int.TryParse(choice.Value, out int id) && id is >= 300 and < 400) return "交流";
            return "日常";
        }

        private void BindOptions(NativeFrame frame)
        {
            _group = "";
            _options.Clear();
            ClearButtons(_catalogue);
            for (int index = 0; index < frame.Choices.Length; ++index)
            {
                var choice = frame.Choices[index];
                string? decoration = BetaDecoration(choice.Label);
                string title = decoration ?? ScrollText(choice.Label);
                string prefix = $"[{choice.Value}]";
                if (title.StartsWith(prefix, StringComparison.Ordinal) && title.Length > prefix.Length)
                    title = title[prefix.Length..].Trim();
                if (title.Length == 0) title = ScrollText(choice.Value);
                if (title.Length == 0) title = $"选项 {index + 1}";
                string group = GroupOf(frame, choice, index, title, decoration is not null);
                var option = new Option(choice, title, group == "交流", index, group);
                _options.Add(option);
                var card = At(_cards, new Button { Text = title, Visible = false, TooltipText = title,
                    AccessibilityName = title, AutowrapMode = TextServer.AutowrapMode.WordSmart,
                    MouseDefaultCursorShape = CursorShape.PointingHand, MouseForcePassScrollEvents = true }, 0, 0, 0, 0);
                card.AddThemeFontOverride("font", _sans);
                BindNativeKey(card, option, frame);
                card.Pressed += () => {
                    if (_veil.Visible && _windowPanel.IsVisibleInTree() && card.IsVisibleInTree() && !card.Disabled && !OutsideDialog)
                        _owner.DispatchScroll(frame, option.Choice);
                };
                _catalogue.Add(card);
            }
        }

        private static void BindNativeKey(Button key, Option option, NativeFrame frame)
        {
            key.SetMeta("native_index", option.Index);
            key.SetMeta("native_value", option.Choice.Value);
            key.Disabled = !ScrollOptionAllowed(frame, option.Choice);
        }

        private void FillSides()
        {
            ClearButtons(_rows);
            var frame = _frame;
            var master = NativeStatus.ReadNumber(frame, "master");
            var people = frame.Region!.People.Where(p => p.Index != master).ToArray();
            _sideFade?.Kill();
            _sideFade = null;
            if (!Menu)
            {
                if (!_still && (_left.Visible || _right.Visible))
                {
                    _sideFade = CreateTween().SetParallel(true);
                    foreach (var side in new[] { _left, _right })
                        _sideFade.TweenProperty(side, "modulate:a", .12f, .20);
                    _sideFade.Chain().TweenCallback(Callable.From(() => { _left.Hide(); _right.Hide(); }));
                }
                else { _left.Hide(); _right.Hide(); }
                return;
            }
            _left.Modulate = _right.Modulate = Colors.White;
            _left.Visible = people.Length != 0;
            _right.Show();
            _left.Size = _leftDeco.Size = new Vector2(196, Math.Min(486, 24 + 50 * people.Length));
            _sceneList.GetParent<ScrollContainer>().Size = new Vector2(172, _left.Size.Y - 24);
            int y = 0;
            foreach (var actor in people)
            {
                var rel = ProjectObservedRelationships(actor);
                string label = $"{(actor == _focusPerson ? "◆" : "◇")} {actor.Name ?? "未具名"}　{rel?.Affection?.ToString() ?? "—"}";
                ulong downAt = 0;
                var row = KeyButton(_sceneList, label, 0, y, 154, 44, () => {
                    if (downAt > 0 && Time.GetTicksMsec() - downAt >= 460) OpenActorMenu(actor);
                    else FocusActor(actor);
                }, 17, _rows);
                row.ButtonDown += () => downAt = Time.GetTicksMsec();
                row.ClipText = true; row.TooltipText = label + " · 右键查看档案";
                row.MouseForcePassScrollEvents = true;
                row.GuiInput += e => {
                    if (e is InputEventMouseButton { ButtonIndex: MouseButton.Right, Pressed: true } &&
                        !_veil.Visible && _owner.ScrollReady() && ReferenceEquals(_frame, frame))
                    {
                        row.AcceptEvent(); OpenActorMenu(actor);
                    }
                };
                y += 50;
            }
            _sceneList.CustomMinimumSize = new Vector2(0, y);
            y = 0;
            void Row(Option option, bool suggested)
            {
                // Split only author-supplied cost annotations, never infer a cost from a command ID.
                string title = option.Title;
                int cost = title.LastIndexOf("耗时", StringComparison.Ordinal);
                if (cost < 1) cost = title.LastIndexOf("消耗", StringComparison.Ordinal);
                string note = cost > 0 && title[cost..].Any(char.IsDigit) ? title[cost..] : "";
                if (note.Length > 0) title = title[..cost].TrimEnd();
                var key = KeyButton(_targetList, (suggested ? "★  " : "  ") + title, 0, y, 232, 40,
                    () => _owner.DispatchScroll(frame, option.Choice), 17, _rows);
                key.ClipText = true; key.Alignment = HorizontalAlignment.Left;
                if (note.Length > 0) key.SetMeta("cost_label", true);
                key.AccessibilityName = option.Title;
                key.TooltipText = option.Title;
                key.MouseForcePassScrollEvents = true;
                BindNativeKey(key, option, frame);
                key.Draw += () => {
                    var look = CurrentLook;
                    Color tint = option.Group switch {
                        "日常" => look.AccentBar.Lerp(look.AccentText, .35f),
                        "移动" => look.AccentText,
                        "物品" => look.AccentBar.Lerp(look.AccentText, .65f),
                        "休憩" => look.Muted,
                        _ => look.AccentBar
                    };
                    key.DrawRect(new Rect2(0, 5, 2, 30), tint);
                    if (note.Length > 0)
                        key.DrawString(_sans, new Vector2(146, 25), note, HorizontalAlignment.Right, 80, 12, look.Muted);
                };
                Tween? slide = null;
                void Shift(float x)
                {
                    if (_still || key.IsQueuedForDeletion()) return;
                    slide?.Kill(); slide = key.CreateTween();
                    slide.TweenProperty(key, "position:x", x, .12);
                }
                key.MouseEntered += () => Shift(4);
                key.MouseExited += () => Shift(0);
                y += 46;
            }
            var pinned = (_suggestions ?? []).Take(3).ToArray();
            foreach (var option in pinned) Row(option, true);
            bool hasCommands = _options.Any(o => o.Group is not ("切换对象" or "其他指令"));
            foreach (var option in _options)
            {
                if (pinned.Any(item => item.Index == option.Index)) continue;
                if (_group != "" && option.Group != _group) continue;
                if (option.Group == "切换对象" || option.Group == "其他指令" && hasCommands) continue;
                Row(option, false);
            }
            _targetList.CustomMinimumSize = new Vector2(0, y);
            _targetList.GetParent<ScrollContainer>().ScrollVertical = 0;
        }
    }
}
