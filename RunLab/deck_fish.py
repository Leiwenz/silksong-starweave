"""A few ordinary casts from a verified submersible deck, without selecting any menu."""
import argparse
import json
import re
import time
from pathlib import Path
from Auto import runner as rt
from Auto.guard import StopInput

# Rear deck anchors observed with the submersible at port. Distances in game units.
PORTS = {
    "Bay_Mansion": (301.15, "Bay Mansion", (3, 4, 7)),
    "Bay_Island_Twins": (133.14, "Bay Twins", (1, 2)),
    "Bay_Island_Clam": (279.48, "Bay Clam", (5, 6, 11)),
    "Bay_Island_Test": (240.5, "Bay Reef Left", (8, 9, 10)),
}
OBS = rt.sensors("bag waters fish read=HeroCorpseMoneyPool,LinecasterToolState")
FISH = re.compile(r"^([\d.]+),([\d.]+) Reelbug Enemy\(Clone\)\|Control\|([^\r\n]+)", re.M)


def inventory(objects, dex):
    if len(objects)!=60 or len({item["name"] for item in objects})!=60:
        raise StopInput("incomplete species list")
    if any(type(obj["given"]) is not bool or type(obj["bag"]) is not int
           or not 0<=obj["bag"]<=99 for obj in objects):
        raise StopInput("unclear catch counts")
    return {dex[obj["name"]]["id"]: (obj["bag"],obj["given"]) for obj in objects}


def gain(old, new):
    if old.keys()!=new.keys() or any(new[i][1]!=old[i][1] for i in old):
        raise StopInput("species list or delivery changed")
    added=[i for i in new if new[i][0]!=old[i][0]]
    if not added:
        return None
    if len(added)!=1 or new[added[0]][0]!=old[added[0]][0]+1:
        raise StopInput("unexpected inventory change")
    return added[0]


def ready(s,room):
    q=s["state"]
    anchor,group,_=PORTS[room]
    hp=re.search(r" hp(\d+)/\d+ silk(\d+) geo\d+ Hunter_v3 ok g([<>])",q["state"])
    if (not hp or q["autoPaused"] or q["scene"]!=room or q["flags"]!="G"
            or int(hp[1])<5 or int(hp[2])<2):
        raise StopInput("need an idle healthy Hunter on deck")
    x,y=map(float,q["xy"].split(","))
    if (not anchor-1.3<x<anchor+8.7 or not 8.85<y<11.3
            or "submersible_outer|Control|" not in s["fsms"]
            or s["room"]["movement"]!="native" or s["progress"]["HeroCorpseMoneyPool"]!=0
            or any(i.get("risk") and i["layer"]!=2 for i in s["near"]["samples"])):
        raise StopInput("unsafe or unexpected deck")
    if (s["waters"]["slot"]!="uf" or s["progress"]["LinecasterToolState"]!=0
            or not any(i["Group"]==group and i["Abundance"]>0 for i in s["waters"]["pools"])):
        raise StopInput("verify tool, bait and active pool")
    return x,y,int(hp[2]),hp[3]


def approach(s,room):
    x,y,_,_=ready(s,room)
    anchor=PORTS[room][0]
    finds=FISH.findall(s["fsms"])
    if not finds or len(finds)==1 and finds[0][2]=="Picked Up":
        return None
    if len(finds)!=1:
        raise StopInput("multiple landed catches")
    a,b=map(float,finds[0][:2])
    if not (anchor-1<a<anchor+8.4 and abs(x-a)<8 and abs(y-b)<3):
        raise StopInput("catch outside deck")
    if abs(x-a)<1.13:
        if "Reelbug Pickup/Hero Detector" not in s["shapes"]:
            return "112:-"
        return "78:u 1719:-"
    return f"{min(830,int(122*abs(x-a)+60))}:~{a:.2f} 124:-"

def fish(room, limit, seconds, *, stop_utc=None):
    if room not in PORTS or type(limit) is not int or not 1<=limit<=12 or not 5<=seconds<=600:
        raise ValueError("one known port, 1 to 12 casts, 5 to 600 seconds")
    anchor,_,targets=PORTS[room]
    dex=json.loads((Path(__file__).resolve().parent/"Bay"/"reelbugs.json").read_text("utf-8-sig"))
    epoch=rt.session_epoch()
    left=seconds if stop_utc is None else min(seconds,stop_utc-time.time())
    if left<5:
        raise StopInput("out of time")
    end=time.monotonic()+left
    def sense(last=""):
        time.sleep(.16)
        s=rt.observe(OBS,last,epoch=epoch,deadline=end)
        # The native catch notification can hold control after the count
        # changes. Observe without pressing through it, then check again.
        for _ in range(6):
            q=s["state"]
            if (not last or " lock g" not in q["state"] or q["autoPaused"] or q["scene"]!=room
                    or q["flags"]!="G" or "fish" not in s):
                break
            time.sleep(.37)
            s=rt.observe(OBS,last,epoch=epoch,deadline=end)
        ready(s,room)
        return s,inventory(s["fish"]["fish"],dex)
    def step(s,line):
        text=rt.validate("here="+room+" "+line,room)
        reply=rt.play(text,expect=room,epoch=epoch,deadline=end,observed=s["state"],show=False)
        return sense(reply)
    s,bag=sense()
    for turn in range(limit):
        pending={i for i in targets if not any(bag[i])}
        if not pending or sum(v[0] for v in bag.values())>=99:
            break
        if ready(s,room)[2]<3 or end-time.monotonic()<59:
            break
        if any(state!="Picked Up" for _,_,state in FISH.findall(s["fsms"])):
            raise StopInput("another catch remains")
        s,check=step(s,f"1370:~{anchor+.48:.2f} 129:- 62:l 202:-")
        x,_,_,face=ready(s,room)
        if check!=bag or abs(x-anchor)>.78 or face!="<" or s["near"]["prompt"]:
            raise StopInput("check cast position, direction or prompt")
        s,now=step(s,"trace 43000:?auto,mid")
        result=s["last"].split(" "+room+" ")[0].split(maxsplit=1)[-1]
        for _ in range(12):
            if gain(bag,now) is not None:
                break
            action=approach(s,room)
            if action is None:
                break
            s,now=step(s,action)
        k=gain(bag,now)
        print(turn+1,result,"received",k,"new",bool(k and not any(bag[k])),
              "species",sum(any(v) for v in now.values()),"net",sum(v[0] for v in now.values()),flush=True)
        bag=now
        if k is None and not result.startswith(("landed-check","pickup-")):
            break
    remaining=[i for i in targets if not any(bag[i])]
    print("remaining",remaining,rt.preview(s["state"]))
    return remaining


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("room",choices=list(PORTS))
    cli.add_argument("--limit",type=int,default=1)
    cli.add_argument("--seconds",type=int,default=120)
    cli.add_argument("--stop-utc",type=int)
    cli.add_argument("--play",action="store_true",required=True)
    args=cli.parse_args()
    try:
        fish(args.room,args.limit,args.seconds,stop_utc=args.stop_utc)
    except (StopInput,RuntimeError,KeyError,ValueError,OSError) as exc:
        raise SystemExit("STOP "+str(exc))
