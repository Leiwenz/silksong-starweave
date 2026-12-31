using System;
using System.Collections.Generic;
using GlobalSettings;
using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Fires the Shaman's energy wave as a SEPARATE projectile on top of the normal swing.
///
/// The first attempt made the slash object itself fly forward, which forced the melee attack and the
/// wave to share one hitbox and therefore one range - so the crest could have the Reaper's reach or
/// the Shaman's, never both. Here they are two objects: the swing stays at the Reaper's reach, and a
/// clone of the Shaman's slash object is spawned and flies out to the Shaman's reach, carrying its
/// own artwork, its own hitbox and its own NailSlashTravel.
/// </summary>
internal static class SwordQiProjectile
{
    private const string CloneName = "HornetCrestSwordQi";

    private sealed class Link
    {
        public NailSlash Origin = null!;
        public GameObject Template = null!;
        public Action Handler = null!;
    }

    private static readonly List<Link> Links = new();
    private static Transform? _parent;

    /// <summary>Subscribes to the crest's swings so each one also releases a wave.</summary>
    public static void Install(HeroController.ConfigGroup ours, HeroController.ConfigGroup? shaman)
    {
        Uninstall();

        if (!CrestTiers.HasSwordQi || !HornetCrestPlugin.ShamanSwordQi || shaman == null || ours.ActiveRoot == null)
        {
            return;
        }

        _parent = ours.ActiveRoot.transform;

        foreach (var (field, template) in WaveSources(shaman))
        {
            var originGo = AttackRangeTransfer.GetObject(ours, field);
            var origin = originGo == null ? null : originGo.GetComponent<NailSlash>();
            if (origin == null || template == null)
            {
                continue;
            }

            var link = new Link { Origin = origin, Template = template };
            link.Handler = () => Fire(link);
            origin.AttackStarting += link.Handler;
            Links.Add(link);
        }

        Plugin.Log($"swordqi: {Links.Count} wave emitters armed");
    }

    public static void Uninstall()
    {
        foreach (var link in Links)
        {
            if (link.Origin != null)
            {
                link.Origin.AttackStarting -= link.Handler;
            }
        }

        Links.Clear();
        SwordQiSequenceGuard.Invalidate();
    }

    private static IEnumerable<(string Field, GameObject? Template)> WaveSources(HeroController.ConfigGroup shaman)
    {
        yield return ("normal", shaman.NormalSlashObject);
        yield return ("alt", shaman.AlternateSlashObject);
        yield return ("up", shaman.UpSlashObject);
        yield return ("down", shaman.DownSlashObject);
        yield return ("wall", shaman.WallSlashObject);
    }

    private static void Fire(Link link)
    {
        try
        {
            if (!CrestTiers.HasSwordQi || _parent == null || link.Template == null)
            {
                return;
            }

            // A fresh clone per swing: it brings the Shaman's sprite collection, animation library,
            // hitbox and its own NailSlashTravel, so the wave looks and reaches exactly like the
            // Shaman's. Parenting to the active attack root keeps it under the hero, so it inherits
            // her facing.
            var clone = UnityEngine.Object.Instantiate(link.Template, _parent);
            clone.name = CloneName;
            clone.transform.localPosition = link.Template.transform.localPosition;
            clone.transform.localScale = link.Template.transform.localScale;

            var slash = clone.GetComponent<NailSlash>();
            if (slash == null)
            {
                UnityEngine.Object.Destroy(clone);
                return;
            }

            slash.StartSlash();

            // The wave outlives its animation; the travel handles the flight itself.
            UnityEngine.Object.Destroy(clone, 2f);
            SwordQiSequenceGuard.Attach(clone);
        }
        catch (Exception e)
        {
            Plugin.LogError($"swordqi fire failed: {e}");
        }
    }
}
