"""Summarise archived Pad CSVs only. No live session, game or client imports."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT.parent/"proof"/"live"
HEADER = "ms,key,x,y,vx,vy,hp,silk,flags".split(",")


def series(rows):
    """Stop each continuous swimming interval at the first non-S sample."""
    start = None
    for i in range(len(rows)+1):
        if i<len(rows) and "S" in rows[i]["flags"]:
            if start is None:
                start=i
            continue
        if start is None:
            continue
        first,last=rows[start],rows[i-1]
        sample=dict(start_ms=int(first["ms"]),last_ms=int(last["ms"]),samples=i-start,
                    left_open=start==0,right_open=i==len(rows),
                    hp_change=int(last["hp"])-int(first["hp"]))
        if i==len(rows):
            sample["outcome"]="end_in_water"
        else:
            sample["first_out"]=rows[i]["flags"]
            sample["first_out_key"]=rows[i]["key"]
            end=next((j for j in range(i,len(rows)) if set(rows[j]["flags"]) & set("SG!HB")
                      or int(rows[j]["hp"])<=0),len(rows))
            sample["outcome"]="end_in_air" if end==len(rows) else next(
                (desc for f,desc in (("H","hazard"),("!","hit"),("S","water"),("B","bind"),("G","ground"))
                 if f in rows[end]["flags"]),"zero_hp")
            k=next((j for j in range(i,end) if "2" in rows[j]["flags"]),end)
            sample["first_rise"]=round(max(float(v["y"]) for v in rows[i-1:k])-float(last["y"]),2)
            if sample["outcome"]=="ground":
                # Relative measurements only. No raw game objects or private paths.
                def point(row):
                    return [int(row["ms"])-int(last["ms"]),round(float(row["x"])-float(last["x"]),2),
                            round(float(row["y"])-float(last["y"]),2)]
                sample["contact"]=any("C" in v["flags"] for v in rows[i:end])
                sample["curve"]=[point(v) for v in rows[i-1:end:2]]+[point(rows[end])]
                sample["ground_ms"]=int(rows[end]["ms"])
                sample["transitions"]=[[int(rows[j]["ms"])-int(last["ms"]),rows[j]["key"]]
                                       for j in range(i,end) if j==i or rows[j-1]["key"]!=rows[j]["key"]]
        yield sample
        start=None


def collect(directory=ARCHIVE):
    traces=sorted(directory.glob("*.csv"))
    summary=Counter(files=len(traces))
    results={}
    velocity=defaultdict(lambda:defaultdict(Counter))
    outcomes=Counter()
    for file in traces:
        with file.open(encoding="utf-8-sig",newline="") as stream:
            reader=csv.DictReader(stream)
            if reader.fieldnames!=HEADER:
                summary["other_formats"]+=1
                continue
            rows=list(reader)
        summary["rows"]+=len(rows)
        segments=list(series(rows))
        if not segments:
            continue
        summary["swim_files"]+=1
        summary["intervals"]+=len(segments)
        results[file.name]=segments
        outcomes.update(v["outcome"] for v in segments)
        for v in rows:
            if "S" not in v["flags"]:
                continue
            summary["swim_rows"]+=1
            if v["key"] in ("l","r",""):
                velocity[file.name.split("-")[0]][v["key"] or "neutral"][v["vx"]]+=1
    return dict(summary=dict(summary),outcomes=dict(outcomes),
                velocity_histograms={scene:{key:dict(counts) for key,counts in data.items()}
                                     for scene,data in velocity.items()},
                intervals=results)


if __name__=="__main__":
    result=collect()
    if "--freeze" in sys.argv:
        (ROOT/"swimmer_reference.json").write_text(
            json.dumps(result,ensure_ascii=False,separators=(",",":"),sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="intervals"},ensure_ascii=False))
