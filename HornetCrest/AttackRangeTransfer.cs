using System;
using System.Collections.Generic;
using System.Linq;
using GlobalSettings;
using UnityEngine;

namespace HornetCrest;

/// <summary>Which artwork the flying wave uses.</summary>
internal enum SwordQiVisual
{
    /// <summary>The Wanderer's own slash arc, stretched to cover the hitbox.</summary>
    Wanderer,

    /// <summary>The Shaman's energy wave, borrowed from its slash objects while our crest is equipped.</summary>
    Shaman,
}

/// <summary>How the down attacks inherit the Reaper's reach.</summary>
internal enum DownAttackMode
{
    /// <summary>Keep the Wanderer's own (short) down-slash.</summary>
    Off,

    /// <summary>
    /// Take the Reaper down-attack hitbox but flatten everything above Hornet to y=0. The Reaper's
    /// downward move is a dive whose hitbox wraps around her body, which makes no sense on a
    /// stationary slash; this keeps its width and depth and drops the part that hits beside and
    /// above her.
    /// </summary>
    ClampedToBelow,

    /// <summary>The Reaper dive hitbox verbatim, wrap-around included.</summary>
    RawDive,
}

/// <summary>
/// Gives the crest the Reaper's attack reach while it keeps the Wanderer's moveset, and stretches
/// the slash sprite so what you see matches what actually hits.
///
/// Reach is not a single number. Every attack is a child object of the hero carrying a NailSlash
/// (the swing) with a PolygonCollider2D (the hitbox) and a <c>scale</c> field that NailAttackBase
/// copies onto transform.localScale each time the swing starts. The effective hitbox is therefore
/// <c>polygon * scale</c>, and the sprite is drawn with that same scale.
///
/// The crest shares the Wanderer attack group, so the transfer is applied to the Wanderer group's
/// objects while our crest is equipped and reverted when it is not.
/// </summary>
internal static class AttackRangeTransfer
{
    private static readonly string[] AttackFields =
    {
        "normal", "alt", "up", "wall", "dashStab", "dashStabAlt",
    };

    private static readonly string[] DownFields = { "down", "altDown" };

    /// <summary>Fields with no Reaper counterpart borrow the shape of another Reaper attack.</summary>
    private static readonly Dictionary<string, string> SourceFallback = new()
    {
        { "altDown", "down" },
        { "dashStabAlt", "dashStab" },
    };

    /// <summary>Travel distances fall back to the Shaman's own numbers if its group is unavailable.</summary>
    private static readonly Dictionary<string, (Vector2 Distance, float Duration)> TravelFallback = new()
    {
        { "normal", (new Vector2(-4.40f, 0f), 0.25f) },
        { "alt", (new Vector2(-4.40f, 0f), 0.25f) },
        { "up", (new Vector2(0f, 3.60f), 0.25f) },
        { "down", (new Vector2(-1.18f, -3.45f), 0.20f) },
        { "altDown", (new Vector2(-1.18f, -3.45f), 0.20f) },
        { "wall", (new Vector2(-4.40f, 0f), 0.25f) },
    };

    private sealed class Snapshot
    {
        public Vector2[] Points = Array.Empty<Vector2>();
        public Vector2 Offset;
        public Vector3 Scale;
        public tk2dSpriteCollectionData? Collection;
        public tk2dSpriteAnimation? AnimLibrary;
    }

    private static readonly Dictionary<PolygonCollider2D, Snapshot> Originals = new();
    private static bool _applied;

    private static IEnumerable<string> Fields()
    {
        foreach (var field in AttackFields)
        {
            yield return field;
        }

        if (HornetCrestPlugin.DownRange == DownAttackMode.Off)
        {
            yield break;
        }

        foreach (var field in DownFields)
        {
            yield return field;
        }
    }

    /// <summary>Forces the next Set() call to re-evaluate (used when the hero instance changes).</summary>
    public static void Invalidate()
    {
        _applied = false;
    }

    internal static void Reset()
    {
        Set(false);
        Originals.Clear();
        _applied = false;
    }

    /// <summary>Applies or reverts the Reaper reach. Safe to call every frame.</summary>
    public static void Set(bool useReaperReach)
    {
        if (_applied == useReaperReach)
        {
            return;
        }

        if (!TryGetGroups(out var wanderer, out var reaper, out var shaman))
        {
            return;
        }

        var changed = 0;
        foreach (var field in Fields())
        {
            var targetGo = GetObject(wanderer, field);
            var targetPoly = targetGo == null ? null : targetGo.GetComponent<PolygonCollider2D>();
            if (targetGo == null || targetPoly == null)
            {
                continue;
            }

            if (!Originals.TryGetValue(targetPoly, out var snapshot))
            {
                snapshot = new Snapshot
                {
                    Points = targetPoly.points,
                    Offset = targetPoly.offset,
                    Scale = GetScaleField(targetGo),
                    Collection = targetGo.GetComponent<tk2dSprite>()?.Collection,
                    AnimLibrary = targetGo.GetComponent<tk2dSpriteAnimator>()?.Library,
                };
                Originals[targetPoly] = snapshot;
            }

            if (!useReaperReach)
            {
                targetPoly.points = snapshot.Points;
                targetPoly.offset = snapshot.Offset;
                SetScaleField(targetGo, snapshot.Scale);
                ApplyQiVisual(targetGo, null, snapshot, useShamanArt: false);
                DestroyDriver(targetGo);
                changed++;
                continue;
            }

            var sourceField = SourceFallback.TryGetValue(field, out var alt) && GetObject(reaper, alt) != null
                ? alt
                : field;
            var sourceGo = GetObject(reaper, sourceField);
            var sourcePoly = sourceGo == null ? null : sourceGo.GetComponent<PolygonCollider2D>();
            if (sourceGo == null || sourcePoly == null)
            {
                continue;
            }

            Apply(targetGo, targetPoly, sourceGo, sourcePoly, field, snapshot);
            changed++;        }

        _applied = useReaperReach;

        Plugin.Log($"attack reach -> {(useReaperReach ? "Reaper" : "Wanderer")} ({changed} attacks, {Originals.Count} cached)");
    }

    private static void Apply(
        GameObject targetGo,
        PolygonCollider2D targetPoly,
        GameObject sourceGo,
        PolygonCollider2D sourcePoly,
        string field,
        Snapshot snapshot)
    {
        var sourceScale = GetEffectiveScale(sourceGo, sourcePoly);
        var origin = targetGo.transform.localPosition;
        var delta = (Vector2)sourceGo.transform.localPosition - (Vector2)origin;

        // Desired hitbox in hero space: exactly the Reaper's shape and placement.
        var desired = new Vector2[sourcePoly.points.Length];
        for (var i = 0; i < desired.Length; i++)
        {
            desired[i] = new Vector2(
                sourcePoly.points[i].x * sourceScale.x,
                sourcePoly.points[i].y * sourceScale.y) + delta;
        }

        if (DownFields.Contains(field) && HornetCrestPlugin.DownRange == DownAttackMode.ClampedToBelow)
        {
            for (var i = 0; i < desired.Length; i++)
            {
                desired[i].y = Mathf.Min(desired[i].y, 0f);
            }
        }

        // Scale the sprite so its drawn size covers the hitbox, then divide the polygon by that same
        // scale so the effective hitbox still equals the Reaper's.
        //
        // The sprite size is taken from the crest's OWN polygon rather than from the renderer: the
        // vanilla slash art is authored to match its hitbox, so the polygon extent is the sprite size
        // in local units. Querying MeshRenderer.localBounds instead was a bug - tk2d rebuilds the
        // slash mesh per animation frame, so a later re-apply (crest switched away and back) could
        // read a tiny frame and blow the scale up to hundreds.
        var wanted = Extent(desired);
        var sprite = Extent(snapshot.Points);
        var newScale = snapshot.Scale;
        if (HornetCrestPlugin.MatchVisualToHitbox && sprite.x > 0.0001f)
        {
            // Uniform stretch, driven by the reach axis. Scaling each axis to the hitbox bounding box
            // separately stretched the Wanderer's flat crescent vertically by ~2.5x, which reads as a
            // smeared blob. One factor keeps the art's proportions and still covers the reach.
            var factor = wanted.x / sprite.x;
            newScale = new Vector3(snapshot.Scale.x * factor, snapshot.Scale.y * factor, snapshot.Scale.z);
        }
        else
        {
            newScale = new Vector3(
                Sign(snapshot.Scale.x) * Mathf.Abs(snapshot.Scale.x),
                Sign(snapshot.Scale.y) * Mathf.Abs(snapshot.Scale.y),
                snapshot.Scale.z);
        }

        var points = new Vector2[desired.Length];
        for (var i = 0; i < desired.Length; i++)
        {
            points[i] = new Vector2(
                Divide(desired[i].x, newScale.x),
                Divide(desired[i].y, newScale.y));
        }

        targetPoly.points = points;
        targetPoly.offset = Vector2.zero;
        SetScaleField(targetGo, newScale);

        Plugin.Log($"  {field}: hitbox={wanted.x:0.00}x{wanted.y:0.00} sprite={sprite.x:0.00}x{sprite.y:0.00} " +
                   $"scale=({snapshot.Scale.x:0.00},{snapshot.Scale.y:0.00})->({newScale.x:0.00},{newScale.y:0.00}) " +
                   $"pts={points.Length}");
    }

    private static float Divide(float value, float divisor) =>
        Mathf.Abs(divisor) < 0.0001f ? value : value / divisor;

    private static float Sign(float value) => value < 0f ? -1f : 1f;

    private static Vector2 Extent(IReadOnlyList<Vector2> points)
    {
        if (points.Count == 0)
        {
            return Vector2.zero;
        }

        var minX = float.MaxValue;
        var maxX = float.MinValue;
        var minY = float.MaxValue;
        var maxY = float.MinValue;
        foreach (var p in points)
        {
            minX = Math.Min(minX, p.x);
            maxX = Math.Max(maxX, p.x);
            minY = Math.Min(minY, p.y);
            maxY = Math.Max(maxY, p.y);
        }

        return new Vector2(maxX - minX, maxY - minY);
    }

    // ------------------------------------------------------------ sword qi

    /// <summary>
    /// Turns the swing into the Shaman's flying energy wave by sliding the slash object forward.
    /// Distances are read from the live Shaman group so they stay correct across game patches.
    /// </summary>
    private static void ApplySwordQi(
        GameObject targetGo,
        string field,
        HeroController.ConfigGroup? shaman,
        Snapshot snapshot)
    {
        if (!HornetCrestPlugin.ShamanSwordQi)
        {
            return;
        }

        var shamanGo = GetObject(shaman, field);

        if (!TravelFallback.TryGetValue(field, out var travel))
        {
            return;
        }

        var shamanTravel = shamanGo == null ? null : shamanGo.GetComponent<NailSlashTravel>();
        var distance = (shamanTravel != null ? shamanTravel.travelDistance : travel.Distance)
                       * HornetCrestPlugin.SwordQiTravelScale;
        var duration = shamanTravel != null ? shamanTravel.travelDuration : travel.Duration;

        if (distance.sqrMagnitude < 0.0001f)
        {
            return;
        }

        var driver = targetGo.GetComponent<SwordQiDriver>();
        if (driver == null)
        {
            driver = targetGo.AddComponent<SwordQiDriver>();
        }

        driver.Distance = distance;
        driver.Duration = duration > 0f ? duration : travel.Duration;
    }

    /// <summary>Swaps the slash artwork between the Wanderer's and the Shaman's, and back.</summary>
    private static void ApplyQiVisual(GameObject targetGo, GameObject? sourceGo, Snapshot snapshot, bool useShamanArt)
    {
        var sprite = targetGo.GetComponent<tk2dSprite>();
        var animator = targetGo.GetComponent<tk2dSpriteAnimator>();

        if (!useShamanArt)
        {
            if (sprite != null && snapshot.Collection != null)
            {
                sprite.Collection = snapshot.Collection;
            }

            if (animator != null && snapshot.AnimLibrary != null)
            {
                animator.Library = snapshot.AnimLibrary;
            }

            return;
        }

        if (sourceGo == null)
        {
            return;
        }

        var sourceSprite = sourceGo.GetComponent<tk2dSprite>();
        var sourceAnimator = sourceGo.GetComponent<tk2dSpriteAnimator>();

        if (animator != null && sourceAnimator != null && sourceAnimator.Library != null)
        {
            animator.Library = sourceAnimator.Library;
        }

        if (sprite != null && sourceSprite != null && sourceSprite.Collection != null)
        {
            sprite.Collection = sourceSprite.Collection;
        }
    }

    private static void DestroyDriver(GameObject targetGo)
    {
        var driver = targetGo.GetComponent<SwordQiDriver>();
        if (driver == null)
        {
            return;
        }

        driver.Restore();
        UnityEngine.Object.Destroy(driver);
    }

    private static Vector3 RestPosition(Transform t) => t.localPosition;

    // ------------------------------------------------------------- helpers

    private static Vector2 GetEffectiveScale(GameObject go, PolygonCollider2D poly)
    {
        var scale = GetScaleField(go);
        if (Mathf.Abs(scale.x) > 0.0001f || Mathf.Abs(scale.y) > 0.0001f)
        {
            return new Vector2(scale.x, scale.y);
        }

        var t = poly.transform.localScale;
        return new Vector2(
            Mathf.Abs(t.x) < 0.0001f ? 1f : t.x,
            Mathf.Abs(t.y) < 0.0001f ? 1f : t.y);
    }

    private static Vector3 GetScaleField(GameObject go)
    {
        var slash = go.GetComponent<NailSlash>();
        return slash != null ? slash.scale : go.transform.localScale;
    }

    private static void SetScaleField(GameObject go, Vector3 scale)
    {
        var slash = go.GetComponent<NailSlash>();
        if (slash != null)
        {
            slash.scale = scale;
        }
        else
        {
            go.transform.localScale = scale;
        }
    }

    /// <summary>Unscaled size of whatever the slash draws, in the slash object's local space.</summary>
    private static Vector2 GetSpriteSize(GameObject go)
    {
        var renderer = go.GetComponent<MeshRenderer>();
        if (renderer != null)
        {
            var size = renderer.localBounds.size;
            if (size.x > 0.0001f && size.y > 0.0001f)
            {
                return new Vector2(size.x, size.y);
            }
        }

        var mesh = go.GetComponent<MeshFilter>();
        if (mesh != null && mesh.sharedMesh != null)
        {
            var size = mesh.sharedMesh.bounds.size;
            if (size.x > 0.0001f && size.y > 0.0001f)
            {
                return new Vector2(size.x, size.y);
            }
        }

        return Vector2.zero;
    }

    private static bool TryGetGroups(
        out HeroController.ConfigGroup wanderer,
        out HeroController.ConfigGroup reaper,
        out HeroController.ConfigGroup? shaman)
    {
        wanderer = null!;
        reaper = null!;
        shaman = null;

        var hc = HeroController.instance;
        if (hc?.configs == null)
        {
            return false;
        }

        var wandererConfig = InheritedMoveset.Config ?? Gameplay.WandererCrest?.HeroConfig;
        var reaperConfig = Gameplay.ReaperCrest?.HeroConfig;
        var shamanConfig = Gameplay.SpellCrest?.HeroConfig;

        foreach (var group in hc.configs)
        {
            if (group?.Config == null)
            {
                continue;
            }

            if (group.Config == wandererConfig)
            {
                wanderer = group;
            }
            else if (group.Config == reaperConfig)
            {
                reaper = group;
            }
            else if (group.Config == shamanConfig)
            {
                shaman = group;
            }
        }

        return wanderer != null && reaper != null;
    }

    internal static GameObject? GetObject(HeroController.ConfigGroup? group, string field)
    {
        if (group == null)
        {
            return null;
        }

        return field switch
        {
            "normal" => group.NormalSlashObject,
            "alt" => group.AlternateSlashObject,
            "up" => group.UpSlashObject,
            "altUp" => group.AltUpSlashObject,
            "down" => group.DownSlashObject,
            "altDown" => group.AltDownSlashObject,
            "wall" => group.WallSlashObject,
            "dashStab" => group.DashStab,
            "dashStabAlt" => group.DashStabAlt,
            _ => null,
        };
    }

    /// <summary>Dumps the reach comparison so the transfer can be verified from the log.</summary>
    public static void LogComparison()
    {
        if (!TryGetGroups(out var wanderer, out var reaper, out var shaman))
        {
            Plugin.Log("range compare: attack groups not found");
            return;
        }

        foreach (var field in AttackFields.Concat(DownFields))
        {
            var targetGo = GetObject(wanderer, field);
            var target = targetGo == null ? null : targetGo.GetComponent<PolygonCollider2D>();
            var sourceField = SourceFallback.TryGetValue(field, out var alt) && GetObject(reaper, alt) != null ? alt : field;
            var sourceGo = GetObject(reaper, sourceField);
            var source = sourceGo == null ? null : sourceGo.GetComponent<PolygonCollider2D>();

            var skipped = DownFields.Contains(field) && HornetCrestPlugin.DownRange == DownAttackMode.Off
                ? "  (off)"
                : string.Empty;

            Plugin.Log($"  {field,-12} wanderer={ExtentText(target, GetEffectiveScaleOrOne(targetGo))}  " +
                       $"reaper({sourceField})={ExtentText(source, GetEffectiveScaleOrOne(sourceGo))}" +
                       $"{SwordQiText(shaman, field)}{skipped}");
        }
    }

    private static string SwordQiText(HeroController.ConfigGroup? shaman, string field)
    {
        var go = GetObject(shaman, field);
        var travel = go == null ? null : go.GetComponent<NailSlashTravel>();
        return travel == null ? string.Empty : $"  qi={travel.travelDistance}/{travel.travelDuration}s";
    }

    private static Vector2 GetEffectiveScaleOrOne(GameObject? go)
    {
        if (go == null)
        {
            return Vector2.one;
        }

        var poly = go.GetComponent<PolygonCollider2D>();
        return poly == null ? Vector2.one : GetEffectiveScale(go, poly);
    }

    private static string ExtentText(PolygonCollider2D? collider, Vector2 scale)
    {
        if (collider == null)
        {
            return "<none>";
        }

        var points = collider.points.Select(p => new Vector2(p.x * scale.x, p.y * scale.y)).ToArray();
        var size = Extent(points);
        var minX = points.Min(p => p.x);
        var minY = points.Min(p => p.y);
        return $"x[{minX:0.00},{minX + size.x:0.00}] y[{minY:0.00},{minY + size.y:0.00}]";
    }
}
