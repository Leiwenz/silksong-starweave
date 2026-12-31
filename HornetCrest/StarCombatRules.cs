using System;

namespace HornetCrest;

// All times are gameplay seconds. No character, save or scene data is stored here.
internal struct StarMeter
{
    internal const int Capacity = 3;
    internal const float Lifetime = 12f;
    internal const float ShieldRecovery = 4.5f;
    internal const float BurstRecovery = .65f;
    internal int Knots { get; private set; }
    internal float ExpiresAt { get; private set; }
    internal float ReadyAt { get; private set; }

    internal void Expire(float now)
    {
        if (now >= ExpiresAt) Knots = 0;
    }

    // A swing shares one credit across its blade and projectiles. A killing blow can
    // upgrade the credit even if a different hit from the swing already connected.
    internal void Reward(ref int credited, bool killed, float now)
    {
        Expire(now);
        int value = killed ? 2 : 1;
        if (value <= credited) return;
        int gain = value - credited;
        credited = value;
        if (now < ReadyAt) return;
        Knots = Math.Min(Capacity, Knots + gain);
        ExpiresAt = now + Lifetime;
    }

    internal bool Spend(float now, bool burst)
    {
        Expire(now);
        if (Knots != Capacity) return false;
        Knots = 0;
        ReadyAt = now + (burst ? BurstRecovery : ShieldRecovery);
        return true;
    }
}

internal static class StarPattern
{
    internal static int Count(int tier, bool burst) => burst ? 4 + tier : tier == 3 ? 3 : 1;
    internal static float Multiplier(int tier, bool burst, int index)
        => burst ? 1.4f : index != 0 ? .5f : 1.4f + .2f * tier;

    // Positive/negative pairs emerge together. Staggering successive pairs makes
    // the volley legible and leaves the target's normal hit recovery intact.
    internal static int Pair(int index, int count) => (index + count % 2) / 2;
    internal static float Spread(int index, int count, bool burst)
    {
        float radius = Pair(index, count) + (count % 2 == 0 ? .5f : 0f);
        return (index % 2 == 0 ? 1f : -1f) * radius * (burst ? 10f : 15f);
    }
}
