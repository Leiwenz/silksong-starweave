// Stand-ins only. These types never reference, start or modify the real game.
using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;
using static FishingDrive;
using Sample = FishingSignals.Sample;

namespace UnityEngine {
    public enum FindObjectsInactive { Exclude }
    public enum FindObjectsSortMode { None }
    public class BoxCollider2D : Component {
        public sealed class Bounds { public (float x,float y) min,max; }
        public Bounds bounds = new Bounds();
    }
}
public enum ToolsActiveStates { Active, Disabled }
public class ToolItem : UnityEngine.Object { }
public class ToolItemManager : Component {
    public static ToolsActiveStates ActiveState;
    private ToolItem[] boundAttackTools;
    private bool queueAttackToolsChanged;
    private ToolItem customToolOverride;
    public ToolItemManager(int slot, bool pending = false, ToolItem special = null) {
        boundAttackTools = new ToolItem[3];
        if(slot >= 0) boundAttackTools[slot] = new ToolItem{name="Linecaster"};
        queueAttackToolsChanged = pending;
        customToolOverride = special;
    }
}
public class ReelbugSource : Component {
    private ReelbugGroup reelbugGroup;
    private PlayMakerFSM corpseSplashFsm;
    public bool CanCatchReelbug = true;
    public void Configure(ReelbugGroup group, PlayMakerFSM fsm = null) {
        reelbugGroup=group; corpseSplashFsm=fsm;
    }
    public void GetReelbug() => throw new InvalidOperationException("No RNG calls permitted");
}
public sealed class LavaBox : ReelbugSource { }
public class ReelbugGroup : UnityEngine.Object {
    private class Chance { public float Probability; public Reelbug Reelbug; }
    private Chance[] reelbugGroup;
    public ReelbugGroup(params Reelbug[] fish) {
        reelbugGroup = fish.Select(f=>new Chance{Reelbug=f,Probability=f.Weight}).ToArray();
    }
    public void GetReelbug() => throw new InvalidOperationException("No RNG calls permitted");
}
public class Reelbug : UnityEngine.Object {
    public bool ShowInCollection=true;
    public int Need=-1;
    public float Weight=1f;
    public int GetRequiredLureType()=>Need;
    public UnityEngine.Object GetCollectibleReelbug()=>this;
}

public static class DriveTests
{
    static int total;
    static readonly HashSet<string> Keys = new HashSet<string> {"","f","a","uf","df","u","l","r"};
    static void Expect(bool ok, string what) {
        if(!ok)throw new InvalidOperationException(what);
        total++;
    }
    static Frame F(float t, string tool="Idle", string slot="f") =>
        new Frame { Scene=5,Safe=true,Ready=true,Grounded=true,Now=t,GameTime=t,X=9,Y=4,
                    EquippedSlot=slot, Signal=new Sample{Valid=true,Active=tool!="Idle",Tool=tool} };
    static Frame Bite(float t,int hp=7,bool first=true) {
        var x=F(t,first?"Caster Hook":"Caster Attack");
        x.Signal.Lure=first?"Hooked":"Attack";
        x.Signal.InputGate=x.Signal.CanReel=true;
        x.Signal.Hooked=first; x.Signal.Fighting=!first;x.Signal.AttackHP=hp;
        return x;
    }
    static Frame Shore(float t,float dx=0,bool prompt=false) {
        var x=F(t);
        x.Signal.Item="Reelbug Spindle";
        x.Signal.PickupActive=true; x.Signal.PickupPrompt=prompt;
        x.Signal.PickupX=x.X+dx; x.Signal.PickupY=x.Y;
        x.Signal.CatchState="Flop Land";
        return x;
    }
    static void Empty(Output r, string reason) =>
        Expect(r.Done && r.Keys=="" && r.Reason==reason, reason+" got "+r.Reason);
    static FishingDrive Land() {
        var d=new FishingDrive("watch");
        d.Tick(Bite(0f));
        var win=F(.1f,"Reel In"); win.Signal.Won=true;
        Expect(d.Tick(win).Keys=="","No extra key after win");
        return d;
    }
    static void Casting() {
        foreach(string slot in new[]{"f","uf","df"}) {
            foreach(string distance in new[]{"short","mid","long"}) {
                var d=new FishingDrive(slot+","+distance);
                Expect(d.Tick(F(0,slot:slot)).Keys=="","Release before start");
                Expect(d.Tick(F(.07f,slot:slot)).Keys==slot,"Exact slot "+slot);
                var charge=F(.13f,"Caster Charge Ground",slot);
                Expect(d.Tick(charge).Keys=="f","Drop direction on charge");
                charge=F(.31f,"Caster Charge Ground",slot);charge.Signal.CanShortThrow=true;
                Expect(d.Tick(charge).Keys==(distance=="short"?"":"f"),"Short threshold");
                if(distance!="short"){
                    Expect(d.Tick(F(.85f,"Caster Charged")).Keys==(distance=="mid"?"":"f"),"Medium threshold");
                    if(distance=="long"){
                        Expect(d.Tick(F(1.9f,"Caster Charge Ground Long")).Keys=="f","Hold long");
                        Expect(d.Tick(F(2f,"Caster Charged Long")).Keys=="","Long threshold");
                    }
                }
                Expect(d.Tick(F(2.15f,"Caster Fishing")).Keys=="","Release during fishing");
            }
        }
        var auto=new FishingDrive("?auto,long");
        auto.Tick(F(0)); Expect(auto.Tick(F(.1f,slot:"df")).Keys=="df","Automatic slot");
        var wrong=new FishingDrive("df");wrong.Tick(F(0)); Empty(wrong.Tick(F(.1f)),"wrong-slot");
        var prompt=new FishingDrive("uf");prompt.Tick(F(0));var near=F(.1f,slot:"uf");
        near.OtherPrompt=true;Empty(prompt.Tick(near),"interaction-in-range");
        var none=new FishingDrive("auto"); none.Tick(F(0));Empty(none.Tick(F(.8f,slot:null)),"slot-unavailable");
        var miss=new FishingDrive("f");miss.Tick(F(0));miss.Tick(F(.1f));Empty(miss.Tick(F(.6f)),"cast-not-started");
        var noLine=new FishingDrive("watch");noLine.Tick(F(0));Empty(noLine.Tick(F(.8f)),"no-line");
        var noCharge=new FishingDrive("f,long");noCharge.Tick(F(0));noCharge.Tick(F(.1f));
        Empty(noCharge.Tick(F(3.2f,"Caster Charge Ground")),"charge-timeout");
    }
    static void Reeling() {
        var second=new FishingDrive("watch");
        var old=F(0,"Caster Fishing");old.Signal.Lure="Wait For Reelbug";
        old.Signal.CatchState="Junk G";old.Signal.InputGate=true;
        Expect(second.Tick(old).Keys=="","Previous junk is not a bite");
        old.Now=old.GameTime=4.2f;
        Expect(!second.Tick(old).Done,"Old junk cannot finish the next cast");
        var bite=Bite(4.5f);bite.Signal.CatchState="Junk G";
        Expect(second.Tick(bite).Keys=="f","Live bite wins over previous junk");
        var wonJunk=F(4.8f,"Reel In");wonJunk.Signal.CatchState="Junk G";wonJunk.Signal.Won=true;
        Expect(second.Tick(wonJunk).Keys=="","No extra input after landing a new junk catch");
        var lost=F(8.5f);lost.Signal.CatchState="Junk G";
        Empty(second.Tick(lost),"landed-check");
        var d=new FishingDrive("df,mid,a");
        foreach(string noise in new[]{"Wait For Reelbug","False Nibble","False Nibble Pause","Nibble","Nibble Pull","Nibble Pause","Hooked Fail","Nibble Fail"}) {
            var x=F(.1f,"Caster Fishing");x.Signal.Lure=noise;x.Signal.InputGate=true;
            var quiet=d.Tick(x);Expect(!quiet.Done&&quiet.Keys=="","No false bite "+noise);
        }
        Expect(d.Tick(Bite(.2f)).Keys=="a","Configured attack key");
        Expect(d.Tick(Bite(.23f,6,false)).Keys=="a","Hold pulse only");
        Expect(d.Tick(Bite(.27f,6,false)).Keys=="","Release pulse");
        Expect(d.Tick(Bite(.36f,6,false)).Keys=="","Spacing");
        Expect(d.Tick(Bite(.43f,6,false)).Keys=="a","Second press");
        var gate=Bite(.7f,5,false);gate.Signal.CanReel=false;
        Expect(d.Tick(gate).Keys=="","Late or early frame suppressed");
        gate.Signal.CanReel=true; gate.Signal.InputGate=false;
        Expect(d.Tick(gate).Keys=="","Inventory suppressed");
        Expect(d.Tick(Bite(.75f,0,false)).Keys=="","Avoid extra input on win");
        Expect(new FishingDrive("watch").Tick(Bite(0,0)).Keys=="f","First junk pull still required");
        var fail=F(.9f,"Hook Fail");Empty(d.Tick(fail),"pull-failed");
        Empty(d.Tick(Bite(1f)),"pull-failed");
        var open=new FishingDrive("watch");
        var depleted=F(0,"Caster Fishing");depleted.Signal.InputGate=true;depleted.Signal.Lure="Depleted";
        Expect(open.Tick(depleted).Keys=="f","Intentional retrieval when empty");
        Empty(open.Tick(F(.6f)),"depleted");
        var boss=new FishingDrive("watch");var special=Bite(0,12);special.Signal.Boss=true;
        Expect(boss.Tick(special).Keys=="f","Boss still requires a pull");
        var won=F(.25f,"Reel In");won.Signal.Won=true;
        Empty(boss.Tick(won),"boss-hooked");
        var max=new FishingDrive("watch");Output r=default;
        for(int n=0;n<25;n++)r=max.Tick(Bite(n*.25f));
        Empty(r,"pull-limit");
        // A 12-pull encounter at multiple frame and game rates. The model only credits
        // a fresh edge and imposes the actual minimum 0.15s gap.
        foreach(int fps in new[]{24,30,60,75,144})foreach(float speed in new[]{.5f,1f}) {
            var rod=new FishingDrive("watch");
            int hp=12,presses=0;
            float accepted=-5;
            string previous="";
            for(int n=0;hp>0&&n<fps*10;n++){
                float t=n/(float)fps;float game=t*speed;
                var frame=Bite(game,hp,hp==12);frame.Now=t;
                frame.Signal.CanReel=game-accepted>.15f;
                var v=rod.Tick(frame);
                if(!Keys.Contains(v.Keys))throw new InvalidOperationException("Unknown key");
                if(v.Keys=="f"&&previous==""){
                    if(presses>0&& (game-accepted<.15f ||game-accepted>.8f))throw new InvalidOperationException("Window missed");
                    accepted=game;hp--;presses++;
                }
                previous=v.Keys;
            }
            Expect(hp==0&&presses==12,"12 presses at "+fps+" fps, time scale "+speed);
        }
    }
    static void Collect() {
        var d=Land();
        Expect(d.Tick(Shore(.7f,0,true)).Keys=="","Delay for pickup");
        Expect(d.Tick(Shore(.86f,0,true)).Keys=="u","Visible pickup");
        var taken=Shore(.95f);taken.Signal.PickingUp=true;taken.Signal.CatchState="Picked Up";
        Empty(d.Tick(taken),"pickup-event");
        d=Land();d.Tick(Shore(.7f,2));
        Expect(d.Tick(Shore(1.1f,2)).Keys=="","No blind travel");
        var off=d.Tick(Shore(1.7f,2));Empty(off,"pickup-right");
        Expect(off.Dx==2&&off.Item=="Reelbug Spindle","Target preserved");
        d=Land();d.Tick(Shore(.7f,-2));
        Expect(d.Tick(Shore(1.1f,-2),dir=>dir==-1).Keys=="l","Authorized short approach");
        Expect(d.Tick(Shore(1.13f,0,true),_=>true).Keys=="","Stop moving before up");
        Expect(d.Tick(Shore(1.25f,0,true),_=>true).Keys=="u","Pickup after settling");
        d=Land(); d.Tick(Shore(.7f,-2));Expect(d.Tick(Shore(1.1f,-2),_=>false).Keys=="","Unsafe direction");
        Empty(d.Tick(Shore(1.6f,-2),_=>false),"pickup-left");
        d=Land();d.Tick(Shore(.7f,7));Expect(d.Tick(Shore(1.1f,7),_=>true).Keys=="","Never chase far");
        Empty(new FishingDrive("auto").Tick(Shore(0,2)),"prior-pickup");
    }
    static void Limits() {
        foreach(string spec in new[]{"foo","f,xyz","uf,mid,l","df,short,a,u","watch,f,mid"})
            Empty(new FishingDrive(spec).Tick(F(0)),"bad-options");
        var d=new FishingDrive("watch",1);d.Tick(Bite(0));
        var stall=Bite(0);stall.Now=1.2f;Empty(d.Tick(stall),"timeout");
        d=new FishingDrive("watch");d.Tick(Bite(1));Empty(d.Tick(Bite(.5f)),"clock-reset");
        d=new FishingDrive("watch");d.Tick(Bite(1));var changed=Bite(2);changed.Scene++; Empty(d.Tick(changed),"scene-changed");
        d=new FishingDrive("watch");Empty(d.Cancel(),"cancelled");Empty(d.Tick(Bite(0)),"cancelled");
        d=new FishingDrive("f");var invalid=F(0);invalid.Safe=false;Empty(d.Tick(invalid),"invalid-frame");
        Empty(new FishingDrive("f").Tick(F(float.NaN)),"invalid-frame");
    }
    static void Survey() {
        foreach(var name in new[]{"f","uf","df"}) {
            ManagerSingleton<ToolItemManager>.UnsafeInstance=new ToolItemManager(name=="f"?0:name=="uf"?1:2);
            Expect(FishingWaters.EquippedSlot()==name,"Resolved "+name);
        }
        ManagerSingleton<ToolItemManager>.UnsafeInstance=new ToolItemManager(0,true);
        Expect(FishingWaters.EquippedSlot()==null,"Stale cache");
        ManagerSingleton<ToolItemManager>.UnsafeInstance=new ToolItemManager(-1);
        Expect(FishingWaters.EquippedSlot()=="none","Missing tool");
        var hero = new HeroController();hero.transform.position=(10,2);
        var water = new ReelbugSource();var magma=new LavaBox();
        var blue = new Reelbug{name="Blue",Need=2};
        var ordinary=new Reelbug{name="Plain"};
        var ignored=new Reelbug{name="Zero",Weight=0};
        water.Configure(new ReelbugGroup(blue,ordinary,ordinary,ignored){name="water"});
        magma.Configure(new ReelbugGroup(new Reelbug{name="Hot"}){name="lava"});
        BoxCollider2D Box(float x,float width){
            var box=new BoxCollider2D();box.bounds.min=(x,0);box.bounds.max=(x+width,1);return box;
        }
        water.gameObject.components.Add(Box(12,4));
        magma.gameObject.components.Add(Box(1,4));
        UnityEngine.Object.TestScene=new UnityEngine.Object[]{magma,water};
        var missing = new HashSet<string>{"Blue"};
        var pools=FishingWaters.Read(hero,missing);
        Expect(pools.Length==2&&pools[0].Group=="water"&&pools[0].Direction=="right"&&pools[1].Direction=="left","Prioritize missing");
        Expect(pools[0].Species.SequenceEqual(new[]{"Blue","Plain"})&&pools[0].Needed.SequenceEqual(new[]{"Blue"}),"Filter unknown, duplicates and zero");
        pools=FishingWaters.Read(hero,missing,0);
        Expect(pools.Length==1&&pools[0].Species.SequenceEqual(new[]{"Plain"})&&pools[0].Needed.Length==0,"Ordinary lure filter");
        Expect(FishingWaters.Read(hero,null,1).Single().Group=="lava","Lava filter");
        Expect(FishingWaters.Read(hero,missing,2).Single().Needed.Single()=="Blue","Blue filter");
        water.CanCatchReelbug=false;Expect(FishingWaters.Read(hero,null,0).Length==0,"Blocked water");
    }
    static void Adapter() {
        var hero = new HeroController();
        var tool=new HutongGames.PlayMaker.Fsm().Set("Idle");
        hero.toolsFSM=new PlayMakerFSM(tool,"Tool Attacks");
        var gm=GameManager.UnsafeInstance=new GameManager();
        var im=ManagerSingleton<InteractManager>.UnsafeInstance=new InteractManager();
        ManagerSingleton<ToolItemManager>.UnsafeInstance=new ToolItemManager(2);
        var d=new FishingDrive("auto,short");
        Time.time=0;
        Expect(d.Tick(hero,0).Keys=="","Adapter starts neutral");
        Time.time=.06f;
        Expect(d.Tick(hero,.06f).Keys=="df","Adapter reads down binding");
        tool.Set("Caster Charge Ground");
        Time.time=.12f;
        Expect(d.Tick(hero,.12f).Keys=="f","Adapter holds only cast");
        tool.Variables.BoolVariables=new[]{new HutongGames.PlayMaker.FsmBool{Name="Can Short Throw",Value=true}};
        Time.time=.33f;
        Expect(d.Tick(hero,.33f).Keys=="","Adapter releases on real state");
        gm.isPaused=true; Empty(d.Tick(hero,.35f),"unavailable");
        gm.isPaused=false; hero.cState.recoiling=true;
        Empty(new FishingDrive("f").Tick(hero,.38f),"interrupted");
        hero.cState.recoiling=false;
        im.Target(new InteractEvents());
        d=new FishingDrive("df");Time.time=0;d.Tick(hero,0);
        tool.Set("Idle");Time.time=.11f;
        d=new FishingDrive("df");d.Tick(hero,.11f);
        Time.time=.22f;Empty(d.Tick(hero,.22f),"interaction-in-range");
        var repeated=new FishingDrive("watch");Output r=default;
        for(int i=0;i<32769;i++) r=repeated.Tick(F(0));
        Empty(r,"tick-limit");
    }
    public static void Run(){
        Casting();Reeling();Collect();Limits();Survey();Adapter();
        Console.WriteLine($"Simulated fishing drive and water checks passed: {total}");
    }
}
