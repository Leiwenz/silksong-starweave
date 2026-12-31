using System;
using System.Linq;
using System.IO;
using System.Collections.Generic;
using UnityEngine;
using UO=UnityEngine.Object;

public sealed partial class SilkPad
{
    // Steer through the same actions as a gamepad. No writes to the character or the world.
    static float dx=1,dy=1;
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
    void AimStart(float t){
        mode=keys[0];steerKeys=keys.Substring(1);
        if(mode=='^'||mode=='~'){
            var coord=steerKeys.Split(',');
            point=new Vector2(float.Parse(coord[0],Inv),float.Parse(coord[1],Inv));
            steerKeys=coord.Length>2?coord[2]:"";
        }
        nextSense=0;lastSeen=t;
        Aim(t);
    }
    bool Aim(float t){
        var h=HeroController.instance;
        if(h==null||h.cState==null||Scene()!=goalScene||h.cState.dead||h.cState.hazardDeath||GameManager.instance==null||GameManager.instance.isPaused){keys="";return true;}
        if(!h.CanInput()||h.cState.transitioning){keys="";return false;}
        var s=h.cState;Vector2 pos=h.transform.position;
        if(mode=='^'||mode=='~'){
            Vector2 delta=point-pos;
            if(mode=='~'){
                if(Mathf.Abs(delta.x)<.21f)return true;
                keys=delta.x>0?"r":"l";
            }else{
                if(Mathf.Abs(delta.x)<.43f&&Mathf.Abs(delta.y)<.52f)return true;
                var unit=delta.normalized;
                dx=Mathf.Clamp(Mathf.Abs(unit.x),.31f,1f);dy=Mathf.Clamp(Mathf.Abs(unit.y),.31f,1f);
                string x=Mathf.Abs(delta.x)<.30f?"":delta.x>0?"R":"L";
                string y=Mathf.Abs(delta.y)<.32f?"":delta.y>0?"U":"D";
                if(s.onGround&&delta.y<.45f)keys=(delta.x>0?"r":"l")+(delta.y>=-.4f?"j":"");
                else keys="e"+x+y;
            }
            if(steerKeys.Contains("a"))keys+=Swing(t);
            return false;
        }
        if(mode=='*'){keys=steerKeys+Swing(t);return false;}
        if(t>=nextSense){
            nextSense=t+.18f;
            threats=UO.FindObjectsOfType<HealthManager>().Where(f=>f!=null&&f.gameObject.layer==11&&f.hp>0&&!f.isDead&&f.GetComponentInChildren<DamageHero>()!=null).ToArray();
        }
        HealthManager enemy=null;
        float distance=24f*24f;
        foreach(var f in threats){
            if(f==null||f.hp<=0||f.isDead||!f.isActiveAndEnabled)continue;
            float ds=((Vector2)f.transform.position-pos).sqrMagnitude;
            if(ds<distance){enemy=f;distance=ds;}
        }
        if(enemy==null){
            keys=steerKeys+Swing(t);
            return until!="keep"&&t-lastSeen>1.1f;
        }
        lastSeen=t;
        Vector2 a=(Vector2)enemy.transform.position-pos;
        string side=a.x>0?"r":"l";
        bool turn=(a.x>0)!=s.facingRight;
        string walk=Mathf.Abs(a.x)>8.4f||turn?side:"";
        if(Mathf.Abs(a.x)<1.8f&&a.y>.9f)walk="u";
        else if(Mathf.Abs(a.x)<1.5f&&a.y< -1.2f&&!s.onGround)walk="d";
        if(a.y>3.3f && s.onGround)walk+="j";
        if(a.y>6.2f && !s.onGround)walk+="eU";
        keys=walk+Swing(t);
        return false;
    }
    string Swing(float t){
        if(t-lastAttack>.23f)lastAttack=t;
        return t-lastAttack<.074f?"a":"";
    }
}
