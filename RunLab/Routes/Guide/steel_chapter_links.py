"""用 Pilot 既有物理模型补搜普通跳与空冲的起跳时长。只处理离线地形和提供的快照。"""
from __future__ import annotations

import heapq
import itertools
import math
from pathlib import Path
import sys

PILOT = Path(__file__).resolve().parents[2] / "Atlas" / "Pilot"
sys.path.insert(0, str(PILOT))
try:
    import arcs
    import navigator as nav
    from field import Field, HAZARD_PAD
    from pilot import compile_move, plan as baseline
finally:
    sys.path.pop(0)

# 原 Pilot 普通跳已经试过 4、7、10、14、17、24、36 个物理步。
EXTRA = (5, 3, 6, 8, 9, 11, 12, 13, 15, 16, 18, 19, 20, 21, 22, 23)
DASH = (10, 14, 19, 22, 24, 7, 12)


def extra_jump(world, src, dst, holds=EXTRA, kind="jump"):
    if not -15 <= dst.z - src.z <= 5.49 or arcs.gap(src, dst) > (18 if kind == "dash" else 10):
        return None
    for p, q in arcs.subplatforms(src, dst):
        for hold in holds:
            move = arcs.flight(world, p, q, kind, hold)
            if move is None or move.margin < .20:
                continue
            packet = compile_move(world, move, src, dst)
            if min(packet["offsetTolerance"] or (0,)) < .10:
                continue
            return move, hold
    return None


def alternative(world, pos, goal, skills, memo, limit=110):
    """离线补搜以实际支撑台为节点。仅返回完整连通的路径，禁止输出未完成的半条跳跃链。"""
    source = world.snap(*pos)
    target = world.snap(*goal)
    if not source or not target or source == target:
        return None
    sequence = itertools.count()
    pending = [(0, next(sequence), 0, source, pos[0], ())]
    done = set()
    while pending and len(done) < limit:
        _, _, cost, p, here, chain = heapq.heappop(pending)
        if p in done:
            continue
        if p == target:
            return chain
        done.add(p)
        for q in world.platforms:
            if q in done or arcs.gap(p, q) > 21 or abs(q.z - p.z) > 32:
                continue
            key = (p, q, tuple(skills))
            if key not in memo:
                edge = next(arcs.candidates(world, p, q, skills, False), None)
                memo[key] = (edge, 0) if edge else extra_jump(world, p, q)
                if not memo[key] and "dash" in skills and arcs.gap(p, q) >= 4:
                    memo[key] = extra_jump(world, p, q, DASH, "dash")
            if not memo[key]:
                continue
            move, hold = memo[key]
            value = cost + abs(here - move.start[0]) / arcs.SPEED + move.score() + (1 if hold else 0)
            h = math.hypot(q.limit(goal[0]) - goal[0], q.y - goal[1]) / 16
            heapq.heappush(pending, (value+h, next(sequence), value, q, move.end[0],
                                    chain + ((p, q, move, hold),)))
    return None


def audit_leg(world, pos, goal, skills=(), memo=None):
    """返回可复查的起止点和候选落脚序列，不把最接近的点冒充到达。"""
    result = baseline(world, pos, goal, skills=skills)
    ready = result["status"] == "candidate"
    steps = result["segments"]
    row = dict(a=list(pos), b=list(goal), skills=list(skills), status=result["status"],
               landings=[x["end"] for x in steps if x["action"] not in ("walk", "sprint")])
    if ready:
        return row
    row["last"] = steps[-1]["end"] if steps else list(pos)
    if not world.snap(*goal):
        row["status"] = "no-target"
        return row
    chain = alternative(world, pos, goal, skills, {} if memo is None else memo)
    if not chain:
        return row
    hints = []
    for p, q, move, hold in chain:
        if not hold:
            continue
        proposal = compile_move(world, move, p, q)
        hints.append(dict(start=proposal["start"], end=proposal["end"], ticks=hold, kind=move.kind,
                          tolerance=proposal["offsetTolerance"]))
    row.update(status="extra", landings=[[round(x, 3) for x in move.end] for _, _, move, _ in chain],
               jumps=hints)
    return row


def reconsider(snapshot, hints, goal, skills):
    """重算本台到相邻台的单次跳跃。原地图的按键、站位和许可不能直接复用。"""
    observed = nav.observe(snapshot, skills)
    if not observed.grounded or observed.locked or observed.hp < 4:
        return None
    foes = nav.threats(observed)
    if any(min(t.distance(observed.pos), t.distance(observed.pos, .5)) < 14 for t in foes):
        return None
    if observed.near.get("prompt") or abs(observed.velocity[1]) > .35:
        return None
    world = nav.scene_field(observed, foes)
    src = world.snap(*observed.pos, max_dx=.15, max_dy=.25)
    if not src:
        return None
    for hint in hints:
        kind = hint["kind"]
        if kind not in ("jump", "dash") or kind == "dash" and "dash" not in observed.skills:
            continue
        if hint["ticks"] not in (EXTRA if kind == "jump" else DASH) or src != world.snap(*hint["start"]):
            continue
        if math.dist(observed.pos, hint["start"]) > 8:
            continue
        target = world.snap(*hint["end"], max_dx=.18, max_dy=.26)
        if not target or src == target:
            continue
        found = extra_jump(world, src, target, (hint["ticks"],), kind)
        if not found:
            continue
        step = compile_move(world, found[0], src, target)
        if math.dist(step["start"], hint["start"]) > .45 or math.dist(step["end"], hint["end"]) > .55:
            continue
        # 仅允许往下一处同段目标方向前进，不能借局部替代跳越过未处理的目标。
        if math.dist(step["end"], goal) >= math.dist(step["start"], goal):
            continue
        l, r = (min(.18, x) for x in step["offsetTolerance"])
        x, y = step["start"]
        if not x-l <= observed.pos[0] <= x+r:
            return dict(align=(x, y))
        # 最新地面探测还能否证实原地有支撑？
        floor = observed.near.get("floor")
        if isinstance(floor, list) and len(floor) == 33 and (
                floor[16] is None or abs(float(floor[16]) - 1.873) > .36):
            continue
        guard = nav.check(x, y, observed.hp, True, l, r, .26)
        return dict(keys=" ".join(["here="+observed.scene, guard, *step["keys"].split()[1:]]),
                    end=step["end"])
    return None


def passage(world, gate, here, *, drop_through=False):
    """核对触发框前的末段扫掠。本函数不模拟跨场景行为，交互门另查原生提示。"""
    if gate["door"]:
        return "prompt"
    name = gate["name"]
    x, y = here
    bounds = [b for key, b in world.gates if key == name]
    if len(bounds) > 1:
        return "ambiguous"
    box = bounds[0] if bounds else gate.get("box")
    if not box:
        return "unknown"
    l, b, r, t = box
    z = y - arcs.FOOT
    trace = [(x, z)]
    if name.startswith(("left", "right")):
        if not b-.1 <= y <= t+.1:
            return "wrong-level"
        dx = 1 if name.startswith("right") else -1
        u = l+.1 if dx == 1 else r-.1
        if not -.75 <= (u-x)*dx <= 8:
            return "wrong-side"
        trace.append((u, z))
    elif name.startswith("top"):
        if not l+.15 <= x <= r-.15 or not -.7 <= b-y <= 7:
            return "unaligned"
        trace.append((x, b+.16-arcs.FOOT))
    elif name.startswith("bot"):
        mid = (l+r)/2
        if not 0 < y-t < 9 or abs(x-mid) > 5:
            return "unaligned"
        trace.extend(((mid, z), (mid, t-.16-arcs.FOOT)))
    else:
        return "unknown"
    obstacles = [row for row in world.objects if not
                 (row[4] == "gate" and row[5] == name or
                  drop_through and row[4] == "oneway" and name.startswith("bot"))]
    return "blocked" if arcs.hits(trace, obstacles) else "clear"


def wall_transfer(snapshot, scene, goal, skills):
    """只接纳已学蹬墙的单段平台到平台动作，保留原生贴墙、落地和多次扰动检查。"""
    if not {"wall", "dash"}.issubset(skills):
        return None
    sys.path.insert(0, str(PILOT))
    try:
        from motion import recommend
    finally:
        sys.path.pop(0)
    move = recommend(snapshot, *goal, target="platform", skills=skills, expected_scene=scene,
                     min_hp=4, max_kicks=2)
    if (move["status"] != "candidate" or move.get("partial") or move.get("action") != "vault"
            or move.get("trials", 0) < 9 or math.dist(move["end"], goal) > .65
            or not move.get("keys", "").startswith(f"here={scene} check=")
            or not 0 < move.get("timeoutMs", 0) <= 6000 or ":wall" not in move["keys"]):
        return None
    return move
