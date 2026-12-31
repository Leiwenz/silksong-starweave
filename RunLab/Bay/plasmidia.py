"""Drowned Depths route and one-cast handoff. Offline decisions only.

review(snapshot, memory) returns a JSON report. plan(snapshot, memory) exposes
the same decision as a bounded candidate or STOP. No client or game access.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys

if __package__:
    from . import angler, fishroute, swimmer
else:
    import angler, fishroute, swimmer

OBSERVE = ("room near map scan " + fishroute.OBSERVE.removeprefix("room ") +
           "," + swimmer.OBSERVE.split("read=",1)[1])
WRECK, CROSS, SHAFT, SEAT, DEEP = ("Bay_Cave_"+n for n in ("Sub","04","12","07","10"))
ROOMS = (WRECK,CROSS,SHAFT,SEAT,DEEP)
NORMAL, BOSS = "Bay Kelp Deep", fishroute.BOSS
BENCH = (99.25,41.563)  # Standing transform. The bench marker itself is lower.
WALL = (2.88,9.609,5.052,17.682)
GATES = {
    (WRECK,CROSS): ("top1","bot1",59.,43.5,59.,38.56),
    (CROSS,SHAFT): ("right1","left1",190.5,6.,188.,5.55),
    (SHAFT,SEAT): ("right1","left1",64.5,63.,61.5,62.55),
    (SEAT,SHAFT): ("left1","right1",-.5,5.,2.5,4.55),
    (SHAFT,DEEP): ("left2","right1",-.5,13.,2.0,12.55),
    (DEEP,SHAFT): ("right1","left2",120.,104.,117.,103.55),
}
_WATCH = re.compile(r"(?i)barnacle.*(?:float|roof)|hang(?:ing)?[ _]|snag|bounc|swing|grapple|pogo|lever|battle gate|breakable wall")
_WALL = re.compile(r"^(-?[\d.]+),(-?[\d.]+) [^|]*Breakable Wall[^|]*\|breakable_wall_v2\|([^\r\n]+)",re.M)


def _pilot():
    """Resolve the same sibling modules as runner, without importing runner."""
    folder = str(Path(__file__).resolve().parents[1]/"Atlas"/"Pilot")
    sys.path.insert(0,folder)
    try:
        from field import Field
        from navigator import navigate
        return Field,navigate
    finally:
        sys.path.pop(0)


def _decision(stage,reason,**details):
    return dict(stage=stage,reason=reason,**details)


def _check(ok,reason):
    if not ok:
        raise ValueError(reason)


def _evidence(s):
    """Surface clues, not a claim that a collider is hookable or safe to strike."""
    names = [row.get("name","") for row in s["map"]["rows"]]
    names.extend(s.get("fsms","").splitlines())
    names.extend(s.get("shapes","").splitlines())
    return list(dict.fromkeys(v[:180] for v in names if _WATCH.search(v)))[:16]


def _water(s):
    scene = s["state"]["scene"]
    w = s["waters"]
    _check(w["scene"]==scene and w["lure"]==-1 and isinstance(w["pools"],list) and w["pools"],
           "缺少本房间未筛饵的完整 waters")
    result = []
    for row in w["pools"]:
        _check(row["Scene"]==scene and row["Lava"] is False,"水面类型或房间不符")
        l,r,y = (angler._number(row[k]) for k in ("Left","Right","Y"))
        _check(l<r,"水面边界无效")
        # Do not let the dry-land planner stand on a submerged floor.
        result.append(dict(name="water surface",layer="Hazard",hazard=True,trigger=True,
                           bounds=[l,y-.1,r,y+.05],paths=None))
    return result


def depth(world, water, x):
    """Estimate depth at this x from mapped solid tops, never from water width."""
    l,y0,r,y1 = water["bounds"]
    if not l<=x<=r:
        return None
    y = round(y1-.05,4)
    supports = [top for a,_,b,top,kind,_ in world.window(x-.01,y-30,x+.01,y+.05)
                if a<x<b and kind=="solid"]
    top = max(supports,default=None)
    return dict(x=round(x,2),surface=y,floor_y=top,
                depth=None if top is None or top>y else round(y-top,3),
                covered=top is not None and top>=y)


def shaft_probe(world):
    """Check the narrow shaft against the supplied map. Do not issue a fall."""
    x=104.45
    around=list(world.window(x-5,18,x+5,101.8))
    left=max((r[2] for r in around if r[2]<x and r[4]=="solid" and r[1]<60<r[3]),default=None)
    right=min((r[0] for r in around if r[0]>x and r[4]=="solid" and r[1]<60<r[3]),default=None)
    floor=max((r[3] for r in world.window(x-.3,-10,x+.3,101.8)
               if r[0]<x<r[2] and r[4]=="solid" and r[3]<101.8),default=None)
    impact=None if floor is None else round(floor+angler._MIN_PAD,3)
    blocked=any(r[4] in ("hazard","gate","solid","oneway")
                for r in world.window(x-.35,18.,x+.35,101.8))
    return dict(center_x=x,sides_at_60=[left,right],blocked=blocked,landing_y=impact,
                vertical_span=None if impact is None else round(101.793-impact,3))


def _calibration(world, pool, x, y, side, drift=.18):
    left,right,level = (pool[k] for k in ("Left","Right","Y"))
    p = world.snap(x,y,max_dx=.06,max_dy=.22)
    if not p or p.margin(x)<drift+.12 or y-level<1.7 or p.margin(x-1.6*side)<.12:
        return []
    if any(v[4] in ("hazard","gate") for v in world.window(x-.45,y-1.5,x+.45,y+.54)):
        return []
    choices = []
    for name,vx,vy in angler._RANGES:
        landings = [angler._arc(x+d,y,side,level,vx,vy,world) for d in (0,-drift,drift)]
        if any(q is None or not left+.22<q<right-.22 for q in landings):
            continue
        choices.append(dict(range=name,landing_x=round(landings[0],2)))
    return choices


def banks(world,pool,pos,limit=4):
    """Suggest distinct stable banks on actual mapped platforms. No path command."""
    x,y = pos
    left,right,level = (pool[k] for k in ("Left","Right","Y"))
    options = []
    for p in world.platforms:
        if not 1.7<=p.y-level<=12.5:
            continue
        a,b = max(p.left+.45,left-20),min(p.right-.45,right+20)
        if b<a:
            continue
        for u in (a+.25*i for i in range(1+math.floor((b-a)/.25))):
            for side in (-1,1):
                angles = _calibration(world,pool,u,p.y,side)
                if angles:
                    cost = math.hypot(x-u,y-p.y)-.8*len(angles)
                    options.append((cost,u,p.y,side,angles))
    out = []
    for _,u,v,d,choices in sorted(options,key=lambda row:row[:4]):
        if any(math.dist((u,v),other["xy"])<2 and other["side"]==d for other in out):
            continue
        out.append(dict(xy=[round(u,2),round(v,3)],side=d,angles=choices))
        if len(out)>=limit:
            break
    return out


def _gate_signal(s,dest):
    scene = s["state"]["scene"]
    gate,entry,gx,gy,x,y = GATES[scene,dest]
    matches = [g for g in s["room"]["gates"] if g["name"]==gate]
    _check(len(matches)==1,"当前房间出口缺失或重复")
    g = matches[0]
    _check(g["closed"] is False and g["door"] is False and g["to"]==dest and g["gate"]==entry
           and math.dist(angler._point(g["xy"]),(gx,gy))<.65, "门已关闭、移动或目的地不同")
    return gate,gx,gy,x,y


def _marker(scene,x,y,dest):
    """Local probes only. Do not infer that any pair forms a traversable edge."""
    if scene==CROSS and x<112.5:
        return (113.25,4.637)
    if scene==SEAT:
        if dest==SEAT:
            if x<15.4:
                return (16,4.553)
            if x<17.5:
                return (18.7,7.049)
            if x<67.1 and y<12:
                return (67.65,7.573)
            return BENCH
        if y>30:
            return (64.64,17.253)
        if x>26.5:
            return (25.3,7.049)
    if scene==SHAFT:
        if y>130 and x<20:
            return (20.6,136.553)
        if y>130:
            return (25,127.068)
        if y>112:
            return (30,96.763)
        if y>77 or (dest==DEEP and y>55 and x>53):
            return (40.82,66.135)
        if dest==DEEP:
            if y>55 and x>33:
                return (29.7,60.583)
            if y>40:
                return (41,36.664)
            if y>17 or x>39:
                return (28,11.8)
    if scene==DEEP and dest==DEEP:
        if y>90:
            return (101.3 if x<104.45 else 107.6,101.793)
        if y<23 and x>70:
            return (67.5,12.565)
    return GATES[scene,dest][4:] if (scene,dest) in GATES else None


def _walk(s,run,actor,dry,target,min_hp,reserve):
    """Check dry occupancy and let Pilot choose at most one native movement."""
    _,navigate = _pilot()
    player = dict(s["room"]["player"])
    if s["progress"].get("hasSuperJump") is True and player.get("hasSuperJump") is not False:
        player["hasSuperJump"] = True
    material = dict(s,room=dict(s["room"],player=player),
                    map=dict(s["map"],rows=s["map"]["rows"]+dry))
    run["water_hint"]=target[0]
    cmd = navigate(material,run.setdefault("nav",{}),*target,expected_scene=actor.room,
                   tolerance=.52,min_hp=min_hp,silk_reserve=reserve+1,
                   max_retries=2,max_steps=16,combat=False,search_limit=40)
    if cmd=="DONE" or cmd.startswith("STOP"):
        return _decision("survey","干地导航未连通，复核水面、挂物和尖刺",
                         waypoint=list(target),pilot=cmd,objects=_evidence(s))
    return _decision("move","仅执行这一段后重新观察",waypoint=list(target),command=cmd)


def _wall(s,run,a,world):
    walls = [r for r in s["map"]["rows"] if r.get("name")=="Breakable Wall" and not r.get("trigger")
             and math.dist(r["bounds"],WALL)<1.0]
    states = [v.strip() for x,y,v in _WALL.findall(s["fsms"])
              if math.dist((float(x),float(y)),(3.99,13.07))<.75]
    if not walls and not states:
        return None
    info = dict(wall=[3.99,13.07],colliders=len(walls),states=states)
    if run.get("wall_attempt"):
        return _decision("wall","已尝试一次，尚未确认墙体消失，不连按",**info)
    if (len(walls)!=1 or states!=["Idle"] or not 5.4<=a.x<=7.1 or not 11.7<=a.y<=14.1
            or a.side!=-1 or a.near.get("prompt") or not 0<angler._number(a.near.get("left",-1))<=2.35
            or not world.snap(a.x,a.y,max_dx=.08,max_dy=.22)):
        return _decision("wall","复核左墙和右侧干地，须面左且能近身命中，水中不出招",**info)
    run["wall_attempt"]=True
    return _decision("strike","只近身挥针一次，重新扫描墙体和门",
                     command=angler._bounds(a,{"min_hp":a.hp})+"80:a 430:-",**info)


def _cross(s,run,a,world,dest):
    gate,gx,gy,x,y = _gate_signal(s,dest)
    if math.dist((a.x,a.y),(x,y))>.82:
        return None
    _check(not a.near.get("prompt"),"门口另有交互提示")
    floor = world.snap(a.x,a.y,max_dx=.12,max_dy=.25)
    _check(floor,"未确认门前实际站台")
    if gate=="top1":
        _check(abs(a.x-gx)<=.65 and not any(
            r[4] in ("solid","hazard") for r in world.window(a.x-.32,a.y+.54,a.x+.32,gy)),
            "顶舱口未对齐或上方受阻")
        cmd="650:j:scene"
    else:
        key="r" if gx>a.x else "l"
        _check(abs(a.y-gy)<1.15 and floor.margin(gx+(1.2 if key=="l" else -1.2))>=0,
               "门口地面不连续或不在入口高度")
        _check(not angler._at_risk(a,gx) and not any(
            r[4] in ("solid","hazard") for r in world.window(min(gx,a.x),a.y-1.48,max(gx,a.x),a.y+.53)),
            "出口有地形阻挡或危险")
        cmd="610:"+key+":scene"
    run["crossing"]=dest
    return _decision("gate","只到换房为止，下一批必须确认实际房间",gate=gate,to=dest,
                     command=angler._bounds(a,{"min_hp":a.hp})+cmd)


def _line(s,run):
    result = angler.plan(s,run["cast"])
    audit = run["cast"].get("angler",{})
    if result.startswith("STOP"):
        return _decision("check_cast",result[4:],report=audit.get("report"))
    if result=="DONE":
        return _decision("collection","单竿已核对，重新交给 fishroute 选目标",
                         report=audit.get("report"),objective=fishroute.plan(s))
    return _decision("cast" if "?" in result else "pickup","交给已有单竿策略，仅本次动作",
                     command=result,aim=audit.get("aim"))


def _pool(s,run,a,world,mode,known,opt,dry):
    pools = s["waters"]["pools"]
    group = BOSS if mode=="boss" else NORMAL
    if len(pools)!=1 or pools[0].get("Group")!=group or pools[0].get("Fallback") is not False:
        return _decision("verify_pool","实际鱼群与目标不符，先复查进房时的鱼饵与首领状态",expected=group)
    pool = pools[0]
    if a.y>23:
        return _decision("shaft","核对竖井两壁和底部，禁止长时间盲落",
                         probe=shaft_probe(world))
    choices = _calibration(world,pool,a.x,a.y,a.side)
    if not choices:
        options=banks(world,pool,(a.x,a.y))
        if options and not a.near.get("prompt"):
            nearest=options[0]
            u,v=nearest["xy"]
            floor=world.snap(a.x,a.y,max_dx=.1,max_dy=.22)
            if (floor and floor.margin(u)>.4 and abs(a.y-v)<.23 and abs(u-a.x)>.8
                    and not angler._at_risk(a,u)):
                result=_walk(s,run,a,dry,(u,v),opt["min_hp"],opt["reserve_silk"])
                result["bank"]=nearest
                return result
            if (nearest["side"]!=a.side and run.get("turns",0)<1 and
                    _calibration(world,pool,a.x-.3*a.side,a.y,-a.side)):
                turn=angler._step(a,-a.side,.3,world)
                if turn:
                    run["turns"]=1
                    return _decision("turn","同一岸上只微调朝向一次，复查人物实际朝向和落点",
                                     command=angler._bounds(a,{"min_hp":a.hp})+turn,bank=nearest)
        return _decision("align","按当前地形重新找岸位和朝向，候选未验证可达",
                         banks=options)
    options = dict(single_cast=True,trace=opt["trace"],min_hp=opt["min_hp"],
                   reserve_silk=opt["reserve_silk"])
    if mode=="boss":
        options["boss"]="plasmidia"
    else:
        options["targets"]=sorted(fishroute.DEEP-known)
    run["cast"]=options
    result = _line(s,run)
    if result["stage"]=="cast" and "?auto" in result["command"]:
        if result["aim"]["range"] not in {choice["range"] for choice in choices}:
            run.pop("cast")
            return _decision("align","默认投距未通过左右偏差复核，重新校准站位")
    return result


def _rescue(s,run,minimum):
    """Prioritise the observed water state over loadout, lock, pickup and route logic."""
    response=swimmer.recovery(s,run,target_x=run.get("water_hint"),cast_memory=run.get("cast"))
    if response is None:
        return None
    run.pop("nav",None)
    run.pop("turns",None)
    run.pop("water_hint",None)
    if response["stage"]=="landed":
        if run.pop("missed_gate",False):
            return _decision("survey","过门时落水，已回岸，重新核对门前位置",recovery=response)
        return None
    if response["stage"] in ("battle","check_cast"):
        if response["stage"]=="battle":
            run["hooked"]=True
        else:
            run["stop"]=response["reason"]
        return response
    if "command" in response:
        if response["hp"]<minimum:
            response.pop("command")
            response.update(stage="urgent",reason="生命低于路线下限，保留现场并接手")
        else:
            return response
    # Keep water diagnostics available even when the three cues disagree or
    # evidence is missing. Never substitute ordinary movement for a refusal.
    Field,_=_pilot()
    world=Field.snapshot(s["map"])
    x,_=angler._point(s["state"]["xy"])
    columns=[]
    if s.get("waters",{}).get("pools"):
        columns=[d for w in _water(s) if (d:=depth(world,w,x))]
    return _decision("water",response["reason"],columns=columns,objects=_evidence(s),recovery=response)


def _review(s,m,run):
    q=s["state"]
    here=q["scene"]
    _check(here in ROOMS, "不在沉船、04、12、07 或 10")
    _check(s["room"]["scene"]==s["near"]["scene"]==s["map"]["room"]==here,
           "地图和角色不是同一房间")
    frame=q["frame"]
    _check(type(frame) is int and frame>run.get("frame",-1) and q["id"] and q["id"]!=run.get("id"),
           "重复帧或旧批次，请重新观察")
    rescuing=swimmer.swimming(s) or "water_rescue" in run
    auto=(rescuing and q["autoPaused"] is True and q["state"].startswith(here+" PAUSED/pause ")
          and q["state"].rstrip().endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
    play=(q["autoPaused"] is False and q["state"].startswith(here+" PLAYING ") and "/pause" not in q["state"])
    _check(q["connected"] is True and q["current"]==q["key"]=="" and q["remaining"]==0
           and (play or auto) and not re.search(r"Options|Remap|SaveProfile|ClearSave|Quit|ExitTo|Settings|Inventory|BenchMenu|CrestMenu|ToolMenu",q["state"]),
           "已暂停、接管、断开或仍有输入")
    _check(not re.search(r"\b(?:safety|error|input timeout|route stopped|manual menu|wrong room)\b",
                         s.get("last","")), "上次动作已中止，需复查现场")
    expected=run.pop("crossing",None)
    if expected and rescuing and here==run.get("room"):
        run["missed_gate"]=True
        expected=None
    _check(here==expected if expected else here==run.get("room",here),
           "未进入预期房间或出现计划外转场")
    if expected:
        run.pop("nav",None)
        run.pop("water_hint",None)
    run.update(room=here,frame=frame,id=q["id"])
    mode=m.get("goal","auto")
    _check(mode in ("auto","boss","deep","bench"), "不支持的目标")
    minimum,reserve=m.get("min_hp",5),m.get("reserve_silk",1)
    _check(type(minimum) is int and 1<=minimum<=99 and type(reserve) is int and 0<=reserve<=98,
           "生命或预留丝量无效")
    _check(all(type(m[k]) is bool for k in ("trace","via_bench") if k in m),"选项必须使用布尔值")
    _check(s["map"]["rows"],"需要当前房间的地形")
    if here==DEEP and angler._report(s.get("last",""))[0]=="boss-hooked":
        run["hooked"]=True
    rescue=_rescue(s,run,minimum)
    if rescue:
        return rescue
    p=s["progress"]
    _check(type(p.get("defeatedBlueAngel")) is bool,"缺少 defeatedBlueAngel，不能判断首领状态")
    if p["defeatedBlueAngel"] and (mode=="boss" or run.get("hooked")):
        return _decision("defeated","游戏击败标记已确认，另核对深海珍珠与平台成就")
    if run.get("hooked"):
        return _decision("battle","已收到首领收线回执，切换至战斗，未确认击败")
    _,known,used=fishroute.inventory(s["fish"])
    if "cast" in run:
        return _line(s,run)
    if used>=99:
        return _decision("deposit","鱼网已满，先交付")
    objective=fishroute.plan(s)
    target=0 if mode=="deep" else 2
    if mode=="auto":
        kind,scene=objective["kind"],objective["scene"]
        if kind=="boss" and scene==DEEP:
            mode="boss"
        elif kind=="fish" and scene==DEEP and objective["lure"]==0:
            mode="deep"
            target=0
        elif kind=="bench" and scene==SEAT:
            mode="bench"
            target=objective["lure"]
        else:
            return _decision("fishroute","当前全图鉴目标不在本段，按 fishroute 结果处理",objective=objective)
    if mode=="deep" and not fishroute.DEEP-known:
        return _decision("collection","21、22 号均已收录，重新核对下一目标",objective=objective)
    if target==2:
        _check(p.get("HasLocketLure") is True,"未确认已取得蓝血饵")
    _check(type(p.get("LinecasterToolState")) is int and p["LinecasterToolState"] in (0,1,2),
           "当前饵料不明")
    tools=[row for row in s["bag"]["tools"] if row["name"]=="Linecaster"]
    _check(len(tools)==1 and tools[0]["owned"] is True and type(tools[0]["equipped"]) is bool,
           "未确认唯一且已持有的投线器")
    ready=tools[0]["equipped"] and p["LinecasterToolState"]==target and s["waters"]["slot"] in ("f","uf","df")
    dry=_water(s)
    Field,_=_pilot()
    world=Field.snapshot(s["map"])
    x,y=angler._point(q["xy"])
    if here==SEAT and math.dist((x,y),BENCH)<2.6 and (" lock " in q["state"] or not ready):
        return _decision("bench","由 tackle 结合长椅画面核对红槽和鱼饵，起身后重读",
                         tackle={"lure":target},marker=fishroute.BENCH[SEAT])
    actor=angler._actor(s,{"min_hp":minimum})
    _check(actor.ready and actor.side and not angler._at_risk(actor,x), "角色未站稳或附近有危险")
    _check(world.snap(x,y,max_dx=.16,max_dy=.3),"当前站位缺少地形支撑")
    _check(not any(r[4]=="hazard" for r in world.window(x-.35,y-1.5,x+.35,y+.53)),
           "脚下或身边有危险碰撞")
    _check(not any(w["bounds"][0]<x<w["bounds"][2] and abs(y-w["bounds"][3])<1.63 for w in dry),
           "脚下可能没入水面，不能当作干地")
    if here==SEAT and math.dist((x,y),BENCH)<=1.35 and ready:
        run["bench_checked"]=True
        if mode=="bench":
            return _decision("bench_ready","已到右侧长椅附近并确认装备，未证明执行过休息")
    _check(not run.get("bench_checked") or ready,"折返时投线器或饵料已改变")
    if here==DEEP:
        if not ready or mode=="bench":
            if x>114 and y>101 and (exit_step:=_cross(s,run,actor,world,SHAFT)):
                return exit_step
            return _decision("verify_pool","需回长椅换饵，复核右侧竖井和上方 right1，不走负高度自环",
                             probe=shaft_probe(world))
        marker=_marker(here,x,y,DEEP)
        if marker and math.dist((x,y),marker)>.8:
            return _walk(s,run,actor,dry,marker,minimum,reserve)
        return _pool(s,run,actor,world,mode,known,dict(trace=m.get("trace",False),
                     reserve_silk=reserve,min_hp=minimum),dry)
    visit=(mode=="bench" or not ready or
           (mode=="boss" and m.get("via_bench",True) and not run.get("bench_checked")))
    dest={WRECK:CROSS,CROSS:SHAFT,SHAFT:SEAT if visit else DEEP,SEAT:SEAT if visit else SHAFT}[here]
    if here==WRECK:
        barriers=[r for r in s["map"]["rows"] if "Battle Gate Bay" in r["name"] and not r.get("trigger")]
        for row in barriers:
            l,b,r,t=row["bounds"]
            if b-1<y<t+1.6 and x<l<59:
                return _decision("lever","沉船舱门仍有实体，先核对对应拉杆与门的状态",
                                 marker=[47.62,37.03] if y>29 else [45.69,22.12],objects=_evidence(s))
    if here!=dest:
        _gate_signal(s,dest)
    if here==SHAFT and dest==DEEP and y<17 and x<9:
        wall=_wall(s,run,actor,world)
        if wall:
            return wall
    if here!=dest:
        exit_step=_cross(s,run,actor,world,dest)
        if exit_step:
            return exit_step
    marker=_marker(here,x,y,dest)
    _check(marker is not None,"缺少可用的房内目标")
    result=_walk(s,run,actor,dry,marker,minimum,reserve)
    result["toward"]=dest
    if result["stage"]=="survey":
        result["waters"]=[[v["Left"],v["Right"],v["Y"]] for v in s["waters"]["pools"]]
    return result


def review(s,m):
    """Use fresh m per route. Only m is changed. All motion is unexecuted text."""
    try:
        run=m.setdefault("plasmidia",{})
        if run.get("stop"):
            return _decision("stop",run["stop"])
        run["steps"]=run.get("steps",0)+1
        _check(run["steps"]<=100,"超过 100 次观测")
        return _review(s,m,run)
    except (ValueError,angler._Stop) as exc:
        reason=str(exc)
    except (AttributeError,ImportError,IndexError,KeyError,TypeError,OverflowError):
        reason="缺少必要快照、参数或离线 Pilot 模块"
    if isinstance(m,dict) and isinstance(m.get("plasmidia"),dict):
        m["plasmidia"]["stop"]=reason
    return _decision("stop",reason)


def plan(s,m):
    answer=review(s,m)
    return answer.get("command","STOP "+answer["reason"])


if __name__=="__main__":
    packet=json.load(sys.stdin)
    print(json.dumps(review(packet["snapshot"],packet.get("options",{})),
                     ensure_ascii=False,allow_nan=False))
