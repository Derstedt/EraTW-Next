#nullable enable
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Godot;
using EraTW.Next.GEmuera;

public partial class NextWorkbench
{
    private LocalStageScore? _stageScore;
    private StageTimeline? _stageTimeline;
    private Guid _stageSession;
    private ulong _stageStart;
    private bool _stageMuted;
    private StageMix _stageMix = new(Device: true);
    private Label? _stageSubtitle;
    private Button? _stageSkip;
    private TextureRect? _stagePose;
    private readonly Queue<NativeEvent> _stageTail = new();
    private readonly HashSet<string> _stageAvailable = new(StringComparer.Ordinal);
    private readonly Dictionary<string, Texture2D> _stagePoses = new(StringComparer.Ordinal);
    private readonly Dictionary<string, AudioStream> _stageAudio = new(StringComparer.Ordinal);
    private readonly Dictionary<StageTrack, (int Start, string Asset, AudioStreamPlayer Player)> _stagePlaying = new();

    private void BuildStage(VBoxContainer column)
    {
        const string prefix = "--next-stage-score=";
        var arg = OS.GetCmdlineUserArgs().FirstOrDefault(a => a.StartsWith(prefix, StringComparison.Ordinal));
        if (arg is null) return;
        try
        {
            var path = Path.GetFullPath(arg[prefix.Length..]);
            _stageScore = LocalStageScore.Load(path);
            foreach (var cue in _stageScore.Cues)
                if (cue.Track is StageTrack.Animation or StageTrack.Camera && ScrollView.IsBetaEffect(cue.Asset))
                    _stageAvailable.Add(cue.Asset);
            var folder = Path.GetDirectoryName(path)!;
            foreach (var cue in _stageScore.Cues.Where(c => c.Track is StageTrack.Music or StageTrack.Ambience
                or StageTrack.Effect or StageTrack.Voice).DistinctBy(c => c.Asset))
            {
                if (string.IsNullOrEmpty(cue.Asset) || Path.GetFileName(cue.Asset) != cue.Asset ||
                    !cue.Asset.EndsWith(".ogg", StringComparison.OrdinalIgnoreCase)) continue;
                var asset = Path.Combine(folder, cue.Asset);
                var info = new FileInfo(asset);
                if (!info.Exists || info.Length > 8 * 1024 * 1024) continue;
                var stream = AudioStreamOggVorbis.LoadFromFile(asset);
                if (stream is null) continue;
                _stageAudio.Add(cue.Asset, stream);
                _stageAvailable.Add(cue.Asset);
            }
            foreach (var cue in _stageScore.Cues.Where(c => c.Track == StageTrack.Pose).DistinctBy(c => c.Asset))
            {
                if (string.IsNullOrEmpty(cue.Asset) || Path.GetFileName(cue.Asset) != cue.Asset ||
                    !cue.Asset.EndsWith(".png", StringComparison.OrdinalIgnoreCase)) continue;
                var asset = Path.Combine(folder, cue.Asset);
                var info = new FileInfo(asset);
                if (!info.Exists || info.Length is < 33 or > 2 * 1024 * 1024) continue;
                using var image = Image.LoadFromFile(asset);
                if (image is null || image.IsEmpty()) continue;
                _stagePoses.Add(cue.Asset, ImageTexture.CreateFromImage(image));
                _stageAvailable.Add(cue.Asset);
            }
        }
        catch (Exception failure) when (failure is IOException or InvalidDataException
            or UnauthorizedAccessException or ArgumentException or System.Text.Json.JsonException)
        {
            _stageScore = null;
            GD.PushWarning("Local stage score not loaded: " + failure.Message);
            return;
        }
        if (_stageScore.Cues.Length == 0) return;
        var row = new HBoxContainer();
        _stageSkip = new Button { Text = "\u8df3\u8fc7\u6f14\u51fa", Disabled = true };
        var mute = new CheckButton { Text = "\u6f14\u51fa\u9759\u97f3" };
        _stageSubtitle = new Label { SizeFlagsHorizontal = SizeFlags.ExpandFill,
            AutowrapMode = TextServer.AutowrapMode.WordSmart };
        _stageSkip.Pressed += () => RenderStage(skip: true);
        mute.Toggled += pressed => { _stageMuted = pressed; RenderStage(); };
        _stagePose = new TextureRect
        {
            Visible = false, CustomMinimumSize = new Vector2(0, 96),
            ExpandMode = TextureRect.ExpandModeEnum.IgnoreSize,
            StretchMode = TextureRect.StretchModeEnum.KeepAspectCentered, MouseFilter = MouseFilterEnum.Ignore
        };
        column.AddChild(_stagePose);
        row.AddChild(_stageSubtitle);
        row.AddChild(_stageSkip);
        row.AddChild(mute);
        column.AddChild(row);
        var options = new Button { Text = "\u6f14\u51fa\u97f3\u91cf", ToggleMode = true };
        row.AddChild(options);
        var levels = new VBoxContainer { Visible = false };
        options.Toggled += visible => levels.Visible = visible;
        column.AddChild(levels);
        const string levelsPath = "user://next-stage-volume.cfg";
        var settings = new ConfigFile();
        if (settings.Load(levelsPath) != Error.Ok) settings = new ConfigFile();
        AddLevel("music", "\u97f3\u4e50", gain => _stageMix with { Music = gain });
        AddLevel("ambience", "\u73af\u5883", gain => _stageMix with { Ambience = gain });
        AddLevel("effect", "\u97f3\u6548", gain => _stageMix with { Effect = gain });
        AddLevel("voice", "\u4eba\u58f0", gain => _stageMix with { Voice = gain });

        void AddLevel(string key, string label, Func<float, StageMix> adjust)
        {
            var saved = settings.GetValue("stage", key, 100);
            int initial = saved.VariantType == Variant.Type.Int && saved.AsInt64() is >= 0 and <= 100
                ? (int)saved.AsInt64() : 100;
            _stageMix = adjust(initial / 100f);
            levels.AddChild(new Label { Text = label });
            var slider = new HSlider { MinValue = 0, MaxValue = 100, Step = 1, Value = initial };
            bool dragging = false;
            slider.DragStarted += () => dragging = true;
            slider.DragEnded += changed => { dragging = false; if (changed) Save(slider.Value); };
            slider.ValueChanged += value =>
            {
                _stageMix = adjust((float)value / 100);
                RenderStage();
                if (!dragging) Save(value);
            };
            levels.AddChild(slider);

            void Save(double value)
            {
                settings.SetValue("stage", key, (int)value);
                if (settings.Save(levelsPath) != Error.Ok) GD.PushWarning("Stage volume could not be saved.");
            }
        }
    }

    private void ObserveStageEvent(NativeEvent entry)
    {
        if (_stageScore is null) return;
        if (_stageTail.Count == 64) _stageTail.Dequeue();
        _stageTail.Enqueue(entry);
    }

    private void ObserveStageBoundary(NativeFrame frame)
    {
        if (_stageScore is null || _stream is null || _legacy) return;
        var tail = _stageTail.ToArray();
        foreach (var (sequence, role) in _stageScore.BindText(tail)) _screenRoles[sequence] = role;
        if (_stageScore.Cues.Length == 0) return;
        if (_stageSession != frame.SessionId)
        {
            _stageTimeline?.Stop();
            _stageSession = frame.SessionId;
            _stageTimeline = new StageTimeline(frame.SessionId);
        }
        _stageTimeline!.Offer(_stageScore.Bind(tail));
    }

    private void RenderStage(bool skip = false)
    {
        if (_stageTimeline is null || _stageSubtitle is null || _stageSkip is null) return;
        bool stageVisible = !_legacy && !_transitioning && !_closing;
        var current = stageVisible ? NextBridge.Latest : null;
        if (!stageVisible) _stageTimeline.Offer(null);
        if (_stageTimeline.StartPublished(current)) _stageStart = Time.GetTicksMsec();
        var view = _stageTimeline.Sample(current,
            (int)Math.Min((ulong)int.MaxValue, Time.GetTicksMsec() - _stageStart), _stageAvailable,
            _stageMix with { Device = AudioServer.GetOutputDevice() != "Dummy", Muted = _stageMuted }, skip);
        _scroll?.SampleEffects(view);
        _stageSubtitle.Text = view.Samples.FirstOrDefault(s => s.Track == StageTrack.Subtitle)?.Value ?? "";
        _stageSkip.Disabled = view.AtEnd;
        if (_stagePose is { } display)
        {
            var pose = view.Samples.FirstOrDefault(s => s.Track == StageTrack.Pose)?.Value;
            var texture = pose is not null && _stagePoses.TryGetValue(pose, out var active) ? active : null;
            if (display.Texture != texture) display.Texture = texture;
            display.Visible = texture is not null;
        }
        foreach (var track in _stagePlaying.Keys.ToArray())
            if (!view.Samples.Any(s => s.Track == track && s.StartMs == _stagePlaying[track].Start
                                       && s.Value == _stagePlaying[track].Asset))
                StopStageTrack(track);
        foreach (var sample in view.Samples)
        {
            if (!_stageAudio.TryGetValue(sample.Value, out var stream) ||
                sample.Track is not (StageTrack.Music or StageTrack.Ambience or StageTrack.Effect or StageTrack.Voice))
                continue;
            if (!_stagePlaying.TryGetValue(sample.Track, out var playing))
            {
                var player = new AudioStreamPlayer { Stream = stream };
                AddChild(player);
                _stagePlaying[sample.Track] = playing = (sample.StartMs, sample.Value, player);
                player.VolumeDb = Mathf.LinearToDb(Math.Max(sample.Gain, .0001f));
                if (sample.Loop && stream.GetLength() > 0)
                    player.Finished += () => player.Play();
                double offset = sample.OffsetMs / 1000d;
                if (sample.Loop && stream.GetLength() > 0) offset %= stream.GetLength();
                if (offset < stream.GetLength()) player.Play((float)offset);
            }
            playing.Player.VolumeDb = Mathf.LinearToDb(Math.Max(sample.Gain, .0001f));
        }
    }

    private void StopStageTrack(StageTrack track)
    {
        var player = _stagePlaying[track].Player;
        _stagePlaying.Remove(track);
        player.Stop();
        player.QueueFree();
    }

    private void ClearStage()
    {
        _scroll?.PlayBetaEffect("clear");
        _stageTimeline?.Stop();
        _stageTimeline?.Offer(null);
        _stageTail.Clear();
        foreach (var track in _stagePlaying.Keys.ToArray()) StopStageTrack(track);
        if (_stageSubtitle is not null) _stageSubtitle.Text = "";
        if (_stagePose is not null) { _stagePose.Texture = null; _stagePose.Hide(); }
        if (_stageSkip is not null) _stageSkip.Disabled = true;
    }

    private string ReviewStage(PresentationJournal history, IReadOnlyList<NativeEvent> page)
    {
        if (_stageScore is null || page.Count == 0) return "";
        // Reuse the caller's page and fetch at most one preceding slice; the
        // per-wait binding below never reopens the journal.
        long offset = page[0].Sequence - 1;
        long first = Math.Max(0, offset - 63);
        var records = (first == offset ? page :
            history.ReadPage(first, (int)(offset - first)).Concat(page).ToArray()).ToArray();
        for (int i = records.Length - 1; i >= offset - first; i--)
        {
            if (records[i].Kind != "state") continue;
            var segment = _stageScore.Bind(records[Math.Max(0, i - 63)..(i + 1)]);
            if (segment is null) continue;
            // History never starts a live timeline or plays audio; use the original subtitle text.
            return string.Join("\n", segment.Cues.Where(c => c.Track == StageTrack.Subtitle)
                .Select(c => segment.Anchor.Lines.First(l => l.Sequence == c.Line).Text).Distinct());
        }
        return "";
    }
}
