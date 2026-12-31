using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using GlobalSettings;
using HarmonyLib;
using UnityEngine;

namespace HornetCrest;

internal static class ReaperVerification
{
    internal static IEnumerator Run()
    {
        var hero = HeroController.instance;
        if (hero == null || !CrestTiers.IsWorn) yield break;
        var p = PlayerData.instance; var silk = p.silk; var health = p.health;
        var rage = hero.warriorState; var reaper = hero.reaperState;
        var stage = ComboStages.Stage; var progress = ComboStages.Progress;
        var target = new GameObject("Reaper payout verification"); target.SetActive(false);
        target.transform.position = hero.transform.position + Vector3.right * 6;
        var enemy = target.AddComponent<HealthManager>(); enemy.hp = 999;
        var scaling = AccessTools.Field(typeof(HealthManager), "damageScaling");
        scaling.SetValue(enemy, Activator.CreateInstance(scaling.FieldType, true));
        var prefix = Gameplay.ReaperBundlePrefab.name;
        HashSet<GameObject> Bundles() => new(Resources.FindObjectsOfTypeAll<Transform>()
            .Where(t => t.gameObject.scene.IsValid() && t.gameObject.activeInHierarchy && t.name.StartsWith(prefix, StringComparison.Ordinal))
            .Select(t => t.gameObject));
        var original = Bundles();
        void Check(bool ok, string label) { if (!ok) throw new Exception("reaper payout failed: " + label); Plugin.Log("reaper PASS " + label); }
        var hit = new HitInstance { Source = hero.normalSlash.gameObject, AttackType = AttackTypes.Nail,
            DamageDealt = 1, Multiplier = 1, SilkGeneration = HitSilkGeneration.Full, IsFirstHit = true };
        void Strike() => enemy.TakeDamage(hit);
        try
        {
            CrestInheritance.DiagnosticOwned = new HashSet<string>();
            hero.reaperState = new HeroController.ReaperCrestStateInfo { IsInReaperMode = true, ReaperModeDurationLeft = 10f };
            enemy.reaperBundles = HealthManager.ReaperBundleTiers.Reduced;
            Strike(); Check(Bundles().Count == original.Count, "unowned Reaper cannot drop bundles");
            CrestInheritance.DiagnosticOwned.Add("Reaper");
            Strike(); Check(Bundles().Count == original.Count + 1, "inherited Reaper native hit actually spawns one reduced-tier bundle");
            hero.warriorState = new HeroController.WarriorCrestStateInfo { IsInRageMode = true, RageEffectTimeLeft = 5, RageHealTimeLeft = 5 };
            hit.RageHit = true;
            Strike(); Check(Bundles().Count == original.Count + 2, "rage hit and Reaper bundle both occur");
            enemy.reaperBundles = HealthManager.ReaperBundleTiers.None;
            Strike(); Check(Bundles().Count == original.Count + 2, "native no-bundle target restriction retained");
            hero.reaperState = default;
            enemy.reaperBundles = HealthManager.ReaperBundleTiers.Reduced;
            Strike(); Check(Bundles().Count == original.Count + 2, "expired Reaper mode stops payout");
            Plugin.Log("reaper payout verification completed");
        }
        finally
        {
            foreach (var bundle in Bundles()) if (!original.Contains(bundle)) UnityEngine.Object.Destroy(bundle);
            UnityEngine.Object.Destroy(target);
            CrestInheritance.DiagnosticOwned = null;
            DiagnosticState.Restore(hero, rage, reaper);
            p.silk = silk; p.health = health; GameCameras.instance.silkSpool.RefreshSilk();
            ComboStages.RestoreDiagnosticState(stage, progress);
        }
        yield break;
    }
}
