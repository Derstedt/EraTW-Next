#nullable enable
using System;
using System.Collections.Generic;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private sealed partial class ScrollView
    {
        private Control _betaScene = null!, _effects = null!;
        private readonly Dictionary<string, float> _previews = new();
        private readonly Dictionary<StageTrack, StageSample> _scoreEffects = new();
        private readonly Dictionary<StageTrack, int> _dismissedCues = new();
        private (Guid Session, long Boundary) _scoreBoundary;
        private Label _message = null!;
        private float _messageSeconds;
        internal bool BetaEffectActive => _previews.Count != 0 || _scoreEffects.Count != 0;

        private void BuildEffects()
        {
            _effects = At(this, new Control { Name = "BetaEffects", MouseFilter = MouseFilterEnum.Ignore,
                Visible = false }, 0, 0, 1920, 1080);
            _effects.Draw += () => {
                foreach (var sample in _scoreEffects.Values) DrawEffect(sample.Value, sample.Progress, sample.OffsetMs / 1000f);
                foreach (var (effect, progress) in _previews) DrawEffect(effect, progress, progress * EffectDuration(effect));
            };
        }

        internal void ShowBetaMessage(string text)
        {
            _message.Text = text;
            _message.Visible = text.Length > 0;
            _messageSeconds = 4;
        }

        private static float EffectDuration(string name) => name switch {
            "screen_shake" => .35f, "blood_splash" => 1.2f, "vignette_pulse" => 2.8f, _ => 2.4f
        };

        internal static bool IsBetaEffect(string value) => value is
            "gloom_filter" or "vignette_pulse" or "blood_splash" or "screen_shake";

        internal void PlayBetaEffect(string effect)
        {
            if (effect is "clear" or "")
            {
                foreach (var pair in _scoreEffects) _dismissedCues[pair.Key] = pair.Value.StartMs;
                _scoreEffects.Clear();
                _previews.Clear();
            }
            else if (IsBetaEffect(effect)) _previews[effect] = 0;
            else return;
            RefreshEffects();
        }

        // Only consume the live projection. Camera/animation tracks hold their last
        // sample at progress=1; unlike a pose, an overlay must disappear then.
        internal void SampleEffects(StageView view)
        {
            if (_scoreBoundary != (view.Session, view.Boundary))
            {
                _scoreBoundary = (view.Session, view.Boundary);
                _dismissedCues.Clear();
            }
            bool redraw = _scoreEffects.Count != 0;
            _scoreEffects.Clear();
            if (!view.History && !view.AtEnd && IsVisibleInTree() && _owner.ScrollReady())
                foreach (var sample in view.Samples)
                    if (sample.Track is StageTrack.Camera or StageTrack.Animation && sample.Progress < 1 &&
                        sample.OffsetMs < EffectDuration(sample.Value) * 1000 &&
                        IsBetaEffect(sample.Value) && _dismissedCues.GetValueOrDefault(sample.Track, -1) != sample.StartMs)
                        _scoreEffects[sample.Track] = sample;
            if (redraw || _scoreEffects.Count != 0) RefreshEffects();
        }

        public override void _Process(double delta)
        {
            if (_message is null || !IsVisibleInTree()) return;
            float dt = (float)delta;
            if (_message.Visible && (_messageSeconds -= dt) <= 0) _message.Hide();
            TickReading(dt);
            if (_previews.Count == 0) return;
            foreach (string effect in _previews.Keys)
            {
                float value = _previews[effect] + dt / EffectDuration(effect);
                if (value >= 1) _previews.Remove(effect);
                else _previews[effect] = value;
            }
            RefreshEffects();
        }

        private void RefreshEffects()
        {
            var offset = Vector2.Zero;
            void Shake(float t)
            {
                if (!_still) offset = new Vector2(Mathf.Sin(t * 42), Mathf.Sin(t * 61)).LimitLength() * (8 * (1 - t));
            }
            if (_previews.TryGetValue("screen_shake", out float progress)) Shake(progress);
            foreach (var sample in _scoreEffects.Values)
                if (sample.Value == "screen_shake") Shake(Mathf.Max(sample.Progress, sample.OffsetMs / 350f));
            // Translate a temporary composition, never individual media or the HUD.
            _betaScene.Position = offset;
            _effects.Visible = BetaEffectActive;
            _effects.QueueRedraw();
        }

        private void DrawEffect(string effect, float t, float seconds)
        {
            float fade = Mathf.Clamp((1 - Mathf.Max(t, seconds / EffectDuration(effect))) * 2, 0, 1);
            void Edge(Color hue, float strength)
            {
                var outer = new Color(hue, strength * fade);
                var inner = new Color(hue, 0);
                for (int i = 0; i < 64; i++)
                {
                    var a = Vector2.Right.Rotated(i * Mathf.Tau / 64) * Size;
                    var b = Vector2.Right.Rotated((i + 1) * Mathf.Tau / 64) * Size;
                    var mid = Size / 2;
                    _effects.DrawPolygon([mid+a*.23f,mid+b*.23f,mid+b*.71f,mid+a*.71f],
                        [inner,inner,outer,outer]);
                }
            }
            switch (effect)
            {
                case "gloom_filter":
                    _effects.DrawRect(new Rect2(Vector2.Zero, Size), new Color(.075f, .095f, .155f, .55f * fade));
                    Edge(new Color("#080d1c"), .5f);
                    break;
                case "vignette_pulse":
                    float pulse = _still ? 1 : .76f + .24f * Mathf.Cos(seconds * Mathf.Tau / 1.4f);
                    Edge(new Color("#200a1a"), .45f * pulse);
                    break;
                case "blood_splash":
                    Edge(new Color("#ac0925"), .65f);
                    if (!_still && seconds < .15f)
                        _effects.DrawRect(new Rect2(Vector2.Zero, Size), new Color(1, .35f, .25f, .27f * (1 - seconds / .15f)));
                    break;
                case "screen_shake" when _still:
                    _effects.DrawRect(new Rect2(Vector2.Zero, Size), new Color(1, .87f, .73f, .15f * fade));
                    break;
            }
        }
    }
}
