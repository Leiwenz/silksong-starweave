using System;
using System.Linq;
using System.Collections.Generic;
using System.IO;
using System.Text;
using UnityEngine;
using UO=UnityEngine.Object;

public sealed partial class SilkPad
{
    // Read active hitboxes and the ground through physics queries. React with the pause button.
    readonly Collider2D[] hits=new Collider2D[160];
    readonly RaycastHit2D[] surfaces=new RaycastHit2D[24];
    static readonly ContactFilter2D groundFilter=new ContactFilter2D { useTriggers=false,useLayerMask=true,layerMask=(1<<8)|(1<<25)|(1<<28) };
    static readonly ContactFilter2D bodyFilter=new ContactFilter2D { useTriggers=true,useLayerMask=true,layerMask=~0 };
    bool pauseIdle,autoPaused,tracing,allowMenu,awaitResume;
    float resumeDeadline;
    int seenHP,misses;
    float idleAt,pauseUp,lastTry,traceAt,started,lastHurt=-20f,lastSafety,guardGrace;
    readonly StringBuilder trace=new StringBuilder();
    void StartTrace(){
        trace.Clear(); tracing=true;started=Time.realtimeSinceStartup;traceAt=0f;
        trace.AppendLine("ms,key,x,y,vx,vy,hp,silk,flags");
    }
    void EndTrace(){ if(!tracing)return;tracing=false;Save("trace.csv",trace.ToString()); }
    static string Flags(HeroControllerStates s)=>
        (s.onGround?"G":"")+(s.jumping?"J":"")+(s.doubleJumping?"2":"")+(s.dashing?"D":"")+(s.isSprinting?"R":"")+
        (s.attacking?"A":"")+(s.wallSliding?"W":"")+(s.touchingWall?"C":"")+(s.swimming?"S":"")+(s.hazardDeath?"H":"")+
        (s.isBinding?"B":"")+(s.recoiling?"!":"")+(s.falling?"F":"")+(s.superDashing?"V":"")+(s.floating?"P":"");
    bool IdleReset(string[] tokens){
        var g=GameManager.UnsafeInstance;
        var first=tokens.Skip(1).FirstOrDefault(k=>k.Contains(":"));
        allowMenu=tokens.Contains("menu"); awaitResume=false;
        if(first==null)return true;
        if(g!=null&&g.isPaused&&!allowMenu){
            string view=Selected();
            if(!autoPaused||!view.Contains("/NewPauseMenuScreen/Container/Controls/")||
               !(view.EndsWith("/ContinueButton")||view.EndsWith("/OptionsButton")))return false;
            awaitResume=true;resumeDeadline=Time.realtimeSinceStartup+.75f;
            steps.Enqueue("85:p");steps.Enqueue("650:-:ready");steps.Enqueue("44:-");
        }
        autoPaused=false; pauseUp=0;guardGrace=Time.realtimeSinceStartup+.4f;misses=0;
        return true;
    }
    bool ManualPause(float t){
        var g=GameManager.UnsafeInstance;
        if(allowMenu||g==null)return false;
        if(!g.isPaused){awaitResume=false;return false;}
        return !awaitResume||t>=resumeDeadline||!Selected().Contains("/NewPauseMenuScreen/");
    }
    bool ImmediateDanger(HeroController h){
        Vector2 here=h.transform.position;
        int n=Find(here,4.25f);
        for(int i=0;i<n;i++){
            var c=hits[i];
            if(Harm(c)==null||c.transform.IsChildOf(h.transform))continue;
            Vector2 delta=c.ClosestPoint(here)-here;
            if(delta.sqrMagnitude<=1.45f*1.45f)return true;
            var rb=c.attachedRigidbody;
            if(rb!=null&&Vector2.Dot(rb.linearVelocity,delta)<-1.4f)return true;
            var foe=c.GetComponentInParent<HealthManager>();
            if(foe!=null&&!foe.isDead&&foe.hp>0&&delta.sqrMagnitude<8.4f)return true;
        }
        return false;
    }
    int Find(Vector2 from,float radius)=>Physics2D.OverlapCircle(from,radius,bodyFilter,hits);
    static DamageHero Harm(Collider2D col){
        if(col==null||!col.isActiveAndEnabled)return null;
        var d=col.GetComponent<DamageHero>();
        return d!=null&&d.isActiveAndEnabled&&d.damageDealt>0?d:null;
    }
    bool Danger(HeroController h,float radius){
        int n=Find(h.transform.position,radius);
        for(int i=0;i<n;i++) if(Harm(hits[i])!=null)return true;
        return n>=hits.Length;
    }
    float Surface(Vector2 from, Vector2 direction, float distance){
        int n=Physics2D.Raycast(from,direction,groundFilter,surfaces,distance);
        float best=distance+.01f;
        for(int i=0;i<n;i++)if(surfaces[i].collider!=null&&surfaces[i].distance<best)best=surfaces[i].distance;
        return best>distance?-1:(float)Math.Round(best,2);
    }
    static void Inventory(){
        var p=PlayerData.instance;
        var items=ManagerSingleton<CollectableItemManager>.Instance.GetAllCollectables()
          .Where(x=>x!=null&&x.CollectedAmount>0).Select(x=>new{x.name,n=x.CollectedAmount}).ToArray();
        var tools=ToolItemManager.GetAllTools().Where(x=>x!=null).Select(x=>new{x.name,type=x.Type.ToString(),
            owned=x.IsUnlocked,equipped=x.IsEquipped,uses=x.SavedData.AmountLeft}).ToArray();
        Put("bag.json",new{p.CurrentCrestID,p.nailUpgrades,items,tools});
    }
    void Nearby(){
        var h=HeroController.UnsafeInstance;if(h==null)return;
        Vector2 o=h.transform.position;
        var samples=new List<object>(); var floor=new List<float>();
        for(int i=-16;i<=16;i++)floor.Add(Surface(o+new Vector2(i,.32f),Vector2.down,22));
        int count=Find(o,19);
        for(int i=0;i<count;i++){
            var col=hits[i];if(col==null||col.transform.IsChildOf(h.transform))continue;
            var b=col.bounds;var d=Harm(col); var rb=col.attachedRigidbody;
            var f=col.GetComponent<PlayMakerFSM>();
            var m=col.GetComponentInParent<HealthManager>();
            if(d==null&&m==null&&col.gameObject.layer!=19&&col.gameObject.layer!=13&&f==null)continue;
            samples.Add(new{col.name,layer=col.gameObject.layer,xy=Pos(b.center),size=Pos(b.size),
                vel=rb!=null?Pos(rb.linearVelocity):"",risk=d!=null?d.damageDealt:0,hp=m!=null?m.hp:0,ai=f!=null?f.ActiveStateName:""});
        }
        var active=UO.FindObjectsOfType<PlayMakerFSM>().Where(x=>x!=null&&x.isActiveAndEnabled&&
            !x.transform.IsChildOf(h.transform)&&Vector2.Distance(o,x.transform.position)<=21f)
            .Select(x=>Pos(x.transform.position)+" "+x.name+"|"+x.FsmName+"|"+x.ActiveStateName).ToArray();
        Put("near.json",new{scene=Scene(),here=Pos(o),status=State(),prompt=InteractManager.IsPromptVisible,
          floor,left=Surface(o,Vector2.left,23),right=Surface(o,Vector2.right,23),up=Surface(o,Vector2.up,66),samples,active});
    }
    void WriteFrame(bool force){
        float t=Time.realtimeSinceStartup;
        string s=Scene();
        if(s!=activeScene){activeScene=s;switchedAt=t;File.AppendAllText(Path.Combine(Root,"rooms.txt"),DateTime.Now.ToString("HH:mm:ss.fff")+" "+s+"\n");}
        var h=HeroController.UnsafeInstance;
        Rigidbody2D rb=h!=null?h.GetComponent<Rigidbody2D>():null;
        var data=new{time=DateTime.Now.ToString("HH:mm:ss.fff"),id,current,key=keys,remaining=steps.Count,frame=Time.frameCount,scene=s,age=Math.Round(t-switchedAt,2),state=State(),xy=h!=null?Pos(h.transform.position):"",velocity=rb!=null?Pos(rb.linearVelocity):"",flags=h!=null&&h.cState!=null?Flags(h.cState):"",focused=Application.isFocused,connected,ticks=InControl.InputManager.CurrentTick,autoPaused};
        try{Put("state.json",data);}catch(IOException){if(force)throw;}
        if(force)Put("status.json",data);
    }
    void Observe(float t){
        if(switchScene.Length!=0&&switchScene!=Scene())ForgetSwitches();
        var h=HeroController.UnsafeInstance;var p=PlayerData.instance;var g=GameManager.UnsafeInstance;
        if(pauseUp>0&&t>=pauseUp){if(keys=="p")keys="";pauseUp=0;}
        if(h==null||h.cState==null||g==null||p==null)return;
        var s=h.cState;
        if(tracing&&t>=traceAt && trace.Length<450000){
            traceAt=t+.025f;
            var rb=h.GetComponent<Rigidbody2D>();
            trace.Append(Mathf.RoundToInt((t-started)*1000)).Append(',').Append(keys).Append(',').Append(Pos(h.transform.position))
                 .Append(',').Append(rb==null?",":Pos(rb.linearVelocity)).Append(',').Append(p.health).Append(',').Append(p.silk)
                 .Append(',').AppendLine(Flags(s));
        }
        if(p.health<seenHP)lastHurt=t;
        seenHP=p.health;
        if(t<lastSafety+.048f||t<guardGrace||t<lastTry+.92f||g.isPaused||s.dead||s.hazardDeath||s.transitioning||p.health<=0||g.GameState!=GlobalEnums.GameState.PLAYING)return;
        lastSafety=t;
        bool critical=p.health<=2&&t-lastHurt<1.2f;
        bool risk=!held&&t-idleAt>.28f&&(s.swimming||s.inAcid||(!s.onGround&&h.acceptingInput)||t-lastHurt<1f||
            (h.acceptingInput&&(pauseIdle||ImmediateDanger(h))));
        if(!(risk||critical)||(!s.swimming&&!h.acceptingInput&&!critical))return;
        if(held){steps.Clear();held=false;current="";if(tracing)EndTrace();Save("done.txt",id+" safety "+State());}
        keys="p";autoPaused=true;pauseUp=t+.075f;lastTry=t;
        if(++misses<5)File.AppendAllText(Path.Combine(Root,"log.txt")," [pause] "+State()+"\n");
    }
}
