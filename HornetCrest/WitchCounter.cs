using UnityEngine;

namespace HornetCrest;

/// <summary>
/// Adds the Witch crest's bind counter to our bind: a radial burst of roots that lashes nearby
/// enemies and heals one Mask per enemy hit.
///
/// The whole thing already exists in the hero prefab as an inactive object named "Witch Bind"
/// carrying <see cref="WitchBindEffects"/> (heals on damaging an enemy, capped by GetWitchHealCap),
/// four circle-collider damagers and a DisableAfterTime that switches it back off. There is no crest
/// check inside it at all - on the real Witch crest the bind state machine is what activates it, so
/// activating it ourselves is the entire job. Its Awake has never run while the object sits
/// inactive, and Unity runs Awake before OnEnable on first activation, so the component sets itself
/// up correctly.
/// </summary>
internal static class WitchCounter
{
    private static WitchBindEffects? _effects;

    public static void Trigger(HeroController hero)
    {
        if (_effects == null || !_effects.transform.IsChildOf(hero.transform))
        {
            _effects = hero.GetComponentInChildren<WitchBindEffects>(true);
            Plugin.Log(_effects == null
                ? "witch counter: WitchBindEffects not found on the hero"
                : $"witch counter: bound to '{_effects.gameObject.name}'");
        }

        if (_effects == null)
        {
            return;
        }

        var go = _effects.gameObject;
        AbilityVfx.Soften(go, .4f, true);
        go.SetActive(false);
        go.SetActive(true);
        Plugin.Log($"witch counter: '{go.name}' fired, active={go.activeSelf} healCapLeft={_effects.healCapLeft}");
    }

    /// <summary>Reports whether the burst is still running, for verification from the log.</summary>
    public static string Describe()
    {
        return _effects == null
            ? "<not bound yet>"
            : $"'{_effects.gameObject.name}' active={_effects.gameObject.activeSelf} healCapLeft={_effects.healCapLeft}";
    }
}
