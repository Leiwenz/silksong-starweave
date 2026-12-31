// This executable references four production source files and no game assemblies.
// Its stand-ins supply canned events and contacts. They do not simulate Unity physics.
#nullable disable
using System;
using System.Collections.Generic;
using System.Reflection;
using System.Reflection.Emit;
using UnityEngine;
using GlobalEnums;

namespace BepInEx.Configuration
{
    public class ConfigEntry<T>(T initial) { public T Value = initial; }
    public class ConfigFile
    {
        readonly Dictionary<(string, string), object> entries = new();
        public ConfigEntry<T> Bind<T>(string section, string key, T value, string description = "")
        {
            entries.TryAdd((section, key), new ConfigEntry<T>(value));
            return (ConfigEntry<T>)entries[(section, key)];
        }
    }
}

namespace HarmonyLib
{
    public class HarmonyMethod { public HarmonyMethod(Type type, string name) { } }
    public class Harmony
    {
        public static int Patches;
        public Harmony(string id) { }
        public void Patch(object method, HarmonyMethod prefix = null, HarmonyMethod postfix = null,
            HarmonyMethod transpiler = null) => Patches++;
        public static void UnpatchID(string id) => Patches = 0;
    }
    public static class AccessTools { public static object Method(Type type, string name, Type[] parameters) => name; }
    public class CodeInstruction(OpCode code, object value = null)
    {
        public OpCode opcode = code;
        public object operand = value;
        public bool Calls(MethodInfo method) => Equals(operand, method);
    }
}

namespace GlobalEnums
{
    public enum AttackDirection { normal, upward, downward }
    public enum CollisionSide { NONE }
    public enum HazardType { ENEMY, SPIKES }
    [Flags] public enum DamagePropertyFlags { None, Self, Special }
    public enum PhysLayers { ENEMIES, ENEMY_ATTACK, PROJECTILES, TERRAIN, SOFT_TERRAIN, TINKER, INTERACTIVE_OBJECT }
    public enum AttackTypes { Nail, NailBeam }
    public enum HitSilkGeneration { None }
    public enum DamageMode { FULL_DAMAGE, OTHER }
    public enum HeroTransitionState { WAITING_TO_TRANSITION, OTHER }
    public enum ToolsActiveStates { Normal, Cutscene }
}

namespace UnityEngine
{
    public static class Time { public static float time, deltaTime = .02f; }
    public enum KeyCode { None, F7, Custom }
    public static class Input
    {
        public static KeyCode Pressed;
        public static bool GetKeyDown(KeyCode key) => key == Pressed;
    }
    public static class Application { public static bool isFocused = true; }
    public readonly record struct Vector2(float x, float y)
    {
        public static Vector2 up => new(0, 1);
        public static Vector2 down => new(0, -1);
        public float magnitude => MathF.Sqrt(x * x + y * y);
        public Vector2 normalized => magnitude > 0 ? this / magnitude : default;
        public static Vector2 operator +(Vector2 a, Vector2 b) => new(a.x + b.x, a.y + b.y);
        public static Vector2 operator -(Vector2 a, Vector2 b) => new(a.x - b.x, a.y - b.y);
        public static Vector2 operator /(Vector2 a, float b) => new(a.x / b, a.y / b);
        public static Vector2 operator *(Vector2 a, float b) => new(a.x * b, a.y * b);
        public static float Dot(Vector2 a, Vector2 b) => a.x * b.x + a.y * b.y;
        public static float SignedAngle(Vector2 a, Vector2 b) => MathF.Atan2(a.x * b.y - a.y * b.x, Dot(a, b)) * Mathf.Rad2Deg;
    }
    public static class Mathf
    {
        public const float Deg2Rad = MathF.PI / 180, Rad2Deg = 180 / MathF.PI;
        public static float Cos(float a) => MathF.Cos(a);
        public static float Sin(float a) => MathF.Sin(a);
        public static float Atan2(float a, float b) => MathF.Atan2(a, b);
        public static float Min(float a, float b) => MathF.Min(a, b);
        public static float Abs(float a) => MathF.Abs(a);
        public static float Clamp(float x, float a, float b) => Math.Clamp(x, a, b);
        public static float Repeat(float x, float length) => x - MathF.Floor(x / length) * length;
        public static int Max(int a, int b) => Math.Max(a, b);
        public static int RoundToInt(float a) => (int)MathF.Round(a);
    }
    public class Transform
    {
        // Read-only in this test so any new direct position write will fail compilation.
        public Vector2 position => default;
        public Transform parent;
        public bool IsChildOf(Transform root) => this == root || parent?.IsChildOf(root) == true;
    }
    public class GameObject(PhysLayers kind = PhysLayers.ENEMIES)
    {
        readonly Dictionary<Type, Component> data = new();
        public readonly Transform transform = new();
        public int layer = (int)kind;
        public T Add<T>() where T : Component, new()
        {
            var part = new T { gameObject = this };
            data.Add(typeof(T), part);
            return part;
        }
        public T GetComponent<T>() where T : Component => data.GetValueOrDefault(typeof(T)) as T;
    }
    public class Component
    {
        public bool isActiveAndEnabled = true;
        public GameObject gameObject;
        public Transform transform => gameObject.transform;
        public T GetComponent<T>() where T : Component => gameObject.GetComponent<T>();
        public T GetComponentInParent<T>() where T : Component => GetComponent<T>();
        public T GetComponentInChildren<T>() where T : Component => GetComponent<T>();
        public void GetComponentsInChildren<T>(bool inactive, List<T> sink) where T : Component
        {
            if (GetComponent<T>() is T child) sink.Add(child);
        }
    }
    public readonly record struct Bounds(Vector2 center);
    public class Collider2D : Component { public bool isTrigger; public Bounds bounds; }
    public readonly record struct RaycastHit2D(Collider2D collider, float distance);
    public struct ContactFilter2D { public bool useLayerMask, useTriggers; public int layerMask; }
    public static class Physics2D
    {
        public static RaycastHit2D[] Hits = [];
        public static Collider2D[] Bodies = [];
        public static int OverlapCircle(Vector2 start, float range, ContactFilter2D filter, Collider2D[] output)
        {
            int n = 0;
            foreach (var body in Bodies)
                if ((filter.layerMask & (1 << body.gameObject.layer)) != 0 && n < output.Length) output[n++] = body;
            return n;
        }
        public static int CircleCast(Vector2 start, float radius, Vector2 direction, ContactFilter2D filter,
            RaycastHit2D[] output, float distance)
        {
            int n = 0;
            foreach (var hit in Hits)
                if (hit.distance <= distance && (filter.layerMask & (1 << hit.collider.gameObject.layer)) != 0 &&
                    n < output.Length) output[n++] = hit;
            return n;
        }
    }
}

namespace UnityEngine.SceneManagement
{
    public record struct Scene(int handle);
    public static class SceneManager
    {
        public static int Room = 1;
        public static Scene GetActiveScene() => new(Room);
    }
}

public class PlayerData { public int health = 5, nailDamage = 10; }
public class HeroState
{
    public bool dead, isMaggoted, hazardDeath, hazardRespawning, transitioning, isInCutsceneMovement,
        isCaptured, isFrostDeath, downSpikeAntic, attacking = true, facingRight = true, wallSliding, wallScrambling;
    public int attackCount;
}
public class HeroController : Component
{
    public PlayerData playerData = new();
    public HeroState cState = new();
    public bool isGameplayScene = true, paused, takeNoDamage;
    public HeroTransitionState transitionState;
    public DamageMode damageMode;
    public Component currentSlashDamager = new GameObject().Add<Component>();
    public Component currentDownspike = new GameObject().Add<Component>();
    public bool IsPaused() => paused;
    public void TakeDamage() => throw new NotSupportedException();
    public void ApplyDeepPearl(ref int amount, ref bool flag) => throw new NotSupportedException();
}
public class DamageHero : Component
{
    public int damageDealt = 1;
    public HazardType hazardType;
    public DamagePropertyFlags damagePropertyFlags;
}
public class NPCControlBase : Component { }
public class HealthManager : Component
{
    public enum EnemyTypes { Regular, Other }
    public EnemyTypes EnemyType;
    public int hp = 100, InvincibleFromDirection, HitCalls;
    public HealthManager SendDamageTo;
    public bool immuneToNailAttacks, immuneToBeams, IsInvincible, IsPartOfSendToTarget, Block;
    public bool GetIsDead() => hp <= 0;
    public bool IsBlockingByDirection(int dir, AttackTypes kind) => Block;
    public HitInstance Last;
    public void Hit(HitInstance hit)
    {
        Last = hit;
        HitCalls++;
        if (!IsInvincible) hp = Math.Max(0, hp - hit.DamageDealt);
    }
}
public class HitInstance
{
    public GameObject Source;
    public AttackTypes AttackType;
    public bool IsFirstHit, IsHeroDamage, IsUsingNeedleDamageMult;
    public float Direction, Multiplier, MagnitudeMultiplier;
    public int DamageDealt;
    public EnemyHitEffectsProfile.EffectsTypes HitEffectsType;
    public HitSilkGeneration SilkGeneration;
}
public static class HitTaker
{
    public static bool TryGetHealthManager(GameObject go, out HealthManager enemy) =>
        (enemy = go.GetComponent<HealthManager>()) != null;
}
public static class DirectionUtils { public static int GetCardinalDirection(float angle) => (int)MathF.Round(angle / 90f) % 4; }
public class EnemyHitEffectsProfile { public enum EffectsTypes { Minimal } }
public class BossSceneController
{
    public static bool IsTransitioning, IsBossScene;
    public static BossSceneController Instance = new();
    public int BossLevel;
}
public static class ToolItemManager { public static ToolsActiveStates ActiveState; }
public static class InteractManager { public static object BlockingInteractable; }
public static class CheatManager { public enum InvincibilityStates { Off, On } public static InvincibilityStates Invincibility; }
public class GameManager
{
    public static GameManager instance = new();
    public GameManager sm => this;
    public bool HeroKeepHealth;
}

namespace HornetCrest
{
    internal enum CrestTier { None, Blade, Hunt, Weave }
    internal static class CrestTiers { public static CrestTier Current = CrestTier.Weave; }
    internal static class VfxSettings { public static void Notify(string text) { } }
    internal static class Plugin
    {
        public static void Log(string text) { }
        public static void LogError(string text) => throw new InvalidOperationException(text);
    }
    internal static class StarSilk
    {
        public static void Pulse(HeroController hero, float now, bool shield) { }
        public static GameObject Source(HeroController hero, Vector2 at) => new();
        public static void Tick(HeroController hero, float now, StarMeter meter) { }
        public static void Clear() { }
        public static void Draw(HeroController hero, int i, Vector2 at, Vector2 dir, float scale, float left) { }
        public static void Hide(int i) { }
        public static void Spark(HeroController hero, Vector2 at, float now, bool enemy) { }
    }
}
