using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using GlobalSettings;
using HarmonyLib;
using UnityEngine;

namespace HornetCrest;

/// <summary>Own attack objects prevent inherited changes leaking into the native crests.</summary>
internal static class InheritedMoveset
{
    private static HeroController? _hero;
    private static readonly Dictionary<int, HeroController.ConfigGroup> Groups = new();
    private static int _key = -1;
    private static bool _qi;
    internal static HeroController.ConfigGroup? Current { get; private set; }
    internal static HeroControllerConfig? Config => Current?.Config;

    // The crest ScriptableObjects outlive individual heroes. Only give a new
    // hero a config from its own config array during the native startup phase.
    private static readonly Dictionary<ToolCrest, HeroControllerConfig> Original = new();
    internal static void Assign(ToolCrest crest)
    {
        var config = Config;
        if (config == null || _hero == null) return;
        if (!Original.ContainsKey(crest)) Original.Add(crest, crest.heroConfig);
        crest.heroConfig = config;
    }

    internal static void ReleaseHero(HeroController __instance)
    {
        if (!ReferenceEquals(__instance, _hero)) return;
        int restored = 0;
        foreach (var pair in Original)
        {
            if (pair.Key == null || !Groups.Values.Any(g => ReferenceEquals(g.Config, pair.Key.heroConfig))) continue;
            pair.Key.heroConfig = pair.Value;
            restored++;
        }
        Original.Clear();
        Current = null;
        _key = -1;
        Plugin.Log($"inheritance released hero: restored {restored} crest configs");
    }

    internal static void Update(HeroController hero)
    {
        if (hero == null || hero.configs == null || hero.configs.Length == 0) return;
        if (_hero != hero)
        {
            SwordQiProjectile.Uninstall();
            AttackRangeTransfer.Reset();
            foreach (var old in Groups.Values)
            {
                if (old.Config != null) UnityEngine.Object.Destroy(old.Config);
                if (old.ActiveRoot != null) UnityEngine.Object.Destroy(old.ActiveRoot);
            }
            _hero = hero; Groups.Clear(); _key = -1; Current = null; _qi = false;
        }
        CrestInheritance.Prepare();
        if (!CrestTiers.IsWorn)
        {
            if (_key >= 0) { AttackRangeTransfer.Set(false); SwordQiProjectile.Uninstall(); _key = -1; _qi = false; }
            return;
        }
        var key = (CrestInheritance.Has("Wanderer") ? 1 : 0) | (CrestInheritance.Has("Toolmaster") ? 2 : 0);
        if (key != _key)
        {
            AttackRangeTransfer.Set(false);
            if (!Groups.TryGetValue(key, out var group)) Groups[key] = group = Build(hero, key);
            Current = group; _key = key;
            foreach (var tier in new[] { CrestTier.Blade, CrestTier.Hunt, CrestTier.Weave })
            {
                var crest = HunterCrestSetup.CrestFor(tier);
                if (crest != null) Assign(crest);
            }
            var arts = hero.GetComponents<PlayMakerFSM>().FirstOrDefault(f => f.FsmName == "Nail Arts");
            if (arts != null)
            {
                var stopper = group.ChargeSlash?.transform.Find("damager/dash stopper");
                if (stopper != null) arts.FsmVariables.FindFsmGameObject("Dash Stopper").Value = stopper.gameObject;
                stopper = group.ChargeSlash?.transform.Find("Lunge Stopper");
                if (stopper != null) arts.FsmVariables.FindFsmGameObject("Wanderer Lunge Stopper").Value = stopper.gameObject;
            }
            AttackRangeTransfer.Invalidate();
            // Update only config selection, not gameplay state (fury/reaper/combo must survive).
            hero.crestConfig = group.Config;
            AccessTools.Method(typeof(HeroController), "UpdateConfig").Invoke(hero, null);
            SwordQiProjectile.Install(group, Find(hero, Gameplay.SpellCrest.HeroConfig));
            _qi = CrestTiers.HasSwordQi;
            Plugin.Log($"inheritance moves: {group.Config.name} charge={group.ChargeSlash?.name}");
        }
        if (_qi != CrestTiers.HasSwordQi)
        {
            _qi = CrestTiers.HasSwordQi;
            if (_qi) SwordQiProjectile.Install(Current!, Find(hero, Gameplay.SpellCrest.HeroConfig));
            else SwordQiProjectile.Uninstall();
        }
    }

    private static HeroController.ConfigGroup? Find(HeroController hero, HeroControllerConfig config) =>
        hero.configs.FirstOrDefault(g => g.Config == config);

    private static HeroController.ConfigGroup Build(HeroController hero, int key)
    {
        var source = (key & 1) != 0 ? Find(hero, Gameplay.WandererCrest.HeroConfig)! : hero.configs[0];
        var mechanic = Find(hero, Gameplay.ToolmasterCrest.HeroConfig)!;
        var config = UnityEngine.Object.Instantiate(source.Config);
        config.name = $"HornetInherited_{key}";
        var holder = new GameObject("HornetInheritedAttacks_" + key);
        holder.transform.SetParent(source.ActiveRoot.transform.parent, false);
        holder.SetActive(false);
        var root = UnityEngine.Object.Instantiate(source.ActiveRoot, holder.transform);
        root.name = "Attacks"; root.SetActive(true);
        var group = new HeroController.ConfigGroup { Config = config, ActiveRoot = holder };
        foreach (var field in typeof(HeroController.ConfigGroup).GetFields(BindingFlags.Instance | BindingFlags.Public))
        {
            if (field.FieldType != typeof(GameObject) || field.Name == nameof(group.ActiveRoot)) continue;
            var original = (GameObject)field.GetValue(source);
            if (original == null) continue;
            GameObject copy;
            if (original.transform.IsChildOf(source.ActiveRoot.transform))
            {
                var parts = new List<string>(); var t = original.transform;
                while (t != source.ActiveRoot.transform) { parts.Insert(0, t.name); t = t.parent; }
                copy = root.transform.Find(string.Join("/", parts)).gameObject;
            }
            else
            {
                copy = UnityEngine.Object.Instantiate(original, holder.transform);
                copy.transform.localPosition = original.transform.localPosition;
                copy.SetActive(false);
            }
            field.SetValue(group, copy);
        }
        if ((key & 2) != 0)
        {
            var charge = UnityEngine.Object.Instantiate(mechanic.ChargeSlash, holder.transform);
            charge.name = "Inherited Mechanic Charge"; charge.SetActive(false);
            group.ChargeSlash = charge;
            foreach (var name in new[] { "canNailCharge", "chargeSlashRecoils", "chargeSlashLungeSpeed", "chargeSlashLungeDeceleration", "chargeSlashChain" })
            {
                var field = AccessTools.Field(typeof(HeroControllerConfig), name);
                field.SetValue(config, field.GetValue(mechanic.Config));
            }
            var libField = AccessTools.Field(typeof(HeroControllerConfig), "heroAnimOverrideLib");
            var sourceLib = (tk2dSpriteAnimation)libField.GetValue(source.Config);
            var mechLib = (tk2dSpriteAnimation)libField.GetValue(mechanic.Config);
            var library = holder.AddComponent<tk2dSpriteAnimation>();
            var clips = sourceLib == null ? new Dictionary<string, tk2dSpriteAnimationClip>() :
                sourceLib.clips.ToDictionary(c => c.name);
            foreach (var clip in mechLib.clips)
                if (clip.name.Contains("Charged") || clip.name.Contains("Drill")) clips[clip.name] = clip;
            library.clips = clips.Values.ToArray();
            libField.SetValue(config, library);
        }
        group.Setup();
        hero.configs = hero.configs.Concat(new[] { group }).ToArray();
        return group;
    }
}
