"""复算第一幕的保守碰撞图。只读已有 Atlas 导出，--write 仅更新同目录候选摘要。"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path

if __package__:
    from . import steel_chapter_data as data
    from . import steel_chapter_links as links
else:
    import steel_chapter_data as data
    import steel_chapter_links as links

FILE = Path(__file__).with_name("steel_chapter_atlas.json")
g = data.g


def skills(n, point):
    # 拿到技能后的返程才允许加入它。章节策略仍以观察到的 player 字段为准。
    dash = n > 30 or (n == 30 and point >= 1)
    wall = n > 82 or (n == 82 and point >= 1)
    return ("dash",) * dash + ("wall",) * wall


def audit(n):
    scene = g.ROUTE[n]["scene"]
    world = links.Field.atlas(scene, True)
    memo = {}
    stops = data.targets(n)
    legs = [links.audit_leg(world, a, b, skills(n, i), memo)
            for i, (a, b) in enumerate(zip(stops, stops[1:]))]
    blocked = [i for i, leg in enumerate(legs, 1) if leg["status"] not in ("candidate", "extra")]
    return dict(step=n, scene=scene, entry=g.ROUTE[n-1]["gate"] if n > 1 else "start",
                exit=g.ROUTE[n]["exit"], to=g.ROUTE[n]["to"],
                passage=passage(world, n),
                clearance=(links.PILOT.parent / "clearance" / (scene + ".json")).is_file(),
                blocked=blocked, legs=legs)


def passage(world, n):
    point = data.endpoint(n)
    if not world.snap(*point):
        return "no-landing"
    return links.passage(world, data.door(n), point)


def summary(rooms):
    counts = Counter(leg["status"] for r in rooms for leg in r["legs"])
    return dict(visits=len(rooms), rooms=len({r["scene"] for r in rooms}),
                connected=sum(not r["blocked"] for r in rooms),
                connectedToGate=sum(not r["blocked"] and r["passage"] == "clear" for r in rooms),
                passage=dict(sorted(Counter(r["passage"] for r in rooms).items())),
                clearanceRooms=len({r["scene"] for r in rooms if r["clearance"]}),
                legs=sum(counts.values()), counts=dict(sorted(counts.items())))


def one_line(row):
    total = len(row["legs"])
    state = f"{total - len(row['blocked'])}/{total}"
    missing = ["%s→%s" % (leg["last"], leg["b"]) for leg in row["legs"]
               if leg["status"] not in ("candidate", "extra")]
    return f"{row['step']:03} {row['scene']} {state} " + " ".join(missing)


def verify(rows):
    """不依赖已存的通过标记，按当前几何逐边复算每条被声称连通的路径。"""
    stats = Counter()
    for room in rows:
        n = room["step"]
        world = links.Field.atlas(g.ROUTE[n]["scene"], True)
        pts = data.targets(n)
        if len(pts) != len(room["legs"])+1 or room["scene"] != world.name:
            raise ValueError(f"第 {n} 步房间或目标数不一致")
        if room["passage"] != passage(world, n):
            raise ValueError(f"第 {n} 步出口前碰撞结果改变")
        stats["clearExit"] += int(room["passage"] == "clear")
        stats["connectedToGate"] += int(not room["blocked"] and room["passage"] == "clear")
        for i, leg in enumerate(room["legs"]):
            def ensure(ok, reason):
                if not ok:
                    raise ValueError(f"第 {n} 步第 {i+1} 段 {reason}")
            ensure(leg["a"] == list(pts[i]) and leg["b"] == list(pts[i+1]), "坐标与路线定义不符")
            ensure(leg["skills"] == list(skills(n, i)), "尝试使用未获得的能力")
            good = leg["status"] in ("candidate", "extra")
            ensure((i+1 in room["blocked"]) != good, "连通状态矛盾")
            if not good:
                stats["pending"] += 1
                continue
            source = world.snap(*leg["a"])
            ensure(source is not None, "起点失去平台")
            special = list(leg.get("jumps", []))
            for point in leg["landings"]:
                target = world.snap(*point)
                ensure(target is not None, "落点没有支撑")
                if special and math.dist(special[0]["end"], point) < .01:
                    hint = special.pop(0)
                    kind, ticks = hint["kind"], hint["ticks"]
                    ensure(kind == "jump" and ticks in links.EXTRA or
                           kind == "dash" and ticks in links.DASH and "dash" in leg["skills"], "未知动作")
                    chosen = links.extra_jump(world, source, target, (ticks,), kind)
                    ensure(chosen and math.dist(chosen[0].start, hint["start"]) < .01, "缺少补跳")
                    move = chosen[0]
                    stats["extra"] += 1
                else:
                    move = next(links.arcs.candidates(world, source, target, leg["skills"], False), None)
                ensure(move and math.dist(move.end, point) < .01, "无法复现轨迹")
                if move.probes:
                    ensure(not links.arcs.hits(move.probes, world.objects), "整条扫掠轨迹碰撞")
                stats["arcs"] += 1
                source = target
            ensure(not special, "记录中的补跳未使用")
            ensure(source == world.snap(*leg["b"]), "末台和目标不匹配")
            stats["linked"] += 1
        stats["visits"] += 1
    return dict(stats)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, nargs="+", choices=range(1, data.LAST+1))
    parser.add_argument("--write", action="store_true", help="完整复算并更新派生摘要")
    parser.add_argument("--verify", action="store_true", help="依据本地 Atlas 逐跳校验候选")
    args = parser.parse_args()
    if args.verify:
        if args.steps or args.write:
            parser.error("--verify 单独使用")
        rows = json.loads(FILE.read_text(encoding="utf-8"))["visits"]
        if len(rows) != data.LAST or any(r["step"] != i for i, r in enumerate(rows, 1)):
            parser.error("候选步骤不完整")
        print(json.dumps(verify(rows), ensure_ascii=False))
        return
    if args.write and args.steps:
        parser.error("局部复查不可覆盖全表")
    rooms = []
    for n in args.steps or range(1, data.LAST+1):
        row = audit(n)
        rooms.append(row)
        print(one_line(row), flush=True)
    stats = summary(rooms)
    print(json.dumps(stats, ensure_ascii=False))
    if args.write:
        payload = dict(schema=1, basis="Atlas normal-world / static only", summary=stats, visits=rooms)
        FILE.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                        + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
