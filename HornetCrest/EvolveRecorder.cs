using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Records the bind frame's opening sequence one rendered frame at a time, with a real timestamp per
/// capture. The file command channel can only be polled twice a second, which is far too coarse to
/// sample an animation, so the capture loop runs inside the plugin instead and writes a manifest of
/// when each frame was taken. The GIF builder then uses those gaps rather than a guessed frame rate.
/// </summary>
internal static class EvolveRecorder
{
    /// <summary>Captures every Nth rendered frame. 1 records all of them; the GIF paces itself from
    /// the timestamps, so a high count costs file size and nothing else.</summary>
    private const int Stride = 1;

    internal static IEnumerator Record(EvolveFrameDemo demo, string prefix)
    {
        Directory.CreateDirectory(Plugin.ShotDir);

        // A frame with the effect off, so the GIF builder can work out what the animation covers
        // instead of being told a crop rectangle by hand.
        demo.Stop();
        yield return new WaitForEndOfFrame();
        ScreenCapture.CaptureScreenshot(Path.Combine(Plugin.ShotDir, prefix + "-baseline.png"));

        // Let the capture above land before the effect starts, or the first recorded frame is the
        // one still being written.
        yield return new WaitForEndOfFrame();

        var samples = new List<(int Index, float Time)>();
        demo.Play();
        if (!demo.IsPlaying)
        {
            Plugin.Log("evorecord: the sequence did not start");
            yield break;
        }

        var expected = demo.CurrentDuration;
        Plugin.Log($"evorecord: recording '{prefix}' at speed {demo.Speed:0.##}, expect about {expected:0.0}s");

        var start = Time.unscaledTime;
        var frame = 0;
        var index = 0;
        var timeout = start + expected + 3f;

        while (demo.IsPlaying && Time.unscaledTime < timeout)
        {
            yield return new WaitForEndOfFrame();

            // The demo destroys its clone the moment the last stage finishes, and that happens
            // during the frame that just ended. Checking again here is what keeps the recording from
            // ending on a bare spool.
            if (!demo.IsPlaying)
            {
                break;
            }

            frame++;
            if (frame % Stride != 0)
            {
                continue;
            }

            var elapsed = Time.unscaledTime - start;
            index++;
            var path = Path.Combine(Plugin.ShotDir, $"{prefix}-{index:000}.png");
            ScreenCapture.CaptureScreenshot(path);
            samples.Add((index, elapsed));
        }

        // The sequence has stopped by now, so the last stage is already gone from screen; the
        // builder holds the final recorded frame instead.
        var manifest = new StringBuilder();
        manifest.AppendLine($"prefix={prefix}");
        manifest.AppendLine($"speed={demo.Speed.ToString(CultureInfo.InvariantCulture)}");
        manifest.AppendLine($"stride={Stride}");
        manifest.AppendLine($"expectedSeconds={expected.ToString(CultureInfo.InvariantCulture)}");
        manifest.AppendLine("index\ttime");
        foreach (var (i, t) in samples)
        {
            manifest.AppendLine($"{i}\t{t.ToString("0.0000", CultureInfo.InvariantCulture)}");
        }

        var manifestPath = Path.Combine(Plugin.ShotDir, prefix + "-manifest.txt");
        File.WriteAllText(manifestPath, manifest.ToString(), new UTF8Encoding(false));

        var total = Time.unscaledTime - start;
        Plugin.Log($"evorecord: {samples.Count} frames in {total:0.00}s -> {manifestPath}");
    }
}
