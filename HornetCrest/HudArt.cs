using System;
using System.Collections.Generic;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// The HUD artwork, sliced out of the approved V6 assets.
///
/// Everything is built once, on first use, from PNGs carried inside the assembly. Sprites are
/// published at one pixel per world unit and pivoted at their top-left, so a caller can work in the
/// composition's own pixel coordinates and let a single parent transform place and scale the whole
/// rig. The composition's y axis runs downwards, so callers negate y when positioning.
///
/// The three layers come from three different assets: the permanent base is one image per tier, the
/// silk-mother growth is a 96-frame atlas read at the frame each combo tier ends on, and the hunter
/// charge is drawn here from the geometry the approved preview uses, because the preview draws it
/// as canvas paths and no bitmap of it exists.
/// </summary>
internal static class HudArt
{
    /// <summary>Size of one composition frame, in the assets' own pixels.</summary>
    internal const int FrameWidth = 700;
    internal const int FrameHeight = 411;

    /// <summary>Columns and rows of the silk-mother growth atlas.</summary>
    private const int GrowthColumns = 8;
    private const int GrowthRows = 12;

    /// <summary>Columns and rows of the per-tier loss atlas.</summary>
    private const int LossColumns = 4;
    private const int LossRows = 2;

    /// <summary>Where the silk orb sits in the composition, in asset pixels.</summary>
    internal static readonly Vector2 OrbCentre = new(101f, 94f);

    /// <summary>Radius of the silk orb in the assets, in pixels.</summary>
    internal const float OrbRadiusPx = 41f;

    internal static Sprite[] Bases { get; private set; } = Array.Empty<Sprite>();
    internal static Sprite[] GrowthFrames { get; private set; } = Array.Empty<Sprite>();
    internal static Sprite[] LossTiers { get; private set; } = Array.Empty<Sprite>();
    internal static Sprite[] Blades { get; private set; } = Array.Empty<Sprite>();
    private static Sprite[,] _bladeGrowth = new Sprite[8, 16];

    internal static Sprite BladeAt(int index, float portion) =>
        _bladeGrowth[index, Mathf.Clamp(Mathf.RoundToInt((portion - 0.1f) / 0.9f * 15f), 0, 15)];

    private static bool _built;
    private static string _status = "hud art: not built";

    /// <summary>Builds every sprite once. Returns false when an asset is missing.</summary>
    internal static bool EnsureBuilt()
    {
        if (_built)
        {
            return true;
        }

        var problems = new List<string>();

        Bases = BuildBases(problems);
        GrowthFrames = BuildGrowth(problems);
        LossTiers = BuildLoss(problems);
        Blades = BuildBlades(problems);

        _built = problems.Count == 0;
        _status = problems.Count == 0
            ? $"hud art: bases={Bases.Length} growth={GrowthFrames.Length} loss={LossTiers.Length} blades={Blades.Length}"
            : "hud art: " + string.Join("; ", problems);

        Plugin.Log(_status);
        return _built;
    }

    private static Sprite[] BuildBases(List<string> problems)
    {
        var list = new List<Sprite>();
        for (var tier = 1; tier <= 3; tier++)
        {
            var sprite = LoadWhole($"HornetCrest.hud_base_{tier}.png", $"hud_base_{tier}", problems);
            if (sprite != null)
            {
                list.Add(sprite);
            }
        }

        return list.ToArray();
    }

    /// <summary>
    /// Slices the growth atlas into 96 whole-frame sprites.
    ///
    /// The atlas was pasted row by row from the top, while a Unity texture rect counts from the
    /// bottom, so the row index is flipped on the way in. Getting this wrong plays the growth
    /// upside down, which is easy to mistake for a drawing problem.
    /// </summary>
    private static Sprite[] BuildGrowth(List<string> problems)
    {
        var texture = CrestArt.LoadTexture("HornetCrest.hud_growth_atlas.png", out var note);
        if (texture == null)
        {
            problems.Add("growth atlas: " + note);
            return Array.Empty<Sprite>();
        }

        var expectedWidth = FrameWidth * GrowthColumns;
        var expectedHeight = FrameHeight * GrowthRows;
        if (texture.width != expectedWidth || texture.height != expectedHeight)
        {
            problems.Add($"growth atlas is {texture.width}x{texture.height}, expected {expectedWidth}x{expectedHeight}");
            return Array.Empty<Sprite>();
        }

        var frames = new Sprite[GrowthColumns * GrowthRows];
        for (var index = 0; index < frames.Length; index++)
        {
            var column = index % GrowthColumns;
            var rowFromTop = index / GrowthColumns;
            var rect = new Rect(
                column * FrameWidth,
                (GrowthRows - 1 - rowFromTop) * FrameHeight,
                FrameWidth,
                FrameHeight);

            var sprite = Sprite.Create(texture, rect, new Vector2(0f, 1f), 1f);
            sprite.name = $"HornetCrest_growth_{index:000}";
            frames[index] = sprite;
        }

        return frames;
    }

    /// <summary>
    /// Slices the loss atlas into the eight per-tier deltas.
    ///
    /// Each tile is only the structure that tier added, so showing one on damage breaks off exactly
    /// the newest tier and leaves everything banked below it alone.
    /// </summary>
    private static Sprite[] BuildLoss(List<string> problems)
    {
        var texture = CrestArt.LoadTexture("HornetCrest.hud_loss_atlas.png", out var note);
        if (texture == null)
        {
            problems.Add("loss atlas: " + note);
            return Array.Empty<Sprite>();
        }

        var count = LossColumns * LossRows;
        var tiers = new Sprite[count];
        for (var index = 0; index < count; index++)
        {
            var column = index % LossColumns;
            var rowFromTop = index / LossColumns;
            var rect = new Rect(
                column * FrameWidth,
                (LossRows - 1 - rowFromTop) * FrameHeight,
                FrameWidth,
                FrameHeight);

            var sprite = Sprite.Create(texture, rect, new Vector2(0f, 1f), 1f);
            sprite.name = $"HornetCrest_loss_{index + 1}";
            tiers[index] = sprite;
        }

        return tiers;
    }

    private static Sprite? LoadWhole(string resource, string name, List<string> problems)
    {
        var texture = CrestArt.LoadTexture(resource, out var note);
        if (texture == null)
        {
            problems.Add($"{name}: {note}");
            return null;
        }

        var sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(0f, 1f), 1f);
        sprite.name = $"HornetCrest_{name}";
        return sprite;
    }

    // ------------------------------------------------------------ hunter charge

    /// <summary>
    /// Draws the eight charge blades into one atlas.
    ///
    /// The geometry is the approved preview's, not a re-invention: four inner blades starting at
    /// radius 43 and four outer ones at 82, spaced 18 degrees apart from 112 degrees, each a closed
    /// path with one quadratic shoulder. The preview rasterises them with the canvas API, so they
    /// are rasterised here instead of being carried as bitmaps.
    /// </summary>
    private static Sprite[] BuildBlades(List<string> problems)
    {
        var texture = CrestArt.LoadTexture("HornetCrest.hud_blade_growth.png", out var note);
        if (texture == null || texture.width != 1760 || texture.height != 3840)
        {
            problems.Add("blade growth atlas: " + note);
            return Array.Empty<Sprite>();
        }
        var blades = new Sprite[8];
        for (var i = 0; i < 8; i++)
        {
            for (var step = 0; step < 16; step++)
            {
                var sprite = Sprite.Create(texture, new Rect(i * 220, (15 - step) * 240, 220, 240),
                    new Vector2(0f, 1f), 1f, 0, SpriteMeshType.FullRect);
                sprite.name = $"HornetCrest_blade_{i}_{step}";
                _bladeGrowth[i, step] = sprite;
            }
            blades[i] = _bladeGrowth[i, 15];
        }
        return blades;
    }

    /// <summary>Status line for the log.</summary>
    internal static string Describe() => _status;
}
