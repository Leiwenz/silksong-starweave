"""Optional offline geometry audit. Reads only the project's static Atlas.

The local model excludes water surfaces from walking. Output has no keys,
coordinates are candidate observations, and no candidate is a gameplay result.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

if __package__:
    from . import plasmidia as p
else:
    import plasmidia as p

ATLAS=Path(__file__).resolve().parents[1]/"Atlas"
W,A,S,B,D=p.ROOMS
SECTIONS=(
    (W,(35,33.55),(59,38.56)),
    (W,(53,18.55),(59,38.56)),
    (A,(31,20.55),(188,5.55)),
    (S,(4,136.55),(60,62.55)),
    (S,(25,127.1),(60,62.55)),
    (B,(3,4.55),(99.25,41.563)),
    (B,(18,7.05),(99.25,41.563)),
    (B,(99.25,41.563),(19,7.05)),
    (S,(60,62.55),(28,11.8)),
    (S,(41,66.1),(28,11.8)),
    (S,(28,11.8),(6,12.55)),
    (D,(109,101.8),(46,12.565)),
    (D,(105,17.6),(46,12.565)),
)


def dry_world(scene):
    Field,_=p._pilot()
    world=Field.atlas(scene)
    for pool in p.fishroute.POOLS[scene]:
        for l,r,y in pool["bounds"]:
            world.add((l,y-.1,r,y+.05),"hazard",False,"water surface")
    world.platforms.clear()
    return world.finish()


def section(scene,start,target):
    world=dry_world(scene)
    from pilot import plan
    proposed=plan(world,start,target,("wall","double","dash","soar"),2,limit=32)
    moves=proposed["segments"]
    return dict(scene=scene,start=list(start),target=list(target),status=proposed["status"],
                steps=len(moves),end=moves[-1]["end"] if moves else list(start),
                via=[dict(action=row["action"],start=row["start"],end=row["end"])
                     for row in moves if row["action"]!="walk"])


def geometry():
    Field,_=p._pilot()
    deep=Field.atlas(D)
    obstacles=json.loads((ATLAS/"terrain"/(D+".json")).read_text(encoding="utf-8-sig"))["obstacles"]
    blockers=[dict(id=o["id"],shape=o["shape"],bounds=o["bounds"]) for o in obstacles
              if o["id"] in (940,955) and o["active"]]
    l,r,y=p.fishroute.POOLS[D][0]["bounds"][0]
    pool=dict(Left=l,Right=r,Y=y)
    x0,y0=46.,12.565
    ideal=[dict(range=name,landing_x=round(p.angler._arc(x0,y0,-1,y,vx,vy,None),2),
                apex_y=round(y0+vy*vy/120,3)) for name,vx,vy in p.angler._RANGES]
    floats=[]
    for scene in p.ROOMS:
        t=json.loads((ATLAS/"terrain"/(scene+".json")).read_text(encoding="utf-8-sig"))
        floats.extend(dict(scene=scene,id=o["id"],name=o["name"],bounds=o["bounds"])
                      for o in t["obstacles"] if o["active"] and p._WATCH.search(o["name"]))
    return dict(shaft=p.shaft_probe(deep),blockers=blockers,
                theoretical_only=dict(x=x0,y=y0,side=-1,ranges=ideal),
                safe_static_banks=p.banks(deep,pool,(x0,y0)),objects=floats)


if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    result=dict(scope="offline Atlas only",geometry=geometry(),sections=[section(*v) for v in SECTIONS])
    print(json.dumps(result,ensure_ascii=False,separators=(",",":"),allow_nan=False))
