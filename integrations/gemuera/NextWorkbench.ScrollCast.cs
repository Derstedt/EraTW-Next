#nullable enable
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private TextureRect _guest = null!;
        private readonly Dictionary<TextureRect, RegionPerson> _cast = new();
        private RegionPerson? _focusPerson;

        private void BuildCast()
        {
            _listener = MediaLayer(0, 0, 0, 0, false);
            _guest = MediaLayer(0, 0, 0, 0, false);
            Lead = MediaLayer(0, 0, 0, 0, false);
            _listener.Name = "BetaListener";
            _guest.Name = "BetaGuest";
            Lead.Name = "BetaLead";
            foreach (var layer in new[] { _listener, _guest, Lead })
            {
                layer.MouseDefaultCursorShape = CursorShape.PointingHand;
                layer.GuiInput += e => {
                    if (e is not InputEventMouseButton { ButtonIndex: MouseButton.Left, Pressed: true } ||
                        !_owner.ScrollReady() || BetaBlocked || !_cast.TryGetValue(layer, out var actor)) return;
                    layer.AcceptEvent();
                    CancelGesture();
                    FocusActor(actor);
                };
            }
            TreeExiting += () => { ReleaseCompanion(_listener); ReleaseCompanion(_guest); };
        }

        private void FocusActor(RegionPerson actor)
        {
            if (_focusPerson != actor)
            {
                CancelBetaAdvice();
                _suggestions = null;
                _focusPerson = actor;
                if (!_cast.ContainsValue(actor)) BindCast(_frame);
                ApplyStageLight();
                FillSides();
                Refresh();
            }
            ShowBetaMessage(_cast.ContainsValue(actor) ? $"镜头 · {actor.Name}　未改变游戏对象" : $"{actor.Name} · 没有可确认的立绘");
        }

        // Lead borrows the runtime's texture. Only companions own their decoded pictures.
        private static void ReleaseCompanion(TextureRect layer)
        {
            var old = layer.Texture;
            layer.Texture = null;
            old?.Dispose();
        }

        private void BindCast(NativeFrame frame)
        {
            var people = frame.Region!.People;
            long? master = NativeStatus.ReadNumber(frame, "master");
            var nearby = people.Where(p => p.Index != master && p.Number is > 0 &&
                people.Count(other => other.Number == p.Number) == 1)
                .OrderByDescending(p => p.Index == _focusPerson?.Index).ToArray();
            string KeyOf(RegionPerson person) => person.Number!.Value.ToString(CultureInfo.InvariantCulture);
            var lead = nearby.FirstOrDefault(p => p.IsTarget && KeyOf(p) == _owner.MediaActorKey);
            _cast.Remove(Lead);
            if (lead is not null && Lead.Texture is not null) _cast[Lead] = lead;
            int next = 0;
            foreach (var layer in new[] { _listener, _guest })
            {
                var previous = _cast.GetValueOrDefault(layer);
                _cast.Remove(layer);
                while (next < nearby.Length)
                {
                    var person = nearby[next++];
                    string key = KeyOf(person);
                    if (person.IsTarget || key == _owner.MediaActorKey || !_owner._mediaPeople.TryGetValue(key, out var media)) continue;
                    if (previous?.Number != person.Number || layer.Texture is null)
                    {
                        ReleaseCompanion(layer);
                        previous = null;
                        _owner._mediaPreferences.TryGetValue("actor:" + key, out var preferred);
                        foreach (var variant in media.Variants.OrderByDescending(v => v.File == preferred))
                            if (_owner.LoadMediaPicture(variant) is { } texture) { layer.Texture = texture; break; }
                    }
                    if (layer.Texture is null) continue;
                    _cast[layer] = person;
                    break;
                }
                if (!_cast.ContainsKey(layer)) ReleaseCompanion(layer);
            }
            var visible = new[] { _listener, Lead, _guest }.Where(layer => layer.Texture is not null).ToArray();
            foreach (var layer in new[] { _listener, Lead, _guest })
            {
                layer.Visible = layer.Texture is not null;
                bool known = _cast.TryGetValue(layer, out var person);
                layer.MouseFilter = known ? MouseFilterEnum.Stop : MouseFilterEnum.Ignore;
                layer.TooltipText = known ? $"聚焦 {person!.Name}" : "";
                if (!layer.Visible) continue;
                float width = visible.Length == 3 ? 470 : 648;
                float x = 960 + (Array.IndexOf(visible, layer) - (visible.Length - 1) * .5f) * width;
                layer.Position = new Vector2(x - width / 2, layer == Lead ? 108 : 164);
                layer.Size = new Vector2(width, 1080 - layer.Position.Y);
            }
            var focus = _cast.Values.FirstOrDefault(p => p.Index == _focusPerson?.Index && p.Number == _focusPerson?.Number)
                ?? lead ?? _cast.Values.FirstOrDefault();
            if (_focusPerson is not null && _focusPerson.Index != focus?.Index) CancelBetaAdvice();
            _focusPerson = focus;
        }

        private void ApplyStageLight()
        {
            _sky.Modulate = Colors.White;
            foreach (var (layer, person) in _cast)
            {
                bool active = person == _focusPerson;
                layer.PivotOffset = layer.Size * new Vector2(.5f, 1);
                layer.Scale = Vector2.One * (active ? 1.03f : .97f);
                layer.Modulate = active ? Colors.White : new Color(.78f, .78f, .78f);
            }
            if (!_cast.ContainsKey(Lead)) { Lead.Modulate = Colors.White; Lead.Scale = Vector2.One; }
        }
    }
}
