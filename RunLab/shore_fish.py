"""Finite casting on a reviewed stretch of bank. Never selects bait or travels."""
import argparse
import json
from pathlib import Path
import re
import time
from Auto import runner as rt
from Auto.guard import StopInput
from deck_fish import FISH, gain, inventory

# Room, pool, x, y, facing, bait, targets, horizontal bounds, throw.
BANKS = {
    "grove": ("Shellwood_19","Shellwood High",45.,6.57,"l",0,(38,39,49),41.1,54.5,"mid"),
    "pens": ("Bay_06","Swamp Bilewater Pens Outer",53.55,10.91,"l",0,(53,),52.79,62.25,"short"),
    "shadow": ("Shadow_02","Swamp Bilewater Low",60.41,24.57,"l",0,(50,),58.,68.6,"short"),
    "kelp": ("Bay_Cave_01", "Bay Kelp Upper", 79.12, 31.60, "r", 0, (15,16,17,18), 66.,81., "mid"),
    "west": ("Bay_04","Swamp Bilewater Low",30.74,8.60,"l",0,(50,51,52,54),27.55,45.,"short"),
    "swamp": ("Bay_04", "Swamp Bilewater Low", 105.57,12.57,"l",0,(50,51,52,54),99.,124.,"mid"),
}
OBS = rt.sensors("bag waters fish read=HeroCorpseMoneyPool,LinecasterToolState")
DEX = json.loads((Path(__file__).resolve().parent/"Bay"/"reelbugs.json").read_text("utf-8-sig"))


def inspect(s, bank):
    scene,group,x0,y0,side,lure,targets,lo,hi,_ = BANKS[bank]
    state = s["state"]
    hp = re.search(r" hp(\d+)/\d+ silk(\d+) geo\d+ Hunter_v3 ok g([<>])",state["state"])
    if (state["scene"]!=scene or state["flags"]!="G" or state["autoPaused"] or not hp
            or int(hp[1])<5 or s["room"]["movement"]!="native"
            or s["progress"]["HeroCorpseMoneyPool"]!=0):
        raise StopInput("check current room, controls and health")
    x,y = map(float,state["xy"].split(","))
    if (not lo<=x<=hi or not abs(y-y0)<.48 or abs(x-x0)>10
            or s["waters"]["slot"]!="uf" or s["progress"]["LinecasterToolState"]!=lure):
        raise StopInput("verify bank, tool slot and bait")
    for enemy in s["near"]["samples"]:
        if enemy.get("risk") and enemy["layer"]!=2:
            a,b=map(float,enemy["xy"].split(","))
            if abs(a-x)<8 and abs(b-y)<6:
                raise StopInput("nearby threat")
    pools=[p for p in s["waters"]["pools"] if p["Group"]==group]
    if not pools:
        raise StopInput("target water is inactive")
    # Some rooms contain multiple patches in the same water group.
    water=min(pools,key=lambda p:max(0,p["Left"]-x0,x0-p["Right"]))
    bag=inventory(s["fish"]["fish"],DEX)
    return x,y,hp[3],int(hp[2]),bag,water


def recover(s,bank):
    x,y,_,_,_,_=inspect(s,bank)
    lo,hi=BANKS[bank][7:9]
    fish=[a for a in FISH.findall(s["fsms"]) if not a[2].startswith(("Junk","Picked Up"))]
    if not fish or len(fish)==1 and fish[0][2]=="Picked Up":
        return None
    if len(fish)!=1:
        raise StopInput("multiple possible catches")
    a,b=map(float,fish[0][:2])
    if not (lo<=a<=hi and abs(a-x)<8 and abs(b-y)<3):
        raise StopInput("fish left the safe bank")
    if abs(x-a)>1.08:
        return f"{min(998,int(122*abs(x-a)+85))}:~{a:.2f} 137:-"
    if "Reelbug Pickup/Hero Detector" not in s["shapes"] or not s["near"]["prompt"]:
        return "183:-"
    for row in s["shapes"].splitlines():
        m=re.fullmatch(r"Hero Detector\* ([-.\d]+),([-.\d]+) ([-.\d]+),([-.\d]+) (.+)",row)
        if not m or "Reelbug Pickup" in m[5] or m[5]=="Bellway Toll Machine/Music Control Bellway/Start Region" or re.fullmatch(
                r"(?:Hazard Respawn Trigger v2|CameraLockArea|Beastling Teleport Region|Swamp Zone)(?: \(\d+\))?",m[5]):
            continue
        l,b,r,t=map(float,m.groups()[:4])
        if l-.3<=x<=r+.3 and b-.6<=y<=t+1.6:
            raise StopInput("another hero interaction on the bank")
    return "78:u 1719:-"

def finish_line(scene,epoch,end):
    """Fallback for a real line when the loaded adapter still sees old junk."""
    until=min(end,time.monotonic()+42.)
    for _ in range(185):
        if time.monotonic()+.5>until:
            raise StopInput("line still active, inspect bobber")
        time.sleep(.076)
        with rt.request("scan status",expect=scene,epoch=epoch,deadline=until) as (rep,stamp):
            fs=rt.read("fsms.txt",since_ns=stamp)
            states=re.findall(r"^.*Linecaster Lure\(Clone\)\|Control\|(.+)",fs,re.M)
            state=rt.data("status",since_ns=stamp)
            if state["id"]!=rep.split()[0] or state["scene"]!=scene or state["autoPaused"]:
                raise StopInput("fishing view changed")
        if not states:
            return
        if len(states)!=1:
            raise StopInput("ambiguous lure")
        tag=states[0].strip()
        if tag in ("Catch","Reeling","Reel In","Unhook","Hook To Roar"):
            return
        empty=tag=="Depleted" and "|Tool Attacks|Caster Fishing" in fs
        if empty or (tag in ("Hooked","Attack") and
                     ("|Tool Attacks|Caster Hook" in fs or "|Tool Attacks|Caster Attack" in fs)):
            time.sleep(.035)
            rt.play("64:f 600:-" if empty else "51:f 97:-",expect=scene,epoch=epoch,deadline=end,
                    show=False,observed=state)
            if empty:
                return
    raise StopInput("check line manually")


def cast(bank,limit,seconds,stop_utc=None):
    if bank not in BANKS or type(limit) is not int or not 1<=limit<=12 or not 5<=seconds<=600:
        raise ValueError("select one bank, 1-12 casts, 5-600 seconds")
    scene,_,x0,y0,side,lure,targets,lo,hi,style=BANKS[bank]
    left=seconds if stop_utc is None else min(seconds,stop_utc-time.time())
    if left<5:
        raise StopInput("out of time")
    end=time.monotonic()+left
    epoch=rt.session_epoch()

    def sense(last=""):
        time.sleep(.16)
        s=rt.observe(OBS,last,epoch=epoch,deadline=end)
        for _ in range(6):
            q=s["state"]
            if " lock g" not in q["state"] or q["autoPaused"] or q["scene"]!=scene or "fish" not in s:
                break
            time.sleep(.35)
            s=rt.observe(OBS,last,epoch=epoch,deadline=end)
        return s,inspect(s,bank)

    def act(s,cmd):
        return rt.play(rt.validate("here="+scene+" "+cmd,scene),expect=scene,epoch=epoch,
                       deadline=end,observed=s["state"],show=False)

    s,ob=sense()
    for turn in range(limit):
        x,y,_,silk,bag,water=ob
        pending={i for i in targets if not any(bag[i])}
        if not pending or sum(v[0] for v in bag.values())>=99 or water["Abundance"]<2:
            break
        if silk<3 or time.monotonic()+60>end:
            break
        if "Linecaster Lure(Clone)|Control|" in s["fsms"] or recover(s,bank):
            raise StopInput("line or prior catch still present")
        start=x0+(.48 if side=="l" else -.48)
        s,ob=sense(act(s,f"1370:~{start:.2f} 135:- 62:{side} 202:-"))
        if (abs(ob[0]-x0)>.64 or ob[2]!=("<" if side=="l" else ">")
                or ob[4]!=bag or s["near"]["prompt"]):
            raise StopInput("wrong position or prompt")
        receipt=act(s,"trace 43000:?auto,"+style)
        if "landed-check" in receipt or "timeout" in receipt:
            finish_line(scene,epoch,end)
            time.sleep(1.25)
        s,ob=sense(receipt)
        for _ in range(12):
            if gain(bag,ob[4]) is not None:
                break
            move=recover(s,bank)
            if not move:
                break
            s,ob=sense(act(s,move))
        k=gain(bag,ob[4])
        if k is not None and not any(bag[k]):
            pending.discard(k)
        print(turn+1,"received",k,"new",bool(k and not any(bag[k])),
              "species",sum(any(v) for v in ob[4].values()),"net",sum(v[0] for v in ob[4].values()),
              "abundance",ob[5]["Abundance"],"missing",sorted(pending),flush=True)
        if k is None and not any(reason in receipt for reason in ("landed-check","pickup-")):
            break
    print("remaining",[i for i in targets if not any(ob[4][i])],rt.preview(s["state"]))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("bank",choices=sorted(BANKS))
    cli.add_argument("--limit",type=int,default=1)
    cli.add_argument("--seconds",type=int,default=120)
    cli.add_argument("--stop-utc",type=int)
    cli.add_argument("--play",action="store_true",required=True)
    args=cli.parse_args()
    try:
        cast(args.bank,args.limit,args.seconds,args.stop_utc)
    except (StopInput,RuntimeError,KeyError,ValueError,OSError) as exc:
        raise SystemExit("STOP "+str(exc))
