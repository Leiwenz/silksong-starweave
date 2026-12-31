"""Offline water observation and bounded shore recovery for supplied Pad snapshots.

review(s, m) returns evidence and at most one candidate. plan(s, m) exposes the
same decision as text. Neither opens a session or sends inputs.
"""
from __future__ import annotations

import json
from functools import lru_cache
import math
from pathlib import Path
import re
import sys

OBSERVE = "room near scan map waters read=SaltWater,Swim,Breath,Oxygen,Drown,Bubble,DeepPearl"
ANGLER_OBSERVE = ("room near scan map waters bag fish read=LinecasterToolState,hasLavaLure,"
                  "HasLocketLure,"+OBSERVE.split("read=",1)[1])
_HERE = Path(__file__).resolve().parent
_REFERENCE = json.loads((_HERE/"swimmer_reference.json").read_text(encoding="utf-8-sig"))
_CURVES = [part["curve"] for name in ("fort01-board.csv","fort01-recover.csv")
           for part in _REFERENCE["intervals"].get(name,[])
           if part["outcome"]=="ground" and not part["contact"]]
_CONTINUE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
_BAD = re.compile(r"ClearSave|Delete|Erase|SaveProfile|SaveSlot|SlotSelect|ProfileSelect|SelectProfile|"
                  r"LoadGame|NewGame|TitleScreen|MainMenu|TitleMenu|Options|Remap|Quit|ExitTo|ExitButton|"
                  r"Settings|KeyBind|Inventory|BenchMenu|ToolMenu|CrestMenu|\b(?:dead|hazard|trans)\b",re.I)
_SWIM = re.compile(r"(?:^|\s)swim(?:\s|$)")
_BUBBLE = re.compile("bubble|anemone",re.I)
_HOSTILE = re.compile("angel|boss|attack|damag|enemy|explod|projectile|spike|poison|acid|lava",re.I)


def _check(ok,msg):
    if not ok:
        raise ValueError(msg)


def _number(v):
    value=float(v)
    _check(math.isfinite(value) and abs(value)<100000,"无效坐标或速度")
    return value


def _pair(value):
    a,b=value.split(",") if isinstance(value,str) else value
    return _number(a),_number(b)


@lru_cache(maxsize=1)
def _model():
    sys.path.insert(0,str(_HERE.parent/"Atlas"/"Pilot"))
    try:
        from field import Field, FOOT
        from arcs import hits
        return Field,FOOT,hits
    finally:
        sys.path.pop(0)


def _clues(s,x,y,previous):
    """Identify observations only. No bubble is classified as a breath refill."""
    clues=[]
    now={}
    objects=s["near"]["samples"]
    for sample in objects:
        name=sample.get("name","")
        if not _BUBBLE.search(name):
            continue
        u,v=_pair(sample["xy"])
        if math.hypot(u-x,v-y)>10:
            continue
        risk=(_HOSTILE.search(name+" "+str(sample.get("ai",""))) or sample.get("risk")!=0 or sample.get("hp",0)>0 or
              str(sample.get("layer","")).lower() in ("11","12","22","enemies","enemy attack","projectiles"))
        if risk:
            kind="avoid"
        elif "anemone" in name.lower():
            kind="anemone"
        else:
            kind="unverified"
            distinct=sum(item.get("name")==name for item in objects)==1
            prior=previous.get(name)
            if distinct:
                now[name]=[u,v]
            if (distinct and prior and abs(u-prior[0])<=.45 and .06<v-prior[1]<1.9
                    and abs(u-x)<1.3 and .3<v-y<4.2):
                kind="rising_candidate"
        clues.append(dict(name=name,xy=[u,v],kind=kind))
    for line in [*s["near"].get("active",[]),*s["fsms"].splitlines()]:
        if not _BUBBLE.search(line) or " " not in line:
            continue
        pos,description=line.split(" ",1)
        if not re.fullmatch(r"-?[\d.]+,-?[\d.]+",pos):
            continue
        u,v=_pair(pos)
        if math.hypot(u-x,v-y)>10:
            continue
        matched=next((c for c in clues if math.dist(c["xy"],(u,v))<.25),None)
        if matched:
            if _HOSTILE.search(description):
                matched["kind"]="avoid"
            continue
        clues.append(dict(name=description[:96],xy=[u,v],
                          kind="avoid" if _HOSTILE.search(description) else "fsm_only"))
    return clues,now


def _surfaces(s,scene,x,y):
    w=s["waters"]
    _check(w["scene"]==scene and w["lure"]==-1 and isinstance(w["pools"],list),
           "需要本房间未筛饵的 waters")
    levels=[]
    for row in w["pools"]:
        _check(row["Scene"]==scene,"水面与当前房间不符")
        l,r,h=(_number(row[k]) for k in ("Left","Right","Y"))
        _check(l<r,"水域边界无效")
        if l-.25<=x<=r+.25 and abs(y-h)<4:
            _check(row["Lava"] is False,"危险液体不使用普通游泳策略")
        if row["Lava"] is False:
            levels.append((l,r,h))
    mapped,hard=[],[]
    for row in s["map"]["rows"]:
        name=row.get("name","")
        if row.get("active") is False or row.get("enabled") is False:
            continue
        region="Surface Water Region" in name and row.get("layer")=="Hero Detector"
        solid="Hard Water Surface" in name and row.get("layer")=="Water Surface"
        if region or solid:
            l,_,r,h=map(_number,row["bounds"])
            if l-.25<=x<=r+.25 and abs(y-h)<4:
                (mapped if region else hard).append((l,r,h))
        elif re.search("No Water Interaction|Acid|Lava",name,re.I):
            l,b,r,t=map(_number,row["bounds"])
            _check(not (l<=x<=r and b<=y<=t),"当前位置为禁用水域或危险液体")
    matches=[t for t in levels if t[0]-.25<=x<=t[1]+.25 and .35<=y-t[2]<=2.7]
    if mapped and matches:
        _check(all(any(abs(t[2]-q[2])<.35 for t in matches) for q in mapped),
               "地图水面与 waters 不一致")
    # FishingWaters omits non-fishable pools. A complete, empty observation
    # can still agree with both active colliders in the same geometry sample.
    if not w["pools"] and len(mapped)==len(hard)==1:
        l,r,h=mapped[0]
        a,b,t=hard[0]
        if (.35<=y-h<=2.7 and .4<t-h<1.9 and abs(y-t)<1.6 and
                max(l,a)<=x<=min(r,b) and "inSaltWater" in s["room"]["enabledStates"]):
            levels=matches=[(max(l,a),min(r,b),h)]
    _check(len(matches)==1,"没有唯一匹配的水面，不猜测水下路线")
    return matches[0],levels


def _projection(s):
    """Use active hitboxes and live enemies. Do not assume a stationary threat."""
    hazards=[]
    for v in s["near"]["samples"]:
        name=v.get("name","")
        if not v.get("risk") and not (v.get("hp",0)>0 or (_BUBBLE.search(name) and _HOSTILE.search(name))):
            continue
        x,y=_pair(v["xy"])
        w,h=_pair(v.get("size") or "1,1")
        vx,vy=_pair(v.get("vel") or "0,0")
        hazards.append((x,y,abs(w)*.5+.7,abs(h)*.5+.7,vx,vy))
    for v in s["room"]["foes"]:
        if v.get("live") is True and v.get("hp",0)>0:
            x,y=_pair(v["xy"])
            hazards.append((x,y,1.7,1.7,0,0))
    return hazards


def _danger(hazards,x,y,t):
    for u,v,w,h,dx,dy in hazards:
        if (min(u,u+dx*t)-w-.3<=x<=max(u,u+dx*t)+w+.3 and
                min(v,v+dy*t)-h-.55<=y<=max(v,v+dy*t)+h+1.55):
            return True
    return False


def _read(s,run):
    q,room,near=s["state"],s["room"],s["near"]
    scene=q["scene"]
    raw=q["state"].strip()
    _check(re.fullmatch(r"Bay_[a-zA-Z0-9_]+",scene) and scene==room["scene"]==near["scene"]==s["map"]["room"],
           "只处理同一海湾房间内的观测")
    _check(q["connected"] is True and q["current"]==q["key"]=="" and q["remaining"]==0,
           "断开连接或仍有输入")
    _check(not re.search(r"\b(?:safety|route stopped|manual menu|input timeout|wrong room|error)\b",s.get("last","")),
           "上次动作被中断，先核对现场")
    _check(room["player"]["mode"] in ("Off","None",0,False) and room.get("movement","native")=="native",
           "仅在普通模式原生移动下评估")
    auto=(q["autoPaused"] is True and raw.startswith(scene+" PAUSED/pause ") and raw.endswith(_CONTINUE))
    play=(q["autoPaused"] is False and raw.startswith(scene+" PLAYING ") and "/pause" not in raw)
    stale_continue=(raw.endswith(" _UIManager/UICanvas"+_CONTINUE)
                    and not re.search(r"\bPAUSED\b|/pause\b",raw,re.I))
    _check(not _BAD.search(raw) and (auto or play) and (auto or stale_continue or
           not re.search(r"PauseMenu|ContinueButton|\bPAUSED\b",raw,re.I)),
           "暂停、菜单或角色异常")
    _check(not any("|Inventory Control|" in line and not line.rstrip().endswith("|Closed")
                   for line in s["fsms"].splitlines()), "背包或其他界面开启")
    _check(type(q["frame"]) is int and q["frame"]>run.get("frame",-1) and q["id"] and
           q["id"]!=run.get("id") and scene==run.get("scene",scene),"重复批次、帧号回退或换房")
    x,y=_pair(q["xy"])
    vx,vy=_pair(q["velocity"])
    _check(math.dist((x,y),_pair(near["here"]))<.4 and
           all(z.strip()==raw for z in (room.get("state",raw),near.get("status",raw))),
           "观测位置或角色状态不同步")
    flags=q["flags"]
    enabled=set(room["enabledStates"])
    _check(not set(flags).intersection("H!BAVD") and
           not enabled.intersection(("inAcid","hazardDeath","hazardRespawning","dead","transitioning","recoiling")),
           "危险液体、受伤、复位或其他动作中")
    wet="S" in flags
    _check(wet==bool(_SWIM.search(raw))==("swimming" in enabled) and not (wet and ("G" in flags or "onGround" in enabled)),
           "游泳状态不一致")
    hp=re.search(r" hp(\d+)/(\d+) ",raw)
    _check(hp and 0<int(hp[1])<=int(hp[2]),"无有效生命值")
    life=int(hp[1])
    _check(isinstance(near["samples"],list) and isinstance(room["foes"],list) and s["map"]["rows"],
           "缺少动态伤害或地形观测")
    timer=room.get("timer")
    if timer is not None:
        _check(type(timer) in (int,float) and math.isfinite(timer) and timer>=run.get("timer",0),
               "游玩计时无效或回退")
        run["timer"]=timer
    first=run.setdefault("seen_at",timer) if wet else None
    clues,now=_clues(s,x,y,run.get("bubbles",{}))
    run.update(scene=scene,frame=q["frame"],id=q["id"],bubbles=now)
    previous=run.get("previous")
    change=None
    if previous:
        dt=timer-previous["timer"] if timer is not None and previous["timer"] is not None else None
        dx,dy=x-previous["x"],y-previous["y"]
        change=dict(dx=round(dx,3),dy=round(dy,3),hp=life-previous["hp"],
                    seconds=round(dt,3) if dt is not None else None,
                    mean_vx=round(dx/dt,3) if dt is not None and dt>=.02 else None)
    run["previous"]=dict(x=x,y=y,hp=life,timer=timer)
    info=dict(scene=scene,xy=[x,y],velocity=[vx,vy],hp=life,swim=wet,change=change,
              salt_flag="inSaltWater" in enabled,auto_pause=auto,
              since_first_seen_s=round(timer-first,3) if first is not None and timer is not None else None,
              breath_remaining_s=None,bubbles=clues,
              salted_icons=sum("|health_display|Salted Idle" in line for line in s["fsms"].splitlines()))
    if wet:
        _check(re.search(r" (?:ok|lock) air[<>] swim(?: |$)",raw) and
               not set(flags).intersection("J2PWR") and abs(vy)<1.5,
               "入水或离水过程尚未稳定")
        water,levels=_surfaces(s,scene,x,y)
        info.update(surface_y=water[2],offset=round(y-water[2],3),
                    surface_source="waters" if s["waters"]["pools"] else "paired_colliders")
    else:
        levels=[]
    return info,levels


def _height_path(curve,double):
    """Replay observed rise. Extrapolate only the final descent with Pilot gravity."""
    points=[tuple(r) for r in curve if double or r[0]<=580]
    t,u,z=points[-1]
    vy=-12 if double else -11
    for _ in range(35):
        vy=max(-30.,vy-1.2)
        t,u,z=t+20,u+.165,z+vy*.02
        points.append((t,u,z))
        if z< -1.5:
            break
    return points


_PATHS={double:[_height_path(c,double) for c in _CURVES] for double in (False,True)}


def _trial(world,harm,p,x,y,sign,delay,double):
    """Require all measured variants to land inside the same supported interval."""
    _,foot,hits=_model()
    outcomes=[]
    obstacles=list(world.window(min(x,x+sign*13)-.6,y-2.5,max(x,x+sign*13)+.6,y+8.5))
    for curve in _PATHS[double]:
        for bx,by in ((-1,-1),(-1,1),(1,-1),(1,1)):
            trace=[]
            for ms,dx,dy in curve:
                u=x+sign*max(0.,dx-delay*.00825)+bx*.16
                v=y+dy+by*.12
                if _danger(harm,u,v,ms/1000):
                    return None
                landed=ms>(820 if double else 360) and v<=p.y and trace and trace[-1][1]>=p.z
                trace.append((u,p.z if landed else v-foot))
                if landed:
                    if p.margin(u)<.35 or hits(trace,obstacles,wide=.035):
                        return None
                    outcomes.append((ms,u))
                    break
            else:
                return None
    if not outcomes:
        return None
    times,xs=zip(*outcomes)
    return dict(ms=[min(times),max(times)],landing_x=[round(min(xs),2),round(max(xs),2)])


def _jump(world,harm,levels,x,y,double_ok,preferred=None):
    choices=[]
    for p in world.platforms:
        if not -.5<=p.y-y<=5.75 or p.right-p.left<1.2:
            continue
        side=1 if p.left>x else -1 if p.right<x else 0
        if not side or abs(p.limit(x)-x)>11.4:
            continue
        for double in (False,True) if double_ok else (False,):
            if p.y-y>(5.75 if double else 3.9):
                continue
            for delay in (0,120,240,360):
                result=_trial(world,harm,p,x,y,side,delay,double)
                if result is None:
                    continue
                lo,hi=result["landing_x"]
                if any(a<hi+.35 and b>lo-.35 and -.15<=h-p.z<=1.9 for a,b,h in levels):
                    continue
                score=(double,side!=preferred if preferred else False,delay,-min(p.margin(lo),p.margin(hi)))
                choices.append((score,dict(result,side=side,double=double,delay=delay,platform=p.span())))
                break
    return min(choices,key=lambda pair:pair[0])[1] if choices else None


def _box(x,y,hp,pad=.36):
    return f"check={x-pad:.2f},{x+pad:.2f},{y-.44:.2f},{y+.44:.2f},{hp},0"


def _jump_command(info,trial):
    x,y=info["xy"]
    d,sign=trial["delay"],trial["side"]
    key="r" if sign>0 else "l"
    words=["here="+info["scene"],_box(x,y,info["hp"])]
    if d:
        words.append(f"{d}:j")
    words.append(f"{390-d}:{key}j")
    u=x+sign*(390-d)*.00825
    words.append(f"check={u-.85:.2f},{u+.85:.2f},{y+2.55:.2f},{y+5.6:.2f},{info['hp']},0")
    if trial["double"]:
        words.extend([f"75:{key}",f"385:{key}j"])
    remaining=trial["ms"][1]-(850 if trial["double"] else 390)
    words.extend([f"{max(160,remaining+135)}:{key}:land","115:-"])
    return " ".join(words)


def _approach(world,harm,levels,x,y,double_ok,preferred,near,water):
    """A swim pulse needs a specific, unobstructed future takeoff. No blind cruise."""
    _,foot,hits=_model()
    for distance in (.7,1.25,1.8,2.45,3.05):
        for side in ((preferred,-preferred) if preferred else (1,-1)):
            dest=x+side*distance
            if not water[0]+.3<dest<water[1]-.3:
                continue
            wall=_number(near["right" if side>0 else "left"])
            if 0<=wall<=distance+.7:
                continue
            approach=[(x+(dest-x)*i/8,y-foot) for i in range(9)]
            if any(_danger(harm,u,y,.65) for u,z in approach):
                continue
            if hits(approach,list(world.window(min(x,dest)-.5,y-foot-.15,max(x,dest)+.5,y+.7)),wide=.08):
                continue
            trial=_jump(world,harm,levels,dest,y,double_ok,side)
            if trial and trial["side"]==side:
                return side,dest,trial
    return None


def _review(s,m,run):
    info,levels=_read(s,run)
    x,y=info["xy"]
    hp=info["hp"]
    near=s["near"]
    Field,_,_=_model()
    world=Field.snapshot(s["map"])
    if not info["swim"]:
        run.pop("seen_at",None)
        ground="G" in s["state"]["flags"]
        support=world.snap(x,y,max_dx=.15,max_dy=.28)
        if (ground and "onGround" in s["room"]["enabledStates"] and " ok g" in s["state"]["state"] and not info["auto_pause"]
                and support and support.margin(x)>.22 and math.hypot(*info["velocity"])<.8):
            floor=near["floor"]
            _check(len(floor)==33 and 1.48<=_number(floor[16])<=2.26,"地面测距与落地状态不符")
            _check(not _danger(_projection(s),x,y,.15),"岸边存在活动伤害判定")
            run["landed"]=True
            return dict(info,stage="landed",reason="当前已在可控地面，交还干地导航")
        return dict(info,stage="air",reason="暂未核实稳定落地，不追加输入")
    _check(not run.get("landed"),"已结束上次落水，重新建立观察")
    _check(near["prompt"] is False,"有交互提示，先核对现场")
    _check(not run.get("jump"),"本轮跳跃后仍在水中，不重复按跳")
    harm=_projection(s)
    for clue in info["bubbles"]:
        if clue["kind"]=="avoid":
            harm.append((*clue["xy"],1.,1.,0.,0.))
    if _danger(harm,x,y,.15):
        return dict(info,stage="urgent",reason="接触伤害或敌人逼近，未确认安全脱离方向")
    target=m.get("target_x")
    prefer=None if target is None else 1 if _number(target)>x else -1
    double_ok=s["room"]["player"].get("hasDoubleJump") is True
    ceiling=_number(near["up"])
    for sign,key in ((-1,"left"),(1,"right")):
        gap=_number(near[key])
        if 0<=gap<=6:
            u=x+sign*gap
            _check(any(ob[4] in ("solid","oneway") for ob in world.window(u-.3,y-.2,u+.3,y+.2)),
                   "近场测距与地图边界不一致")
    if 0<=ceiling<5.7:
        trial=None
    else:
        trial=_jump(world,harm,levels,x,y,double_ok and (ceiling<0 or ceiling>=8.5),prefer)
    if trial:
        run["jump"]=True
        return dict(info,stage="escape",reason="近岸候选，出水后再次核实站立",trial=trial,
                    command=_jump_command(info,trial))
    if hp<=2:
        return dict(info,stage="urgent",reason="低生命且没有通过校验的上岸轨迹，不滞水或缚丝")
    if 0<=ceiling<1.2:
        return dict(info,stage="urgent",reason="上方净空不足，不猜测水下通道")
    if run.get("pulses",0)>=2:
        return dict(info,stage="urgent",reason="已尝试两段短游，未找到上岸轨迹")
    if "pulse" in run:
        before,side,old_hp=run["pulse"]
        if hp<old_hp or (x-before)*side<.18:
            return dict(info,stage="urgent",reason="水中受损、逆流或未向岸边移动，不再续游")
    water,_=_surfaces(s,info["scene"],x,y)
    option=_approach(world,harm,levels,x,y,double_ok,prefer,near,water)
    if not option:
        return dict(info,stage="urgent",reason="没有验证过的近岸起跳窗口，不向未知深水前进")
    side,dest,future=option
    key,op=("r",">") if side>0 else ("l","<")
    cap=min(310,max(85,round(1000*abs(dest-x)/5)))
    command=f"here={info['scene']} {_box(x,y,hp)} {cap}:{key}:x{op}{dest:.2f} 55:-"
    run["pulse"]=[x,side,hp]
    run["pulses"]=run.get("pulses",0)+1
    return dict(info,stage="approach",reason="短游向已找到的候选起跳点，方向和距离须重测",
                command=command,takeoff_x=round(dest,2),future=future)


def review(s,m):
    """Fresh JSON memory per rescue. An urgent or invalid observation stops output."""
    try:
        run=m.setdefault("swimmer",{})
        if run.get("stop"):
            return dict(stage="stop",reason=run["stop"],breath_remaining_s=None)
        result=_review(s,m,run)
        if result["stage"]=="urgent":
            run["stop"]=result["reason"]
        return result
    except ValueError as exc:
        reason=str(exc)
    except (TypeError,AttributeError,KeyError,IndexError,ImportError,OverflowError):
        reason="游泳快照不完整或 Pilot 不可用"
    if isinstance(m,dict) and isinstance(m.get("swimmer"),dict):
        m["swimmer"]["stop"]=reason
    return dict(stage="stop",reason=reason,breath_remaining_s=None)


def swimming(s):
    """A single cue suspends ordinary movement. review requires all three to agree."""
    q=s.get("state") or {}
    return ("S" in str(q.get("flags","")) or bool(_SWIM.search(str(q.get("state",""))))
            or "swimming" in ((s.get("room") or {}).get("enabledStates") or ()))


def _receipt(s,memory,cast):
    """Remember the actual cast reply before a later rescue reply replaces it."""
    if not cast or not cast.get("pending") or "receipt" in memory:
        return
    if __package__:
        from . import angler
    else:
        import angler
    pending=cast["pending"]
    if "result" in pending:
        reason,item=pending["result"],pending.get("item","")
    else:
        try:
            reason,item,_,_=angler._report(str(s.get("last") or ""))
        except angler._Stop:
            reason,item="",""
    memory["receipt"]={"result":reason,"item":item}


def _after_cast(s,report,cast,receipt):
    """Only a ledger check is allowed after an interrupted cast, never a pickup."""
    if __package__:
        from . import angler
    else:
        import angler
    if receipt["result"]=="boss-hooked":
        cast["outcome"]="boss-hooked"
        report.update(stage="battle",reason="已收到首领上钩回执，停止钓鱼并核对战斗")
    else:
        report.update(stage="check_cast",reason="投线或拾取期间落水，已回岸，复核后重新开始")
        try:
            _check(cast["room"]==report["scene"],"上次投线与当前房间不同")
            counts,_,given=angler._inventory(s)
            d=dict(cast["pending"],**receipt)
            confirmed=angler._net_change(d,counts,given)
            if confirmed:
                receipt["confirmed"]=confirmed
                receipt["outcome"]="duplicate" if confirmed in d["counts"] or confirmed in given else "new"
                cast["outcome"]=receipt["outcome"]
                if receipt["outcome"]=="duplicate":
                    cast["duplicates"]=cast.get("duplicates",0)+1
                elif confirmed not in cast.setdefault("new",[]):
                    cast["new"].append(confirmed)
        except (angler._Stop,ValueError,KeyError,TypeError,AttributeError):
            report["reason"]="本竿前后明细与回执不符，未确认入网"
    report["report"]=dict(receipt)
    cast["report"]=dict(receipt)
    cast.pop("pending",None)
    cast["stop"]=report["reason"]


def recovery(s,route_memory,*,target_x=None,cast_memory=None):
    """Give water priority over generic lock/dialogue handling in a parent route.

    None means no incident. A successful landing returns 'landed' exactly once
    and clears the rescue, so the caller can discard its old navigation estimate.
    Only 'approach' and 'escape' may contain a candidate command. All other
    stages require the caller to stop without falling back to ordinary actions.
    """
    try:
        if "water_rescue" not in route_memory and not swimming(s):
            return None
        memory=route_memory.setdefault("water_rescue",{})
        if target_x is not None and "target_x" not in memory:
            memory["target_x"]=_number(target_x)
        cast=(cast_memory or {}).get("angler")
        _receipt(s,memory,cast)
        result=review(s,memory)
        if result["stage"]=="landed":
            route_memory.pop("water_rescue")
            if "receipt" in memory and cast:
                _after_cast(s,result,cast,memory["receipt"])
        return result
    except (AttributeError,TypeError,ValueError,KeyError,OverflowError):
        return dict(stage="stop",reason="落水处理缺少可靠的快照或目标",breath_remaining_s=None)


def angler_plan(s,m):
    """Use ANGLER_OBSERVE for the optional wrapper. The runner registry is unchanged."""
    rescue=recovery(s,m,cast_memory=m)
    if rescue is not None:
        m.pop("nav",None)
        if isinstance(m.get("angler"),dict):
            m["angler"].pop("bank",None)
        return rescue.get("command","STOP "+rescue["reason"])
    if __package__:
        from . import angler
    else:
        import angler
    _model()  # Make the existing Pilot geometry module available to angler.
    return angler.plan(s,m)


def plan(s,m):
    report=review(s,m)
    if report["stage"]=="landed":
        return "DONE"
    return report.get("command","STOP "+report["reason"])


if __name__=="__main__":
    request=json.load(sys.stdin)
    print(json.dumps(review(request["snapshot"],request.get("options",{})),
                     ensure_ascii=False,allow_nan=False))
