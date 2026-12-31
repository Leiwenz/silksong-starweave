using System;
using System.Collections.Generic;
using System.Reflection;
using System.Reflection.Emit;
using BepInEx.Configuration;
using GlobalEnums;
using HarmonyLib;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace HornetCrest;

internal static partial class StarCombat
{
    private sealed class Swing
    {
        internal int Credited;
        internal GameObject? Blade;
        internal float BladeUntil;
        internal bool Burst;
    }

    private static ConfigEntry<bool>? _autoGuard;
    private static bool _installed, _faulted, _guardPatched;
    private static HeroController? _owner;
    private static PlayerData? _player;
    private static CrestTier _tier;
    private static int _scene, _lastAttack;
    private static StarMeter _meter;
    private static Swing? _swing;
    private static int _swings, _shots, _hits, _cuts, _kills, _guards, _bursts, _walls;

    internal static string Describe() =>
        $"star={(_faulted ? "error" : _tier.ToString())} knots={_meter.Knots}/3 swings={_swings} shots={_shots} " +
        $"hits={_hits} cuts={_cuts} kills={_kills} guards={_guards} bursts={_bursts} walls={_walls} live={_live}";

    internal static void Install(Harmony harmony, ConfigFile config)
    {
        if (_installed) return;
        _autoGuard = config.Bind("StarCombat", "AutoGuard", true,
            "满三结时自动抵挡一次普通敌人攻击。关闭后可保留星结用于上斩齐射。");
        harmony.Patch(AccessTools.Method(typeof(HeroController), "Attack", new[] { typeof(AttackDirection) }),
            postfix: new HarmonyMethod(typeof(StarCombat), nameof(AfterSwing)));
        harmony.Patch(AccessTools.Method(typeof(HealthManager), nameof(HealthManager.Hit), new[] { typeof(HitInstance) }),
            prefix: new HarmonyMethod(typeof(StarCombat), nameof(BeforeBladeHit)),
            postfix: new HarmonyMethod(typeof(StarCombat), nameof(AfterBladeHit)));
        harmony.Patch(AccessTools.Method(typeof(HeroController), nameof(HeroController.TakeDamage), new[] {
            typeof(GameObject), typeof(CollisionSide), typeof(int), typeof(HazardType), typeof(DamagePropertyFlags), typeof(bool)
        }), transpiler: new HarmonyMethod(typeof(StarCombat), nameof(GuardBeforePearl)));
        _installed = true;
        Plugin.Log($"star combat installed, guard={_guardPatched}, autoGuard={_autoGuard.Value}");
    }

    private static bool CanPlay(HeroController hero)
    {
        var state = hero.cState;
        return hero.isActiveAndEnabled && hero.isGameplayScene && hero.playerData != null &&
            hero.playerData.health > 0 && state != null && !state.dead && !state.isMaggoted &&
            !state.hazardDeath && !state.hazardRespawning && !state.transitioning &&
            !state.isInCutsceneMovement && !state.isCaptured && !state.isFrostDeath &&
            hero.transitionState == HeroTransitionState.WAITING_TO_TRANSITION &&
            !BossSceneController.IsTransitioning && ToolItemManager.ActiveState != ToolsActiveStates.Cutscene &&
            InteractManager.BlockingInteractable == null;
    }

    private static bool Current(HeroController hero) =>
        hero != null && hero == _owner && ReferenceEquals(_player, hero.playerData) &&
        _tier != CrestTier.None && _tier == CrestTiers.Current && CanPlay(hero) &&
        !hero.IsPaused() && SceneManager.GetActiveScene().handle == _scene;

    internal static void Tick(HeroController? hero, bool enabled)
    {
        try
        {
            CrestTier tier = enabled && _installed && !_faulted ? CrestTiers.Current : CrestTier.None;
            if (tier == CrestTier.None || hero == null || !CanPlay(hero))
            {
                if (_tier != CrestTier.None) Clear();
                return;
            }
            int scene = SceneManager.GetActiveScene().handle;
            if (hero != _owner || !ReferenceEquals(_player, hero.playerData) || _scene != scene || _tier != tier)
            {
                Clear();
                _owner = hero;
                _player = hero.playerData;
                _tier = tier;
                _scene = scene;
                _lastAttack = hero.cState.attackCount;
            }
            if (hero.IsPaused() || Time.deltaTime <= 0f) return;
            float now = Time.time;
            _meter.Expire(now);
            if (_swing != null && now > _swing.BladeUntil) _swing = null;
            if (_live > 0) Advance(hero, now, Time.deltaTime);
            if (_owner != null) StarSilk.Tick(hero, now, _meter);
        }
        catch (Exception error) { Fail(error); }
    }

    internal static void Clear()
    {
        _owner = null;
        _player = null;
        _swing = null;
        _tier = CrestTier.None;
        _meter = default;
        _live = 0;
        Array.Clear(Needles, 0, Needles.Length);
        StarSilk.Clear();
    }

    private static void Fail(Exception error)
    {
        if (!_faulted) Plugin.LogError("star combat disabled for this session: " + error);
        _faulted = true;
        Clear();
    }

    // Only HeroController.Attack originates a normal player swing. Starting a
    // NailSlash alone (including the Shaman clone) cannot create another volley.
    private static void AfterSwing(HeroController __instance, AttackDirection attackDir)
    {
        try
        {
            var hero = __instance;
            if (!Current(hero) || hero.cState.attackCount == _lastAttack) return;
            _lastAttack = hero.cState.attackCount;
            bool up = attackDir == AttackDirection.upward;
            bool down = attackDir == AttackDirection.downward;
            var state = hero.cState;
            var blade = down && state.downSpikeAntic ? (Component?)hero.currentDownspike : hero.currentSlashDamager;
            if (blade == null || (!state.attacking && !state.downSpikeAntic)) return;
            float now = Time.time;
            bool burst = up && _meter.Spend(now, burst: true);
            _swing = new Swing { Blade = blade.gameObject, BladeUntil = now + .55f, Burst = burst };
            int sign = state.facingRight ? 1 : -1;
            if (!up && !down && (state.wallSliding || state.wallScrambling)) sign = -sign;
            Vector2 forward = new Vector2(sign, 0f);
            Vector2 axis = up ? Vector2.up : down ? Vector2.down : forward;
            // Up + Attack covers overhead and the facing side, including ground-level foes.
            if (burst)
            {
                axis = (forward + Vector2.up).normalized;
                _bursts++;
                StarSilk.Pulse(hero, now, shield: false);
            }
            _swings++;
            Fire(hero, _swing, axis, now);
        }
        catch (Exception error) { Fail(error); }
    }

    // The game's DamageEnemy response is also returned for some immune targets.
    // Read the actual HP recipient around Hit instead, and only for this swing's blade.
    private readonly struct BladeHit
    {
        internal readonly HealthManager Recipient;
        internal readonly int Health;
        internal readonly Swing Swing;
        internal BladeHit(HealthManager recipient, Swing swing)
        {
            Recipient = recipient;
            Health = recipient.hp;
            Swing = swing;
        }
    }

    private static void BeforeBladeHit(HealthManager __instance, HitInstance hitInstance, out BladeHit __state)
    {
        __state = default;
        try
        {
            var swing = _swing;
            if (swing == null || swing.Burst || swing.Blade == null || swing.Blade != hitInstance.Source ||
                hitInstance.AttackType != AttackTypes.Nail || !hitInstance.IsFirstHit || Time.time > swing.BladeUntil ||
                _owner == null || !Current(_owner) || !Hostile(__instance)) return;
            __state = new BladeHit(Recipient(__instance), swing);
        }
        catch (Exception error) { Fail(error); }
    }

    private static void AfterBladeHit(BladeHit __state)
    {
        try
        {
            if (__state.Recipient == null || __state.Recipient.hp >= __state.Health || __state.Swing != _swing) return;
            _cuts++;
            Credit(__state.Swing, __state.Recipient.hp <= 0);
        }
        catch (Exception error) { Fail(error); }
    }

    private static void Credit(Swing swing, bool killed)
    {
        if (killed) _kills++;
        if (!swing.Burst) _meter.Reward(ref swing.Credited, killed, Time.time);
    }

    // In 1.1.33502 this is the one normal damage path AFTER native immunity,
    // evasion, parry, Bell Bind and Lucky Dice. Keep the native pearl call and
    // the entire zero-damage recoil path, including its own short invulnerability.
    private static IEnumerable<CodeInstruction> GuardBeforePearl(IEnumerable<CodeInstruction> instructions)
    {
        var body = new List<CodeInstruction>(instructions);
        var pearl = typeof(HeroController).GetMethod(nameof(HeroController.ApplyDeepPearl),
            new[] { typeof(int).MakeByRefType(), typeof(bool).MakeByRefType() });
        int count = 0;
        foreach (var instruction in body) if (pearl != null && instruction.Calls(pearl)) count++;
        _guardPatched = count == 1;
        if (!_guardPatched) Plugin.LogError($"star guard disabled: expected one native pearl call, found {count}");
        foreach (var instruction in body)
        {
            if (_guardPatched && instruction.Calls(pearl))
            {
                // Preserve all original branch labels on the first instruction.
                var callPearl = new CodeInstruction(instruction.opcode, instruction.operand);
                instruction.opcode = OpCodes.Ldarg_0;
                instruction.operand = null;
                yield return instruction;
                yield return new CodeInstruction(OpCodes.Ldarg_1);
                yield return new CodeInstruction(OpCodes.Ldarga_S, (byte)3);
                yield return new CodeInstruction(OpCodes.Ldarg_S, (byte)4);
                yield return new CodeInstruction(OpCodes.Ldarg_S, (byte)5);
                yield return new CodeInstruction(OpCodes.Call,
                    typeof(StarCombat).GetMethod(nameof(Guard), BindingFlags.NonPublic | BindingFlags.Static));
                yield return callPearl;
                continue;
            }
            yield return instruction;
        }
    }

    private static void Guard(HeroController hero, GameObject source, ref int amount, HazardType hazard, DamagePropertyFlags flags)
    {
        try
        {
            if (_meter.Knots < StarMeter.Capacity || _autoGuard?.Value != true ||
                hazard != HazardType.ENEMY || flags != DamagePropertyFlags.None || amount < 1 || amount > 4 ||
                source == null || !Current(hero) || hero.takeNoDamage || hero.damageMode != DamageMode.FULL_DAMAGE ||
                CheatManager.Invincibility != CheatManager.InvincibilityStates.Off || GameManager.instance.sm.HeroKeepHealth ||
                (BossSceneController.IsBossScene && BossSceneController.Instance.BossLevel >= 2)) return;
            var layer = (PhysLayers)source.layer;
            if (layer != PhysLayers.ENEMIES && layer != PhysLayers.ENEMY_ATTACK && layer != PhysLayers.PROJECTILES) return;
            var damage = source.GetComponent<DamageHero>();
            if (!EnemyAttack(damage) || damage.damagePropertyFlags != DamagePropertyFlags.None ||
                damage.damageDealt > 4 || !_meter.Spend(Time.time, burst: false)) return;
            amount = 0;
            _guards++;
            StarSilk.Pulse(hero, Time.time, shield: true);
        }
        catch (Exception error) { Fail(error); }
    }

    private static bool EnemyAttack(DamageHero damage) => damage != null && damage.isActiveAndEnabled &&
        damage.hazardType == HazardType.ENEMY && damage.damageDealt > 0 &&
        (damage.damagePropertyFlags & DamagePropertyFlags.Self) == 0;
}
