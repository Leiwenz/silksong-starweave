using System;
using System.IO;
using System.Reflection;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// The crest's own artwork, carried inside the assembly so a copied plugin folder is all that is
/// needed. Three sprites are derived from the one drawing, matching what a ToolCrest expects:
/// the artwork itself, a filled silhouette for the dimmed list entries, and a soft glow for the
/// equip effect. Their scale follows the crest this one is cloned from, so the drawing lands on the
/// same slot ring.
/// </summary>
internal static class CrestArt
{
    private const string ResourceName = "HornetCrest.crest_hornet.png";

    internal static Sprite? Sprite { get; private set; }
    internal static Sprite? Silhouette { get; private set; }
    internal static Sprite? Glow { get; private set; }

    internal static int WidthPx { get; private set; }
    internal static int HeightPx { get; private set; }

    /// <summary>
    /// Builds the three sprites once. <paramref name="reference"/> is the crest sprite being
    /// replaced: its pixels-per-unit is reused so this artwork occupies the same space on screen.
    /// </summary>
    internal static bool EnsureBuilt(Sprite? reference)
    {
        if (Sprite != null)
        {
            return true;
        }

        var texture = LoadTexture(ResourceName, out var note);
        if (texture == null)
        {
            Plugin.Log($"crest art: {note}");
            return false;
        }

        // The drawing is laid out at a fixed 81 px per slot unit, which is the scale the game's own
        // crest art uses, so that is the pixels-per-unit to publish it at. Reusing the reference's
        // value would rescale the artwork away from the slot ring it was drawn around.
        const float ppu = 81f;

        // The pivot has to sit on the slot origin inside the drawing, not on the middle of the
        // image: the pane centres the sprite, so a centred pivot slides the whole emblem off the
        // slot ring. tools/make_crest_icon.py prints this value whenever the artwork is redrawn.
        var pivot = new Vector2(0.5f, 0.4167f);

        WidthPx = texture.width;
        HeightPx = texture.height;

        Sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), pivot, ppu);
        Sprite.name = "HornetCrest_art";

        Silhouette = Sprite.Create(Flatten(texture), new Rect(0, 0, texture.width, texture.height),
            pivot, ppu);
        Silhouette.name = "HornetCrest_silhouette";

        Glow = Sprite.Create(Soften(texture), new Rect(0, 0, texture.width, texture.height),
            pivot, ppu);
        Glow.name = "HornetCrest_glow";

        var referenceSize = reference == null
            ? "<none>"
            : $"{reference.rect.width:0}x{reference.rect.height:0} @{reference.pixelsPerUnit:0.##}ppu";
        Plugin.Log($"crest art: built {texture.width}x{texture.height} @{ppu:0.##}ppu " +
                   $"(reference {referenceSize})");
        return true;
    }

    /// <summary>
    /// Loads one PNG carried inside the assembly. Shared with the three-tier artwork loader, which
    /// ships its drawings the same way.
    /// </summary>
    internal static Texture2D? LoadTexture(string resourceName, out string note)
    {
        note = string.Empty;
        try
        {
            var assembly = Assembly.GetExecutingAssembly();
            using var stream = assembly.GetManifestResourceStream(resourceName);
            if (stream == null)
            {
                var names = string.Join(", ", assembly.GetManifestResourceNames());
                note = $"resource '{resourceName}' not found; have [{names}]";
                return null;
            }

            using var memory = new MemoryStream();
            stream.CopyTo(memory);

            var texture = new Texture2D(2, 2, TextureFormat.RGBA32, false);
            if (!texture.LoadImage(memory.ToArray()))
            {
                note = "LoadImage rejected the embedded png";
                return null;
            }

            texture.filterMode = FilterMode.Bilinear;
            texture.wrapMode = TextureWrapMode.Clamp;
            texture.name = "HornetCrest_art_tex";
            note = "ok";
            return texture;
        }
        catch (Exception e)
        {
            note = $"load threw {e.GetType().Name}: {e.Message}";
            return null;
        }
    }

    /// <summary>A solid version of the drawing, used where the game dims a crest's entry.</summary>
    internal static Texture2D Flatten(Texture2D source)
    {
        var pixels = source.GetPixels32();
        for (var i = 0; i < pixels.Length; i++)
        {
            var alpha = pixels[i].a;
            pixels[i] = new Color32(255, 255, 255, alpha);
        }

        var texture = new Texture2D(source.width, source.height, TextureFormat.RGBA32, false);
        texture.SetPixels32(pixels);
        texture.Apply();
        texture.filterMode = FilterMode.Bilinear;
        texture.wrapMode = TextureWrapMode.Clamp;
        return texture;
    }

    /// <summary>A widened, dimmed copy, which is what the equip glow wants.</summary>
    internal static Texture2D Soften(Texture2D source)
    {
        var width = source.width;
        var height = source.height;
        var pixels = source.GetPixels32();

        // A cheap separable box blur; two passes over a copy is plenty for a glow.
        var alpha = new int[pixels.Length];
        for (var i = 0; i < pixels.Length; i++)
        {
            alpha[i] = pixels[i].a;
        }

        var radius = Mathf.Max(2, width / 90);
        var blurred = Blur(Blur(alpha, width, height, radius), width, height, radius);

        var result = new Color32[pixels.Length];
        for (var i = 0; i < pixels.Length; i++)
        {
            result[i] = new Color32(255, 255, 255, (byte)Mathf.Clamp(blurred[i], 0, 255));
        }

        var texture = new Texture2D(width, height, TextureFormat.RGBA32, false);
        texture.SetPixels32(result);
        texture.Apply();
        texture.filterMode = FilterMode.Bilinear;
        texture.wrapMode = TextureWrapMode.Clamp;
        return texture;
    }

    private static int[] Blur(int[] source, int width, int height, int radius)
    {
        var horizontal = new int[source.Length];
        for (var y = 0; y < height; y++)
        {
            var row = y * width;
            for (var x = 0; x < width; x++)
            {
                var total = 0;
                var count = 0;
                for (var d = -radius; d <= radius; d++)
                {
                    var sx = x + d;
                    if (sx < 0 || sx >= width)
                    {
                        continue;
                    }

                    total += source[row + sx];
                    count++;
                }

                horizontal[row + x] = total / Mathf.Max(1, count);
            }
        }

        var vertical = new int[source.Length];
        for (var x = 0; x < width; x++)
        {
            for (var y = 0; y < height; y++)
            {
                var total = 0;
                var count = 0;
                for (var d = -radius; d <= radius; d++)
                {
                    var sy = y + d;
                    if (sy < 0 || sy >= height)
                    {
                        continue;
                    }

                    total += horizontal[sy * width + x];
                    count++;
                }

                vertical[y * width + x] = total / Mathf.Max(1, count);
            }
        }

        return vertical;
    }
}
