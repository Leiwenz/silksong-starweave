using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Globalization;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using BepInEx;
using HarmonyLib;
using InControl;
using Newtonsoft.Json;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.SceneManagement;
using UO=UnityEngine.Object;

[BepInPlugin("local.silkpad","Session controller","1.2.1")]
public sealed partial class SilkPad : BaseUnityPlugin
{
    // Local, finite, controller input only. No programmatic actions on any UI or gameplay objects.
    static readonly string Root=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"SilkLab","session");
    static readonly string Request=Path.Combine(Root,"control.txt"), Arm=Path.Combine(Root,"session.on");
    static readonly Dictionary<string,char> Map = new Dictionary<string,char>{
        {"Left",'l'},{"Right",'r'},{"Up",'u'},{"Down",'d'},{"Jump",'j'},{"Attack",'a'},{"Dash",'c'},
        {"Super Dash",'s'},{"Dream Nail",'n'},{"Cast",'b'},{"Quick Cast",'f'},{"Taunt",'v'},{"Quick Map",'m'},
        {"Submit",'z'},{"Cancel",'x'},{"Pause",'p'},{"Menu Extra",'y'},{"Menu Super",'w'},
        {"openInventory",'i'},{"openInventoryMap",'M'},{"openInventoryTools",'T'},{"openInventoryJournal",'J'},
        {"openInventoryQuests",'Q'},{"Pane Left",'['},{"Pane Right",']'},{"RS_Up",'U'},{"RS_Down",'D'},{"RS_Left",'L'},{"RS_Right",'R'}};
    static string keys="";
    static SilkPad self;
    readonly Queue<string> steps=new Queue<string>();
    string id="",current="",until="",activeScene="",cmd="",goalScene="",origin="",message="";
    float began,end,readAt,tickAt,watch,switchedAt;
    int samples, lastFrame=-1, oldRate;
    bool held, armed, background, savedSuspend, connected;
    Harmony input;
    static readonly CultureInfo Inv=CultureInfo.InvariantCulture;
    static string Pos(Vector3 v)=>v.x.ToString("0.00",Inv)+","+v.y.ToString("0.00",Inv);
    static string AsText(float n)=>n.ToString("0.00",Inv);
    static string Scene()=>SceneManager.GetActiveScene().name;
    static string PathOf(Transform t) { var s=t.name; for(int i=0;i<5 && t.parent!=null;i++) { t=t.parent; s=t.name+"/"+s; } return s; }
    static void Save(string name, string text) {
        string dst=Path.Combine(Root,name),tmp=dst+".part";
        File.WriteAllText(tmp,text,new UTF8Encoding(false));
        if(File.Exists(dst))File.Replace(tmp,dst,null);else File.Move(tmp,dst);
    }
    static void Put(string file,object value)=>Save(file,JsonConvert.SerializeObject(value));
    void Awake(){
        if(!File.Exists(Arm)||DateTime.UtcNow-File.GetLastWriteTimeUtc(Arm)>TimeSpan.FromMinutes(10))return;
        self=this;
        input=new Harmony("local.silkpad");
        input.Patch(AccessTools.Method(typeof(PlayerAction),"UpdateBindings"),prefix:new HarmonyMethod(typeof(SilkPad),nameof(Press)));
        armed=true;
        background=Application.runInBackground;
        Application.runInBackground=true;
        oldRate=Application.targetFrameRate;
        Application.targetFrameRate=75;
        File.AppendAllText(Path.Combine(Root,"log.txt"),DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")+" START "+Application.version+" "+(Path.GetFileName(Paths.GameRootPath)=="test-game"?"sandbox":"live")+"\n");
        Logger.LogInfo("Session controller armed, F12 disconnects");
    }
    static void Press(PlayerAction __instance,ulong __0,float __1){
        if(keys.Length!=0 && __instance.Owner is HeroActions && Map.TryGetValue(__instance.Name,out var c) && keys.IndexOf(c)>=0){
            __instance.UpdateWithValue(1f,__0,__1);
        }
    }
    void Disconnect(){
        if(!armed)return;
        armed=false;keys="";steps.Clear();held=false;ForgetSwitches();
        Application.runInBackground=background;
        Application.targetFrameRate=oldRate;
        if(connected)InControl.InputManager.SuspendInBackground=savedSuspend;
        input.UnpatchSelf();
        Save("disconnected.txt",DateTime.UtcNow.ToString("s"));
    }
    void OnDestroy(){if(self==this)Disconnect();}
    static string Selected(){var e=EventSystem.current;return e!=null&&e.currentSelectedGameObject!=null ? PathOf(e.currentSelectedGameObject.transform):"";}
    static string State(){
        var g=GameManager.UnsafeInstance;
        var h=HeroController.UnsafeInstance;var p=PlayerData.instance;
        return Scene()+" "+(g!=null?g.GameState.ToString()+(g.isPaused?"/pause":""):"")+ (h!=null && p!=null && h.cState!=null ?
            " "+Pos(h.transform.position)+" hp"+p.health+"/"+p.maxHealth+" silk"+p.silk+" geo"+p.geo+" "+p.CurrentCrestID+" "+(h.acceptingInput?"ok":"lock")+
            (h.cState.onGround?" g":" air")+(h.cState.facingRight?">":"<")+(h.cState.dead?" dead":"")+(h.cState.hazardDeath?" hazard":"")+(h.cState.attacking?" atk":"")+
            (h.cState.swimming?" swim":"")+(h.cState.isSprinting?" sprint":"")+(h.cState.transitioning?" trans":""):"")+" "+Selected();
    }
    static object[] Foes()=>UO.FindObjectsOfType<HealthManager>().Where(x=>x!=null&&x.hp>0&&!x.isDead).Select(x=>(object)new{x.name,xy=Pos(x.transform.position),x.hp,live=x.isActiveAndEnabled}).ToArray();
    static object[] Doors()=>UO.FindObjectsOfType<TransitionPoint>().Select(x=>(object)new{x.name,xy=Pos(x.transform.position),to=x.targetScene,gate=x.entryPoint,door=x.isADoor,closed=x.isInactive}).ToArray();
    static string Describe(string type){
        try {var m=AccessTools.TypeByName(type)?.GetMethod("Describe",BindingFlags.Static|BindingFlags.Public|BindingFlags.NonPublic);return m?.Invoke(null,null)?.ToString()??"";}
        catch(Exception e){return e.Message;}
    }
    static void Details(){
        var p=PlayerData.instance;var h=HeroController.UnsafeInstance;
        Put("room.json",new{scene=Scene(),state=State(),gates=Doors(),foes=Foes(),timer=GameManager.UnsafeInstance?.PlayTime,
           player=p==null?null:new{p.playTime,p.maxHealth,p.silkMax,p.completionPercentage,p.respawnScene,p.hasDash,p.hasWalljump,p.hasBrolly,p.hasDoubleJump,p.hasHarpoonDash,p.hasNeedolin,p.nailDamage,mode=p.permadeathMode.ToString()},
           enabledStates=h?.cState==null?null:typeof(HeroControllerStates).GetFields().Where(x=>x.FieldType==typeof(bool)&&(bool)x.GetValue(h.cState)).Select(x=>x.Name).ToArray(),
           weave=Describe("HornetCrest.StarCombat"),movement="native"});
    }
    static void Fishing(){
        var p=PlayerData.instance;
        var fish=ManagerSingleton<CollectableItemManager>.Instance.GetAllCollectables().OfType<CollectableItemReelbug>()
            .Where(r=>r!=null).Select(r=>new{r.name,bag=r.CollectedAmount,given=p.ReelbugsDeposited.GetData(r.name).IsDeposited}).ToArray();
        Put("fish.json",new{count=fish.Count(x=>x.given||x.bag>0),fish});
    }
    static void Waters(int lure){
        var p=PlayerData.instance;
        var missing=new HashSet<string>(ManagerSingleton<CollectableItemManager>.Instance.GetAllCollectables()
            .OfType<CollectableItemReelbug>().Where(x=>x!=null&&x.CollectedAmount==0&&!p.ReelbugsDeposited.GetData(x.name).IsDeposited)
            .Select(x=>x.name));
        var h=HeroController.UnsafeInstance;
        Put("waters.json",new{scene=Scene(),slot=FishingWaters.EquippedSlot(),lure,
            pools=FishingWaters.Read(h,missing,lure)});
    }
    static void Journal(){
        var m=UO.FindObjectOfType<EnemyJournalManager>();if(m==null){Save("journal.json","{}");return;}
        var list=(EnemyJournalRecordList)AccessTools.Field(typeof(EnemyJournalManager),"recordList").GetValue(m);
        var entries=new List<object>();int all=0,complete=0;
        foreach(var x in list){
            if(x==null||!x.IsRequiredForCompletion)continue;
            all++;
            if(x.KillCount>=x.KillsRequired){complete++;continue;}
            entries.Add(new{x.name,label=x.DisplayName.ToString(),have=x.KillCount,want=x.KillsRequired});
        }
        Put("journal.json",new{all,complete,entries});
    }
    static void Survey(){
        var entries=new List<string>();
        foreach(var f in UO.FindObjectsOfType<PlayMakerFSM>()){
            if(f==null||!f.isActiveAndEnabled||!f.gameObject.scene.IsValid())continue;
            entries.Add(Pos(f.transform.position)+" "+PathOf(f.transform)+"|"+f.FsmName+"|"+f.ActiveStateName);
        }
        Save("fsms.txt",string.Join("\n",entries));
        entries.Clear();
        foreach(var c in UO.FindObjectsOfType<Collider2D>()){
            if(!c.enabled||!c.gameObject.scene.IsValid())continue;var b=c.bounds;
            entries.Add(LayerMask.LayerToName(c.gameObject.layer)+(c.isTrigger?"*":"")+" "+Pos(b.min)+" "+Pos(b.max)+" "+PathOf(c.transform));
        }
        Save("shapes.txt",string.Join("\n",entries));
    }
    static void Progress(string term){
        var p=PlayerData.instance;if(p==null)return;
        var values=new SortedDictionary<string,object>();var filters=term.Split(',');
        foreach(var f in typeof(PlayerData).GetFields(BindingFlags.Instance|BindingFlags.Public)){
            if(!filters.Any(s=>f.Name.IndexOf(s,StringComparison.OrdinalIgnoreCase)>=0)) continue;
            if(f.FieldType.IsPrimitive||f.FieldType.IsEnum||f.FieldType==typeof(string))values[f.Name]=f.GetValue(p);
        }
        Put("progress.json",values);
    }
    void MakePlan(string line){
        steps.Clear();keys="";held=false;current=until=message="";
        var parts=line.Split(new[]{' ','\n','\t','\r'},StringSplitOptions.RemoveEmptyEntries);
        id=parts.Length==0?"0":parts[0];
        cmd=string.Join(" ",parts.Skip(1));origin=Scene();goalScene=origin;
        if(IdleReset(parts)){
            foreach(string step in parts.Skip(1).Take(1500))steps.Enqueue(step);
        }else message="manual menu";
        watch=Time.realtimeSinceStartup+180;
        File.AppendAllText(Path.Combine(Root,"log.txt"),DateTime.Now.ToString("HH:mm:ss.fff")+" "+id+" "+State()+" | "+cmd+"\n");
    }
    bool Goal(){
        if(until=="")return false;
        var h=HeroController.UnsafeInstance;var g=GameManager.UnsafeInstance;
        if(until=="scene")return Scene()!=goalScene;
        if(until=="ready")return h!=null&&h.CanInput();
        if(until=="pause")return g!=null&&g.isPaused;
        if(until=="resume")return g!=null&&!g.isPaused;
        if(until.StartsWith("in="))return Scene()==until.Substring(3);
        if(until.StartsWith("ui="))return Selected().EndsWith(until.Substring(3),StringComparison.OrdinalIgnoreCase);
        if(h==null||h.cState==null)return false;
        if(until=="prompt")return InteractManager.IsPromptVisible;
        if(until=="fall")return h.cState.falling;
        if(until=="control")return h.acceptingInput&&h.CanInput()&&h.cState.onGround;
        if(until=="water")return h.cState.swimming;
        if(until=="hit")return h.cState.recoiling;
        if(until=="takeoff")return !h.cState.onGround&&h.GetComponent<Rigidbody2D>().linearVelocity.y>8f;
        if(until=="danger")return Danger(h,4);
        if(until=="land")return h.cState.onGround;
        if(until=="air")return !h.cState.onGround;
        if(until=="wall")return h.cState.touchingWall;
        if(until=="lock")return !h.acceptingInput;
        if(until.Length>2&&(until[0]=='x'||until[0]=='y')){
            var v=h.transform.position;float a=until[0]=='x'?v.x:v.y;
            return float.TryParse(until.Substring(2),NumberStyles.Float,Inv,out float t)&&(until[1]=='>'?a>=t:a<=t);
        }
        return false;
    }
    void Next(float t){
        keys=current=until="";held=false;mode=' ';
        while(steps.Count>0){
            string word=steps.Dequeue();
            if(word=="snap"){StartCoroutine(Capture(id));continue;}
            if(word=="room"){Details();continue;}
            if(word=="switches"){Switches();continue;}
            if(word.StartsWith("check=")){
                if(!Within(word.Substring(6))){steps.Clear();message="route stopped";Details();break;}
                continue;
            }
            if(word=="scan"){Survey();continue;}
            if(word=="journal"){Journal();continue;}
            if(word=="fish"){Fishing();continue;}
            if(word=="waters"){Waters(-1);continue;}
            if(word.StartsWith("waters=")){Waters(int.Parse(word.Substring(7),Inv));continue;}
            if(word=="map"){Geometry();continue;}
            if(word=="near"){Nearby();continue;}
            if(word=="bag"){Inventory();continue;}
            if(word=="status"){WriteFrame(true);continue;}
            if(word=="trace"){StartTrace();continue;}
            if(word=="endtrace"){EndTrace();continue;}
            if(word=="menu")continue; if(word=="safe"){pauseIdle=true;continue;}
            if(word=="normal"){pauseIdle=false;continue;}
            if(word.StartsWith("read=")){Progress(word.Substring(5));continue;}
            if(word=="halt"){Disconnect();return;}
            if(word.StartsWith("here=")){if(word.Substring(5)!=Scene()){steps.Clear();message="wrong room";break;}continue;}
            string[] v=word.Split(':');
            if(v.Length<2||!int.TryParse(v[0],out var ms)||ms<1||ms>45000)throw new FormatException("Bad input step "+word);
            current=word;keys=v[1]=="-"?"":v[1];until=v.Length>2?v[2]:"";goalScene=Scene();
            began=t;end=t+ms*.001f;lastFrame=Time.frameCount;held=true;
            if(keys.Length>0 && "~!*%@?".IndexOf(keys[0])>=0) AimStart(t);
            else if(keys.Any(c=>!Map.ContainsValue(c)))throw new FormatException("Invalid controller action: "+word);
            return;
        }
        string s=State();
        idleAt=t;
        if(tracing)EndTrace();
        Save("done.txt",id+" "+message+" "+s);
        File.AppendAllText(Path.Combine(Root,"log.txt")," -> "+s+"\n");
    }
    void Update(){
        if(!armed)return;
        float t=Time.realtimeSinceStartup;
        try{
            if(!connected&&InControl.InputManager.IsSetup){savedSuspend=InControl.InputManager.SuspendInBackground;InControl.InputManager.SuspendInBackground=false;connected=true;}
            if(Application.isFocused&&Input.GetKeyDown(KeyCode.F12)){Disconnect();return;}
            if(t>=readAt){
                readAt=t+.032f;
                if(!File.Exists(Arm)){Disconnect();return;}
                if(File.Exists(Request)){string line=File.ReadAllText(Request);File.Delete(Request);MakePlan(line);Next(t);}
            }
            if(held&&Time.frameCount!=lastFrame){
                if(ManualPause(t)){steps.Clear();message="manual menu";Next(t);}
                else if(t>watch){steps.Clear();keys="";held=false;Save("done.txt",id+" input timeout");}
                else if(t>=end||Goal()||(mode!=' '&&Aim(t)))Next(t);
            }
            Observe(t);
            if(t>=tickAt){tickAt=t+.12f; WriteFrame(false);}
        }catch(Exception e){
            keys="";held=false;steps.Clear();readAt=t+.3f;tickAt=t+.3f;
            if(samples++<30)File.AppendAllText(Path.Combine(Root,"issues.txt"),id+" "+e+"\n");
            Save("done.txt",id+" error "+e.Message);
        }
    }
    IEnumerator Capture(string tag){
        yield return new WaitForEndOfFrame();
        Texture2D tex=ScreenCapture.CaptureScreenshotAsTexture();
        if(tex==null)yield break;
        byte[] bytes=tex.EncodeToJPG(88);Destroy(tex);
        File.WriteAllBytes(Path.Combine(Root,"screen.jpg"),bytes);
        Save("screen.txt",tag);
    }
}
