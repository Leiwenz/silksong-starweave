"""逐段回放实际导航器。每次仅以预测落点合成下一帧，不访问设备、会话或存档。"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path

if __package__:
    from . import steel_chapter as chapter, steel_chapter_links as links
else:
    import steel_chapter as chapter
    import steel_chapter_links as links

OUT = Path(__file__).with_suffix(".json")


def pad_rectangles(world):
    """从已有 Atlas 离线矩形构造 Geometry。额外落脚点必须再通过原始台面校验。"""
    items = []
    for x, y, u, v, kind, name in world.objects:
        offset = links.HAZARD_PAD if kind == "hazard" else 0
        items.append(dict(name=name, layer="Transition Gates" if kind == "gate" else "Terrain",
                          bounds=[x+offset, y+offset, u-offset, v-offset],
                          hazard=kind == "hazard", trigger=kind == "gate", oneway=kind == "oneway",
                          surface=(x, u) in world.tops.get(round(v, 3), ())))
    for x, y, u, v in world.no_mantle:
        items.append(dict(name="no_clamber", layer="Hero Detector", bounds=[x, y, u, v], trigger=True))
    for x, y, u, v in world.forbid:
        items.append(dict(name="non slider", layer="Hero Detector", bounds=[x, y, u, v], trigger=True))
    check = links.Field.snapshot(dict(room=world.name, rows=items))
    if [p.span() for p in check.platforms] != [p.span() for p in world.platforms]:
        raise ValueError(f"{world.name} 投影后的可站区间改变")
    return items


def frame(world, rows, point, skills, i):
    scene = world.name
    xy = ",".join(str(round(x, 3)) for x in point)
    text = f"{scene} PLAYING {xy} hp5/5 silk9 geo0 Hunter ok g>"
    player = dict(hasDash="dash" in skills, hasWalljump="wall" in skills, hasDoubleJump=False)
    return dict(state=dict(scene=scene, xy=xy, flags="G", velocity="0,0", state=text, frame=i,
                           time=str(i), connected=True, remaining=0, current="", autoPaused=False),
                room=dict(scene=scene, state=text, player=player, foes=[], enabledStates=["onGround"], timer=i),
                near=dict(scene=scene, here=xy, status=text, prompt=False, samples=[], active=[]),
                map=dict(room=scene, rows=rows))


def replay(n, index, leg, world, rows):
    """实际调用 Chapter.go 和 Navigator。只检查当前地形段，不凭借过门或剧情状态向后推断。"""
    m = dict(checkedStep=n)
    point = leg["a"]
    result = dict(step=n, leg=index, segments=0, status="stop")

    def stop(reason):
        result.update(at=[round(v, 3) for v in point], reason=reason)
        return result

    for i in range(1, 91):
        s = frame(world, rows, point, leg["skills"], i)
        try:
            actor = chapter.Chapter(s, m, chapter.g.Snapshot(s["room"]))
            cmd = actor.go("离线地形复核", leg["b"], .65)
        except chapter.c.Stop as exc:
            return stop(str(exc))
        if not cmd:
            if world.snap(*point) != world.snap(*leg["b"]):
                return stop("目标附近但支撑不同")
            result["status"] = "reached"
            return result
        if not cmd.startswith(f"here={world.name} check="):
            return stop("没有可核对的动作")
        duration = sum(int(tok.split(":")[0]) for tok in cmd.split() if ":" in tok)
        if not 0 < duration <= 6000:
            return stop("输入时间异常")
        if m.get("phase", "").startswith("复核现场后"):
            end = m["target"]
            result["extra"] = result.get("extra", 0) + 1
        else:
            pending = m["nav"].get("pilot_nav", {}).get("pending")
            if not pending:
                pending = actor.v.get("align", {}).get("pilot_nav", {}).get("pending")
            if not pending or pending.get("stamp", [None])[0] != str(i):
                return stop("没有本轮预测落点")
            end = pending["end"]
        if not world.snap(*end, max_dx=.18, max_dy=.25):
            return stop("预测落点在原始 Atlas 中缺乏支撑")
        if math.dist(point, end) < .005:
            return stop("没有前进")
        result["segments"] += 1
        point = end
    return stop("超过单段 90 次观测")


def batch(steps):
    for n in steps:
        room = chapter.REVIEW[n]
        if len(room["blocked"]) == len(room["legs"]):
            continue
        world = links.Field.atlas(room["scene"], True)
        rows = pad_rectangles(world)
        for i, leg in enumerate(room["legs"], 1):
            if leg["status"] in ("candidate", "extra"):
                yield replay(n, i, leg, world, rows)


def wall_sample():
    # 此段由独立的动态模型复核，绝不合并进 Pilot 静态候选计数。
    n, index = 105, 6
    leg = chapter.REVIEW[n]["legs"][index-1]
    world = links.Field.atlas(chapter.g.ROUTE[n]["scene"], True)
    return replay(n, index, leg, world, pad_rectangles(world))


def summary(cases):
    counts = Counter(r["status"] for r in cases)
    reached = {(r["step"], r["leg"]) for r in cases if r["status"] == "reached"}
    visits = [n for n, room in chapter.REVIEW.items() if all(
        (n, i) in reached for i in range(1, len(room["legs"])+1))]
    clear = [n for n in visits if chapter.REVIEW[n]["passage"] == "clear"]
    return dict(linked=len(cases), reached=counts["reached"], stopped=counts["stop"],
                visits=len(visits), clear=len(clear), segments=sum(r["segments"] for r in cases),
                extra=sum(r.get("extra", 0) for r in cases))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", type=int, nargs="+", choices=range(1, 109), metavar="1..108")
    parser.add_argument("--write", action="store_true", help="将完整回放摘要写入同名 JSON")
    args = parser.parse_args()
    if args.steps and args.write:
        parser.error("不使用局部回放覆盖完整记录")
    if len(chapter.REVIEW) != 108:
        parser.error("请先完成地形复核")
    cases = []
    for row in batch(args.steps or range(1, 109)):
        cases.append(row)
        if row["status"] != "reached":
            print(row, flush=True)
    stats = summary(cases)
    print(json.dumps(stats, ensure_ascii=False))
    wall = None
    if not args.steps or 105 in args.steps:
        wall = wall_sample()
        print(json.dumps(dict(wallSample=wall), ensure_ascii=False))
    if args.write:
        payload = dict(schema=1, basis="Navigator / projected positions only", summary=stats, cases=cases, wallSample=wall)
        OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                       + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
