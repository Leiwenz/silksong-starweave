using System;
using UnityEngine;
using UnityEngine.Events;
using Object = UnityEngine.Object;

namespace HornetCrest;

// These tiny local sprites have no colliders, animators, post effects or
// persistent object links. Their pool belongs to one equipped crest in one room.
internal static class StarSilk
{
    private static readonly SpriteRenderer?[] Blades = new SpriteRenderer?[StarCombat.Limit];
    private static readonly SpriteRenderer?[] Knots = new SpriteRenderer?[StarMeter.Capacity];
    private static readonly SpriteRenderer?[] Sparks = new SpriteRenderer?[8];
    private static readonly float[] Ages = new float[Sparks.Length];
    private static SpriteRenderer? _pulse;
    private static Transform? _root;
    private static GameObject? _source;
    private static Sprite? _needle, _knot, _halo;
    private static int _layer, _order, _next;
    private static float _z, _started;
    private static bool _shield;

    private static Transform Root(HeroController hero)
    {
        if (_root != null) return _root;
        var body = hero.GetComponent<Renderer>();
        _layer = body != null ? body.sortingLayerID : 0;
        _order = body != null ? body.sortingOrder + 2 : 2;
        _z = hero.transform.position.z - .03f;
        _root = new GameObject("HornetCrest Star Silk") { layer = hero.gameObject.layer }.transform;
        return _root;
    }

    // HealthManager reads its journal-kill policy from the DamageEnemies on the
    // source. The marker stays inactive and can never run a second damage pass.
    internal static GameObject Source(HeroController hero, Vector2 point)
    {
        if (_source == null)
        {
            _source = new GameObject("Star Needle Hit");
            _source.SetActive(false);
            _source.transform.SetParent(Root(hero), false);
            var marker = _source.AddComponent<DamageEnemies>();
            marker.enabled = false;
            marker.AwardJournalKill = true;
            marker.attackType = AttackTypes.NailBeam;
            marker.Tinked = new UnityEvent();
        }
        _source.transform.position = new Vector3(point.x, point.y, _z);
        return _source;
    }

    private static SpriteRenderer Show(HeroController hero, ref SpriteRenderer? item, Sprite sprite)
    {
        if (item == null)
        {
            var go = new GameObject(sprite.name) { layer = hero.gameObject.layer };
            go.transform.SetParent(Root(hero), false);
            item = go.AddComponent<SpriteRenderer>();
            item.sprite = sprite;
            item.sortingLayerID = _layer;
            item.sortingOrder = _order;
        }
        item.enabled = true;
        return item;
    }

    private static Color Tint(float alpha) => VfxSettings.Mode switch
    {
        VisualMode.Low => new Color(.73f, .86f, .94f, alpha * .72f),
        VisualMode.Original => new Color(1, 1, 1, alpha),
        _ => new Color(.96f, .99f, 1, alpha * .9f)
    };

    internal static void Draw(HeroController hero, int index, Vector2 point, Vector2 direction, float scale, float left)
    {
        if (_needle == null) _needle = Build("Star shuttle", 224, 40, 95f, .965f, Blade);
        var item = Show(hero, ref Blades[index], _needle);
        item.transform.SetPositionAndRotation(new Vector3(point.x, point.y, _z),
            Quaternion.Euler(0, 0, Mathf.Atan2(direction.y, direction.x) * Mathf.Rad2Deg));
        item.transform.localScale = Vector3.one * scale;
        item.color = Tint(Mathf.Clamp01(left / 1.5f));
    }

    internal static void Hide(int index)
    {
        var item = Blades[index];
        if (item != null) item.enabled = false;
    }

    private static Sprite KnotSprite =>
        _knot != null ? _knot : _knot = Build("Star knot", 64, 64, 118f, .5f, Knot);

    internal static void Spark(HeroController hero, Vector2 point, float now, bool enemy)
    {
        int i = _next++ % Sparks.Length;
        var item = Show(hero, ref Sparks[i], KnotSprite);
        item.transform.position = new Vector3(point.x, point.y, _z);
        item.transform.localRotation = Quaternion.Euler(0, 0, enemy ? 26f : 45f);
        Ages[i] = now;
    }

    internal static void Pulse(HeroController hero, float now, bool shield)
    {
        if (_halo == null) _halo = Build("Star veil", 160, 160, 62f, .5f, Ring);
        Show(hero, ref _pulse, _halo);
        _shield = shield;
        _started = now;
        Tick(hero, now, default);
    }

    internal static void Tick(HeroController hero, float now, StarMeter meter)
    {
        if (_root == null && meter.Knots == 0) return;
        var center = hero.transform.position;
        center.y += .16f;
        for (int i = 0; i < Knots.Length; i++)
        {
            var item = Knots[i];
            if (i >= meter.Knots)
            {
                if (item != null) item.enabled = false;
                continue;
            }
            item = Show(hero, ref Knots[i], KnotSprite);
            float angle = now * 1.72f + i * (2f * Mathf.PI / Knots.Length);
            float y = Mathf.Sin(angle);
            item.transform.position = new Vector3(center.x + 1.03f * Mathf.Cos(angle), center.y + .78f * y, _z);
            item.transform.localScale = Vector3.one * ((meter.Knots == Knots.Length ? 1f : .77f) + .09f * y);
            float remaining = meter.ExpiresAt - now;
            item.color = Tint(remaining > 2f ? 1f : .68f + .24f * Mathf.Cos(now * 8f));
        }
        if (_pulse != null && _pulse.enabled)
        {
            float phase = Mathf.Clamp01((now - _started) / .34f);
            _pulse.transform.position = new Vector3(center.x, center.y, _z);
            _pulse.transform.localScale = Vector3.one * (_shield ? .78f + phase * .73f : 1.2f - phase * .68f);
            _pulse.color = Tint(.92f * (1f - phase));
            if (phase >= 1f) _pulse.enabled = false;
        }
        for (int i = 0; i < Sparks.Length; i++)
        {
            var item = Sparks[i];
            if (item == null || !item.enabled) continue;
            float phase = Mathf.Clamp01((now - Ages[i]) / .14f);
            item.transform.localScale = Vector3.one * (1.35f - phase);
            item.color = Tint(1f - phase);
            if (phase >= 1f) item.enabled = false;
        }
    }

    internal static void Clear()
    {
        if (_root != null)
        {
            _root.gameObject.SetActive(false);
            Object.Destroy(_root.gameObject);
        }
        _root = null;
        _source = null;
        _pulse = null;
        Array.Clear(Blades, 0, Blades.Length);
        Array.Clear(Knots, 0, Knots.Length);
        Array.Clear(Sparks, 0, Sparks.Length);
        Release(ref _needle);
        Release(ref _knot);
        Release(ref _halo);
    }

    private static void Release(ref Sprite? sprite)
    {
        if (sprite == null) return;
        Object.Destroy(sprite.texture);
        Object.Destroy(sprite);
        sprite = null;
    }

    private static Sprite Build(string name, int width, int height, float ppu, float pivot,
        Func<float, float, Color> pixel)
    {
        var texture = new Texture2D(width, height, TextureFormat.RGBA32, false)
            { wrapMode = TextureWrapMode.Clamp, filterMode = FilterMode.Bilinear, hideFlags = HideFlags.HideAndDontSave };
        var pixels = new Color32[width * height];
        for (int y = 0; y < height; y++)
            for (int x = 0; x < width; x++)
                pixels[y * width + x] = pixel((x + .5f) / width, (y + .5f) / height);
        texture.SetPixels32(pixels);
        texture.Apply(false, true);
        var sprite = Sprite.Create(texture, new Rect(0, 0, width, height), new Vector2(pivot, .5f),
            ppu, 0, SpriteMeshType.FullRect);
        sprite.name = name;
        sprite.hideFlags = HideFlags.HideAndDontSave;
        return sprite;
    }

    private static Color Silk(float edge, float glow)
    {
        float core = Mathf.Clamp01(edge);
        return new Color(.23f + .74f * core, .68f + .31f * core, 1f, Mathf.Max(core, Mathf.Clamp01(glow)));
    }

    // A flat white point, a diamond eye and two tapering strands of silk.
    private static Color Blade(float x, float y)
    {
        float v = Mathf.Abs(y - .5f);
        float tail = Mathf.Clamp01(x / .46f);
        float tip = Mathf.Clamp01((.98f - x) / .37f);
        float eye = Mathf.Clamp01(1f - Mathf.Abs(x - .46f) / .083f);
        float strand = Mathf.Abs(v - eye * .15f - (1f - tail) * .19f);
        float d = strand - (.03f + .041f * tip) * tail * tip;
        return Silk((.02f - d) * 30f * tail, (.25f - strand) * 1.9f * tail * tip);
    }

    private static Color Knot(float x, float y)
    {
        float u = Mathf.Abs(x - .5f), v = Mathf.Abs(y - .5f);
        float cut = u + .8f * v + 6f * u * v;
        float diamond = Mathf.Abs(u + v - .24f);
        return Silk(Mathf.Max((.36f - cut) * 15f, (.029f - diamond) * 28f), (.48f - u - v) * 1.42f);
    }

    private static Color Ring(float x, float y)
    {
        x -= .5f;
        y -= .5f;
        float radius = Mathf.Sqrt(x * x + y * y);
        float arc = Mathf.Abs(Mathf.Sin(Mathf.Atan2(y, x) * 3f));
        float thread = Mathf.Min(Mathf.Abs(radius - .414f), Mathf.Abs(radius - .414f + .072f * arc));
        return Silk((.011f - thread) * 108f, (.051f - thread) * 5.7f);
    }
}
