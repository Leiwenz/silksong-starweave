using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BepInEx;
using HarmonyLib;
using UnityEngine;
using HutongGames.PlayMaker;
[BepInPlugin("private.silksong.test","Local Test Probe","1.0.0")]
public sealed class Probe:BaseUnityPlugin {
 static string root="";
 int last;
 void Awake(){
  root=Path.Combine(Paths.GameRootPath,"saves");
  if(!Directory.Exists(Path.Combine(root,"default")) || Path.GetFileName(Paths.GameRootPath)!="test-game")return;
  var h=new Harmony("private.silksong.test");
  h.Patch(AccessTools.Method(typeof(DesktopPlatform),"CreateOnlineSubsystem"),prefix:new HarmonyMethod(typeof(Probe),nameof(Offline)));
  h.Patch(AccessTools.Method(typeof(DesktopPlatform),"Awake"),transpiler:new HarmonyMethod(typeof(Probe),nameof(Redirect)),postfix:new HarmonyMethod(typeof(Probe),nameof(Check)));
 }
 static bool Offline()=>false;
 static string Root()=>root;
 static IEnumerable<CodeInstruction> Redirect(IEnumerable<CodeInstruction> instructions){
  return instructions.MethodReplacer(AccessTools.PropertyGetter(typeof(Application),"persistentDataPath"),AccessTools.Method(typeof(Probe),nameof(Root)));
 }
 static void Check(string ___saveDirPath){Debug.Log("PROBE save path="+___saveDirPath);}
 bool done;
 void LateUpdate(){
  if(done || !File.Exists(Path.Combine(root,"renderers.txt")))return;
  var hc=HeroController.instance;if(hc==null)return;
  done=true;
  var rows=new List<string>();
  var type=AccessTools.TypeByName("HornetCrest.AbilityVfxScope");
  foreach(var scope in Resources.FindObjectsOfTypeAll(type).OfType<Component>()){
   foreach(var r in scope.GetComponentsInChildren<Renderer>(true)){
    var mat=r.sharedMaterial;if(mat==null)continue;
    var shader=mat.shader;
    rows.Add($"{scope.name}/{r.transform.parent?.name}/{r.name} | {r.GetType().Name} size={r.bounds.size} {r.transform.localScale} kids={r.transform.childCount} col={r.GetComponentsInChildren<Collider2D>(true).Length} {mat.name} {shader.name} props="+string.Join(",",Enumerable.Range(0,shader.GetPropertyCount()).Select(i=>shader.GetPropertyName(i))));
   }
  }
  File.WriteAllLines(Path.Combine(root,"dump.txt"),rows.Distinct());
  File.WriteAllLines(Path.Combine(root,"shaders.txt"),Resources.FindObjectsOfTypeAll<Shader>().Select(t=>t.name).Distinct());
 }
 void Update(){
  if(!File.Exists(Path.Combine(root,"probe.txt")))return;
  var hc=HeroController.instance;
  if(hc==null||last==hc.GetInstanceID())return;
  var fsm=hc.GetComponents<PlayMakerFSM>().FirstOrDefault(f=>f.FsmName=="Silk Specials");
  if(fsm==null)return;
  last=hc.GetInstanceID();
  var t=AccessTools.TypeByName("MiyabiHornetCrestCompat.TauntParry");
  AccessTools.Method(t,"BeforeState").Invoke(null,new object[]{fsm.FsmStates.Single(s=>s.Name=="Taunt Check")});
  Logger.LogInfo("PROBE combined states="+fsm.FsmStates.Count(s=>s.Name.StartsWith("Miyabi "))+" active="+fsm.ActiveStateName);
 }
}
