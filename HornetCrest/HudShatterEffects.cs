using System;
using UnityEngine;

namespace HornetCrest;

/// <summary>Independent, pooled bursts cut from the exact lost structure layer.</summary>
internal sealed class HudShatterEffects
{
    private sealed class Burst
    {
        internal readonly SpriteRenderer[] Renderers = new SpriteRenderer[35];
        internal int Tier;
        internal float Age = 2f;
    }

    private readonly Burst[] _bursts = new Burst[8];
    private int _next;
    internal int ActiveCount { get; private set; }

    internal HudShatterEffects(Transform parent, string sortingLayer, int order)
    {
        var root = new GameObject("ShatterEffects");
        root.layer = parent.gameObject.layer;
        root.transform.SetParent(parent, false);
        var mask = root.AddComponent<SpriteMask>();
        mask.sprite = HudAnimationAssets.Mask;
        mask.alphaCutoff = 0.1f;
        mask.isCustomRangeActive = true;
        mask.frontSortingLayerID = mask.backSortingLayerID = SortingLayer.NameToID(sortingLayer);
        mask.frontSortingOrder = order;
        mask.backSortingOrder = order - 1;
        for (var i = 0; i < _bursts.Length; i++)
        {
            var burst = _bursts[i] = new Burst();
            for (var j = 0; j < burst.Renderers.Length; j++)
            {
                var go = new GameObject($"Burst{i}_{j}");
                go.layer = root.layer;
                go.transform.SetParent(root.transform, false);
                var r = burst.Renderers[j] = go.AddComponent<SpriteRenderer>();
                r.sortingLayerName = sortingLayer;
                r.sortingOrder = order;
                r.maskInteraction = SpriteMaskInteraction.VisibleOutsideMask;
                r.enabled = false;
            }
        }
    }

    internal void Emit(int tier)
    {
        if (tier < 1 || tier > 8) return;
        var b = _bursts[_next++ % _bursts.Length];
        b.Tier = tier - 1;
        b.Age = 0;
        Plugin.Log($"hud shatter: lost={tier}");
    }

    internal void Clear()
    {
        ActiveCount = 0;
        foreach (var b in _bursts)
        {
            b.Age = 2f;
            foreach (var r in b.Renderers) if (r != null) r.enabled = false;
        }
    }

    internal void Tick(float delta, float hudAlpha)
    {
        ActiveCount = 0;
        foreach (var b in _bursts)
        {
            b.Age += delta;
            var age = b.Age;
            if (age > 1.1f)
            {
                foreach (var r in b.Renderers) if (r != null) r.enabled = false;
                continue;
            }
            ActiveCount++;
            var n = b.Tier;
            var group = HudAnimationAssets.Data.lossGroups[n];
            for (var j = 0; j < 6; j++)
            {
                var p = group.pieces[j];
                var x = p.x + p.width * 0.5f;
                var y = p.y + p.height * 0.5f;
                Draw(b.Renderers[j], HudAnimationAssets.LossPieces[n][j],
                    x + (x - 101f) * .55f * age, y + (y - 94f) * .4f * age + 45f * age * age,
                    (Random(n, j) - .5f) * age * .9f, 1f, (1f - age / .85f) * hudAlpha);
                var a = group.anchors[j];
                Draw(b.Renderers[7 + j], HudAnimationAssets.Crack, a.x, a.y, 0f, 1f,
                    Mathf.Clamp01(1f - age / .25f) * hudAlpha);
            }
            var angle = (112f + n % 4 * 18f) * Mathf.Deg2Rad;
            Draw(b.Renderers[6], HudAnimationAssets.LostBlades[n], Mathf.Cos(angle) * age * 65f,
                Mathf.Sin(angle) * age * 65f + age * age * 50f, 0f, 1f,
                Mathf.Clamp01(1f - age / .5f) * hudAlpha);
            for (var j = 0; j < 22; j++)
            {
                var seed = Random(n + 1, j);
                var a = group.anchors[j % group.anchors.Length];
                angle = Mathf.Atan2(a.y - 94f, a.x - 101f) + seed - .5f;
                var v = 38f + seed * 75f;
                Draw(b.Renderers[13 + j], HudAnimationAssets.Particles[j % 4],
                    a.x + Mathf.Cos(angle) * v * age, a.y + Mathf.Sin(angle) * v * age + 85f * age * age,
                    seed * 5f + age * (seed - .5f) * 11f, (6f + seed * 7f) / 23f,
                    Mathf.Clamp01(1f - age / (.65f + seed * .4f)) * hudAlpha);
            }
        }
    }

    private static float Random(int i, int j)
    {
        var value = Math.Sin(i * 127.1 + j * 311.7) * 43758.5453;
        return (float)(value - Math.Floor(value));
    }

    private static void Draw(SpriteRenderer r, Sprite sprite, float x, float y, float angle, float scale, float alpha)
    {
        if (r == null) return;
        r.enabled = alpha > .001f;
        r.sprite = sprite;
        r.color = new Color(1, 1, 1, Mathf.Clamp01(alpha));
        r.transform.localPosition = new Vector3(x, -y, 0);
        r.transform.localRotation = Quaternion.Euler(0, 0, -angle * Mathf.Rad2Deg);
        r.transform.localScale = Vector3.one * scale;
    }
}
