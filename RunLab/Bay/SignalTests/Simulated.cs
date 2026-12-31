// Stand-ins only. This test executable has no game or Unity assembly references.
using System;
using System.Collections.Generic;
using System.Linq;
using HutongGames.PlayMaker;
using UnityEngine;

namespace UnityEngine {
    public class Object {
        public string name;
        public static Object[] TestScene = Array.Empty<Object>();
        public static T[] FindObjectsByType<T>(FindObjectsInactive inactive, FindObjectsSortMode sort) => TestScene.OfType<T>().ToArray();
        public static implicit operator bool(Object x) => x != null;
    }
    public class Component : Object {
        public bool isActiveAndEnabled = true, enabled = true;
        public GameObject gameObject = new GameObject();
        public Transform transform => gameObject.transform;
        public T[] GetComponents<T>() where T:Component => gameObject.components.OfType<T>().ToArray();
    }
    public class GameObject : Object {
        public bool activeInHierarchy = true;
        public UnityEngine.SceneManagement.Scene scene = new UnityEngine.SceneManagement.Scene {isLoaded=true,name="test"};
        public Transform transform = new Transform();
        public List<Component> components = new List<Component>();
        public void GetComponents<T>(List<T> list) where T:Component => list.AddRange(components.OfType<T>());
        public T GetComponent<T>() where T:Component => components.OfType<T>().FirstOrDefault();
    }
    public class Transform { public (float x, float y) position; }
    public static class Time { public static float timeScale = 1, time; }
}
namespace UnityEngine.SceneManagement {
    public struct Scene { public int handle; public bool isLoaded; public string name; public bool IsValid()=>true; }
    public static class SceneManager { public static Scene current; public static Scene GetActiveScene() => current; }
}
namespace HutongGames.PlayMaker {
    public abstract class NamedVariable { public string Name; }
    public sealed class FsmBool : NamedVariable { public bool Value; }
    public sealed class FsmInt : NamedVariable { public int Value; }
    public sealed class FsmFloat : NamedVariable { public float Value; }
    public sealed class FsmString : NamedVariable { public string Value; }
    public sealed class FsmObject : NamedVariable { public UnityEngine.Object Value; }
    public sealed class FsmGameObject : NamedVariable { public GameObject Value; }
    public class FsmState { public string Name; public float StateTime; }
    public class FsmVariables {
        public FsmBool[] BoolVariables;
        public FsmInt[] IntVariables;
        public FsmFloat[] FloatVariables;
        public FsmString[] StringVariables;
        public FsmObject[] ObjectVariables;
        public FsmGameObject[] GameObjectVariables;
    }
    public class Fsm {
        public string ActiveStateName;
        public FsmState[] States;
        public FsmVariables Variables = new FsmVariables();
        public Fsm Set(string name, float seconds=0) {
            ActiveStateName = name; States = new[]{ new FsmState{Name=name,StateTime=seconds} }; return this;
        }
    }
}
public sealed class PlayMakerFSM : Component {
    private Fsm fsm;
    public string FsmName;
    public FsmVariables FsmVariables => fsm.Variables;
    public PlayMakerFSM(Fsm model, string name="Control") { fsm=model; FsmName=name; }
}
public sealed class HeroController : Component {
    public static HeroController UnsafeInstance;
    public bool acceptingInput = true;
    public PlayMakerFSM toolsFSM;
    public State cState = new State();
    public sealed class State { public bool lineCasterActive, dead, hazardDeath, recoiling, swimming, transitioning; public bool onGround=true; }
}
public sealed class GameManager : Component {
    public static GameManager UnsafeInstance;
    public bool isPaused;
}
public abstract class ManagerSingleton<T> { public static T UnsafeInstance; }
public sealed class InteractEvents : Component { public bool IsDisabled; }
public sealed class PromptMarker : Component { public bool IsVisible; }
public sealed class InteractManager : Component {
    private class Entry { public InteractEvents Interactable; public PromptMarker Prompt; }
    private Entry currentInteractable;
    public void Target(InteractEvents ev, bool on=true) {
        currentInteractable = new Entry{ Interactable=ev, Prompt=new PromptMarker{IsVisible=on} };
    }
}
public static class Simulated {
    static int checks;
    static void Check(bool ok,string description) {
        if (!ok) throw new InvalidOperationException(description);
        ++checks;
    }
    static void Main() {
        Check(!FishingSignals.Read().Valid,"No hero");
        var hero = HeroController.UnsafeInstance = new HeroController();
        var gm = GameManager.UnsafeInstance = new GameManager();
        var im = ManagerSingleton<InteractManager>.UnsafeInstance = new InteractManager();
        var tool = new Fsm().Set("Idle");
        var bait = new Fsm().Set("Air");
        var fish = new Fsm().Set("Reeling");
        hero.toolsFSM = new PlayMakerFSM(tool,"Tool Attacks");
        var v = tool.Variables;
        var b = bait.Variables;
        var c = fish.Variables;
        var go = new GameObject();
        var bug = new GameObject();
        var pick = new GameObject();
        var use = new InteractEvents();
        go.components.Add(new PlayMakerFSM(bait));
        go.transform.position=(30,14);
        bug.components.Add(new PlayMakerFSM(new Fsm().Set("Ignored"),"Dmg Response"));
        bug.components.Add(new PlayMakerFSM(fish));
        pick.components.Add(use);
        pick.transform.position=(10,12);
        v.GameObjectVariables=new [] { new FsmGameObject{Name="Linecaster Lure",Value=go} };
        v.BoolVariables=new [] {new FsmBool{Name="Is Inventory Open",Value=true},new FsmBool{Name="Can Short Throw",Value=true}};
        b.GameObjectVariables=new [] { new FsmGameObject{Name="Reelbug",Value=bug} };
        b.BoolVariables=new [] {new FsmBool{Name="Reelbug Hooked"},new FsmBool{Name="Landed",Value=true}};
        b.StringVariables=new [] {new FsmString{Name="Catch Difficulty",Value="Hard"},new FsmString{Name="Reelbug Behaviour",Value="Boss"}};
        b.IntVariables=new [] {new FsmInt{Name="Nibbles",Value=3},new FsmInt{Name="Attack HP",Value=10}};
        b.FloatVariables=new [] {new FsmFloat{Name="Hooked Time",Value=.65f},new FsmFloat{Name="Attack Timeout",Value=.8f},new FsmFloat{Name="Wait Time",Value=8}};
        c.GameObjectVariables=new [] {new FsmGameObject{Name="Reelbug Pickup",Value=pick}};
        c.ObjectVariables=new [] {new FsmObject{Name="Collectible Item",Value=new UnityEngine.Object {name="Reelbug Stick Insect"}}};
        var s=FishingSignals.Read(hero);
        Check(s.Valid&&!s.Active&&!s.LureActive&&!s.PickupActive,"Inactive tool and stale pool");
        tool.Set("Caster Charge Ground");
        Check(FishingSignals.Read().CanShortThrow,"Charge");
        tool.Set("Caster Fishing");bait.Set("Wait For Reelbug");
        s=FishingSignals.Read();
        Check(!s.Boss,"No disclosure before a bite");
        Check(s.Landed&&!s.CanReel&&s.LureX==30&&s.LureY==14&&s.WaitSeconds==8,"Wait and lure");
        foreach (var state in new [] {"False Nibble","Nibble","Nibble Pull","Nibble Pause","Nibble Fail","Depleted","Hooked Fail"}) {
            bait.Set(state);
            Check(!FishingSignals.Read().CanReel,state);
        }
        tool.Set("Caster Hook");bait.Set("Hooked",.15f);
        s=FishingSignals.Read();
        Check(s.Boss&&s.Difficulty=="Hard","Boss behavior distinct from Catch Difficulty");
        Check(s.CanReel&&s.Hooked&&!s.Won&&s.AttackHP==10&&s.Item==null&&Math.Abs(s.WindowLeft-.50f)<.001f,"First strike");
        v.BoolVariables[0].Value=false;Check(!FishingSignals.Read().CanReel,"Inventory open");
        v.BoolVariables[0].Value=true;gm.isPaused=true;Check(!FishingSignals.Read().CanReel,"Pause");
        gm.isPaused=false;Time.timeScale=0;Check(!FishingSignals.Read().CanReel,"Time stopped");
        Time.timeScale=1;bait.Set("Hooked",.65f);Check(!FishingSignals.Read().CanReel,"Late");
        tool.Set("Caster Attack",.14f);bait.Set("Attack",.14f);
        Check(!FishingSignals.Read().CanReel,"Reel cooldown");
        tool.Set("Caster Attack",.22f);bait.Set("Attack",.22f);
        s=FishingSignals.Read();
        Check(s.Fighting&&s.CanReel&&Math.Abs(s.WindowLeft-.58f)<.001f,"Repeat strike");
        bait.Set("Hook Fail"); Check(FishingSignals.Read().Failed&&!FishingSignals.Read().CanReel,"Failure");
        tool.Set("Reel In");bait.Set("Reeling");
        Check(!FishingSignals.Read().PickupActive,"No catch on early retrieval");
        b.BoolVariables[0].Value=true;pick.activeInHierarchy=false;
        s=FishingSignals.Read();
        Check(s.Won&&s.Reeling&&s.Item=="Reelbug Stick Insect"&&s.CatchState=="Reeling"&&!s.PickupActive,"Win");
        go.activeInHierarchy=false;tool.Set("Idle");fish.Set("Flop Land");pick.activeInHierarchy=true;
        s=FishingSignals.Read();
        Check(!s.Active&&!s.LureActive&&s.PickupActive&&s.PickupX==10&&s.PickupY==12,"Catch outlives lure");
        im.Target(new InteractEvents());
        Check(!FishingSignals.Read().PickupPrompt,"Wrong interaction");
        im.Target(use,false);
        Check(!FishingSignals.Read().PickupPrompt,"Hidden interaction");
        im.Target(use);
        Check(FishingSignals.Read().PickupPrompt,"Matched prompt");
        fish.Set("Picked Up");
        Check(FishingSignals.Read().PickingUp&&!FishingSignals.Read().PickupActive,"Picked up");
        fish.Set("Land");UnityEngine.SceneManagement.SceneManager.current.handle++;
        Check(!FishingSignals.Read().PickupActive,"Scene cleanup");
        Check(!FishingSignals.Read(null).Valid,"Unload");
        Console.WriteLine($"Simulated fishing signal checks passed: {checks}");
        DriveTests.Run();
    }
}
