using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Measures the crest pane so the artwork can be published at the right scale. The slot positions
/// live in the pane's own units, and the sprite's pixels-per-unit decides how big the drawing is,
/// so the two have to be compared on screen rather than reasoned about: this reads the live slot
/// transforms and the live sprite bounds and reports the pixels-per-unit that would line the
/// drawing's own slot ring up with the slots the game actually places.
/// </summary>
internal static class CrestPaneProbe
{
    /// <summary>The scale the artwork was drawn at, in pixels per slot unit.</summary>
    internal const float DesignPxPerUnit = 81f;

    internal static string Describe(int artworkWidthPx, int artworkHeightPx)
    {
        var lines = new List<string>();

        var panes = UnityEngine.Object.FindObjectsOfType<InventoryToolCrest>(true)
            .Where(c => c != null && c.CrestData != null && c.CrestData.name == CrestFactory.Id)
            .ToArray();

        lines.Add($"crest pane instances for '{CrestFactory.Id}': {panes.Length}");
        if (panes.Length == 0)
        {
            lines.Add("  <open the inventory first; the pane is built when it is shown>");
            return string.Join("\n", lines);
        }

        foreach (var pane in panes)
        {
            lines.Add($"  on '{pane.gameObject.name}' active={pane.gameObject.activeInHierarchy}");

            var slots = pane.GetSlots().Where(s => s != null).ToArray();
            var world = slots.Select(s => (Vector2)s.transform.position).ToArray();
            lines.Add($"    live slots: {world.Length}");
            if (world.Length > 0)
            {
                var minX = world.Min(p => p.x);
                var maxX = world.Max(p => p.x);
                var minY = world.Min(p => p.y);
                var maxY = world.Max(p => p.y);
                lines.Add($"    world bbox x[{minX:0.###}..{maxX:0.###}] y[{minY:0.###}..{maxY:0.###}] " +
                          $"size=({maxX - minX:0.###}, {maxY - minY:0.###})");
            }

            var unit = pane.CrestData.Slots;
            var unitMinX = unit.Min(s => s.Position.x);
            var unitMaxX = unit.Max(s => s.Position.x);
            var unitMinY = unit.Min(s => s.Position.y);
            var unitMaxY = unit.Max(s => s.Position.y);
            var unitW = unitMaxX - unitMinX;
            var unitH = unitMaxY - unitMinY;
            lines.Add($"    unit bbox size=({unitW:0.###}, {unitH:0.###}) from {unit.Length} slot definitions");

            var spriteRenderer = SpriteRendererOf(pane);
            if (spriteRenderer == null)
            {
                lines.Add("    <no crest sprite renderer found>");
                continue;
            }

            var bounds = spriteRenderer.bounds.size;
            var sprite = spriteRenderer.sprite;
            lines.Add($"    crest sprite '{(sprite == null ? "<null>" : sprite.name)}' " +
                      $"rect={(sprite == null ? "-" : $"{sprite.rect.width:0}x{sprite.rect.height:0}")} " +
                      $"ppu={(sprite == null ? 0 : sprite.pixelsPerUnit):0.##} " +
                      $"worldSize=({bounds.x:0.###}, {bounds.y:0.###})");

            if (world.Length < 2 || unitW <= 0f || bounds.x <= 0f)
            {
                continue;
            }

            var worldPerUnitX = (world.Max(p => p.x) - world.Min(p => p.x)) / unitW;
            var worldPerUnitY = (world.Max(p => p.y) - world.Min(p => p.y)) / unitH;
            var worldPerUnit = (worldPerUnitX + worldPerUnitY) / 2f;
            lines.Add($"    world units per slot unit: x={worldPerUnitX:0.####} y={worldPerUnitY:0.####} " +
                      $"avg={worldPerUnit:0.####}");

            var wantedWorldWidth = artworkWidthPx / DesignPxPerUnit * worldPerUnit;
            var wantedWorldHeight = artworkHeightPx / DesignPxPerUnit * worldPerUnit;
            var needed = DesignPxPerUnit * (bounds.x / wantedWorldWidth);
            lines.Add($"    artwork should be ({wantedWorldWidth:0.###}, {wantedWorldHeight:0.###}) " +
                      $"but is ({bounds.x:0.###}, {bounds.y:0.###})");
            lines.Add($"    => pixelsPerUnit that lines the ring up: {needed:0.##} " +
                      $"(currently {(sprite == null ? 0 : sprite.pixelsPerUnit):0.##})");
        }

        return string.Join("\n", lines);
    }

    private static SpriteRenderer? SpriteRendererOf(InventoryToolCrest pane)
    {
        var field = typeof(InventoryToolCrest).GetField("crestSprite",
            BindingFlags.Instance | BindingFlags.NonPublic);
        var target = field?.GetValue(pane) as Component;
        return target == null ? null : target.GetComponent<SpriteRenderer>();
    }
}
