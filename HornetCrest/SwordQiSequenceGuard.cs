using System;
using System.Collections.Generic;
using System.Reflection;
using GlobalEnums;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace HornetCrest;

// Only on our disposable Shaman wave. NailSlashTravel can reopen the slash
// collider during FixedUpdate, so apply the pair filter after that script.
[DefaultExecutionOrder(30000)]
internal sealed class SwordQiSequenceGuard : MonoBehaviour
{
    private const BindingFlags Fields = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    private static readonly FieldInfo? Entries = typeof(HitSequence).GetField("hitTargets", Fields);
    private static readonly FieldInfo? Receiver = Entries?.FieldType.GetElementType()?.GetField("Target", Fields);

    private readonly struct PairTarget
    {
        internal readonly HitSequence Sequence;
        internal readonly HitRigidbody2D Body;
        internal readonly BoxCollider2D Box;
        internal PairTarget(HitSequence sequence, HitRigidbody2D body, BoxCollider2D box)
            => (Sequence, Body, Box) = (sequence, body, box);
    }

    private static PairTarget[]? _cache;
    private static int _scene, _count;
    private PairTarget[] _targets = Array.Empty<PairTarget>();
    private Collider2D[] _wave = Array.Empty<Collider2D>();

    internal static void Invalidate() => _cache = null;

    internal static void Attach(GameObject clone)
    {
        int scene = SceneManager.GetActiveScene().handle, count = SceneManager.sceneCount;
        if (_cache == null || _scene != scene || _count != count)
        {
            _cache = FindTargets();
            _scene = scene;
            _count = count;
        }
        if (_cache.Length == 0) return;
        var guard = clone.AddComponent<SwordQiSequenceGuard>();
        guard._targets = _cache;
        // Horizontal, alternate and upward slashes also have an initially
        // inactive HERO_ATTACK filler. Never use the parent hero's colliders.
        guard._wave = clone.GetComponentsInChildren<Collider2D>(true);
        guard.Apply();
    }

    private static PairTarget[] FindTargets()
    {
        if (Entries == null || Receiver == null) return Array.Empty<PairTarget>();
        var found = new List<PairTarget>();
        foreach (var sequence in UnityEngine.Object.FindObjectsByType<HitSequence>(
                     FindObjectsInactive.Include, FindObjectsSortMode.None))
        {
            if (Entries.GetValue(sequence) is not Array items) continue;
            foreach (var item in items)
            {
                if (item == null || Receiver.GetValue(item) is not HitRigidbody2D body || body == null ||
                    body.gameObject.layer != (int)PhysLayers.INTERACTIVE_OBJECT) continue;
                foreach (var box in body.GetComponents<BoxCollider2D>())
                    if (box.isTrigger) found.Add(new PairTarget(sequence, body, box));
            }
        }
        return found.ToArray();
    }

    private void FixedUpdate() => Apply();

    private void Apply()
    {
        foreach (var wave in _wave)
        {
            if (wave == null || !wave.isActiveAndEnabled || wave.gameObject.layer != (int)PhysLayers.HERO_ATTACK)
                continue;
            foreach (var target in _targets)
            {
                if (target.Sequence == null || !target.Sequence.isActiveAndEnabled ||
                    target.Body == null || !target.Body.isActiveAndEnabled ||
                    target.Box == null || !target.Box.isActiveAndEnabled || !target.Box.isTrigger ||
                    target.Box.gameObject.layer != (int)PhysLayers.INTERACTIVE_OBJECT) continue;
                if (!Physics2D.GetIgnoreCollision(wave, target.Box))
                    Physics2D.IgnoreCollision(wave, target.Box, true);
            }
        }
    }
}
