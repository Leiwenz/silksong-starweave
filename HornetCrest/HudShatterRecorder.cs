using System.Collections;
using System.IO;
using UnityEngine;

namespace HornetCrest;

/// <summary>Records the live HUD and its actual damage callback at a fixed animation timestep.</summary>
internal static class HudShatterRecorder
{
    private static bool _running;

    internal static IEnumerator Record()
    {
        var hero = HeroController.instance;
        if (_running || hero == null || ComboStages.Cap != 8 || !HudCanvas.IsVisible ||
            GameManager.instance.isPaused || Time.timeScale <= 0f) yield break;
        _running = true;
        var stage = ComboStages.Stage;
        var progress = ComboStages.Progress;
        var captureRate = Time.captureFramerate;
        var controlled = hero.controlReqlinquished;
        var scale = Time.timeScale;
        var dir = Path.Combine(Plugin.ShotDir, "shatter-eight-to-zero");
        Directory.CreateDirectory(dir);
        var index = 0;
        try
        {
            Time.captureFramerate = 30;
            hero.RelinquishControl();
            Time.timeScale = 0f;
            HunterHudRig.RecordingDelta = 1f / 30f;
            ComboStages.RestoreDiagnosticState(8, 0);
            yield return null;
            for (var lost = 9; lost >= 1; lost--)
            {
                if (lost <= 8)
                {
                    hero.ResetHunterUpgCrestState();
                    if (ComboStages.Stage != lost - 1)
                        throw new System.InvalidOperationException("Recording damage did not step down one tier.");
                    Plugin.Log($"shatter record PASS {lost}->{ComboStages.Stage}");
                }
                var frames = lost == 9 ? 24 : lost == 1 ? 66 : 36;
                for (var f = 0; f < frames; f++)
                {
                    yield return new WaitForEndOfFrame();
                    HunterHudRig.Capture(Path.Combine(dir, $"frame-{index++:0000}.png"), 800, 560);
                    yield return null;
                }
            }
            Plugin.Log($"shatter record completed: frames={index} fps=30 path={dir}");
        }
        finally
        {
            Time.captureFramerate = captureRate;
            Time.timeScale = scale;
            HunterHudRig.RecordingDelta = -1f;
            if (!controlled && hero != null) hero.RegainControl();
            ComboStages.RestoreDiagnosticState(stage, progress);
            _running = false;
            Plugin.Log("shatter record restored original combo and timing");
        }
    }
}
