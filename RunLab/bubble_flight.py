"""Measure the bubble column in an observed cave before one normal input sequence."""
import sys, math, shutil, re, time
from pathlib import Path
import controller as c
from Auto.runner import validate

ROUTES={
    "Bay_Cave_02": (95.4, 11.45, "4540:%27.72 663:r 361:rc 121:r 412:rj 170:r 368:rs 426:rj 74:r 427:rj 424:rc 98:r 441:rs 1600:r:x>156 650:-:land"),
    "Bay_Cave_11": (46.94, 12.63, "4370:%27.53 687:l 375:ls 432:lj 61:l 426:lj 165:l 750:~27.05 870:-:land 106:-"),
}

def preflight(title,line,x,y,flight,room,at):
    if room not in ROUTES or not re.fullmatch(r"cave(02|11)-flight-[a-zA-Z0-9_-]{1,32}",title):
        raise ValueError("unknown room or trace label")
    if not title.startswith("cave"+room[-2:]+"-flight-") or line!=ROUTES[room][2]:
        raise ValueError("unreviewed flight")
    if (not all(math.isfinite(i) for i in (x,y,flight,at))
            or abs(at-ROUTES[room][0])>.15 or not (15<=y<=45 and 1<flight<9)
            or not (118<x<130 if room=="Bay_Cave_02" else 27<x<45)):
        raise ValueError("invalid timing sample")
    return validate(line,room)

def rise(title,line,x,y,flight,room="Bay_Cave_02",at=95.4):
    line=preflight(title,line,x,y,flight,room,at)
    epoch=c.session_epoch()
    with c.request("room near scan status",expect=room,epoch=epoch) as (rep,stamp):
        q=c.data("status",since_ns=stamp)
        px,py=map(float,q["xy"].split(','))
        if (q["id"]!=rep.split()[0] or q['autoPaused'] or " ok g" not in q["state"]
                or "Hunter_v3" not in q["state"] or not abs(px-at)<.35
                or not abs(py-ROUTES[room][1])<.3 or q["scene"]!=room):
            raise RuntimeError("wrong launch state")
        obs=c.read("shapes.txt",since_ns=stamp)
        samples=[]
        for row in obs.splitlines():
            if "Interactive Object* " not in row or "bay_bubble_plant_bubble(Clone)" not in row:continue
            a,b=row.split()[2:4]
            u,v=[(float(i)+float(j))/2 for i,j in zip(a.split(','),b.split(','))]
            if abs(u-x)<3.0 and v>15:samples.append((u,v))
        if not samples:raise RuntimeError("bubble column unavailable")
        u,v=min(samples,key=lambda p:abs(p[1]-21))
        # Timed in real seconds using unfocused rendered frames. One finite idle step.
        delay=((y-v-2.13*(flight+.16))%10)/2.13
        d=round(delay*1000)
        print(q["xy"],samples,"delay",d)
        extra=(str(d)+":- ") if d>10 else ""
    time.sleep(.13)
    with c.request("trace "+extra+line+" room near scan read=HeroCorpse,respawn status",
                   expect=room,epoch=epoch,observed=q) as (reply,stamp):
        print(reply.split(" _UIManager")[0])
        target=Path(__file__).resolve().parent/'proof'/'live'
        target.mkdir(parents=True,exist_ok=True)
        for name in ['trace.csv','room.json','near.json','fsms.txt','shapes.txt','progress.json']:
            shutil.copyfile(c.ROOT/name,target/(title+('.csv' if name=="trace.csv" else "-"+name)))
if __name__=="__main__":
    if len(sys.argv)==8:
        rise(sys.argv[1],sys.argv[2],*map(float,sys.argv[3:6]),sys.argv[6],float(sys.argv[7]))
    else:
        rise(sys.argv[1],sys.argv[2],*map(float,sys.argv[3:6]))
