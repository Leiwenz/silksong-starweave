"""Execute one bounded in-game route. A local armed SilkPad 1.2.1+ is required.

Planners propose a finite set of normal buttons after each observation. No title
screen, load, install, external keyboard, profile or achievement controls live here.
"""
import argparse
import datetime
import importlib
import json
import math
from pathlib import Path
import re
import sys
import time

LAB=Path(__file__).resolve().parents[1]
for folder in [LAB,LAB/"Atlas"/"Pilot",LAB/"Routes"/"Guide",LAB/"Bay",LAB/"Journal",LAB/"Auto"]:
    sys.path.insert(0,str(folder))
from controller import ROOT, data, read, play, expand

SENSORS={"near","bag","fish","waters","map","switches","room","scan","journal","status"}
ALLOW={"reef","gamorga","campaign","angler","hunts","fort","mansion","chamber","tavern","mariner","returnship","reach"}
BADVIEWS=("ClearSave","Delete","SaveProfile","OptionsMenu","OptionsScreen","Remap","QuitTo","QuitGame","ExitTo")
def sensors(request):
    words=list(dict.fromkeys(["room","near","scan"]+request.split()))
    words=[w for w in words if w!="status"]
    if sum(w.startswith('read=') for w in words)>1:raise ValueError("combine read filters")
    for w in words:
        if w not in SENSORS and not re.fullmatch(r'read=[A-Za-z0-9_,]+|waters=[012]',w):
            raise ValueError("bad observation "+w)
    return words+["status"]

def in_play(q):
    scene=q["scene"]
    v=q["state"]
    if not scene or scene=="Menu_Title" or scene.startswith(('Pre_Menu','Menu_','End_Game')):
        return False
    if any(word in v for word in ('/SaveProfileScreen/','/ClearSaveButton',' dead')):return False
    if "PAUSED" in v or "/pause" in v:
        return bool(q.get("autoPaused") and re.search(r'/NewPauseMenuScreen/Container/Controls/(Continue|Options)Button$',v))
    return " PLAYING " in v

def read_state():
    for _ in range(8):
        try:return data()
        except (OSError,ValueError,TimeoutError):time.sleep(.025)
    raise RuntimeError("state unavailable")

def observe(words,previous):
    view=read_state()
    if not in_play(view):return dict(state=view,last=previous)
    play(" ".join(words),expect=view["scene"],show=False)
    q=data("status")
    s=dict(state=q,last=previous)
    if q["scene"]!=view["scene"]:raise RuntimeError("room changed mid-observation")
    for w in words:
        if w=="scan":
            for n in ["fsms","shapes"]:s[n]=read(n+".txt")
        elif w!="status":
            key="progress" if w.startswith("read=") else w.split("=")[0]
            s[key]=data(key)
    if s.get("room",{}).get("scene")!=q["scene"] or s.get("near",{}).get("scene")!=q["scene"]:
        raise RuntimeError("stale observation")
    if "map" in s and s["map"].get("room")!=q["scene"]:raise RuntimeError("stale geometry")
    return s

def validate(cmd,scene):
    line=expand(cmd)
    ms=0
    for w in line.split():
        if w=="here="+scene or w in ("trace","endtrace","normal"):continue
        if w in SENSORS or w.startswith("read="):sensors(w);continue
        if re.fullmatch(r"check=-?[\d.]+(?:,-?[\d.]+){3,5}",w):continue
        parts=w.split(":")
        if not 2<=len(parts)<=3 or not parts[0].isdigit() or not 0<int(parts[0])<=45000:
            raise ValueError("bad input step "+w)
        keys=parts[1]
        if not re.fullmatch(r'-|[lrudjacbsnfvzx]+|[*][lrudjcas]*|![a-z]*|[%][.\d]*|[~@][-.,\drcalv]+|[?][a-z,]+',keys):
            raise ValueError("not a gameplay action "+w)
        if len(parts)==3 and not re.fullmatch(r"[\w=<>. -]+",parts[2],re.ASCII):raise ValueError("bad condition")
        ms+=int(parts[0])
    if not 0<ms<=60000:raise ValueError("only finite movement segments up to 60s")
    return line

def preview(q):
    return q["state"].split(" _UIManager")[0][:124]

def run(name,memory,steps=25,seconds=420,record=True):
    if name not in ALLOW:raise ValueError("unregistered route")
    mode=importlib.import_module(name)
    words=sensors(mode.OBSERVE)
    last=""; started=time.monotonic()
    stamp=datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest=LAB/"proof"/"routes"/(stamp+"-"+name+".jsonl")
    if record:dest.parent.mkdir(exist_ok=True,parents=True)
    def emit(**fields):
        msg=json.dumps(fields,ensure_ascii=False,separators=(',',':'))
        if record:
            with dest.open("a",encoding="utf8") as f:f.write(msg+"\n")
        print(msg,flush=True)
    for i in range(steps):
        if time.monotonic()-started>=seconds:break
        q=read_state()
        if not q.get("connected") or not (ROOT/"session.on").is_file() or (ROOT/"disconnected.txt").is_file() and (ROOT/"disconnected.txt").stat().st_mtime>(ROOT/"session.on").stat().st_mtime:
            return "STOP 控制器未连接"
        if q.get("current") or q.get("remaining"):return "STOP 当前还有未结束的输入"
        if not in_play(q):
            if "LOADING" in q["state"] or "ENTERING" in q["state"] or "EXITING" in q["state"] or "CUTSCENE" in q["state"]:
                time.sleep(.36);continue
            if q['scene'].startswith('End_Game') and name=='campaign':return mode.plan(dict(state=q,last=last),memory)
            return "STOP 主菜单、手动暂停或角色失去控制"
        s=observe(words,last)
        if not in_play(s["state"]):return "STOP 观测时场景切换"
        scene=s["state"]["scene"]
        result=mode.plan(s,memory)
        if not isinstance(result,str) or not result.strip():return "STOP 无有效策略"
        emit(i=i,state=preview(s["state"]),action=result)
        if result=="DONE" or result.startswith("STOP"):return result
        line=validate(result,scene)
        now=read_state()
        if now["scene"]!=scene or not in_play(now):return "STOP 拒绝向不同房间或菜单发键"
        if not now.get("autoPaused") and not "PAUSED" in now["state"]:
            if math.dist(tuple(map(float,s["state"]["xy"].split(","))),tuple(map(float,now["xy"].split(","))))>2.5:
                emit(replan="position changed");continue
        try:last=play(line,expect=scene,show=False)
        except RuntimeError as error:
            last=str(error)
            if " route stopped " not in last and " safety " not in last:
                emit(error=last[:100]);return "STOP 游戏控制已中止"
        emit(i=i,observed=last.split(" _UIManager")[0][:145])
        time.sleep(.20)
        # The game needs to complete its own pause transition before another button.
        if read_state().get("autoPaused"):time.sleep(.69)
    return "STOP 已到本轮步数或用时上限"

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("name",choices=sorted(ALLOW))
    p.add_argument("--steps",type=int,default=25)
    p.add_argument("--seconds",type=int,default=420)
    p.add_argument("--options",default="{}")
    p.add_argument("--play",action="store_true",help="issue gameplay buttons to an already running armed session")
    args=p.parse_args()
    if not args.play:p.error("use --play to control the current session")
    answer=run(args.name,json.loads(args.options),args.steps,args.seconds)
    print(answer,flush=True)
    sys.exit(0 if answer=="DONE" else 2)
