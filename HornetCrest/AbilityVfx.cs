using System;
using HarmonyLib;
using HutongGames.PlayMaker.Actions;
using UnityEngine;

namespace HornetCrest;

internal static class AbilityVfx
{
    internal static float SpawnStrength = -1f;
    private static int _binding;
    internal static int MutedFlashes, SoftenedSpawns;

    internal static void Install(Harmony harmony)
    {
        harmony.Patch(AccessTools.Method(typeof(HeroController), "BindCompleted"),
            prefix: new HarmonyMethod(typeof(AbilityVfx), nameof(BeforeBind)),
            finalizer: new HarmonyMethod(typeof(AbilityVfx), nameof(AfterBind)));
        harmony.Patch(AccessTools.Method(typeof(BrightnessEffect), "ExtraEffectFadeTo"),
            prefix: new HarmonyMethod(typeof(AbilityVfx), nameof(Brightness)));
        harmony.Patch(AccessTools.Method(typeof(SpawnObjectFromGlobalPool), "OnEnter"),
            prefix: new HarmonyMethod(typeof(AbilityVfx), nameof(BeforeSpawn)),
            postfix: new HarmonyMethod(typeof(AbilityVfx), nameof(AfterSpawn)));
        harmony.Patch(AccessTools.Method(typeof(HeroShamanRuneEffect), "Refresh"),
            prefix: new HarmonyMethod(typeof(AbilityVfx), nameof(BeforeRune)),
            finalizer: new HarmonyMethod(typeof(AbilityVfx), nameof(AfterRune)));
        harmony.Patch(AccessTools.Method(typeof(ObjectPool), "Spawn", new[] {
            typeof(GameObject), typeof(Transform), typeof(Vector3), typeof(Quaternion), typeof(bool) }),
            postfix: new HarmonyMethod(typeof(AbilityVfx), nameof(PoolSpawned)));
    }

    private static void BeforeRune(HeroShamanRuneEffect __instance, out float __state)
    {
        __state = SpawnStrength;
        var scope = __instance.GetComponentInParent<AbilityVfxScope>();
        // The rune's separately spawned sparks are cosmetic; the rune and storm bodies stay native.
        if (scope != null && scope.Applies)
            SpawnStrength = scope.Strength >= .999f ? .25f : scope.Strength;
    }
    private static void AfterRune(float __state) => SpawnStrength = __state;
    private static void PoolSpawned(GameObject __result)
    {
        if (SpawnStrength >= 0f && __result != null) Soften(__result, SpawnStrength);
    }

    private static void BeforeBind(HeroController __instance, out bool __state)
    {
        __state = CrestTiers.IsWorn;
        if (!__state) return;
        _binding++;
        PrepareHero(__instance);
    }
    private static void AfterBind(bool __state) { if (__state) _binding--; }
    private static void Brightness(ref float brightness, ref float contrast)
    {
        if (_binding <= 0 || VfxSettings.Mode == VisualMode.Original) return;
        if (brightness > 1f && VfxSettings.Mode == VisualMode.Soft)
            CrestPulse.Play(HeroController.instance);
        brightness = Mathf.Min(brightness, 1f);
        contrast = Mathf.Min(contrast, 1f);
    }

    internal static void PrepareHero(HeroController hero)
    {
        foreach (var path in new[] { "Special Attacks/Silk Charge", "Special Attacks/Silk Charge DashBurst",
            "Special Attacks/Silk Charge WallBonk", "Effects/Silk Charge Particles", "Effects/Silk Charge Particles Zap" })
        {
            var t = hero.transform.Find(path);
            if (t != null) Soften(t.gameObject, .5f, true);
        }
        foreach (var field in new[] { "rageModeEffect", "reaperModeEffect" })
            if (AccessTools.Field(typeof(HeroController), field)?.GetValue(hero) is Component c)
                Soften(c.gameObject, .35f, true);
    }

    private static bool BeforeSpawn(SpawnObjectFromGlobalPool __instance, out float __state)
    {
        __state = SpawnStrength;
        var owner = __instance.Owner;
        var scope = owner == null ? null : owner.GetComponentInParent<AbilityVfxScope>();
        if (scope != null && scope.Applies) __state = scope.Strength;
        if (CrestTiers.IsWorn && owner == HeroController.instance?.gameObject)
        {
            if (__instance.Fsm.Name == "Bind") __state = .35f;
            else if (__instance.Fsm.Name == "Silk Specials" && __instance.State.Name.StartsWith("Silk Charge", StringComparison.Ordinal))
                __state = .5f;
        }
        if (__state < 0f || __instance.gameObject.Value == null) return true;
        // Pure white screen flashes are cosmetic. All damaging prefab spawns still run normally.
        if (!__instance.gameObject.Value.name.StartsWith("White Flash", StringComparison.Ordinal) ||
            VfxSettings.Mode == VisualMode.Original) return true;
        if (VfxSettings.Mode == VisualMode.Soft) CrestPulse.Play(HeroController.instance);
        MutedFlashes++;
        __instance.Finish();
        return false;
    }
    private static void AfterSpawn(SpawnObjectFromGlobalPool __instance, float __state)
    {
        if (__state < 0f || __instance.gameObject.Value == null ||
            __instance.gameObject.Value.name.StartsWith("White Flash", StringComparison.Ordinal)) return;
        var spawned = __instance.storeObject?.Value;
        if (spawned != null) { Soften(spawned, __state); SoftenedSpawns++; }
    }

    internal static void Soften(GameObject root, float strength, bool whileWorn = false)
    {
        var scope = root.GetComponent<AbilityVfxScope>() ?? root.AddComponent<AbilityVfxScope>();
        scope.Strength = strength; scope.WhileWorn = whileWorn; scope.Softened = true;
        foreach (var renderer in root.GetComponentsInChildren<Renderer>(true))
        {
            if (renderer is SpriteRenderer sr) LocalGlow.LearnScreen(sr);
            var visual = renderer.GetComponent<SoftAbilityVisual>() ?? renderer.gameObject.AddComponent<SoftAbilityVisual>();
            visual.Scope = scope;
        }
    }
}

internal sealed class AbilityVfxScope : MonoBehaviour
{
    internal float Strength = .4f;
    internal bool WhileWorn;
    internal bool Softened;
    internal bool Applies => WhileWorn ? CrestTiers.IsWorn : Softened;
    private void OnDisable() { if (!WhileWorn) Softened = false; }
}

/// <summary>Legacy opacity caps are exclusive to Low. Restore pooled renderers on reuse.</summary>
[DefaultExecutionOrder(30000)]
internal sealed class SoftAbilityVisual : MonoBehaviour
{
    internal AbilityVfxScope? Scope;
    private SpriteRenderer? _sprite;
    private tk2dBaseSprite? _tk;
    private Renderer? _renderer;
    private Material[]? _original, _dimmed;
    private Color _originalColor;
    private bool _captured;
    private bool _forceOff;
    internal LocalGlow? Glow;
    private bool _checkedGlow;
    internal bool LowApplied => _captured;
    private float VisualStrength
    {
        get
        {
            var label = name.ToLowerInvariant();
            return Mathf.Min(Scope!.Strength, label.Contains("glow") || label.Contains("flash") ||
                label.Contains("haze") || label.Contains("bloom") ? .08f : 1f);
        }
    }

    private void LateUpdate()
    {
        var mode = VfxSettings.Mode;
        if (Scope == null || !Scope.Applies || mode == VisualMode.Original) { Restore(); return; }
        if (mode == VisualMode.Soft)
        {
            if (_captured) Restore();
            if (!_checkedGlow)
            {
                var sprite=GetComponent<SpriteRenderer>();
                if (sprite != null) Glow=LocalGlow.For(sprite,Scope.name);
                _checkedGlow=true;
            }
            Glow?.Apply();
            return;
        }
        if (Glow?.Active == true) Glow.Restore();
        if (!_captured)
        {
            _sprite = GetComponent<SpriteRenderer>(); _tk = GetComponent<tk2dBaseSprite>();
            _renderer = GetComponent<Renderer>();
            _forceOff = _renderer != null && _renderer.forceRenderingOff;
            _originalColor = _sprite != null ? _sprite.color : _tk != null ? _tk.color : Color.white;
            if (_renderer != null)
            {
                _original = _renderer.sharedMaterials;
                _dimmed = new Material[_original.Length];
                for (var i = 0; i < _original.Length; i++)
                {
                    var mat = _original[i];
                    if (mat == null) continue;
                    var clone = _dimmed[i] = new Material(mat);
                    foreach (var property in new[] { "_Color", "_TintColor" })
                        if (clone.HasProperty(property))
                        {
                            // Additive shaders may ignore opacity: reduce their RGB energy too.
                            var color = clone.GetColor(property) * VisualStrength;
                            clone.SetColor(property, color);
                        }
                }
                _renderer.sharedMaterials = _dimmed;
            }
            _captured = true;
        }
        if (_renderer != null && name.IndexOf("Camera Bloom", StringComparison.OrdinalIgnoreCase) >= 0)
            _renderer.forceRenderingOff = true;
        // A cap cannot compound across frames and preserves native fade-out below the cap.
        Color Limit(Color color)
        {
            color.a = Mathf.Min(color.a, VisualStrength);
            color.r = Mathf.Min(color.r, VisualStrength);
            color.g = Mathf.Min(color.g, VisualStrength);
            color.b = Mathf.Min(color.b, VisualStrength);
            return color;
        }
        if (_sprite != null) _sprite.color = Limit(_sprite.color);
        else if (_tk != null) _tk.color = Limit(_tk.color);
    }

    private void Restore()
    {
        if (Glow?.Active == true) Glow.Restore();
        if (!_captured) return;
        if (_renderer != null) _renderer.forceRenderingOff = _forceOff;
        if (_sprite != null) _sprite.color = _originalColor;
        else if (_tk != null) _tk.color = _originalColor;
        if (_original != null && _renderer != null) _renderer.sharedMaterials = _original;
        if (_dimmed != null) foreach (var mat in _dimmed) if (mat != null) Destroy(mat);
        _original = _dimmed = null; _captured = false;
    }
    private void OnDisable() => Restore();
    private void OnDestroy() => Restore();
}
