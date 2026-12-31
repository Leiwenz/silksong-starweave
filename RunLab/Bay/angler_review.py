"""Review one archived cast from JSON on stdin. No controller, session or game APIs."""
from __future__ import annotations

import csv
import io
import json
import sys

import angler


def _trace(text):
    """Trace times are real milliseconds. Input sampling cannot prove a live bite."""
    rows = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if rows.fieldnames != "ms,key,x,y,vx,vy,hp,silk,flags".split(","):
        raise ValueError("轨迹表头与 SilkPad 不符")
    edges = {k:[] for k in "fau"}
    previous = ""
    first = last = None
    n = 0
    for row in rows:
        ms,hp,silk = (int(row[k]) for k in ("ms","hp","silk"))
        key = row["key"]
        if (None in row or not isinstance(key,str) or ms < 0 or hp < 0 or silk < 0
                or (last and ms < last[0])):
            raise ValueError("轨迹行不完整或时间倒退")
        last = ms,hp,silk
        if first is None:
            first = last
        for button in edges:
            if button in key and button not in previous:
                edges[button].append(ms)
        n += 1
        previous = key
    if first is None:
        raise ValueError("空轨迹不能复核按键")
    return {"samples":n, "span_ms":last[0]-first[0], "sampled_down_ms":edges,
            "hp_delta":last[1]-first[1], "silk_delta":last[2]-first[2]}


def review(record):
    """before/after are fish snapshots. observed is the *cast* result from runner."""
    before,known,given = angler._inventory({"fish":record["before"]})
    after,_,deposited = angler._inventory({"fish":record["after"]})
    result,item,dx,dy = angler._report(record["observed"])
    if not result:
        raise ValueError("缺少单竿回执，请取投线或接续收线那段的 observed")
    run = {}
    angler._snapshot(run,before,given,"","")
    d = run["pending"]
    d.update(result=result,item=item)
    confirmed = angler._net_change(d,after,deposited)
    status = "unconfirmed"
    if result == "boss-hooked":
        status = "boss-hooked"
    elif confirmed:
        status = "duplicate" if confirmed in known else "new"
    report = {"status":status, "result":result, "reported_item":item, "confirmed_item":confirmed}
    if result in {"pickup-left","pickup-right","pickup-near"}:
        report["reported_offset"] = [dx,dy]
    if "trace" in record:
        report["trace"] = _trace(record["trace"])
    return report


def main():
    try:
        report = review(json.load(sys.stdin))
    except (ValueError,KeyError,TypeError,AttributeError,csv.Error,angler._Stop) as exc:
        print(json.dumps({"status":"rejected","reason":str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps(report,ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
