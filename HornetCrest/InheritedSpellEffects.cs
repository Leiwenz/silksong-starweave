using System;
using System.Linq;
using GlobalSettings;
using HarmonyLib;
using HutongGames.PlayMaker;
using HutongGames.PlayMaker.Actions;
using UnityEngine;

namespace HornetCrest;

internal static class InheritedSpellEffects
{
    internal static int CastCount { get; private set; }
    internal static int DashCount { get; private set; }
    private static PlayMakerFSM? Specials(HeroController h) => h.GetComponents<PlayMakerFSM>().FirstOrDefault(f => f.FsmName == "Silk Specials");

    internal static void Trigger(HeroController hero)
    {
        if (!CrestInheritance.Has("Spell")) return;
        // Native effect prefabs can coexist. Driving the player's spell FSM twice would cancel
        // the first spell and steal control from the bind burst.
        var sphere = hero.transform.Find("Special Attacks/Sphere Ball");
        var specials = Specials(hero);
        if (sphere == null || specials == null) { Plugin.LogError("inheritance: native spell sources missing"); return; }
        var bubble = UnityEngine.Object.Instantiate(sphere.gameObject, sphere.parent);
        bubble.name = "Inherited Silk Storm";
        bubble.transform.localPosition = sphere.localPosition;
        AbilityVfx.Soften(bubble, 1f);
        bubble.SetActive(true);
        UnityEngine.Object.Destroy(bubble, .65f);

        var spawn = specials.FsmStates.First(s => s.Name == "Blast Enemy").Actions.OfType<SpawnObjectFromGlobalPool>().First();
        var prefab = spawn.gameObject.Value;
        var origin = hero.transform.position;
        var enemies = Physics2D.OverlapCircleAll(origin, 8f)
            .Select(c => c.GetComponentInParent<HealthManager>()).Where(h => h != null && h.hp > 0)
            .Distinct().Where(h => !Physics2D.Linecast(origin, h.transform.position, 1 << 8))
            .OrderBy(h => (h.transform.position - origin).sqrMagnitude).Take(3).ToArray();
        for (var i = 0; i < 3; i++)
        {
            var position = i < enemies.Length ? enemies[i].transform.position : origin +
                Quaternion.Euler(0, 0, i * 120f + UnityEngine.Random.Range(-20f, 20f)) * Vector3.right * UnityEngine.Random.Range(3.5f, 8f);
            if (i >= enemies.Length && Physics2D.Linecast(origin, position, 1 << 8)) continue;
            var previousStrength = AbilityVfx.SpawnStrength;
            try
            {
                AbilityVfx.SpawnStrength = 1f;
                AbilityVfx.Soften(prefab.Spawn(position), 1f);
            }
            finally { AbilityVfx.SpawnStrength = previousStrength; }
        }
        // The normal bind burst already communicates the cast; omit the duplicate bright cast burst.
        CastCount++;
        Plugin.Log($"inheritance bind spells: storm+rune together casts={CastCount} silk={PlayerData.instance.silk}");
    }

    internal static bool TryDash(HeroController hero)
    {
        if (!CrestInheritance.Has("Spell")) return false;
        var fsm = Specials(hero);
        if (fsm == null || !fsm.isActiveAndEnabled) return false;
        if (fsm.ActiveStateName != "Idle" && fsm.ActiveStateName != "Check Init" && fsm.ActiveStateName != "Cancel Frame") return false;
        // Keep normal facing selection, air-dash budget and input queue semantics.
        var input = hero.inputHandler.inputActions;
        if (hero.cState.wallSliding) hero.FlipSprite();
        else if (input.Right.IsPressed && !input.Left.IsPressed) hero.FaceRight();
        else if (input.Left.IsPressed && !input.Right.IsPressed) hero.FaceLeft();
        if (!hero.cState.onGround) AccessTools.Field(typeof(HeroController), "airDashed").SetValue(hero, true);
        AccessTools.Field(typeof(HeroController), "dashQueueSteps").SetValue(hero, 0);
        AccessTools.Field(typeof(HeroController), "startWithDash").SetValue(hero, false);
        hero.CancelAttack();
        AccessTools.Method(typeof(HeroController), "CancelBounce").Invoke(hero, null);
        AccessTools.Method(typeof(HeroController), "CancelHeroJump").Invoke(hero, null);
        hero.RelinquishControlNotVelocity();
        hero.StopAnimationControl();
        hero.SetDashCooldownTimer();
        AbilityVfx.PrepareHero(hero);
        // Enter after the native resource deduction; all movement, collision, invulnerability,
        // animation and cleanup below this point remain the original Silk Charge implementation.
        fsm.SetState("Silk Charge Kick Up?");
        DashCount++;
        Plugin.Log($"inheritance silk dash: count={DashCount} silk={PlayerData.instance.silk}");
        return true;
    }
}
