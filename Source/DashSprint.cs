using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using BepInEx.Logging;
using HarmonyLib;
using UnityEngine;

namespace MiyabiHornetCrestCompat;

// Restore the sprint request omitted when HornetCrest bypasses HeroDash/FinishedDashing.
// Never force movement/control flags: the original Sprint FSM owns all movement and eligibility.
internal static class DashSprint
{
    private static readonly Dictionary<HeroController, float> pending = new();
    private static MonoBehaviour host = null!;
    private static ManualLogSource log = null!;
    private static readonly FieldInfo inputField = AccessTools.Field(typeof(HeroController), "inputHandler");

    internal static void Install(Harmony harmony, Assembly assembly, MonoBehaviour owner, ManualLogSource logger)
    {
        host = owner; log = logger;
        var dash = AccessTools.Method(assembly.GetType("HornetCrest.InheritedSpellEffects"), "TryDash");
        if (dash == null) throw new MissingMethodException("InheritedSpellEffects.TryDash");
        harmony.Patch(dash, postfix: new HarmonyMethod(typeof(DashSprint), nameof(Started)));
        harmony.Patch(AccessTools.Method(typeof(HeroController), "SilkChargeEnd"),
            postfix: new HarmonyMethod(typeof(DashSprint), nameof(Ended)));
        log.LogInfo("Silk dash -> native sprint handoff enabled.");
    }

    private static void Started(HeroController hero, bool __result)
    {
        if (!__result || hero == null) return;
        pending[hero] = Time.unscaledTime;
    }

    private static void Ended(HeroController __instance)
    {
        if (!pending.TryGetValue(__instance, out var started)) return;
        pending.Remove(__instance);
        if (Time.unscaledTime - started > 4f) return;
        host.StartCoroutine(ResumeSprint(__instance));
    }

    private static IEnumerator ResumeSprint(HeroController hero)
    {
        // SilkChargeEnd occurs before its FSM finishes cleanup. Let the current state exit
        // and input refresh first, so the sprint FSM cannot have its animation overwritten.
        yield return null;
        if (hero == null || !hero.isActiveAndEnabled || pending.ContainsKey(hero)) yield break;
        var state = hero.cState;
        if (state.dead || state.hazardDeath || state.hazardRespawning || state.transitioning ||
            state.recoiling || state.recoilFrozen || state.isSprinting || hero.IsInputBlocked() ||
            !hero.CanSprint()) yield break;
        if (!(inputField.GetValue(hero) is InputHandler input) || !input.inputActions.Dash.IsPressed) yield break;
        var gm = GameManager.instance;
        if (gm == null || gm.isPaused || gm.GameState != GlobalEnums.GameState.PLAYING) yield break;
        var specials = hero.GetComponents<PlayMakerFSM>().FirstOrDefault(f => f.FsmName == "Silk Specials");
        if (specials == null || !specials.isActiveAndEnabled ||
            (specials.ActiveStateName != "Idle" && specials.ActiveStateName != "Check Init")) yield break;
        var sprint = hero.sprintFSM;
        if (sprint == null || !sprint.isActiveAndEnabled ||
            (sprint.ActiveStateName != "Idle" && sprint.ActiveStateName != "Dashed")) yield break;
        sprint.SendEvent("TRY SPRINT");
        log.LogInfo("Replacement silk dash completed -> TRY SPRINT; ground=" + state.onGround +
                    " sprintState=" + sprint.ActiveStateName);
    }
}
