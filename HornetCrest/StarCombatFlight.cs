using System;
using System.Collections.Generic;
using GlobalEnums;
using UnityEngine;

namespace HornetCrest;

internal static partial class StarCombat
{
    internal const int Limit = 24;
    private const int Enemies = 1 << (int)PhysLayers.ENEMIES;
    private const int Barriers = (1 << (int)PhysLayers.TERRAIN) | (1 << (int)PhysLayers.SOFT_TERRAIN) |
        (1 << (int)PhysLayers.TINKER);
    private const float Radius = .105f;
    private static readonly Collider2D[] Candidates = new Collider2D[48];
    private static readonly RaycastHit2D[] Contacts = new RaycastHit2D[24];
    private static readonly List<DamageHero> Attacks = new();
    private static readonly Needle[] Needles = new Needle[Limit];
    private static int _live;

    private struct Needle
    {
        internal Swing? Owner;
        internal Collider2D? Lock;
        internal Vector2 Position, Direction, Axis;
        internal float Start, Left, Scale;
        internal int Damage;
    }

    private static HealthManager Recipient(HealthManager enemy) =>
        enemy.SendDamageTo != null ? enemy.SendDamageTo : enemy;

    private static bool Alive(HealthManager enemy) => enemy != null && enemy.isActiveAndEnabled &&
        enemy.hp > 0 && !enemy.GetIsDead() && enemy.EnemyType == HealthManager.EnemyTypes.Regular &&
        !enemy.immuneToNailAttacks && !enemy.immuneToBeams;

    // Require an enemy body and an active hostile attack. A HealthManager alone
    // also exists on props. Some bosses swap their combat children for NPCs.
    private static bool Hostile(HealthManager enemy)
    {
        if (!Alive(enemy) || enemy.gameObject.layer != (int)PhysLayers.ENEMIES ||
            !Alive(Recipient(enemy)) || enemy.GetComponentInParent<HeroController>() != null ||
            enemy.GetComponentInParent<NPCControlBase>() != null) return false;
        var dialogue = enemy.GetComponentInChildren<NPCControlBase>();
        if (dialogue != null && dialogue.isActiveAndEnabled) return false;
        if (EnemyAttack(enemy.GetComponent<DamageHero>())) return true;
        try
        {
            enemy.GetComponentsInChildren(false, Attacks);
            foreach (var attack in Attacks)
            {
                if (!EnemyAttack(attack)) continue;
                var layer = (PhysLayers)attack.gameObject.layer;
                if ((layer == PhysLayers.ENEMIES || layer == PhysLayers.ENEMY_ATTACK) &&
                    attack.GetComponentInParent<HealthManager>() == enemy) return true;
            }
        }
        finally { Attacks.Clear(); }
        return false;
    }

    private static ContactFilter2D Filter(int layers) =>
        new ContactFilter2D { useLayerMask = true, layerMask = layers, useTriggers = true };

    private static bool Wall(Collider2D collider)
    {
        // Inherited sword waves carry their own Tinker and Terrain Thunker colliders.
        // Ignore only our current hero's hierarchy. Real terrain and enemy parries still win.
        if (_owner != null && collider.transform.IsChildOf(_owner.transform)) return false;
        return collider.gameObject.layer == (int)PhysLayers.TINKER || !collider.isTrigger;
    }

    private static bool Obstructed(Vector2 from, Vector2 offset)
    {
        int count = Physics2D.CircleCast(from, Radius, offset.normalized, Filter(Barriers), Contacts, offset.magnitude);
        for (int i = 0; i < count; i++)
            if (Contacts[i].collider != null && Wall(Contacts[i].collider)) return true;
        return count == Contacts.Length;
    }

    // Acquire once per real input. A moving target can pull the needle slightly,
    // but can never turn it around or acquire a new target behind the player.
    private static Collider2D? Aim(Vector2 origin, Vector2 axis, float range, bool burst)
    {
        Collider2D? target = null;
        float best = float.MaxValue;
        int count = Physics2D.OverlapCircle(origin, range, Filter(Enemies), Candidates);
        try
        {
            for (int i = 0; i < count; i++)
            {
                var collider = Candidates[i];
                if (collider == null || !collider.isActiveAndEnabled) continue;
                var offset = (Vector2)collider.bounds.center - origin;
                float distance = offset.magnitude;
                if (distance < .05f || distance > range) continue;
                float alignment = Vector2.Dot(offset / distance, axis);
                if (alignment < (burst ? .49f : .79f)) continue;
                float score = distance + (1f - alignment) * 8f;
                if (score >= best || !HitTaker.TryGetHealthManager(collider.gameObject, out var enemy) ||
                    !Hostile(enemy) || (enemy.IsInvincible && enemy.InvincibleFromDirection == 0) ||
                    Obstructed(origin, offset)) continue;
                best = score;
                target = collider;
            }
            return target;
        }
        finally { Array.Clear(Candidates, 0, count); }
    }

    private static Vector2 Turn(Vector2 direction, float degrees)
    {
        float angle = degrees * Mathf.Deg2Rad;
        float c = Mathf.Cos(angle), s = Mathf.Sin(angle);
        return new Vector2(direction.x * c - direction.y * s, direction.x * s + direction.y * c);
    }

    private static void Fire(HeroController hero, Swing swing, Vector2 axis, float now)
    {
        int tier = (int)_tier;
        bool burst = swing.Burst;
        float range = 11f + 1.6f * tier;
        Vector2 origin = (Vector2)hero.transform.position + new Vector2(0, .12f);
        var target = Aim(origin, axis, range, burst);
        var center = target != null ? ((Vector2)target.bounds.center - origin).normalized : axis;
        int emitted = 0, count = StarPattern.Count(tier, burst);
        for (int i = 0; i < Limit && emitted < count; i++)
        {
            if (Needles[i].Owner != null) continue;
            int index = emitted++;
            var direction = Turn(center, StarPattern.Spread(index, count, burst));
            Needles[i] = new Needle
            {
                Owner = swing,
                Lock = target,
                Position = origin,
                Direction = direction,
                Axis = axis,
                Start = now + StarPattern.Pair(index, count) * .045f,
                Left = range,
                Scale = burst ? .88f : index == 0 ? 1f : .72f,
                Damage = Mathf.Max(1, Mathf.RoundToInt(hero.playerData.nailDamage * StarPattern.Multiplier(tier, burst, index)))
            };
            _live++;
            _shots++;
        }
    }

    private static void Advance(HeroController hero, float now, float delta)
    {
        for (int i = 0; i < Limit && _live > 0; i++)
        {
            ref var needle = ref Needles[i];
            var swing = needle.Owner;
            if (swing == null || now <= needle.Start) continue;
            float dt = Mathf.Min(now - needle.Start, delta);
            float distance = Mathf.Min(needle.Left, dt * (swing.Burst ? 36f : 32f));
            var target = needle.Lock;
            if (target != null && target.isActiveAndEnabled)
            {
                var offset = (Vector2)target.bounds.center - needle.Position;
                float limit = dt * (swing.Burst ? 550f : 350f);
                float angle = Vector2.SignedAngle(needle.Direction, offset);
                if (Mathf.Abs(angle) < 79f && Vector2.Dot(offset, needle.Axis) > 0)
                    needle.Direction = Turn(needle.Direction, Mathf.Clamp(angle, -limit, limit));
            }
            bool impact = Sweep(ref needle, distance, out var enemy);
            if (impact)
            {
                if (enemy != null) Strike(hero, needle, enemy, swing);
                else _walls++;
                if (_owner != hero || needle.Owner != swing) return;
                StarSilk.Spark(hero, needle.Position, now, enemy != null);
            }
            if (impact || needle.Left <= 0)
            {
                StarSilk.Hide(i);
                needle = default;
                _live--;
            }
            else StarSilk.Draw(hero, i, needle.Position, needle.Direction, needle.Scale, needle.Left);
        }
    }

    // Circle-cast the entire travelled segment, including the first frame out of
    // Hornet's centre. At equal distances blockers take precedence over enemies.
    private static bool Sweep(ref Needle needle, float distance, out HealthManager? enemy)
    {
        int count = Physics2D.CircleCast(needle.Position, Radius, needle.Direction,
            Filter(Barriers | Enemies), Contacts, distance);
        float first = float.MaxValue;
        enemy = null;
        if (count == Contacts.Length) return true;
        for (int i = 0; i < count; i++)
        {
            var hit = Contacts[i];
            var collider = hit.collider;
            if (collider == null || !collider.isActiveAndEnabled || hit.distance > first) continue;
            if (collider.gameObject.layer == (int)PhysLayers.ENEMIES)
            {
                if (hit.distance >= first || !HitTaker.TryGetHealthManager(collider.gameObject, out var body)) continue;
                enemy = body;
            }
            else if (Wall(collider)) enemy = null;
            else continue;
            first = hit.distance;
        }
        needle.Position += needle.Direction * Mathf.Min(distance, first);
        needle.Left -= distance;
        return first <= distance;
    }

    private static void Strike(HeroController hero, Needle needle, HealthManager body, Swing swing)
    {
        if (!Hostile(body) || !Current(hero)) return;
        var recipient = Recipient(body);
        float angle = Mathf.Repeat(Mathf.Atan2(needle.Direction.y, needle.Direction.x) * Mathf.Rad2Deg, 360f);
        int cardinal = DirectionUtils.GetCardinalDirection(angle);
        if (body.IsBlockingByDirection(cardinal, AttackTypes.NailBeam) ||
            recipient.IsBlockingByDirection(cardinal, AttackTypes.NailBeam)) return;
        // This is the same routing used by DamageEnemies for shared boss parts.
        var target = body.IsPartOfSendToTarget ? recipient : body;
        int before = recipient.hp;
        target.Hit(new HitInstance
        {
            Source = StarSilk.Source(hero, needle.Position),
            AttackType = AttackTypes.NailBeam,
            IsHeroDamage = true,
            IsFirstHit = true,
            IsUsingNeedleDamageMult = true,
            Direction = angle,
            DamageDealt = needle.Damage,
            Multiplier = 1f,
            MagnitudeMultiplier = .28f,
            HitEffectsType = EnemyHitEffectsProfile.EffectsTypes.Minimal,
            SilkGeneration = HitSilkGeneration.None
        });
        if (recipient == null || recipient.hp >= before || _owner != hero) return;
        _hits++;
        Credit(swing, recipient.hp <= 0);
    }
}
