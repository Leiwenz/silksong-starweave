using System;
using System.Linq;
using System.Collections.Generic;
using System.Reflection;
using HarmonyLib;
using UnityEngine;
using UO=UnityEngine.Object;

public sealed partial class SilkPad
{
    // Read the progress of real world switches. The listener only retains facts in this class.
    readonly Dictionary<HitRigidbody2D,Action<HitInstance>> switches=new Dictionary<HitRigidbody2D,Action<HitInstance>>();
    readonly List<object> observedHits=new List<object>();
    string switchScene="";
    static object From(object item,string name) => item==null?null:AccessTools.Field(item.GetType(),name)?.GetValue(item);
    void ForgetSwitches(){
        foreach(var pair in switches)if(pair.Key!=null)pair.Key.WasHitBy-=pair.Value;
        switches.Clear();observedHits.Clear();switchScene="";
    }
    void Switches(){
        string scene=Scene();
        if(switchScene!=scene)ForgetSwitches();
        switchScene=scene;
        var rows=new List<object>();
        foreach(var s in UO.FindObjectsOfType<HitSequence>()){
            if(!s.isActiveAndEnabled)continue;
            var targets=From(s,"hitTargets") as Array;
            var names=new List<string>();
            if(targets!=null)foreach(var t in targets){
                var r=From(t,"Target") as HitRigidbody2D;
                if(r==null)continue;
                names.Add(r.name+" x"+From(t,"HitCount"));
                if(switches.ContainsKey(r))continue;
                Action<HitInstance> listener=hit=>{
                    try{
                        if(!armed||r==null||s==null||observedHits.Count>=100)return;
                        observedHits.Add(new{frame=Time.frameCount,target=r.name,
                            src=hit.Source==null?"":hit.Source.name,first=hit.IsFirstHit,
                            next=From(s,"nextHitIndex"),count=From(s,"hitCount"),done=From(s,"isComplete")});
                    }catch(Exception){ /* A failed observation must never affect game handling. */ }
                };
                switches.Add(r,listener);r.WasHitBy+=listener;
            }
            rows.Add(new{s.name,next=From(s,"nextHitIndex"),count=From(s,"hitCount"),done=From(s,"isComplete"),order=names});
        }
        Put("switches.json",new{scene,rows,hits=observedHits});
    }
    // Stop the rest of a sequence if the previous input did not land in the expected region.
    bool Within(string spec){
        var h=HeroController.UnsafeInstance;var p=PlayerData.instance;
        if(h==null||h.cState==null||h.cState.dead||h.cState.hazardDeath||p==null)return false;
        float[] z=spec.Split(',').Select(x=>float.Parse(x,Inv)).ToArray();
        if(z.Length<4||z.Length>6)throw new FormatException("check needs xmin,xmax,ymin,ymax[,hp[,ground]]");
        var a=h.transform.position;
        return a.x>=z[0]&&a.x<=z[1]&&a.y>=z[2]&&a.y<=z[3]&&(z.Length<5||p.health>=z[4])&&
            (z.Length<6||z[5]==0||h.cState.onGround);
    }
}
