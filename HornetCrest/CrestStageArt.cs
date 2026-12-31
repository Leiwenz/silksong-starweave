using System;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// The three crest drawings, one per permanent tier.
///
/// They are drawn on a 740x1040 canvas whose centre is the slot origin, at 100px per slot unit, so
/// they publish at 100ppu with a centred pivot and land exactly on the slot ring the game places.
/// The older self-drawn artwork used 81ppu and an off-centre pivot, which is why it cannot be
/// reused here: those two numbers are properties of the drawing, not of the crest.
///
/// Each drawing also produces a filled silhouette (for the dimmed list entry) and a soft glow (for
/// the equip effect), matching what a ToolCrest expects.
/// </summary>
internal static class CrestStageArt
{
    /// <summary>Pixels per slot unit the three drawings are authored at.</summary>
    internal const float PixelsPerUnit = 100f;

    /// <summary>
    /// The canvas centre. The drawings put the slot origin dead centre, so a centred pivot is what
    /// aligns them; anything else slides the whole emblem off the ring.
    /// </summary>
    private static readonly Vector2 Pivot = new(0.5f, 0.5f);

    /// <summary>The three sprites a crest needs, built from one drawing.</summary>
    internal sealed class Artwork
    {
        internal Sprite? Art;
        internal Sprite? Silhouette;
        internal Sprite? Glow;
        internal int Width;
        internal int Height;
    }

    private static readonly Artwork[] Tiers = new Artwork[4];

    private static string ResourceFor(CrestTier tier)
    {
        switch (tier)
        {
            case CrestTier.Blade:
                return "HornetCrest.crest_stage_1.png";
            case CrestTier.Hunt:
                return "HornetCrest.crest_stage_2.png";
            case CrestTier.Weave:
                return "HornetCrest.crest_stage_3.png";
            default:
                return string.Empty;
        }
    }

    /// <summary>Builds the three sprites for a tier once; returns null when unavailable.</summary>
    internal static Artwork? Get(CrestTier tier)
    {
        var index = (int)tier;
        if (index < 1 || index >= Tiers.Length)
        {
            return null;
        }

        var existing = Tiers[index];
        if (existing != null)
        {
            return existing;
        }

        var resource = ResourceFor(tier);
        if (string.IsNullOrEmpty(resource))
        {
            return null;
        }

        var texture = CrestArt.LoadTexture(resource, out var note);
        if (texture == null)
        {
            Plugin.Log($"crest stage art: {note}");
            return null;
        }

        var built = new Artwork
        {
            Width = texture.width,
            Height = texture.height,
        };

        built.Art = Make(texture, $"{tier}_art");
        built.Silhouette = Make(CrestArt.Flatten(texture), $"{tier}_silhouette");
        built.Glow = Make(CrestArt.Soften(texture), $"{tier}_glow");

        Tiers[index] = built;

        Plugin.Log($"crest stage art: {tier} built {texture.width}x{texture.height} " +
                   $"@{PixelsPerUnit:0.##}ppu pivot=({Pivot.x},{Pivot.y}) from '{resource}'");

        return built;
    }

    private static Sprite Make(Texture2D texture, string name)
    {
        var sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), Pivot, PixelsPerUnit);
        sprite.name = $"HornetCrest_{name}";
        return sprite;
    }

    /// <summary>Reports which tiers have been built, for verification from the log.</summary>
    internal static string Describe()
    {
        var parts = new System.Collections.Generic.List<string>();
        for (var i = 1; i < Tiers.Length; i++)
        {
            var tier = (CrestTier)i;
            var built = Tiers[i];
            parts.Add(built == null
                ? $"{tier}=<not built>"
                : $"{tier}={built.Width}x{built.Height} art={built.Art?.name ?? "<null>"}");
        }

        return "crest stage art: " + string.Join(" ", parts);
    }
}
