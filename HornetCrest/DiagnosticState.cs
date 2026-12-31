using HarmonyLib;
using System;
using System.Collections;
using System.Linq;
using GlobalSettings;
using UnityEngine;

namespace HornetCrest;

internal static class DiagnosticState
{
    internal static bool RageVisible()
    {
        // 1.1 selects the highest priority vignette when several are present.
        var instance = StatusVignette.GetInstance();
        return instance != null && instance.currentStatuses != null &&
            instance.currentStatuses.Any(list => list != null && list.Contains(StatusVignette.StatusTypes.InRageMode));
    }
    internal static int RageIndicators() => Resources.FindObjectsOfTypeAll<HealthSpecialHealIndicator>().Count(i =>
        i != null && i.gameObject.scene.IsValid() && (int)i.healCapType == 0 && i.isStateActive);
    internal static IEnumerator Verify()
    {
        var h = HeroController.instance;
        if (h == null || !h.isGameplayScene || !CrestInheritance.Has("Warrior")) yield break;
        var warrior = h.warriorState; var reaper = h.reaperState;
        try
        {
            h.BindCompleted();
            if (!RageVisible()) throw new Exception("Rage start status missing");
            yield return new WaitForSeconds(Mathf.Max(Gameplay.WarriorRageDuration + Gameplay.WarriorRageGraceTime, Gameplay.ReaperModeDuration) + 1f);
            if (h.warriorState.IsInRageMode || RageVisible() || RageIndicators() != 0)
                throw new Exception("Rage expiry left state, vignette or mask indicator active");
            Plugin.Log("lifecycle PASS native expiry clears rage state, red vignette and mask indicators");
            h.BindCompleted();
            Restore(h, default, default);
            yield return new WaitForSeconds(.6f);
            if (RageVisible() || RageIndicators() != 0) throw new Exception("Diagnostic cleanup left indicators active");
            Plugin.Log("lifecycle PASS interrupted verification cleanup clears vignette and mask indicators");
        }
        finally { Restore(h, warrior, reaper); }
    }
    // Native status effects and HUD indicators are event-driven, not derived each frame.
    internal static void Restore(HeroController hero, HeroController.WarriorCrestStateInfo warrior,
        HeroController.ReaperCrestStateInfo reaper)
    {
        hero.ResetWarriorCrestState();
        hero.ResetReaperCrestState();
        StatusVignette.RemoveStatus(StatusVignette.StatusTypes.InRageMode);
        EventRegister.SendEvent(EventRegisterEvents.WarriorRageEnded);
        hero.warriorState = warrior;
        hero.reaperState = reaper;
        if (warrior.IsInRageMode && warrior.RageEffectTimeLeft > 0f)
        {
            StatusVignette.AddStatus(StatusVignette.StatusTypes.InRageMode);
            AccessTools.Method(typeof(HeroController), "RestartWarriorRageEffect").Invoke(hero, null);
            EventRegister.SendEvent(EventRegisterEvents.WarriorRageStarted);
        }
        if (reaper.IsInReaperMode && hero.reaperModeEffect != null)
        { hero.reaperModeEffect.gameObject.SetActive(false); hero.reaperModeEffect.gameObject.SetActive(true); }
    }
}
