// Narrow simulation of the interfaces used by the two candidate files.
// This project does not load Unity, instantiate the game or drive any input.
using UnityEngine;
using GlobalEnums;

namespace GlobalEnums
{
    public enum PhysLayers { ENEMIES = 11, TINKER = 16, HERO_ATTACK = 17, INTERACTIVE_OBJECT = 19 }
}

namespace UnityEngine.SceneManagement
{
    public record struct Scene(int handle);
    public static class SceneManager
    {
        public static int Active = 1;
        public static int sceneCount = 1;
        public static Scene GetActiveScene() => new(Active);
    }
}

namespace UnityEngine
{
    public enum FindObjectsInactive { Include }
    public enum FindObjectsSortMode { None }
    public sealed class DefaultExecutionOrder(int order) : Attribute { public int Order => order; }
    public class Object
    {
        public static HitSequence[] Current = [];
        public static int Scans;
        public static T[] FindObjectsByType<T>(FindObjectsInactive inactive, FindObjectsSortMode order)
        {
            Scans++;
            return Current.Cast<T>().ToArray();
        }
        public static GameObject? LastClone;
        public static int Clones;
        public static GameObject Instantiate(GameObject template, Transform parent)
        {
            Clones++;
            var copy = LastClone = new GameObject(PhysLayers.HERO_ATTACK);
            copy.AddComponent<NailSlash>();
            copy.AddComponent<Collider2D>().isActiveAndEnabled = template.EnabledAtSpawn;
            var filler = new GameObject(PhysLayers.HERO_ATTACK);
            filler.AddComponent<BoxCollider2D>().isActiveAndEnabled = false;
            var tink = new GameObject(PhysLayers.TINKER);
            tink.AddComponent<BoxCollider2D>();
            copy.Children.AddRange([filler, tink]);
            return copy;
        }
        public static void Destroy(GameObject go, float delay = 0) => go.DestroyTime = delay;
    }

    public class Transform { public int localPosition; public int localScale; }
    public class GameObject(PhysLayers layerId) : Object
    {
        public int layer = (int)layerId;
        public string name = "fixture";
        public readonly Transform transform = new();
        public readonly List<GameObject> Children = [];
        public float DestroyTime = -1;
        public bool EnabledAtSpawn;
        private readonly List<Component> components = [];
        public T AddComponent<T>() where T : Component, new()
        {
            var obj = new T { gameObject = this };
            components.Add(obj);
            return obj;
        }
        public T? GetComponent<T>() where T : Component => components.OfType<T>().FirstOrDefault();
        public T[] GetComponents<T>() => components.OfType<T>().ToArray();
        public T[] GetComponentsInChildren<T>(bool includeInactive) =>
            GetComponents<T>().Concat(Children.SelectMany(o => o.GetComponentsInChildren<T>(includeInactive))).ToArray();
    }
    public class Component : Object
    {
        public GameObject gameObject = null!;
        public string name => gameObject.name;
        public bool isActiveAndEnabled = true;
        public T[] GetComponents<T>() => gameObject.GetComponents<T>();
    }
    public class MonoBehaviour : Component { }
    public class Collider2D : Component { public bool isTrigger = true; }
    public class BoxCollider2D : Collider2D { }
    public static class Physics2D
    {
        internal static readonly HashSet<(Collider2D, Collider2D)> Pairs = [];
        internal static int Writes;
        public static bool GetIgnoreCollision(Collider2D a, Collider2D b) => Pairs.Contains((a, b));
        public static void IgnoreCollision(Collider2D a, Collider2D b, bool ignore)
        {
            if (!ignore || !a.isActiveAndEnabled || !b.isActiveAndEnabled)
                throw new InvalidOperationException("Inactive or unexpected pair");
            Writes++;
            Pairs.Add((a, b));
        }
        public static void SimulateDisable(Collider2D a)
        {
            a.isActiveAndEnabled = false;
            Pairs.RemoveWhere(p => p.Item1 == a || p.Item2 == a);
        }
    }
}
namespace GlobalSettings { internal static class Empty { } }
public class HitRigidbody2D : MonoBehaviour { }
public class HitSequence : MonoBehaviour
{
    private sealed record EntryData { public HitRigidbody2D? Target; }
    private EntryData[]? hitTargets;
    public void Declare(params HitRigidbody2D?[] targets)
        => hitTargets = targets.Select(t => new EntryData { Target = t }).ToArray();
}

public class NailSlash : MonoBehaviour
{
    public event Action? AttackStarting;
    public int Starts;
    public void StartSlash() { Starts++; AttackStarting?.Invoke(); }
}

public static class HeroController
{
    public sealed class ConfigGroup
    {
        public readonly GameObject ActiveRoot = new(PhysLayers.HERO_ATTACK);
        public readonly GameObject NormalSlashObject = NewSlash();
        public readonly GameObject AlternateSlashObject = NewSlash();
        public readonly GameObject WallSlashObject = NewSlash();
        public readonly GameObject UpSlashObject = NewSlash();
        public readonly GameObject DownSlashObject = NewSlash();
        private static GameObject NewSlash()
        {
            var go = new GameObject(PhysLayers.HERO_ATTACK);
            go.AddComponent<NailSlash>();
            go.AddComponent<Collider2D>();
            return go;
        }
    }
}

namespace HornetCrest
{
    internal static class HornetCrestPlugin { public static bool ShamanSwordQi = true; }
    internal static class CrestTiers { public static bool HasSwordQi = true; }
    internal static class Plugin
    {
        public static void Log(string text) { }
        public static void LogError(string text) => throw new Exception(text);
    }
    internal static class AttackRangeTransfer
    {
        public static GameObject GetObject(HeroController.ConfigGroup group, string field) => field switch
        {
            "normal" => group.NormalSlashObject,
            "alt" => group.AlternateSlashObject,
            "up" => group.UpSlashObject,
            "down" => group.DownSlashObject,
            "wall" => group.WallSlashObject,
            _ => throw new Exception(field)
        };
    }
}
