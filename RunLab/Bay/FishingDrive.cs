// Silksong 1.1.33502. Single-cast input policy. The caller owns the input device.
// Tick returns a complete key set for this frame. It never submits input or game events.
using System;
using System.Collections.Generic;
using System.Reflection;
using UnityEngine;
using UnityEngine.SceneManagement;

public sealed class FishingDrive
{
    public readonly struct Output
    {
        public readonly string Keys, Reason, Item;
        public readonly bool Done;
        public readonly float Dx, Dy;
        internal Output(string keys, bool done, string reason, string item, float dx, float dy)
        {
            Keys = keys; Done = done; Reason = reason; Item = item; Dx = dx; Dy = dy;
        }
    }

    // Separating the snapshot from the decision lets tests use recorded or simulated
    // timing without running the Unity player. No reference to a save or player profile.
    public struct Frame
    {
        public FishingSignals.Sample Signal;
        public float Now, GameTime, X, Y;
        public int Scene;
        public bool Safe, Ready, Grounded, OtherPrompt;
        public string EquippedSlot;
    }

    enum Phase { Begin, Prepare, Charge, Fish, Landing, Collect, Retract, Stopped }
    const float ReleaseGap = .055f, Pulse = .055f, PullSpacing = .22f;
    const int MaxPulls = 24;
    readonly float timeout;
    readonly string slot, range, pull;
    readonly bool watchOnly;
    Phase phase;
    Output final;
    float start, lastNow, lastGame, stageAt, lastPress = -100f;
    float dx, dy, lastStep = -100f;
    int scene, pulls, attempts, ticks;
    bool sentCast, boss, sawPickup;
    string castKeys, item = "", retractReason;
    public FishingSignals.Sample Last { get; private set; }

    // Examples: f,short   uf,mid   df,long,a   auto,mid   watch,f
    // Empty and "a" retain the old watch-only behavior.
    public FishingDrive(string spec, float timeoutSeconds = 42f)
    {
        var words = (spec ?? "").Trim().TrimStart('?').ToLowerInvariant().Split(',');
        slot = words[0];
        watchOnly = slot == "" || slot == "watch" || slot == "a";
        range = !watchOnly && words.Length > 1 ? words[1] : "mid";
        int pullIndex = watchOnly ? 1 : 2;
        pull = words.Length > pullIndex ? words[pullIndex] : slot == "a" ? "a" : "f";
        timeout = Math.Min(timeoutSeconds, 44f);
        if (!Finite(timeout) || timeout <= 0 ||
            (!watchOnly && slot != "f" && slot != "uf" && slot != "df" && slot != "auto") ||
            (range != "short" && range != "mid" && range != "long") ||
            (pull != "f" && pull != "a") || words.Length > pullIndex + 1)
            Stop("bad-options");
    }

    static bool Finite(float n) => !float.IsNaN(n) && !float.IsInfinity(n);
    Output Wait(string reason, string keys = "") => new Output(keys, false, reason, item, dx, dy);
    Output Stop(string reason)
    {
        phase = Phase.Stopped;
        return final = new Output("", true, reason, item, dx, dy);
    }
    public Output Cancel() => phase == Phase.Stopped ? final : Stop("cancelled");

    // Main-thread adapter. safeStep is optional. Without it this class never walks.
    public Output Tick(HeroController hero, float now, Func<int, bool> safeStep = null)
    {
        if (phase == Phase.Stopped) return final;
        var gm = GameManager.UnsafeInstance;
        if (!hero || hero.cState == null || !gm || gm.isPaused || Time.timeScale <= 0)
            return Stop("unavailable");
        var h = hero.cState;
        if (h.dead || h.hazardDeath || h.recoiling || h.swimming || h.transitioning)
            return Stop("interrupted");
        var xy = hero.transform.position;
        var snapshot = FishingSignals.Read(hero);
        bool preparing = (phase == Phase.Begin || phase == Phase.Prepare) && !watchOnly && !snapshot.Active;
        return Tick(new Frame {
            Now = now, GameTime = Time.time, X = xy.x, Y = xy.y,
            Scene = SceneManager.GetActiveScene().handle, Safe = true,
            Ready = hero.acceptingInput, Grounded = h.onGround,
            OtherPrompt = preparing && FishingWaters.HasInteraction,
            EquippedSlot = preparing ? FishingWaters.EquippedSlot() : null,
            Signal = snapshot
        }, safeStep);
    }

    public Output Tick(Frame x, Func<int, bool> safeStep = null)
    {
        if (phase == Phase.Stopped) return final;
        if (++ticks > 32768) return Stop("tick-limit");
        var s = Last = x.Signal;
        if (!x.Safe || !s.Valid || !Finite(x.Now) || !Finite(x.GameTime)) return Stop("invalid-frame");
        if (phase == Phase.Begin)
        {
            scene = x.Scene;
            start = lastNow = x.Now;
            stageAt = lastGame = x.GameTime;
            if (s.PickupActive || s.PickingUp) return Stop("prior-pickup");
            phase = s.Active ? Phase.Fish : Phase.Prepare;
        }
        if (x.Scene != scene) return Stop("scene-changed");
        if (x.Now < lastNow || x.GameTime < lastGame) return Stop("clock-reset");
        lastNow = x.Now; lastGame = x.GameTime;
        float left = timeout - (x.Now - start);
        if (left <= 0) return Stop("timeout");
        float age = x.GameTime - stageAt;

        if (phase == Phase.Prepare)
        {
            if (s.Active) phase = Phase.Fish; // A manually started cast already exists.
            else if (watchOnly) return age < .7f ? Wait("watch") : Stop("no-line");
            else
            {
                if (!x.Grounded || !x.Ready) return age < 1f ? Wait("await-control") : Stop("not-ready");
                if (age < ReleaseGap) return Wait("release");
                if (left < 1f) return Stop("too-little-time");
                if (string.IsNullOrEmpty(x.EquippedSlot))
                    return age < .8f ? Wait("slot-check") : Stop("slot-unavailable");
                castKeys = slot == "auto" ? x.EquippedSlot : slot;
                if (castKeys != "f" && castKeys != "uf" && castKeys != "df") return Stop("no-linecaster");
                if (castKeys != x.EquippedSlot) return Stop("wrong-slot");
                if (x.OtherPrompt && castKeys != "f") return Stop("interaction-in-range");
                phase = Phase.Charge; stageAt = x.GameTime; sentCast = true;
                return Wait("cast", castKeys);
            }
        }

        if (phase == Phase.Charge)
        {
            if (!x.Grounded) return Stop("left-ground");
            if (age >= 3f) return Stop("charge-timeout");
            if (s.Tool == "Caster Start") return Wait("charging", "f");
            if (s.Tool == "Caster Charge Ground" || s.Tool == "Caster Charged" ||
                s.Tool == "Caster Charge Ground Long" || s.Tool == "Caster Charged Long")
            {
                bool release = s.Tool == "Caster Charged Long" ||
                    (range != "long" && (s.Tool == "Caster Charged" || s.Tool == "Caster Charge Ground Long")) ||
                    (range == "short" && s.CanShortThrow);
                if (!release) return Wait("charging", "f");
                phase = Phase.Fish; stageAt = x.GameTime;
                return Wait("release-cast");
            }
            if (!s.Active)
                return age < .48f ? Wait("await-cast", castKeys) : Stop("cast-not-started");
            phase = Phase.Fish; stageAt = x.GameTime;
        }

        // Trash from an earlier cast can stay on shore for minutes. The
        // next active line must still follow its own bobber and pull count.
        bool priorJunk = s.Active && !s.Won && !s.PickupActive && !s.PickingUp &&
                         s.CatchState == "Junk G";
        if (!priorJunk && !string.IsNullOrEmpty(s.Item)) item = s.Item;
        if (s.Boss) boss = true;
        if (s.PickupActive)
        {
            sawPickup = true;
            dx = s.PickupX - x.X; dy = s.PickupY - x.Y;
        }
        if (phase == Phase.Retract)
        {
            if (!s.Active || age >= 1.1f) return Stop(retractReason);
            return Wait("retract", age < Pulse && s.Tool == "Caster Fishing" ? "f" : "");
        }
        if (phase == Phase.Fish)
        {
            if (s.Won || s.PickupActive || (!priorJunk && !string.IsNullOrEmpty(s.CatchState)))
            {
                if (boss) return Stop("boss-hooked");
                phase = Phase.Landing; stageAt = x.GameTime;
                return Wait("landing");
            }
            if (s.Lure == "Hook Fail" || s.Tool == "Hook Fail") return Stop("pull-failed");
            if (s.Lure == "Lava Fail" || s.Lure == "Spike Fail" || s.Lure == "No Catch Fail" ||
                s.Lure == "Timeout Fail" || s.Lure == "Abyss Fail" ||
                s.Lure == "Lava Lure In Water Fail" || s.Tool == "Caster Spike Cancel")
                return Stop("bad-landing");
            if (!s.Active)
                return Stop(sentCast ? "cast-ended" : "line-ended");
            if (s.Lure == "Hooked Fail" || s.Lure == "Nibble Fail" || s.Tool == "Unhook") boss = false;

            // A light nibble or a false nibble is never a bite. During Caster Fishing
            // a press retrieves an empty line. Deliberate retrieval is only for a
            // depleted pool or an expiring, unattended wait in this cast.
            if (s.Tool == "Caster Fishing" && s.InputGate && !s.Nibbling &&
                (s.Lure == "Depleted" || (!watchOnly && left <= 1.3f && s.Lure == "Wait For Reelbug")))
            {
                retractReason = s.Lure == "Depleted" ? "depleted" : "wait-expired";
                phase = Phase.Retract; stageAt = x.GameTime;
                return Wait("retract", "f");
            }
            if (!(s.Hooked || s.Fighting) || !s.InputGate)
                return Wait(s.Nibbling ? "nibble" : "waiting");
            float gap = x.GameTime - lastPress;
            if (gap < Pulse) return Wait("press", pull);
            if (gap < PullSpacing || !s.CanReel || (s.Fighting && s.AttackHP <= 0))
                return Wait("release");
            if (pulls >= MaxPulls) return Stop("pull-limit");
            ++pulls; lastPress = x.GameTime;
            return Wait("press", pull);
        }

        if (phase == Phase.Landing)
        {
            if (s.CatchState == "Picked Up") return Stop("pickup-event");
            if (s.PickupActive && !s.Active && x.Ready && x.Grounded)
            {
                phase = Phase.Collect; stageAt = x.GameTime; age = 0;
            }
            else if (age > 3.5f)
                return Stop(sawPickup ? "pickup-unavailable" : "landed-check");
            else return Wait("landing");
        }
        if (s.CatchState == "Picked Up") return Stop("pickup-event");
        if (s.PickingUp) return age < 4f ? Wait("picking-up") : Stop("pickup-check");
        if (!s.PickupActive) return Stop(attempts > 0 ? "pickup-check" : "pickup-lost");
        if (age >= 4f || !x.Grounded) return Stop("pickup-unavailable");
        if (!x.Ready || s.Active) return Wait("await-pickup");
        if (s.PickupPrompt)
        {
            if (age < .13f || x.GameTime - lastStep < .09f) return Wait("settle");
            float gap = x.GameTime - lastPress;
            if (attempts > 0 && gap < Pulse) return Wait("pickup", "u");
            if (gap < .5f) return Wait("settle");
            if (attempts >= 2) return Stop("pickup-check");
            ++attempts; lastPress = x.GameTime;
            return Wait("pickup", "u");
        }
        if (attempts > 0) return age < 2.5f ? Wait("pickup-check") : Stop("pickup-check");
        if (age < .30f) return Wait("await-prompt");
        if (!Finite(dx) || !Finite(dy)) return Stop("bad-position");
        int dir = dx > 0 ? 1 : -1;
        if (safeStep != null && Math.Abs(dx) > .50f && Math.Abs(dx) <= 5f &&
            Math.Abs(dy) < 1.8f && age < 1.35f && safeStep(dir))
        {
            lastStep = x.GameTime;
            return Wait("approach", dir > 0 ? "r" : "l");
        }
        return age < .85f ? Wait("await-prompt") : Stop(dx < -.5f ? "pickup-left" :
            dx > .5f ? "pickup-right" : "pickup-near");
    }
}

// On-demand, read-only fishing spots for the loaded room. Never run this every frame.
// The caller may pass a set of missing item names from its own legitimate observation.
public static class FishingWaters
{
    const BindingFlags Fields = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
    static readonly FieldInfo Current = typeof(InteractManager).GetField("currentInteractable", Fields);
    static readonly FieldInfo Bound = typeof(ToolItemManager).GetField("boundAttackTools", Fields);
    static readonly FieldInfo Changed = typeof(ToolItemManager).GetField("queueAttackToolsChanged", Fields);
    static readonly FieldInfo Override = typeof(ToolItemManager).GetField("customToolOverride", Fields);
    static readonly FieldInfo Group = typeof(ReelbugSource).GetField("reelbugGroup", Fields);
    static readonly FieldInfo Rows = typeof(ReelbugGroup).GetField("reelbugGroup", Fields);
    static readonly Type Row = Rows?.FieldType.GetElementType();
    static readonly FieldInfo Fish = Row?.GetField("Reelbug", Fields);
    static readonly FieldInfo Weight = Row?.GetField("Probability", Fields);
    static readonly FieldInfo Splash = typeof(ReelbugSource).GetField("corpseSplashFsm", Fields);
    static readonly string[] Slots = { "f", "uf", "df" };

    // Do not call GetBoundAttackTool here. It rebuilds the live binding cache.
    public static string EquippedSlot()
    {
        var mgr = ManagerSingleton<ToolItemManager>.UnsafeInstance;
        if (!mgr || ToolItemManager.ActiveState != ToolsActiveStates.Active ||
            !(Changed?.GetValue(mgr) is bool pending) || pending || Override == null)
            return null;
        var special = Override.GetValue(mgr) as ToolItem;
        if (special) return special.name == "Linecaster" ? "f" : "none";
        var tools = Bound?.GetValue(mgr) as ToolItem[];
        if (tools == null || tools.Length < 3) return null;
        for (int i = 0; i < 3; ++i)
            if (tools[i] && tools[i].name == "Linecaster") return Slots[i];
        return "none";
    }

    internal static bool HasInteraction
    {
        get
        {
            var mgr = ManagerSingleton<InteractManager>.UnsafeInstance;
            return !mgr || Current == null || Current.GetValue(mgr) != null;
        }
    }

    public sealed class Pool
    {
        public string Scene, Group, Direction;
        public float Left, Right, Y, Distance;
        public bool Lava, Ocean, Fallback;
        public int Abundance = -1;
        public string[] Species, Needed;
    }

    // lure = -1 lists all candidate species. 0 standard, 1 lava, 2 lifeblood.
    // The bounds are water coordinates, not walkable ground or a trajectory prediction.
    public static Pool[] Read(HeroController hero, ISet<string> missing = null, int lure = -1)
    {
        if (!hero || lure < -1 || lure > 2) return Array.Empty<Pool>();
        var here = hero.transform.position;
        var pools = new List<Pool>();
        foreach (var source in UnityEngine.Object.FindObjectsByType<ReelbugSource>(
                     FindObjectsInactive.Exclude, FindObjectsSortMode.None))
        {
            if (!source || !source.isActiveAndEnabled || !source.CanCatchReelbug) continue;
            var scene = source.gameObject.scene;
            if (!scene.IsValid() || !scene.isLoaded) continue;
            bool lava = source is LavaBox;
            if (lure >= 0 && (lure == 1) != lava) continue;
            var group = Group?.GetValue(source) as ReelbugGroup;
            var candidates = new SortedSet<string>(StringComparer.Ordinal);
            var needed = new List<string>();
            // The stored probability rows are read directly. GetReelbug would consume
            // RNG and modify the group's dynamic catch weights.
            var rows = group ? Rows?.GetValue(group) as Array : null;
            if (rows != null)
            {
                foreach (var row in rows)
                {
                    if (row == null || !(Weight?.GetValue(row) is float weight) || weight <= 0) continue;
                    var fish = Fish?.GetValue(row) as Reelbug;
                    if (!fish || !fish.ShowInCollection) continue;
                    int required = (int)fish.GetRequiredLureType();
                    if (lure >= 0 && required >= 0 && required != lure) continue;
                    var collectable = fish.GetCollectibleReelbug();
                    if (collectable) candidates.Add(collectable.name);
                }
            }
            if (missing != null)
                foreach (string name in candidates)
                    if (missing.Contains(name)) needed.Add(name);
            var species = new string[candidates.Count];
            candidates.CopyTo(species);
            var targets = needed.ToArray();
            int abundance = -1;
            bool ocean = false;
            var splash = Splash?.GetValue(source) as PlayMakerFSM;
            if (splash && splash.isActiveAndEnabled && splash.FsmVariables != null)
            {
                foreach (var v in splash.FsmVariables.IntVariables)
                    if (v != null && v.Name == "Value") abundance = v.Value;
                foreach (var v in splash.FsmVariables.BoolVariables)
                    if (v != null && v.Name == "Is Ocean") ocean = v.Value;
            }
            foreach (var box in source.GetComponents<BoxCollider2D>())
            {
                if (!box || !box.enabled) continue;
                var bounds = box.bounds;
                float x0 = bounds.min.x, x1 = bounds.max.x, y = bounds.max.y;
                if (x1 <= x0) continue;
                float dx = Math.Max(x0 - here.x, Math.Max(0f, here.x - x1));
                float dy = y - here.y;
                pools.Add(new Pool {
                    Scene = scene.name, Group = group ? group.name : "", Fallback = rows == null,
                    Left = x0, Right = x1, Y = y, Lava = lava, Ocean = ocean, Abundance = abundance,
                    Direction = here.x < x0 ? "right" : here.x > x1 ? "left" : "overlap",
                    Distance = (float)Math.Sqrt(dx * dx + dy * dy), Species = species, Needed = targets
                });
            }
        }
        pools.Sort((a, b) => {
            int n = b.Needed.Length.CompareTo(a.Needed.Length);
            return n != 0 ? n : a.Distance.CompareTo(b.Distance);
        });
        return pools.ToArray();
    }
}
