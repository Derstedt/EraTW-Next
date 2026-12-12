#nullable enable
using System;
using System.Threading.Tasks;
using EraTW.Next.GEmuera;
using Godot;

public partial class NextWorkbench
{
    private async Task<NativeFrame> TestBackdropCaptionAsync(NativeFrame frame)
    {
        if (_backdropProfile is null) return await Act(frame, "10", "NEXT_STATE:20:");
        await AssertBackdropAsync(frame, new Color("#245ca0"));
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        var titleBefore = _stageCaption.GetGlobalRect();
        var next = await Act(frame, "10", "NEXT_STATE:20:");
        await WaitForPresentationAsync(next);
        await AssertBackdropAsync(next, null);
        for (int i = 0; i < 4; i++) await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        var status = _backdropNotice.GetGlobalRect();
        var titleAfter = _stageCaption.GetGlobalRect();
        AssertNative(_backdropNotice.IsVisibleInTree() &&
            _backdropNotice.Text.Contains("未配置", StringComparison.Ordinal) &&
            !titleAfter.Intersects(status) && titleBefore.IsEqualApprox(titleAfter) &&
            _sceneStage.GetGlobalRect().Grow(1).Encloses(status),
            $"Backdrop status pushed or covered the short stage title: titleBefore={titleBefore} " +
            $"titleAfter={titleAfter} status={status}.");
        AssertNative(_fallbackBackdrop.Visible && _stageTitle.IsVisibleInTree() &&
            NextBridge.Latest?.SessionId == frame.SessionId && NextBridge.Latest?.RequestId == next.RequestId &&
            NextBridge.Latest?.Receipt == next.Receipt, "Backdrop status interfered with fallback or game input.");
        void CheckFallback(string file, float minimumRetention)
        {
            var texture = _fallbackBackdrop.Texture;
            float source = texture is null ? 0 : (float)texture.GetWidth() / texture.GetHeight();
            float stage = _sceneStage.Size.X / _sceneStage.Size.Y;
            float retention = source <= 0 ? 0 : Math.Min(source / stage, stage / source);
            AssertNative(_fallbackBackdrop.Visible && texture?.ResourcePath.EndsWith(file, StringComparison.Ordinal) == true &&
                _fallbackBackdrop.StretchMode == TextureRect.StretchModeEnum.KeepAspectCovered &&
                retention >= minimumRetention,
                $"Wrong fallback art direction for stage {stage:F2}: {texture?.ResourcePath} retention={retention:P0}.");
        }

        CheckFallback("reading-scene-strip.svg", .55f);
        await ResizeReadingFixtureAsync(new Vector2I(720, 600));
        CheckFallback("reading-scene-strip.svg", .55f);
        await ResizeReadingFixtureAsync(new Vector2I(1280, 720));
        CheckFallback("reading-scene.svg", .55f);
        AssertNative(NextBridge.Latest?.SessionId == frame.SessionId &&
            NextBridge.Latest?.RequestId == next.RequestId && NextBridge.Latest?.Receipt == next.Receipt,
            "Responsive fallback artwork changed native ownership.");
        GD.Print("ERATW_FALLBACK_ART:PASS compact=true ordinary=true sameVM=true");
        AssertNative(_sceneStage.GetGlobalRect().Grow(1).Encloses(_backdropNotice.GetGlobalRect()) &&
            !_stageCaption.GetGlobalRect().Intersects(_backdropNotice.GetGlobalRect()),
            "Wide backdrop status was not independently readable.");
        GD.Print("ERATW_STAGE_CAPTION:PASS separate=true compact=true sameVM=true");
        return next;
    }

    private async Task TestBackdropCompositionAsync(NativeFrame waiting, bool portrait)
    {
        if (_backdropProfile is null) return;
        var texture = _localBackdrop.Texture;
        AssertNative(texture is not null &&
            texture.GetWidth() == (portrait ? 64 : 160) && texture.GetHeight() == (portrait ? 192 : 120),
            "Backdrop composition did not use the actual local test image.");
        var wide = new Vector2I(1280, 720);
        await ResizeReadingFixtureAsync(wide);
        var wideMode = portrait ? TextureRect.StretchModeEnum.KeepAspectCentered
                                : TextureRect.StretchModeEnum.KeepAspectCovered;
        // Landscape should normally fill; very tall art on the same frame already needs a matte.
        AssertNative(_localBackdrop.StretchMode == wideMode, "Wide stage applied the wrong backdrop composition.");
        await ResizeReadingFixtureAsync(new Vector2I(720, 420));
        float imgAspect = (float)texture!.GetWidth() / texture.GetHeight();
        float stageAspect = _sceneStage.Size.X / _sceneStage.Size.Y;
        AssertNative(_sceneStage.Size.Y <= 63 && Math.Min(imgAspect / stageAspect, stageAspect / imgAspect) < .20 &&
            _localBackdrop.StretchMode == TextureRect.StretchModeEnum.KeepAspectCentered,
            $"Short stage would crop most of the source: texture={imgAspect:F2} stage={stageAspect:F2} " +
            $"mode={_localBackdrop.StretchMode}.");
        AssertNative(!_fallbackBackdrop.Visible &&
            ((StyleBoxFlat)_sceneStage.GetThemeStylebox("panel")).BgColor == CurrentPalette.Frame &&
            _sceneStage.GetGlobalRect().Grow(1).Encloses(_stageCaption.GetGlobalRect()) &&
            _stageTitle.IsVisibleInTree() && !_backdropNotice.Visible &&
            ReferenceEquals(_localBackdrop.Texture, texture) && NextBridge.Latest?.SessionId == waiting.SessionId &&
            NextBridge.Latest?.RequestId == waiting.RequestId && NextBridge.Latest?.Receipt == waiting.Receipt,
            "Composing a fitted backdrop changed the image, caption or active request.");
        await ResizeReadingFixtureAsync(wide);
        AssertNative(_localBackdrop.StretchMode == wideMode && ReferenceEquals(_localBackdrop.Texture, texture),
            "Restoring the wide stage did not restore its projection without reloading.");
        GD.Print($"ERATW_BACKDROP_COMPOSITION:PASS portrait={portrait.ToString().ToLowerInvariant()} sameVM=true");
    }
}
