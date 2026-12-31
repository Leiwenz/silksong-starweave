using System;

namespace HornetCrest;

// Time is measured in physics seconds. Nothing here belongs to a save file.
internal struct StarSkein
{
    internal float Limit { get; private set; }
    internal float Left { get; private set; }
    internal bool Taut { get; private set; }
    internal bool Spent { get; private set; }
    private float _lastCatch;
    internal float Ratio => Limit > 0f ? Left / Limit : 0f;
    internal void Reset(int tier, bool cloak, bool wings)
    {
        this = default;
        if (tier < 1 || tier > 3) return;
        Limit = Left = 1.25f + .35f * (tier-1) + (cloak ? .25f : 0f) + (wings ? .30f : 0f);
        _lastCatch = -10f;
    }
    internal void Release() => Taut = false;
    internal void Catch(float clock)
    {
        if (clock - _lastCatch < .24f || Limit <= 0) return;
        _lastCatch = clock;
        Recover(.46f);
    }
    private void Recover(float amount)
    {
        Left = Math.Min(Limit, Left + amount);
        if (Left >= .28f) Spent = false;
    }
    internal bool Pull(bool hold, bool grounded, bool gripped, float vertical, float dt)
    {
        if (Limit <= 0 || dt <= 0) { Release(); return false; }
        if (!hold || Spent || (grounded && vertical < .01f))
        {
            Release();
            if (grounded || gripped) Recover(dt*(grounded ? 4.5f : 2.6f));
            return false;
        }
        var rate = vertical > .05f ? 1f : vertical < -.05f ? .22f : .48f;
        Left = Math.Max(0f, Left - dt * rate);
        if (Left <= 0) { Spent = true; Release(); return false; }
        return Taut = true;
    }
}
