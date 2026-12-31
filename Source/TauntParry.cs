using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using BepInEx.Logging;
using HarmonyLib;
using HutongGames.PlayMaker;
using HutongGames.PlayMaker.Actions;
using UnityEngine;

namespace MiyabiHornetCrestCompat;

// Keep one native combat FSM. Only compose its entry actions; the original Parry
// Stance -> Clash -> Cross Slash -> recovery and cancellation paths remain in charge.
internal static class TauntParry
{
    private const string Combined = "Miyabi Taunt Parry";
    private const string CombinedRings = "Miyabi Ring Taunt Parry";
    private const string Route = "MIYABI TAUNT PARRY";
    private static readonly ConditionalWeakTable<Fsm, Context> contexts = new();
    private static Func<string, bool> inherited = null!;
    private static MonoBehaviour host = null!;
    private static ManualLogSource log = null!;
    private static readonly HashSet<string> parryStates = new()
    {
        Combined, CombinedRings, "Parry Stance", "Parry Recover", "Parry Clash",
        "Change Facing?", "CrossSlash L", "CrossSlash R", "Parry Cross Slash",
        "Parry Catch", "Parry End"
    };

    private sealed class Context
    {
        internal bool Ready, Failed, Active, PaidSilk;
        internal HeroController Hero = null!;
        internal GameObject? Slash;
        internal Coroutine? Tail;
    }

    internal static void Install(Harmony harmony, Assembly assembly, MonoBehaviour owner, ManualLogSource logger)
    {
        host = owner; log = logger;
        var has = AccessTools.Method(assembly.GetType("HornetCrest.CrestInheritance"), "Has", new[] { typeof(string) });
        inherited = (Func<string, bool>)Delegate.CreateDelegate(typeof(Func<string, bool>), has);
        harmony.Patch(AccessTools.Method(typeof(FsmState), nameof(FsmState.OnEnter)),
            prefix: new HarmonyMethod(typeof(TauntParry), nameof(BeforeState)));
        log.LogInfo("Shaman-gated Taunt + Cross Stitch synergy enabled; native Taunt cost, both thread effects and voices retained.");
    }

    private static void BeforeState(FsmState __instance)
    {
        var fsm = __instance.Fsm;
        if (fsm == null || fsm.Name != "Silk Specials") return;
        if (contexts.TryGetValue(fsm, out var context) && context.Active && !parryStates.Contains(__instance.Name))
            Cleanup(context);
        if (__instance.Name != "Taunt Check") return;
        var hero = fsm.GameObject.GetComponent<HeroController>();
        if (hero == null || hero != HeroController.instance) return;
        context ??= contexts.GetValue(fsm, _ => new Context { Hero = hero });
        if (context.Ready || context.Failed) return;
        try { Prepare(fsm, context); context.Ready = true; }
        catch (Exception e)
        {
            context.Failed = true;
            log.LogError("Taunt synergy could not be prepared; original Taunt retained: " + e);
        }
    }

    private static FsmState State(Fsm fsm, string name) => fsm.States.Single(s => s.Name == name);
    private static FsmStateAction[] Copy(Fsm fsm, string name) => new FsmState(State(fsm, name)).Actions;
    private static FsmTransition Transition(string eventName, FsmState target) => new()
        { FsmEvent = FsmEvent.GetFsmEvent(eventName), ToState = target.Name, ToFsmState = target };

    private static void Prepare(Fsm fsm, Context context)
    {
        // Validate all dependencies before changing either native entry.
        var parry = State(fsm, "Parry Start");
        if (parry.Actions.OfType<TakeSilk>().Count() != 1 ||
            parry.Actions.OfType<PlayRandomAudioClipTableV3>().Count() != 1 ||
            parry.Actions.OfType<AudioPlayerOneShotSingle>().Count() != 1)
            throw new InvalidOperationException("Unexpected Parry Start actions");
        var silk = State(fsm, "Silk Taunt");
        if (silk.Actions.OfType<TakeSilk>().Single().amount.Name != "Taunt Cost" ||
            !silk.Actions.OfType<ActivateGameObject>().Any(a => a.gameObject.GameObject.Name == "Taunt Thread"))
            throw new InvalidOperationException("Unexpected native Taunt cost/thread binding");
        foreach (var name in parryStates.Where(n => n != Combined && n != CombinedRings)) State(fsm, name);
        var normal = Build(fsm, context, false);
        var rings = Build(fsm, context, true);
        var antic = State(fsm, "Taunt Antic");
        var ringAntic = State(fsm, "Taunt Antic Rings");
        fsm.States = fsm.States.Concat(new[] { normal, rings }).ToArray();
        AddGate(antic, normal, context, false);
        AddGate(ringAntic, rings, context, true);
        log.LogInfo("Taunt synergy prepared: native cost/voice selection -> combined entry -> native Parry Stance; both VFX retained.");
    }

    private static FsmState Build(Fsm fsm, Context context, bool rings)
    {
        var combined = new FsmState(fsm) { Name = rings ? CombinedRings : Combined, IsSequence = false };
        var actions = new List<FsmStateAction> { new Begin(context) };
        // Normal Standard/Beast voice selection and Silk Taunt already ran natively.
        // Ring voice selection lives in its antic state, so preserve that here too.
        actions.AddRange(Copy(fsm, rings ? "Taunt Antic Rings" : "Taunt Antic")
            .Where(a => a is AudioPlayerOneShotSingle || a is PlayRandomAudioClipTable));
        actions.AddRange(Copy(fsm, rings ? "Taunt Rings" : "Taunt")
            .Where(a => !(a is GameObjectCompare) && !(a is Tk2dWatchAnimationEvents) &&
                        a.GetType().Name != "CheckIsCharacterGrounded"));
        // Also retain both visual effects on the native ring/silkless variants.
        // SetActive(true) is a no-op when the paid Taunt already activated this.
        actions.AddRange(Copy(fsm, "Silk Taunt").OfType<ActivateGameObject>());
        // Native parry setup owns movement, hitbox, animations, flash, regular/zap
        // thread and the prepare sound. No second silk deduction or competing voice.
        actions.AddRange(Copy(fsm, "Parry Start").Where(a => !(a is TakeSilk) &&
            !(a is GetPlayerDataVariable) && !(a is PlayRandomAudioClipTableV3)));
        var tailSound = Copy(fsm, "Taunt End").OfType<PlayRandomAudioClipTable>().Single();
        actions.Add(new CommitTaunt(context, rings, tailSound));
        combined.Actions = actions.ToArray();
        combined.Transitions = new[] { Transition("FINISHED", State(fsm, "Parry Stance")) };
        return combined;
    }

    private static void AddGate(FsmState source, FsmState target, Context context, bool rings)
    {
        source.Transitions = source.Transitions.Concat(new[] { Transition(Route, target) }).ToArray();
        source.Actions = new FsmStateAction[] { new Gate(context) }.Concat(source.Actions).ToArray();
    }

    private sealed class Gate : FsmStateAction
    {
        private readonly Context context;
        internal Gate(Context context) { this.context = context; }
        public override void OnEnter()
        {
            // Acquisition is the only extra unlock condition; native Taunt checks
            // have already decided ground/control eligibility and its resource cost.
            if (context.Ready && inherited("Spell"))
                Fsm.Event(Route);
            Finish();
        }
    }

    private sealed class Begin : FsmStateAction
    {
        private readonly Context context;
        internal Begin(Context context) { this.context = context; }
        public override void OnEnter()
        {
            Cleanup(context);
            context.Active = true;
            context.PaidSilk = Fsm.Variables.FindFsmString("Method Name").Value == "SilkTaunted";
            Finish();
        }
    }

    private sealed class CommitTaunt : FsmStateAction
    {
        private readonly Context context;
        private readonly bool rings;
        private readonly PlayRandomAudioClipTable tailSound;
        internal CommitTaunt(Context context, bool rings, PlayRandomAudioClipTable tailSound)
            { this.context = context; this.rings = rings; this.tailSound = tailSound; }
        public override void OnEnter()
        {
            // Taunt's buff commits with the combined stance, including when its
            // defensive window immediately counters an incoming enemy attack.
            if (rings) context.Hero.RingTaunted();
            else if (context.PaidSilk) context.Hero.SilkTaunted();
            var slash = rings ? null : Fsm.Variables.FindFsmGameObject("Taunt Slash").Value;
            if (slash != null)
            {
                var clip = context.Hero.GetComponent<IHeroAnimationController>()?.GetClip("Taunt");
                var events = clip?.frames.Select((frame, index) => (frame, index))
                    .Where(x => x.frame.triggerEvent).Select(x => x.index).ToArray() ?? Array.Empty<int>();
                // Original Taunt Slash lasts between its two animation events.
                // Never extend its damaging lifetime to cover the whole counter.
                if (events.Length >= 2 && clip != null && clip.fps > 0)
                {
                    context.Slash = slash;
                    slash.SetActive(true);
                    context.Tail = host.StartCoroutine(EndSlash(context, (events[1] - events[0]) / clip.fps, tailSound, State));
                }
                else log.LogWarning("Taunt Slash has no verified timing; skipped optional slash, parry and Taunt buff remain enabled.");
            }
            if (context.Tail == null) PlayTail(tailSound, State);
            log.LogInfo("Combined Taunt committed: rings=" + rings + " silk=" + PlayerData.instance.silk +
                        "; native parry window + Taunt Thread active.");
            Finish();
        }
    }

    private static IEnumerator EndSlash(Context context, float duration, PlayRandomAudioClipTable sound, FsmState owner)
    {
        yield return new WaitForSeconds(duration);
        if (context.Slash != null) context.Slash.SetActive(false);
        context.Slash = null;
        context.Tail = null;
        if (context.Active && context.Hero != null) PlayTail(sound, owner);
    }

    private static void PlayTail(PlayRandomAudioClipTable sound, FsmState owner)
    {
        sound.Init(owner);
        sound.OnEnter();
        sound.OnExit();
    }

    private static void Cleanup(Context context)
    {
        context.Active = false;
        if (context.Tail != null) host.StopCoroutine(context.Tail);
        context.Tail = null;
        if (context.Slash != null) context.Slash.SetActive(false);
        context.Slash = null;
        // Parry and Taunt Thread are cleaned by the original Special End/Cancel All.
    }
}
