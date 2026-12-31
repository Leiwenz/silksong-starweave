using System;
using System.Linq;
using System.IO;
using System.Collections.Generic;
using UnityEngine;
using UO=UnityEngine.Object;

public sealed partial class SilkPad
{
    float jumpedAt;
    bool extraJump;
    Vector2 join;
    string aiCtrl="";
    float nextCmd,firstAir,holdThrough,since,targetY;
    int phase;
    void AimStart(float t){
        mode=keys[0];steerKeys=keys.Substring(1);
        if(mode=='~'||mode=='@'){
            var coord=steerKeys.Split(',');
            point=new Vector2(float.Parse(coord[0],Inv),coord.Length>1?float.Parse(coord[1],Inv):-999f);
            steerKeys=coord.Length>2?coord[2]:"";
        }
        if(mode=='%')targetY=string.IsNullOrEmpty(steerKeys)?9999f:float.Parse(steerKeys,Inv);
        nextSense=nextCmd=0;lastSeen=t;firstAir=0;phase=0;holdThrough=0;since=Time.time;aiCtrl="";
        extraJump=false;
        var hero=HeroController.instance;
        if(hero!=null)join=hero.transform.position;
        Aim(t);
    }
    bool Aim(float t){
        var h=HeroController.instance;
        if(h==null||h.cState==null||Scene()!=goalScene||h.cState.dead||h.cState.hazardDeath||GameManager.instance==null||GameManager.instance.isPaused){keys="";return true;}
        var s=h.cState;Vector2 pos=h.transform.position;
        if(mode=='*'){keys=steerKeys+Swing(t);return false;}
        if(mode=='?')return Reel(t);
        if(mode=='%'){
            // Press down + Clawline from the floor. Ascent starts only after the game's full charge.
            if(t-began<.085f){keys="d";return false;}
            if(phase==0&&!s.onGround&&pos.y>join.y+1f){phase=1;firstAir=t;}
            if(phase==0){keys=t-began<1.16f?"ds":"";return t-began>3.1f;}
            keys="";
            if(pos.y>=targetY||s.onGround||t-firstAir>5f){keys="";return true;}
            return false;
        }
        if(!h.CanInput()||s.transitioning){keys="";return false;}
        var p=PlayerData.instance;
        var rb=h.GetComponent<Rigidbody2D>();
        Vector2 vel=rb!=null?rb.linearVelocity:Vector2.zero;
        if(mode=='~'||mode=='@'){
            Vector2 delta=point-pos;
            if(Mathf.Abs(delta.x)<.18f||((point.x-join.x)*delta.x<0f))return true;
            bool right=delta.x>0;
            int sign=right?1:-1;
            keys=right?"r":"l";
            if(mode=='@'){
                // Short, native input pulses. A platform can still be too high or an approach blocked.
                var dir=Vector2.right*sign;
                float wall=Surface(pos+Vector2.down*.74f,dir,1.9f);
                float ledge=Surface(pos+dir*1.95f,Vector2.down,4.3f);
                bool hazard=HarmAhead(pos+dir*1.9f+Vector2.down*1.14f,.9f);
                if(s.onGround){
                    firstAir=0;
                    if(!s.jumping&&t>jumpedAt+.3f){
                        extraJump=false;
                        if(wall>=0||hazard||(ledge<0&&steerKeys.IndexOf('v')<0)||delta.y>2.2f&&Mathf.Abs(delta.x)<6){
                            jumpedAt=t;holdThrough=t+.315f;
                        }
                    }
                }else{
                    if(firstAir==0)firstAir=t;
                    if(p.hasDoubleJump&&!extraJump&&t>jumpedAt+.39f&&vel.y<1.5f&&
                        (delta.y>1.2f||wall>=0||hazard||(ledge<0&&steerKeys.IndexOf('v')<0))){
                        extraJump=true;holdThrough=t+.26f;jumpedAt=t;
                    }
                }
                if(t<holdThrough)keys+="j";
                if(steerKeys.Contains("c")&&p.hasDash&&Mathf.Abs(delta.x)>10f&&wall<0&&!hazard&&
                    t>jumpedAt+.26f)keys+="c";
            }else if(steerKeys.Contains("c")&&p.hasDash&&Mathf.Abs(delta.x)>8f)keys+="c";
            if(steerKeys.Contains("a"))keys+=Swing(t);
            return false;
        }
        if(mode!='!')return true;
        if(t>=nextSense){
            nextSense=t+.12f;
            threats=UO.FindObjectsOfType<HealthManager>().Where(f=>f!=null&&f.gameObject.layer==11&&f.hp>0&&!f.isDead&&f.GetComponentInChildren<DamageHero>()!=null).ToArray();
        }
        HealthManager enemy=null;
        float best=26f*26f;
        foreach(var f in threats){
            if(f==null||f.hp<=0||f.isDead||!f.isActiveAndEnabled)continue;
            var ds=((Vector2)f.transform.position-pos).sqrMagnitude;
            if(ds<best){enemy=f;best=ds;}
        }
        if(enemy==null){
            keys=steerKeys.Contains("hold")?"":Swing(t);
            return until!="keep"&&t-lastSeen>1.45f;
        }
        lastSeen=t;
        Vector2 a=(Vector2)enemy.transform.position-pos;
        string side=a.x>0?"r":"l";
        bool turn=(a.x>0)!=s.facingRight;
        string walk=(Mathf.Abs(a.x)>8.3f&&!steerKeys.Contains("hold"))||turn?side:"";
        if(Mathf.Abs(a.x)<3.6f&&a.y>1.15f)walk="u";
        else if(Mathf.Abs(a.x)<2f&&a.y< -1.6f&&!s.onGround)walk="d";
        if(t>=nextCmd){
            nextCmd=t+.048f;
            if(p.health<=p.maxHealth-2 && p.silk>=9 && best>76f && s.onGround && !s.attacking&&t>=holdThrough&&h.CanBind()){
                aiCtrl="b";holdThrough=t+1.25f;
            }else if(s.onGround&&t>=holdThrough+.16f&&t-jumpedAt>.46f&&(a.y>3.5f || best<6.25f || HarmAhead(pos,1.8f))){
                aiCtrl="j";holdThrough=t+.30f;jumpedAt=t;
            }
        }
        if(s.isBinding){keys="b";return false;}
        if(t<holdThrough&&aiCtrl=="b"&&best>25f){keys="b";return false;}
        if(t<holdThrough&&aiCtrl=="j")walk+="j";
        if((walk.StartsWith("l")||walk.StartsWith("r"))&&s.onGround&&Surface(pos+(walk[0]=='l'?Vector2.left:Vector2.right)*1.18f,Vector2.down,3.6f)<0){
            walk=turn && t-lastAttack<.035f?side:"";
        }
        keys=walk+Swing(t);
        return false;
    }
    bool HarmAhead(Vector2 o,float r){
        int n=Find(o,r);
        for(int i=0;i<n;i++)if(Harm(hits[i])!=null)return true;
        return false;
    }
    string Swing(float t){
        if(t-lastAttack>.22f)lastAttack=t;
        return t-lastAttack<.07f?"a":"";
    }
    bool Reel(float t){
        var h=HeroController.instance;
        if(h==null)return true;
        var fsm=h.GetComponents<PlayMakerFSM>().FirstOrDefault(f=>f.FsmName=="Tools");
        string state=fsm!=null?fsm.ActiveStateName:"";
        keys="";
        if(state=="Caster Hook"||state=="Caster Attack"){
            if(phase==0||Time.time-since>.219f){phase=1;since=Time.time;}
            if(Time.time-since<.067f)keys=steerKeys=="a"?"a":"f";
        }
        if(state.StartsWith("Caster "))lastSeen=t;
        return t-lastSeen>.65f;
    }
}
