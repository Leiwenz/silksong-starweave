using System;
using System.Collections.Generic;

namespace HornetCrest;

/// <summary>A permanent upgrade queue, independent from the temporary combo counter.</summary>
internal sealed class HudEvolutionTrack
{
    private readonly Queue<int> _pending = new();
    private float _elapsed;
    internal int Tier { get; private set; }
    internal int Target { get; private set; }
    internal bool Playing => Target > Tier;
    internal int Frame => Math.Min(71, (int)(_elapsed * 24f));
    internal int PendingCount => _pending.Count;

    internal void Snap(int tier)
    {
        _pending.Clear();
        Tier = Target = tier;
        _elapsed = 0f;
    }

    internal void Upgrade(int tier)
    {
        if (tier < 2 || tier > 3) return;
        if (Tier < 1) Snap(tier - 1);
        var last = Target;
        foreach (var pending in _pending) last = pending;
        if (tier <= last) return;
        for (var next = Math.Max(2, last + 1); next <= tier; next++) _pending.Enqueue(next);
        StartNext();
    }

    private void StartNext()
    {
        if (!Playing && _pending.Count > 0)
        {
            Target = _pending.Dequeue();
            _elapsed = 0f;
        }
    }

    internal void Tick(float seconds)
    {
        if (seconds < 0f || float.IsNaN(seconds) || float.IsInfinity(seconds)) return;
        while (Playing)
        {
            var remaining = 3f - _elapsed;
            if (seconds < remaining) { _elapsed += seconds; break; }
            seconds -= remaining;
            Tier = Target;
            _elapsed = 0f;
            StartNext();
        }
    }
}
