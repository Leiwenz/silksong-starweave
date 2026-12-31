using System;
using System.Linq;
using System.IO;
using System.Collections.Generic;
using UnityEngine;
using UO=UnityEngine.Object;

public sealed partial class SilkPad
{
    // Steer through the same actions as a gamepad. No writes to the character or the world.
    char mode;
    Vector2 point;
    string steerKeys="";
    float nextSense, lastAttack, lastSeen;
    HealthManager[] threats=Array.Empty<HealthManager>();
    static void Geometry(){
        var rows=new List<object>();
        foreach(var c in UO.FindObjectsOfType<Collider2D>()){
            if(!c.enabled || !c.gameObject.scene.IsValid())continue;
            var tr=c.transform;
            var b=c.bounds; var ly=LayerMask.LayerToName(c.gameObject.layer);
            if(c.isTrigger && c.GetComponent<DamageHero>()==null && ly!="Hazard" && ly!="Hero Detector" && ly!="Transition Gates")continue;
            float[] XY(Vector2 v){Vector2 a=tr.TransformPoint(v+c.offset);return new[]{a.x,a.y};}
            object paths=null;
            if(c is PolygonCollider2D poly)paths=Enumerable.Range(0,poly.pathCount).Select(j=>poly.GetPath(j).Select(XY).ToArray()).ToArray();
            else if(c is EdgeCollider2D edge)paths=new[]{edge.points.Select(XY).ToArray()};
            else if(c is BoxCollider2D box && Mathf.Abs(tr.eulerAngles.z)>.01f){
                Vector2 half=box.size/2;paths=new[]{new[]{XY(-half),XY(new Vector2(half.x,-half.y)),XY(half),XY(new Vector2(-half.x,half.y))}};
            }
            rows.Add(new{layer=ly,c.name,trigger=c.isTrigger,oneway=c.usedByEffector,hazard=c.GetComponent<DamageHero>()!=null,
                 bounds=new[]{b.min.x,b.min.y,b.max.x,b.max.y},paths});
        }
        Put("map.json",new{room=Scene(),rows});
    }
}
