// Read-only Silksong 1.1.33502 linecaster observer. Call on the Unity main thread.
// Prefer Read(hero) if the caller already has a hero reference.
using System;
using System.Collections.Generic;
using System.Reflection;
using HutongGames.PlayMaker;
using UnityEngine;

public static class FishingSignals
{
    // No Unity objects escape into a JSON serializer. All times are scaled game seconds.
    public struct Sample
    {
        public bool Valid, Active, InputGate, CanShortThrow, QuickSling;
        public string Tool, Lure, CatchState, Difficulty, Item;
        public bool LureActive, Landed, InWater, InLava, Nibbling, Hooked, Fighting;
        public bool CanReel, Won, Reeling, Failed, PickupActive, PickupPrompt, PickingUp, Boss;
        public int LureType, Nibbles, AttackHP;
        public float ToolAge, LureAge, WaitSeconds, HookSeconds, AttackSeconds, WindowLeft;
        public float LureX, LureY, PickupX, PickupY;
    }

    // HeroController.instance may initialize the singleton. PlayMakerFSM.Fsm writes its
    // owner. Read the backing references instead. Missing fields disable the related signal.
    const BindingFlags InstanceFields = BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public;
    static readonly FieldInfo FsmField = typeof(PlayMakerFSM).GetField("fsm", InstanceFields);
    static readonly FieldInfo CurrentField = typeof(InteractManager).GetField("currentInteractable", InstanceFields);
    static readonly FieldInfo TargetField = CurrentField?.FieldType.GetField("Interactable", InstanceFields);
    static readonly FieldInfo PromptField = CurrentField?.FieldType.GetField("Prompt", InstanceFields);
    static readonly List<PlayMakerFSM> Components = new List<PlayMakerFSM>(4);

    // Cache only our own references, never create or set a variable on a game FSM.
    static HeroController owner;
    static PlayMakerFSM tools, lureControl, bugControl;
    static GameObject lure, bug, pickup;
    static InteractEvents interaction;
    static UnityEngine.Object lastItem;
    static string itemName;
    static int sceneHandle;

    static PlayMakerFSM Control(GameObject go)
    {
        if (!go) return null;
        go.GetComponents(Components);
        PlayMakerFSM result = null;
        foreach (var x in Components)
            if (x && x.FsmName == "Control") { result = x; break; }
        Components.Clear();
        return result;
    }

    static void ResetCatch()
    {
        bug = pickup = null;
        bugControl = null;
        interaction = null;
        lastItem = null;
        itemName = null;
    }

    static void Clear()
    {
        owner = null;
        tools = lureControl = null;
        lure = null;
        ResetCatch();
    }

    static Fsm Inspect(PlayMakerFSM source)
        => source && source.isActiveAndEnabled ? FsmField?.GetValue(source) as Fsm : null;

    // ActiveStateName reads the raw state name. Avoid Fsm.ActiveState and Actions,
    // which may lazily resolve a state or load a state action list.
    static float Age(Fsm fsm, string name)
    {
        var states = fsm?.States;
        if (states != null && !string.IsNullOrEmpty(name))
            foreach (var st in states)
                if (st != null && st.Name == name) return st.StateTime;
        return -1f;
    }

    // Reading the arrays bypasses PlayMaker's lazy variable dictionary construction.
    static T Find<T>(T[] vars, string key) where T : NamedVariable
    {
        if (vars != null)
            foreach (var value in vars)
                if (value != null && value.Name == key) return value;
        return null;
    }

    static bool Flag(FsmVariables vars, string key) => Find(vars.BoolVariables, key)?.Value == true;
    static int Number(FsmVariables vars, string key) => Find(vars.IntVariables, key)?.Value ?? -1;
    static float Seconds(FsmVariables vars, string key) => Find(vars.FloatVariables, key)?.Value ?? -1f;
    static GameObject Ref(FsmVariables vars, string key) => Find(vars.GameObjectVariables, key)?.Value;

    static bool IsCaster(string state)
    {
        if (string.IsNullOrEmpty(state)) return false;
        return state.StartsWith("Caster ", StringComparison.Ordinal) ||
            state.StartsWith("Reel Vox ", StringComparison.Ordinal) ||
            state == "Set Lure Spawn" || state == "Wait For Lure Landed" ||
            state == "Fishing Start" || state == "Reel In" ||
            state == "Linecaster Catch Small" || state == "Linecaster End" ||
            state == "Unhook" || state == "Hook Fail" || state == "Hook To Roar";
    }

    public static Sample Read() => Read(HeroController.UnsafeInstance);

    public static Sample Read(HeroController hero)
    {
        if (!hero || !hero.toolsFSM)
        {
            Clear();
            return default;
        }
        int scene = UnityEngine.SceneManagement.SceneManager.GetActiveScene().handle;
        if (owner != hero || tools != hero.toolsFSM || sceneHandle != scene)
        {
            Clear();
            owner = hero;
            tools = hero.toolsFSM;
            sceneHandle = scene;
        }
        var t = Inspect(tools);
        var v = t?.Variables;
        if (v == null) { Clear(); return default; }
        var s = new Sample {
            Valid = true, Tool = t.ActiveStateName, LureType = -1, Nibbles = -1, AttackHP = -1,
            LureAge = -1, ToolAge = -1, WaitSeconds = -1, HookSeconds = -1, AttackSeconds = -1, WindowLeft = -1
        };
        s.Active = IsCaster(s.Tool) || (hero.cState != null && hero.cState.lineCasterActive);
        if (s.Active)
        {
            s.ToolAge = Age(t, s.Tool);
            s.QuickSling = Flag(v, "Quick Sling Equipped");
            s.CanShortThrow = s.Tool == "Caster Charge Ground" && Flag(v, "Can Short Throw");
            // GetInventoryOpen is followed by BoolFlipEveryFrame in these three states.
            var manager = GameManager.UnsafeInstance;
            s.InputGate = manager && !manager.isPaused && (s.Tool == "Caster Hook" || s.Tool == "Caster Attack" || s.Tool == "Caster Fishing") &&
                          Flag(v, "Is Inventory Open") && Time.timeScale > 0f;
        }
        var liveLure = s.Active ? Ref(v, "Linecaster Lure") : null;
        if (liveLure && liveLure.activeInHierarchy)
        {
            if (lure != liveLure || !lureControl)
            {
                lure = liveLure;
                lureControl = Control(lure);
            }
            var f = Inspect(lureControl);
            if (f?.Variables != null) ObserveLure(ref s, f);
        }
        else
        {
            lure = null;
            lureControl = null;
        }
        if (bug && bug.activeInHierarchy) ObserveCatch(ref s);
        else if (!ReferenceEquals(bug, null)) ResetCatch();
        return s;
    }

    static void ObserveLure(ref Sample s, Fsm f)
    {
        var v = f.Variables;
        s.LureActive = true;
        s.Lure = f.ActiveStateName;
        s.LureAge = Age(f, s.Lure);
        var xy = lure.transform.position;
        s.LureX = xy.x; s.LureY = xy.y;
        s.LureType = Number(v, "LinecasterToolState");
        s.Landed = Flag(v, "Landed");
        s.InWater = Flag(v, "In Water");
        s.InLava = Flag(v, "In Lava");
        s.Nibbling = s.Tool == "Caster Nibble" || s.Lure == "Nibble" || s.Lure == "Nibble Pull" ||
                     s.Lure == "False Nibble" || s.Lure == "False Nibble Pull";
        if (s.Lure == "Wait For Reelbug") s.WaitSeconds = Seconds(v, "Wait Time");
        if (s.Lure == "Wait For Reelbug" || s.Nibbling || s.Lure == "Nibble Pause" ||
            s.Lure == "False Nibble Pause" || s.Lure == "Hooked" || s.Lure == "Attack")
            s.Nibbles = Number(v, "Nibbles");
        s.Hooked = s.Tool == "Caster Hook" && s.Lure == "Hooked";
        s.Fighting = s.Tool == "Caster Attack" && s.Lure == "Attack";
        if (s.Hooked || s.Fighting)
        {
            s.AttackHP = Number(v, "Attack HP");
            s.Difficulty = Find(v.StringVariables, "Catch Difficulty")?.Value;
            s.HookSeconds = Seconds(v, "Hooked Time");
            s.AttackSeconds = Seconds(v, "Attack Timeout");
            float limit = s.Hooked ? s.HookSeconds : s.AttackSeconds;
            if (s.LureAge >= 0 && limit >= 0) s.WindowLeft = Math.Max(0f, limit - s.LureAge);
            // The listener counts down 0.15 s before it checks WasPressed again.
            s.CanReel = s.InputGate && s.WindowLeft > 0f &&
                        (s.Hooked || (s.Fighting && s.ToolAge >= 0.15f));
        }
        s.Won = Flag(v, "Reelbug Hooked");
        // Boss is a behavior, not a member of CatchDifficulty. Only expose it once
        // the player has a live hook or has completed the pull.
        s.Boss = (s.Hooked || s.Fighting || s.Won) &&
                 Find(v.StringVariables, "Reelbug Behaviour")?.Value == "Boss";
        s.Reeling = s.Lure == "Reeling" || s.Tool == "Reel In" || s.Tool == "Linecaster Catch Small";
        s.Failed = s.Lure == "Hooked Fail" || s.Lure == "Hook Fail" || s.Lure == "Nibble Fail" ||
                   s.Lure == "Lava Fail" || s.Lure == "Timeout Fail" || s.Lure == "Spike Fail" ||
                   s.Lure == "Abyss Fail" || s.Lure == "No Catch Fail" || s.Lure == "Depleted";
        // The bait returns to its pool while the caught bug is still jumping on shore.
        // Latch only the object from this real reel-in, never a pool's stale reference.
        if (s.Won && (s.Lure == "Reel Start" || s.Lure == "Reeling" || s.Lure == "Catch"))
        {
            var target = Ref(v, "Reelbug");
            if (target && target.activeInHierarchy && (target != bug || !bugControl))
            {
                ResetCatch();
                bug = target;
                bugControl = Control(bug);
            }
        }
    }

    static void ObserveCatch(ref Sample s)
    {
        var f = Inspect(bugControl);
        if (f?.Variables == null) return;
        s.CatchState = f.ActiveStateName;
        var v = f.Variables;
        s.PickingUp = Flag(v, "Picking Up") || s.CatchState == "Picked Up";
        var item = Find(v.ObjectVariables, "Collectible Item")?.Value;
        if (item != lastItem)
        {
            lastItem = item;
            itemName = item ? item.name : null;
        }
        s.Item = itemName;
        var candidate = Ref(v, "Reelbug Pickup");
        if (candidate != pickup)
        {
            pickup = candidate;
            interaction = candidate ? candidate.GetComponent<InteractEvents>() : null;
        }
        var xy = (pickup ? pickup : bug).transform.position;
        s.PickupX = xy.x; s.PickupY = xy.y;
        s.PickupActive = pickup && pickup.activeInHierarchy && interaction && interaction.isActiveAndEnabled &&
                         !interaction.IsDisabled && !s.PickingUp;
        if (!s.PickupActive) return;
        var manager = ManagerSingleton<InteractManager>.UnsafeInstance;
        var entry = manager ? CurrentField?.GetValue(manager) : null;
        s.PickupPrompt = entry != null && ReferenceEquals(TargetField?.GetValue(entry), interaction) &&
                         PromptField?.GetValue(entry) is PromptMarker marker && marker && marker.IsVisible;
    }

    public static string Describe()
    {
        var s = Read();
        if (!s.Valid) return "unavailable";
        return FormattableString.Invariant($"tool={s.Tool} lure={s.Lure} hp={s.AttackHP} reel={s.CanReel} left={s.WindowLeft:F2} catch={s.CatchState} item={s.Item} pickup={s.PickupPrompt} xy={s.PickupX:F2},{s.PickupY:F2}");
    }
}
