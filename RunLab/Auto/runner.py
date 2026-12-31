"""Execute one bounded in-game route. A local armed SilkPad 1.2.1+ is required.

Planners propose a finite set of normal buttons after each observation. No title
screen, load, install, external keyboard, profile or achievement controls live here.
"""
import argparse
import datetime
import importlib
import json
from pathlib import Path
import re
import sys
import time

LAB=Path(__file__).resolve().parents[1]
# Guide owns the campaign module called "guide"; Bay/guide.py builds offline tables.
for folder in [LAB,LAB/"Atlas"/"Pilot",LAB/"Bay",LAB/"Routes"/"Guide",LAB/"Journal",LAB/"Auto"]:
    sys.path.insert(0,str(folder))
from controller import data, read, play, expand, request, session_epoch
from Auto.guard import StopInput, check_plan

SENSORS={"near","bag","fish","waters","map","switches","room","scan","journal","status"}
ALLOW={"reef","gamorga","campaign","angler","hunts","fort","reach",
       "armada","armada_live","assault","deepcave","fort01","fort02plan","fort06","fort_return","hunter_bench",
       "manor","migo","sea_trial","seafarer","ship","treasure","voyage","farm","harbor_route",
       "inland_route","plasmidia","swimmer","steel_start","steel_chapter"}
def sensors(request):
    words=list(dict.fromkeys(["room","near","scan"]+request.split()))
    words=[w for w in words if w!="status"]
    if sum(w.startswith('read=') for w in words)>1:raise ValueError("combine read filters")
    for w in words:
        if w not in SENSORS and not re.fullmatch(r'read=[A-Za-z0-9_,]+|waters=[012]',w):
            raise ValueError("bad observation "+w)
    return words+["status"]

def in_play(q):
    try:check_plan(q,q)
    except StopInput:return False
    return True

def read_state():
    for _ in range(8):
        try:return data()
        except (OSError,ValueError,TimeoutError):time.sleep(.025)
    raise RuntimeError("state unavailable")

def settle(view,q,deadline=None):
    """Periodic state can still be the last frame before the sensor batch."""
    until=time.monotonic()+.75
    if deadline is not None:until=min(until,deadline)
    while True:
        now=read_state()
        if now.get("frame",-1)>=q["frame"]:
            check_plan(q,now)
            return
        if now.get("id")==view["id"]:
            check_plan(view,now)
        elif now.get("id")==q["id"]:
            check_plan(now,q)
        else:
            raise StopInput("another request while waiting for observation")
        if time.monotonic()>=until:raise StopInput("no periodic state for observation")
        time.sleep(.012)

def observe(words,previous,*,epoch=None,deadline=None):
    view=read_state()
    if not in_play(view):return dict(state=view,last=previous)
    with request(" ".join(words),expect=view["scene"],epoch=epoch,deadline=deadline) as (reply,stamp):
        q=data("status",since_ns=stamp)
        if q.get("id")!=reply.split()[0] or q.get("scene")!=view["scene"]:
            raise StopInput("observation id or room changed")
        check_plan(q,q)
        s=dict(state=q,last=previous)
        for w in words:
            if w=="scan":
                for n in ["fsms","shapes"]:s[n]=read(n+".txt",since_ns=stamp)
            elif w!="status":
                key="progress" if w.startswith("read=") else w.split("=")[0]
                s[key]=data(key,since_ns=stamp)
        for key in ("room","near","waters","switches"):
            if key in s and s[key].get("scene")!=q["scene"]:
                raise StopInput("stale observation "+key)
        if "map" in s and s["map"].get("room")!=q["scene"]:raise StopInput("stale geometry")
        if re.search(r"Inventory\|Inventory Control\|(?!Closed(?:\r?$))",s.get("fsms",""),re.M):
            raise StopInput("inventory in use")
        settle(view,q,deadline)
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
    try:
        return _run(name,memory,steps,seconds,record)
    except (OSError,RuntimeError,ValueError) as error:
        return "STOP "+str(error).split(" _UIManager")[0][:160]

def _run(name,memory,steps,seconds,record):
    if name not in ALLOW:raise ValueError("unregistered route")
    if type(steps) is not int or not 1<=steps<=500 or type(seconds) is not int or not 1<=seconds<=3600:
        raise ValueError("need bounded route steps and duration")
    if not isinstance(memory,dict):raise ValueError("expected a route options object")
    deadline=time.monotonic()+seconds
    epoch=session_epoch()
    mode=importlib.import_module(name)
    words=sensors(mode.OBSERVE)
    last=""
    stamp=datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest=LAB/"proof"/"routes"/(stamp+"-"+name+".jsonl")
    if record:dest.parent.mkdir(exist_ok=True,parents=True)
    def emit(**fields):
        msg=json.dumps(fields,ensure_ascii=False,separators=(',',':'))
        if record:
            with dest.open("a",encoding="utf8") as f:f.write(msg+"\n")
        print(msg,flush=True)
    for i in range(steps):
        if time.monotonic()>=deadline:break
        session_epoch(epoch)
        q=read_state()
        if q.get("connected") is not True:return "STOP 控制器未连接"
        if q.get("current") or q.get("remaining") or q.get("key"):return "STOP 当前还有未结束的输入"
        if not in_play(q):
            if re.match(r"^\S+ (LOADING|ENTERING|EXITING|CUTSCENE) ",q.get("state","")):
                time.sleep(min(.36,max(0,deadline-time.monotonic())));continue
            if q.get("scene","").startswith('End_Game') and name=='campaign':return mode.plan(dict(state=q,last=last),memory)
            return "STOP 主菜单、手动暂停或角色失去控制"
        s=observe(words,last,epoch=epoch,deadline=deadline)
        if not in_play(s["state"]):return "STOP 观测时场景切换"
        scene=s["state"]["scene"]
        result=mode.plan(s,memory)
        if not isinstance(result,str) or not result.strip():return "STOP 无有效策略"
        emit(i=i,state=preview(s["state"]),action=result)
        if result=="DONE" or result.startswith("STOP"):return result
        line=validate(result,scene)
        try:last=play(line,expect=scene,show=False,observed=s["state"],epoch=epoch,deadline=deadline)
        except (OSError,RuntimeError,ValueError) as error:
            emit(error=str(error)[:100])
            raise
        emit(i=i,observed=last.split(" _UIManager")[0][:145])
        # The pad decides on an idle danger pause after .28 s. A second
        # sensor batch at .20 s can collide with its pending pause key.
        time.sleep(min(.51,max(0,deadline-time.monotonic())))
        # The game needs to complete its own pause transition before another button.
        if read_state().get("autoPaused"):time.sleep(min(.69,max(0,deadline-time.monotonic())))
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
