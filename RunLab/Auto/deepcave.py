"""Bounded native-input proposals for the Kelp Caves, build 33502.

One fresh observation in, one string out. No controller or session dependency.
Movement uses the supplied map. Offline terrain is used by the tests, never as
a substitute for an observed switch, breakable, available gate or battle flag.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import re
import sys

try:
    from . import pirates
except ImportError:
    import pirates

# Standalone runner and unittest discovery have different import roots.
_pilot = str(Path(__file__).resolve().parents[1] / "Atlas" / "Pilot")
sys.path.insert(0, _pilot)
try:
    import navigator as nav
    import arcs
    from field import Field, FOOT, box
finally:
    sys.path.pop(0)


OBSERVE = ("room near scan map waters journal bag read=BaySub,DiscoveredLocation,respawn,Galleon,Seafarer,TownAssault,"
           "HeroCorpseMoneyPool,hasSuperJump,Kelp,Pirate,Lodestone,SaltWater,Swim,Breath,"
           "Oxygen,Drown,Bubble,DeepPearl")
SUB = pirates.SUB
C1, C9, C6, W, C4, C5, C2, C11 = pirates.CAVE
BOSS = "Bay Pirate Hulk Kelp Variant"
CONTINUE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
BLOCKED = re.compile(r"Options|Remap|Quit|ExitTo|SaveProfile|ClearSave|Delete|Inventory|MainMenu", re.I)
ABORT = re.compile(r"manual menu|safety\b|input timeout|wrong room|error\b|disconnect", re.I)
GOALS = ("wreck", "track", "bench", "stone", "roundtrip")


class Stop(ValueError):
    pass


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def _swimmer():
    """Load the project recovery module only when a wet observation needs it."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Bay"))
    try:
        import swimmer
        return swimmer
    except (ImportError, OSError, ValueError) as exc:
        raise Stop("游泳恢复器或离线标定数据不可用") from exc
    finally:
        sys.path.pop(0)


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    task: str = "walk"
    radius: float = .78

    @property
    def xy(self):
        return (self.x, self.y)


# Transform.y includes the hero's foot offset. Object and gate centres can be
# several units above or below these support positions. Reverse trips take their
# own corridor through the wreck and ascend the independent shafts in 06 and 09.
OUT = {
    SUB: (Point(22, 8.43, "top1", .32),),
    C1: (Point(35, 31.59), Point(81.8, 31.58), Point(117, 30.61, "water"),
         Point(148.2, 33.56, "right1")),
    C9: (Point(20.2, 49.25), Point(16, 31.79), Point(22, 30.56),
         Point(25.5, 12.55), Point(1.9, 8.55, "left2")),
    C6: (Point(42.5, 112.32), Point(42.5, 90.55), Point(35.5, 70.61),
         Point(26.8, 58.91), Point(24.5, 28.39), Point(21, 17.76),
         Point(25.65, 10.11, "launch", .17), Point(38.5, 18.55, "plank", .38),
         Point(38.5, 18.55, "right3", .42)),
    W: (Point(16, 24.93), Point(47.6, 33.56, "upper", .45),
        Point(101, 33.56), Point(115.66, 28.57, "track", .52),
        Point(102, 18.56), Point(52.51, 18.56, "bench", .45),
        Point(45.73, 18.56, "lower", .42), Point(101.8, 18.56),
        Point(112.3, 28.57), Point(100, 33.56), Point(59, 38.56, "top1", .44)),
    C4: (Point(85.94, 20.56, "track"), Point(118, 34.69, "top1", .42)),
    C5: (Point(88.31, 23.57, "track"), Point(135.1, 23.58, "wall5", .48),
         Point(132, 3.63), Point(144.1, 6.62), Point(191.8, 7.55, "right1")),
    C2: (Point(39.45, 11.55, "track"), Point(61.9, 11.55),
         Point(86.1, 11.43, "water"), Point(95.4, 11.43),
         Point(155.8, 30.55, "water"), Point(178.35, 30.55, "track"),
         Point(217.9, 30.55, "right1")),
    C11: (Point(21.1, 9.57), Point(47.85, 12.61, "water"),
          Point(48.90, 12.61, "track", .34), Point(55.86, 14.57, "wall11", .48),
          Point(77.21, 13.72, "bench", .48), Point(48.7, 12.61),
          Point(40.1, 40.63, "rise"), Point(79, 48.86),
          Point(82.85, 48.86), Point(113.7, 52.67, "water"),
          Point(145.8, 52.67, "arena"), Point(177.12, 52.67, "inspect", .65)),
}
BACK = {
    C11: (Point(151, 52.67, "arena"), Point(111.3, 52.67),
          Point(82.1, 48.86, "water"), Point(69.15, 47.82, "overhang", .18),
          Point(54.75, 40.63), Point(40.1, 40.63), Point(28.55, 33.69, "shaft", .18),
          Point(20.8, 9.57), Point(1.8, 8.55, "left1")),
    C2: (Point(154.4, 30.55), Point(94.3, 11.43, "water"), Point(84.7, 11.43),
         Point(61.8, 11.55, "water"), Point(1.8, 11.55, "left1")),
    C5: (Point(168, 7.55), Point(143.5, 6.62), Point(129.1, 3.63, "bot1", .55)),
    C4: (Point(86.1, 20.56), Point(29, 20.56), Point(26, 22.74, "bot1", .55)),
    W: (Point(54.4, 33.56, "upper_back"), Point(21.8, 33.56),
        Point(16, 24.93), Point(11, 12.79), Point(6.8, 12.79, "left1")),
    C6: (Point(38.5, 18.55, "reverse", .24), Point(25.6, 10.11),
         Point(20.8, 17.76), Point(24.6, 28.39), Point(26.8, 58.91),
         Point(35.1, 70.61), Point(42.4, 112.32), Point(77.9, 140.55, "right1")),
    C9: (Point(25.45, 12.55), Point(21.9, 30.56), Point(16.1, 31.79),
         Point(20.1, 49.25), Point(1.9, 60.55, "left1")),
    C1: (Point(116, 30.61), Point(81.8, 31.58, "water"), Point(35, 31.59),
         Point(20.7, 33.35, "bot_sub", .55)),
}
# Room ID, local gate name -> destination, entry name, anchor x, y.
GATES = {
    (SUB, "top1"): (C1, "bot_sub", 22, 13.5),
    (C1, "right1"): (C9, "left1", 150.5, 34),
    (C9, "left2"): (C6, "right1", -.5, 9),
    (C6, "right3"): (W, "left1", 42.346, 21.029),
    (W, "top1"): (C4, "bot1", 59, 43.5),
    (C4, "top1"): (C5, "bot1", 118, 40.5),
    (C5, "right1"): (C2, "left1", 194.5, 8),
    (C2, "right1"): (C11, "left1", 220.5, 31),
    (C11, "left1"): (C2, "right1", -.5, 9),
    (C2, "left1"): (C5, "right1", -.5, 12),
    (C5, "bot1"): (C4, "top1", 125.5, -.5),
    (C4, "bot1"): (W, "top1", 22.5, 19.51),
    (W, "left1"): (C6, "right3", 1.159, 13.22),
    (C6, "right1"): (C9, "left2", 80.5, 141),
    (C9, "left1"): (C1, "right1", -.5, 61),
    (C1, "bot_sub"): (SUB, "top1", 17.005, 29.931),
}

# Centre of the passage to inspect, not the lever or hero target. A signed hit,
# prompt or frame count alone never opens a door in the planner.
BARRIERS = {
    "plank": (40.45, 18.57, r"Hero Solid|plank_wall", "ra"),
    "upper": (51.1, 33.56, r"Battle Gate Bay|Wall Collider", "ua"),
    "upper_back": (51.1, 33.56, r"Battle Gate Bay|Wall Collider", ""),
    "lower": (43.6, 18.56, r"Battle Gate Bay|Wall Collider", "ua"),
    "wall5": (137.26, 24.8, r"Breakable Wall", "ra"),
    "wall11": (58.12, 14.57, r"Breakable Wall", "ra"),
    "arena": (148.28, 52.67, r"Battle Gate Kelp|Wall", ""),
}
# Surface strips only. In 05 the return tunnel is below a covered pool.
SURFACE = {
    C1: ((-1.3, 39.4, 26.8), (81.1, 121.7, 25.6)),
    C6: ((3.8, 58.4, 1.1),), W: ((-8.7, 42.1, 7.6),),
    C4: ((112.8, 185.8, .5),),
    C5: ((36.6, 65.6, 22.9), (9.6, 27.4, 39.6), (67.8, 96.8, 12), (142.8, 192.3, 20.2)),
    C2: ((60.1, 169.3, 6.7),),
    C11: ((55.7, 75.8, 36), (.1, 12.1, 28.8), (80.5, 114.1, 43.7), (18.5, 48.2, 3.9)),
}


def guarded_map(geometry):
    """The only additions are no-go strips at surveyed water levels."""
    rows = list(geometry["rows"])
    for lo, hi, height in SURFACE.get(geometry["room"], ()):
        rows.append(dict(name="salt water", layer="Hazard", hazard=True, trigger=True,
                         bounds=[lo, height - .18, hi, height + .08]))
    return dict(geometry, rows=rows)


def _flags(s):
    p = s["progress"]
    for name in (pirates.SUB_OK, pirates.DEPTHS, pirates.CREW, pirates.TAKEN, pirates.ARMADA):
        require(type(p.get(name)) is bool, "需要原生字段 " + name)
    require(p[pirates.SUB_OK] and p[pirates.DEPTHS], "泅海号或溺亡海渊尚未开放")
    require(not p[pirates.ARMADA], "米戈已开舰队航点，退出海渊路线")
    for k in (pirates.CREST,pirates.ASSAULT):
        require(k not in p or p[k] is True, "海渊航点与远航者记忆或港口结算不一致")
    for k in (pirates.ENGINE,pirates.SEEN,pirates.UPGRADE):
        require(k not in p or p[k] is False, "已推进至舰队或终战，不重跑磁石流程")
    require(p.get("HeroCorpseMoneyPool") == 0, "须先核实丝茧")
    missing = pirates._journal(s.get("journal"))
    won = p[pirates.CREW]
    bag = s.get("bag", {})
    if won and not p[pirates.TAKEN]:
        require(isinstance(bag.get("items"),list), "缺少磁石物品栏，不能把缺失当作未领取")
    require(not pirates._hidden_stone(bag), "磁石暂时隐藏，不能重取或交付")
    stone = p[pirates.TAKEN] or pirates._has_stone(bag)
    require(not stone or won, "物品与恐怖之爪战斗标记矛盾")
    if missing is not None:
        require(pirates.CAPTAIN in missing, "完整日志已记船长终战，不重走磁石路线")
        require(won == (pirates.DREAD not in missing), "恐怖之爪日志与战斗标记不同步")
    return won, stone


def _gate(room, task):
    target, entry, x, y = GATES[room["scene"], task]
    matches = [d for d in room["gates"] if d["name"] == task]
    require(len(matches) == 1, "需核实出口 " + task)
    gate = matches[0]
    hx, hy = nav.xy(gate["xy"])
    near = math.dist((hx, hy), (x, y)) <= .42
    # The deck hatch can be closed until the actor enters its moving Open Range.
    if task == "bot_sub":
        near = abs(hx-x) < .8 and abs(hy-y) < 1.7
    require(gate["to"] == target and gate["gate"] == entry and gate["door"] is False and
            type(gate["closed"]) is bool and (task == "bot_sub" or not gate["closed"]) and near,
            f"{task} 关闭、位置异常或未通往 {target}")
    return target, hx, hy


def _blocking(world, name):
    """Classify a passage using the current map, never the serialized initial flag."""
    x, y, regex, _ = BARRIERS[name]
    hits = [label for *_, kind, label in world.window(x - .29, y - 1.22, x + .29, y + .41)
            if kind in ("solid", "hazard")]
    if not hits:
        require(world.snap(x, y, max_dx=.37, max_dy=.52), "机关处未确认可走台面 " + name)
        return False
    require(all(re.search(regex, n, re.I) for n in hits), "机关处存在未知阻挡 " + name)
    return True


def dash_trace(world, start, reverse):
    """Delay horizontal movement on the first jump to fit the narrow 06 landing."""
    x, y = start
    source = world.snap(x, y, .16, .27)
    u, v = (25.6, 10.11) if reverse else (38.5, 18.553)
    dest = world.snap(u, v, .03, .18)
    require(source and dest and dest.margin(u) >= .12, "06 窄口缺少起跳或落地支撑")
    kind, hold = ("dash", 0) if reverse else ("double-dash", 18)
    heights = arcs.landing(kind, hold, round(dest.z - source.z, 5))
    require(heights, "06 窄口高度超出原生跳跃范围")
    trace = [(x, source.z)]
    for i, dy in enumerate(heights[1:], 1):
        if reverse:
            dx = arcs.dash_displacement(i * arcs.DT)
        else:
            dx = arcs.DX * max(0, min(41, i) - 22) + arcs.dash_displacement(max(0, i - 41) * arcs.DT)
        trace.append((x + (-1 if reverse else 1) * min(abs(u - x), dx), source.z + dy))
    require(abs(trace[-1][0] - u) < .04 and not arcs.hits(trace, world.objects, wide=.06),
            "06 窄口轨迹或碰撞未通过")
    return trace


LANDINGS = {"launch": (38.5, 18.55), "reverse": (25.6, 10.11),
            "overhang": (54.75, 40.63), "shaft": (20.8, 9.57)}


def fall_trace(world, start, task, *, offset=0., damp=.85):
    """Cave 11, fall off the actual ledge and dash back under the lower lip."""
    high = task == "overhang"
    direction = -1 if high else 1
    x, y = start
    source, dest = world.snap(x, y, .12, .2), world.snap(*LANDINGS[task], .1, .23)
    require(source and dest, "11 回程支撑不足")
    z, u = source.z, LANDINGS[task][0]
    edge = source.left-.61 if high else source.right+.61
    require(.3 < (edge-x)*direction < 2.4, "11 台沿位置改变")
    trace = [(x,z)]
    while (edge-x)*direction > 0:
        x += direction * arcs.DX
        trace.append((x,z))
    vy = 0.
    for _ in range(65):
        if high or x < 31.13:
            x += direction * arcs.DX
        vy = max(-30., vy-arcs.ACC)
        z += vy * arcs.DT
        trace.append((x,z))
        if z+FOOT <= (44.6 if high else 14.7) + offset:
            break
    require(63.8 < x < 65.75 if high else 30.55 < x < 31.65, "11 起冲位置偏离")
    release_x = x
    for tick in range(1, 26):
        x = release_x-arcs.dash_displacement(tick * arcs.DT)
        vy = vy * damp if tick <= 12 else 0.
        z += vy * arcs.DT
        trace.append((x,z))
    require(z >= dest.z, "11 横冲高度不足")
    for _ in range(28):
        x += max(-arcs.DX, min(arcs.DX, u-x))
        vy = max(-30., vy-arcs.ACC)
        z = max(dest.z, z+vy*arcs.DT)
        trace.append((x,z))
        if z == dest.z:
            break
    require(z == dest.z and abs(x-u) < .12 and not arcs.hits(trace, world.objects, wide=.04),
            "11 下降轨迹不通")
    return trace


class Route:
    def __init__(self, s, m, goal):
        self.s, self.m, self.goal = s, m, goal
        q, room, near = s["state"], s["room"], s["near"]
        self.room, self.near, self.p = room, near, s["progress"]
        scene = self.scene = q["scene"]
        self.raw = raw = q["state"]
        self.pos = nav.xy(q["xy"])
        self.x, self.y = self.pos
        self.speed = math.hypot(*nav.xy(q["velocity"]))
        require(scene in OUT and room["scene"] == near["scene"] == s["map"]["room"] == scene
                and raw.startswith(scene + " ") and math.dist(self.pos, nav.xy(near["here"])) <= 1.4,
                "海渊房间或位置不一致")
        require(q["connected"] is True and not (q["current"] or q["remaining"] or q.get("key")),
                "断开连接或仍有输入")
        require(s["map"]["rows"] and room.get("movement", "native") == "native" and
                room["player"]["mode"] in ("Off", "None", 0, False), "缺少地形或不是普通模式原生移动")
        auto = q.get("autoPaused") is True and " PAUSED/pause " in raw and raw.rstrip().endswith(CONTINUE)
        require(not BLOCKED.search(raw) and (auto or (" PLAYING " in raw and not q.get("autoPaused")
                and "/pause" not in raw and re.search(r"\b(ok|lock)\b", raw))), "手动暂停或菜单中")
        require(not ABORT.search(s.get("last", "")), "上次输入已被安全机制中止")
        self.flags = q["flags"]
        enabled = set(room.get("enabledStates", []))
        require(not re.search(r"\b(dead|hazard|trans)\b", raw) and "H" not in self.flags and
                not enabled & {"dead", "hazardDeath", "hazardRespawning", "transitioning", "inAcid"},
                "复位、危险液体或转场中")
        self.ground = "G" in self.flags
        self.swim = "S" in self.flags or " swim" in raw or "swimming" in enabled
        require(not (self.ground and self.swim), "落水和地面标记冲突")
        self.lock = (" lock " in raw and not auto) or "B" in self.flags or "!" in self.flags
        self.hp, self.maximum, self.silk = map(int, re.search(r" hp(\d+)/(\d+) silk(\d+)\b", raw).groups())
        require(4 <= self.hp <= self.maximum, "生命不足或异常")
        self.player = dict(room["player"])
        if self.p.get("hasSuperJump") is False:
            self.player["hasSuperJump"] = False
        elif self.p.get("hasSuperJump") is True and self.player.get("hasSuperJump", True) is True:
            self.player["hasSuperJump"] = True
        self.won, self.stone = _flags(s)
        if scene in (SUB, C1):
            require(self.p.get("BaySubEnteredFromScene") == C1, "艇内停靠记录未指向溺亡海渊")
        require(self.p.get("respawnScene") and self.p["respawnScene"] == self.player.get("respawnScene"),
                "角色和进度的重生点不一致")
        self.rested = pirates._at_rest(s,scene)
        if self.goal in ("wreck","track"):
            require(not self.won and scene in (SUB,C1,C9,C6,W), "已越过沉船目标，不按早期预设继续")
        if self.goal == "bench" and self.won:
            require(scene == C11 and self.rested, "海渊战已完成，不重走长椅前置")
        self.prompt = near["prompt"] is True
        self.fsms = [*s.get("fsms", "").splitlines(), *near.get("active", [])]
        self.foes = [(e["name"], *nav.xy(e["xy"]), e["hp"]) for e in room["foes"]
                     if e.get("live") is True and e.get("hp", 0) > 0]
        self.local = dict(s, room=dict(room, player=self.player), map=guarded_map(s["map"]))
        self.world = Field.snapshot(self.local["map"])
        if self.ground and not self.lock:
            require(self.world.snap(*self.pos, .56, .72), "站立位置与碰撞图不符")
            floor = self.near.get("floor")
            if floor is not None:
                require(len(floor) == 33 and abs(float(floor[16]) - .32 - FOOT) < .68,
                        "脚下地面探测与站立状态不符")
        self.sync(q)

    def sync(self, q):
        m = self.m
        require(type(q["frame"]) is int and q["frame"] > m.get("frame", -1), "重复或倒退的帧号")
        require(m.get("goal", self.goal) == self.goal, "切换目标时需要新的局部记忆")
        require(not m.get("stone") or self.stone, "磁石持有状态回退")
        require(not m.get("won") or self.won, "海渊战斗状态回退")
        m["frame"] = q["frame"]
        m["goal"] = self.goal
        changed = self.scene != m.get("scene")
        if changed and "scene" in m:
            require(m.get("expect") == self.scene, "未计划的转场，请核对房间")
        if changed or self.stone != m.get("stone") or self.won != m.get("won"):
            m.update(scene=self.scene, stone=self.stone, won=self.won, i=0, pending="", local={},
                     attempts={}, visits={}, miss=0, step_in_room=0)
            m.pop("landing", None)
            if not changed or not m.get("expect"):
                m["i"] = self.resume()
        m.pop("expect", None)
        m["miss"] = m["miss"] + 1 if "route stopped" in self.s.get("last", "") else 0
        require(m["miss"] < 3, "连续未通过站位检查")
        if m["miss"]:
            m.update(pending="", local={})
        m["hurt"] = m.get("hurt", 0) + 1 if self.hp < m.get("hp", 0) else 0
        require(m["hurt"] < 3, "连续受伤")
        m["hp"] = self.hp
        self.before = m["pending"]

    def resume(self):
        """Locate the current layer after interruption. Never infer a switch hit."""
        scene, x, y = self.scene, self.x, self.y
        if self.swim:
            self.m["wet_entry"] = True
            if scene == C2 and 60 <= x <= 170:
                return (1 if x > 96 else 3) if self.stone else (2 if x < 84 else 4)
            if scene == C1 and x > 72:
                return 1 if self.stone else 2
            if scene == C11 and x >= 79 and y > 35:
                return 2 if self.stone else 9
            if scene == C11 and y < 10:
                return 7 if self.stone else 1
            # Water safety precedes route localisation. A nearby waypoint only
            # hints the preferred shore, it does not confirm the route layer.
            if scene in SURFACE:
                pts = (BACK if self.stone else OUT)[scene]
                return min(range(len(pts)), key=lambda k: math.dist(pts[k].xy,self.pos))
        if scene == SUB:
            return 0
        # A layer test alone (e.g. y > 56) is not sufficient for a fresh
        # handoff. Bound it to the known corridor, including both entry ends.
        anchors = [p.xy for route in (OUT, BACK) for p in route[scene]]
        anchors += [v[2:] for (room, _), v in GATES.items() if room == scene]
        xs, ys = zip(*anchors)
        require(min(xs)-10 <= x <= max(xs)+10 and min(ys)-10 <= y <= max(ys)+10,
                "中断位置超出已知路线范围")
        points = (BACK if self.stone else OUT)[scene]
        if scene == W and not self.stone:
            if self.goal == "track" and x > 52:
                return 3
            if y >= 37 and 56 < x < 62:
                return len(points) - 1
            if self.rested and 15 < y < 23 and 43 < x < 70:
                return 6
            if 15.5 < y < 21 and 43 < x < 70:
                return 5
            if 15.5 < y < 21 and 70 <= x <= 102:
                return 7 if self.rested or self.won else 5
            if 30 < y < 37 and 21 < x < 51:
                return 1
            if 30 < y < 37 and 52 < x < 104:
                return 10 if self.rested or self.won else 2
            if x > 102 and 15 < y < 37:
                if self.rested or self.won:
                    return 8 if y < 27 else 9
                return 4 if y < 25 else 3
        if scene == C11:
            if 149 < x < 190 and 49 < y < 71:
                return 0 if self.stone else len(points)-1
            if self.stone:
                if 109 < x <= 149 and 49 < y < 71:
                    return 1
                if x < 24 and y < 15:
                    return len(points)-1
            elif 10 < y < 20 and 61 < x < 86:
                return 5 if self.won or self.rested else 4
            elif (self.rested or self.won) and 44 < x < 61 and 10 < y < 20:
                return 6 if x <= 50 else 5
            elif 47.4 <= x < 61 and 10 < y < 20:
                # The way back from the hidden bench crosses the tracking
                # mark. Nearest-point matching alone would skip the bench.
                if x < 48.5:
                    return 1
                return 2 if x < 49.4 else 3
            elif 49 <= y < 71 and 108 < x <= 149:
                return 10
            elif y > 35 and 40 < x < 79:
                return 7
            elif y < 14 and 22.6 < x < 46:
                return 1
        if scene == C6 and y < 22 and x > 36:
            return 0 if self.stone else 7
        if scene == C4 and not self.stone and 18 < y < 23 and 24 < x < 86:
            return 0
        if scene == C9 and ((not self.stone and y > 56) or (self.stone and y < 11)):
            return 0
        if scene == C1 and self.stone and x > 116 and y > 27:
            return 0
        if scene == C2 and ((self.stone and x > 155 and y > 26) or
                            (not self.stone and x < 39.45 and 7 < y < 15)):
            return 0
        if scene == C5:
            if self.stone and x > 165 and y < 12:
                return 0
            if not self.stone and 100 < x < 120 and 10 < y < 23:
                return 1 if self.won else 0
        near = [(math.dist(w.xy, self.pos), n) for n, w in enumerate(points)]
        d, i = min(near)
        if d <= 3.5:
            return i
        # Interior of a long corridor: a unique forward edge is stronger
        # evidence than the first point in the room or the previous command.
        candidates = []
        for i,(a,b) in enumerate(zip(points,points[1:])):
            dx,dy = b.x-a.x,b.y-a.y
            length = dx*dx+dy*dy
            if length < .01:
                continue
            t = ((x-a.x)*dx+(y-a.y)*dy)/length
            if not 0 < t < 1:
                continue
            distance = math.hypot(x-a.x-t*dx,y-a.y-t*dy)
            if distance <= 4:
                candidates.append((distance,i+1))
        if candidates:
            return min(candidates)[1]
        # Preserve the first leg when landing near an actual entry. Refuse
        # distant unknown positions instead of replaying the whole room.
        previous = BACK if self.stone else OUT
        for (other,key),(dest,entry,_,_) in GATES.items():
            if dest != scene or other not in previous or previous[other][-1].task != key:
                continue
            gx,gy = GATES[scene,entry][2:]
            if math.dist((gx,gy),self.pos) < 10:
                return 0
        if scene == C6 and 112 < y < 143:
            return len(points)-1 if self.stone else 0
        raise Stop("中断位置不在已知平台或通道，请核对当前层")

    def emit(self, tag, keys, limit=4, pending=""):
        m = self.m
        require(m.get("steps", 0) < 640 and m["step_in_room"] < 110, "已到分段预算")
        token = f"{m['i']}/{tag}"
        attempts = m["attempts"]
        attempts[token] = attempts.get(token, 0) + 1
        require(attempts[token] <= limit, "重复尝试 " + tag)
        if self.swim:
            cell = f"{int(self.x * 2)}/{int(self.y * 2)}"
            m["visits"][cell] = m["visits"].get(cell, 0) + 1
            require(m["visits"][cell] < 3, "连续落水未离开当前位置")
        if not keys.startswith("here="):
            keys = f"here={self.scene} {nav.check(self.x, self.y, self.hp, self.ground)} " + keys
        # The original Pad parser expects a numeric second coordinate when a
        # modifier follows ~x. It ignores y for this horizontal-only command.
        keys = keys.replace(",,c", ",0,c")
        require(keys.startswith("here=" + self.scene + " check=") and 0 < nav.length(keys.split()) <= 6000,
                "无守卫或动作时长越界")
        m.update(pending=pending, phase=tag, steps=m.get("steps", 0) + 1,
                 step_in_room=m["step_in_room"] + 1)
        return keys

    def wait(self, tag, count=4, pending=""):
        return self.emit(tag, "650:-", count, pending)

    def danger(self, radius=6):
        if any(math.dist(self.pos, (x, y)) < radius for _, x, y, _ in self.foes):
            return True
        return any(e.get("risk", 0) and math.dist(self.pos, nav.xy(e["xy"])) < radius
                   for e in self.near["samples"])

    def near_fsm(self, pattern, radius=4.6):
        found = []
        for line in self.fsms:
            pos, sep, body = line.partition(" ")
            if not sep or not re.search(pattern, body.split("|", 1)[0], re.I):
                continue
            if math.dist(self.pos, nav.xy(pos)) <= radius:
                found.append(body)
        return found

    def visible(self, pattern, radius):
        # CollectableItemPickup + InteractEvents need not expose a PlayMaker FSM.
        # Cross-check nearby collider names/parent paths at the same coordinates.
        if self.near_fsm(pattern, radius):
            return True
        for row in self.near["samples"]:
            if re.search(pattern, row.get("name", ""), re.I) and math.dist(
                    self.pos, nav.xy(row["xy"])) < radius:
                return True
        for line in self.s.get("shapes", "").splitlines():
            if not re.search(pattern, line, re.I):
                continue
            found = re.search(r" ([-.0-9]+,[-.0-9]+) ([-.0-9]+,[-.0-9]+) ", line)
            if found:
                a, b = map(nav.xy, found.groups())
                centre = ((a[0]+b[0])/2, (a[1]+b[1])/2)
                if math.dist(self.pos, centre) < radius:
                    return True
        return False

    def gate(self, task):
        target, x, y = _gate(self.room, task)
        require(self.ground and not self.danger(3.2), "门前未落稳或有近敌")
        if task.startswith(("left", "right")):
            direction = "r" if task[0] == "r" else "l"
            require(abs(self.x - x) < 6.4, "距离房间出口过远")
            action = "970:" + direction + ":scene"
        elif task == "top1":
            require(abs(self.x - x) <= .52, "上舱口未对齐")
            require(self.player.get("hasDoubleJump") is True, "上舱口需要二段跳")
            action = f"443:j 66:- here={self.scene} 436:j:scene"
        elif task == "bot_sub":
            sensors = [box(r["bounds"]) for r in self.s["map"]["rows"] if
                       r["layer"] == "Hero Detector" and r["name"] == "Open Range" and r["trigger"]]
            require(sum(l < x < r and b < y+3.5 < t for l,b,r,t in sensors) == 1,
                    "缺少唯一的移动舱盖感应区")
            require(.35 < abs(self.x - x) < 5.8 and 2.65 < self.y-y < 4.4 and self.speed < 2,
                    "先在泅海号艇面站稳")
            action = f"1260:~{nav.number(x)}:scene"
        else:
            require(abs(self.x - x) < 4.6, "向下出口未对齐")
            action = f"770:~{nav.number(x)}"
        self.m["expect"] = target
        return self.emit(task + "→" + target, action + f" 3400:-:in={target} 900:-:control",
                         1 if task == "bot_sub" else 2)

    def barrier(self, task):
        if not _blocking(self.world, task):
            return None
        attack = BARRIERS[task][3]
        require(attack, "门尚未开放或已重新落下 " + task)
        require(not self.danger(4), "机关旁有伤害源")
        action = "85:" + attack + " 440:-"
        if attack == "ua" and self.before == task:
            action = "105:j 79:ua 800:-:control"
        return self.emit("机关 " + task, action, 4, task)

    def advance(self):
        self.m["i"] += 1
        self.m.update(local={}, pending="", visits={})
        self.before = ""

    def interact(self, task):
        if task == "bench":
            if self.rested:
                return None
            require(self.prompt and self.visible(r"(?:^|/)RestBench(?:/|$)",2.4)
                    and not self.danger(7), "长椅未出现可用提示、本体不明或周围有敌")
            return self.emit("长椅", "70:u 2300:-", 2, "bench")
        if task == "track":
            if self.won:
                return None
            names = self.near_fsm(r"Tracking Object|Bay Cave Tracking Inspect Override")
            trails = self.near_fsm(r"Tracking Trail", 7)
            active = any(re.match(r"(?:Active|Track|Tracking|Follow|Show|Trace)\b", f.rsplit("|", 1)[-1], re.I)
                         for f in [*names, *trails])
            if active:
                self.m.setdefault("clues", {})[f"{self.scene}/{self.m['i']}"] = self.m["frame"]
                return None
            if self.before == "track":
                # A lost prompt can occur without any persistent state change.
                # It permits continued exploration but never a verified trail.
                if not self.prompt and self.goal != "track":
                    self.m["unconfirmed_trail"] = self.scene
                    return None
                if self.scene != W:
                    return None
            if not names or not self.prompt:
                if self.scene != W:
                    return None
                return self.wait("待沉船追踪提示", 3, self.before)
            require(not self.danger(4), "追踪点旁有敌")
            return self.emit("调查磁石线索", "70:u 1260:-", 2, "track")
        if task == "inspect":
            require(self.hp >= 6, "恐怖之爪前需补充生命")
            require(self.rested, "请先在海渊 11 隐藏长椅休息")
            require(self.prompt and self.visible(r"Inspect Region|Bay Pirate Hulk Kelp Variant", 3.5),
                    "遗体缺少可识别的调查提示")
            return self.emit("调查遗体", "70:u 1250:-", 1, "inspect")
        if task == "pickup":
            if not self.prompt:
                return self.wait("待磁石拾取提示", 3)
            require(self.visible(r"(?:^|/)(?:Collectable Item Pickup Return|Bay Wayfinder Stone|"
                                 r"Pirate Lodestone)(?:\(Clone\))?(?:/|$)", 2.6),
                    "磁石处提示来源待确认")
            return self.emit("拾取磁石", "70:u 1280:-", 2, "pickup")
        return None

    def arena(self):
        actors = [(name, x, y, hp) for name, x, y, hp in self.foes
                  if 149 < x < 189 and 46 < y < 72 and
                  (name.startswith("Bay Pirate ") or name.startswith("Bay Jelly "))]
        if self.won:
            require(not any(name == BOSS for name, *_ in actors), "恐怖之爪仍在场，等待结算一致")
            return None
        if self.x < 149 or not 46 < self.y < 72:
            return None
        if self.before == "inspect" and not self.lock and not self.prompt:
            self.m["started"] = True
        if self.prompt and not self.m.get("started"):
            return None
        active = self.m.get("started") or any(
            re.search(r"Battle Scene|Dreadclaw Battle", f)
            and re.match(r"(?:Wave|Battle|Fight)\b", f.rsplit("|", 1)[-1])
            for f in self.fsms)
        if not active and not any(n.startswith("Bay Pirate ") and n != BOSS for n, *_ in actors):
            return None
        self.m["started"] = True
        if not actors:
            return self.wait("待下一波或原生战后标记", 8)
        # The nearest native target can change when Jelly Tiny or other waves spawn.
        current = sum(e[-1] for e in actors)
        prev = self.m.get("arena_hp")
        stale = self.m.get("arena_stale", 0) + 1 if current == prev else 0
        require(stale < 7, "连续七段海渊战未见血量变化")
        self.m.update(arena_hp=current, arena_stale=stale)
        require(self.hp >= 5, "战斗中生命过低")
        if self.ground and self.silk >= 9 and self.hp <= self.maximum - 3 and not self.danger(12):
            return self.emit("战中缚丝", "1390:b 730:-", 3)
        name, x, y, _ = min(actors, key=lambda e: math.dist(self.pos, e[1:3]))
        if self.ground and abs(x - self.x) > 18 and abs(y - self.y) < 5:
            floor = self.world.snap(*self.pos)
            u = max(154, min(181, self.x + math.copysign(5, x - self.x)))
            if floor and floor.margin(u) > 1 and not self.danger(6):
                return self.emit("战中接近", f"870:~{nav.number(u)}:danger 100:-", 10)
        # Short !hold allows turns and attacks but disables long-range chase.
        action = "850:!hold 185:-" if abs(x - self.x) < 8.4 or self.x < 154 or self.x > 182 else "940:! 185:-"
        return self.emit("恐怖之爪" if name == BOSS else "海渊波次", action, 36)

    def approach(self, point):
        # Keep steering within native geometry; no optimistic endpoint updates.
        memory = self.m["local"]
        target = self.world.snap(*point.xy, max_dx=.52, max_dy=.75)
        x, y = point.xy if not target else target.pose(target.limit(point.x))
        result = nav.navigate(self.local, memory, x, y, min_hp=4, tolerance=point.radius,
                              max_retries=4, search_limit=36, expected_scene=self.scene)
        if result == "DONE":
            require(self.ground and math.dist(point.xy, self.pos) <= point.radius + .65,
                    "支撑与目标误差过大")
            return None
        if result.startswith("STOP"):
            raise Stop(result.removeprefix("STOP ") + f" @ {self.scene} {point.xy}")
        return self.emit("平台 " + point.task, result, 22)

    def islet(self, point, regions):
        """Take a shorter, fully checked dry arc if a real intermediate shelf is visible."""
        source = self.world.snap(*self.pos, max_dx=.42, max_dy=.4)
        if not self.ground or not source:
            return None
        sign = 1 if point.x > self.x else -1
        ledges = []
        for q in self.world.platforms:
            x = q.limit(self.x + 10 * sign)
            if (arcs.gap(source, q) <= .35 or q.right-q.left < 1 or not -5 < q.y-self.y < 9
                    or not 3 < sign*(x-self.x) < min(abs(point.x-self.x)-2, 17)):
                continue
            if not any(lo < x < hi and q.z > h+.4 for lo, hi, h in regions):
                continue
            ledges.append((abs(point.x - x), q))
        for _, q in sorted(ledges, key=lambda z: z[0])[:4]:
            move = next(arcs.candidates(self.world, source, q,
                                       nav.unlocked(self.player, None), False), None)
            if move and move.margin >= .3 and (move.end[0] - self.x)*sign > 2.5:
                return Point(*move.end)
        return None

    def crossing(self, point):
        """Dry takeoff or airborne steering. Swimming belongs to the recovery module."""
        dx = point.x - self.x
        require(not self.swim, "游泳时禁用陆上跨越策略")
        require(self.scene in SURFACE and self.scene in (C1, C2, C11), "非路线水域")
        regions = [(a, b, h) for a, b, h in SURFACE[self.scene] if
                   min(self.x, point.x) < b + 2 and max(self.x, point.x) > a - 2 and
                   -1 <= self.y - h <= 27]
        require(regions, "当前水面与跨水目标不符")
        sign = 1 if dx > 0 else -1
        side, op = ("r", ">") if sign > 0 else ("l", "<")
        require(self.hp >= 6, "跨水生命不足")
        if point.y - self.y > 7 and self.scene in (C2, C11):
            assist = self.bubble()
            if assist:
                return assist
        if self.ground and abs(dx) <= 17:
            return self.approach(point)
        shelf = self.islet(point, regions)
        if shelf:
            return self.approach(shelf)
        if not self.ground:
            require(self.player.get("hasBrolly") is True and "V" not in self.flags, "空中无法开伞收尾")
            if abs(dx) <= 4:
                return self.emit("跨水落台", f"550:~{nav.number(point.x)} 650:-:land", 3)
            return self.emit("空中续行", f"710:{side}j:x{op}{nav.number(point.x)} 270:-:land", 3)
        require(self.player.get("hasDoubleJump") is True and self.player.get("hasDash") is True,
                "长距离跨水需要二段跳与冲刺")
        require(self.world.snap(*self.pos, max_dx=.42, max_dy=.4), "未确认跨水支撑")
        require(not self.danger(4), "起跳口有近身威胁")
        left, right = sorted((self.x, self.x + 7 * sign))
        ceiling = min((b - self.y for _, b, _, _, k, _ in
                       self.world.window(left - .3, self.y + .55, right + .3, self.y + 14)
                       if k in ("hazard", "solid", "gate")), default=15)
        if ceiling < 3.7:
            # Only allow a horizontal dash if the current snapshot contains a
            # matching surface ahead and a clean, body-height horizontal lane.
            a, b = sorted((self.x, self.x + 9.8 * sign))
            observed = [box(r["bounds"]) for r in self.s["map"]["rows"] if r.get("layer") == "Water Surface"]
            over_pool = any(left < b and right > a and abs(high - level) < 1.4
                            for left, _, right, high in observed for _, _, level in regions)
            clear = not any(k in ("solid", "hazard", "gate") for *_, k, _ in
                            self.world.window(a-.26, self.y-FOOT+.06, b+.26, self.y+.64))
            require(self.scene == C2 and self.hp >= 7 and over_pool and clear and ceiling >= 1.2,
                    "起跳上方净空不足，核对水面和低顶")
            return self.emit("低顶平冲", f"390:{side}c 480:{side}:water 160:-", 2)
        can_double = ceiling >= 10.9
        # These timings are candidate controls based on the reef's native action
        # order. A dash/Clawline gap is not certified by the dry-land model.
        words = [f"{390 if can_double else 160}:{side}j"]
        if can_double:
            words += [f"72:{side}", f"410:{side}j", f"65:{side}"]
        words.append(f"409:{side}c")
        if abs(dx) > 25 and self.player.get("hasHarpoonDash") is True:
            words += [f"85:{side}", f"420:{side}s"]
        if self.player.get("hasBrolly") is True and abs(dx) > 23:
            words.append(f"975:{side}j:x{op}{nav.number(point.x)}")
        words += [f"610:~{nav.number(point.x)}", "640:-:land"]
        return self.emit("跨水", " ".join(words), 3)

    def bubble(self):
        if self.prompt or self.danger(4):
            return None
        for item in self.near["samples"]:
            name = item["name"]
            dx, dy = (a - b for a, b in zip(nav.xy(item["xy"]), self.pos))
            if self.ground and re.search("anemone", name, re.I) and abs(dx) <= 2.6 and abs(dy) < 2:
                side = "r" if dx > 0 else "l"
                self.m["local"] = {}
                return self.emit("调整海葵", f"58:{side}a 780:-", 2)
            if self.ground and re.search(r"bubble", name, re.I) and \
                    not item.get("risk") and abs(dx) < 1.3 and 0 < dy < 4.2:
                self.m["local"] = {}
                return self.emit("借近处气泡", "365:j 660:-:land", 2)
        return None

    def shaft(self, point):
        # The cave 11 high ledge may need an actual anemone/bubble. Reuse
        # only recognized, nearby active objects; absence is not a platform.
        try:
            return self.approach(point)
        except Stop as exc:
            if not str(exc).startswith(("当前能力与地形", "未连通目标平台")):
                raise
        assist = self.bubble()
        if assist:
            return assist
        raise Stop("11 上层通路待确认，需实测海葵、气泡或站立跳台")

    def move(self, point):
        if point.task == "rise":
            return self.shaft(point)
        if point.task == "water":
            return self.crossing(point)
        return self.approach(point)

    def launch(self, reverse):
        require(self.player.get("hasDash") is True and
                (reverse or self.player.get("hasDoubleJump") is True), "06 窄口缺少原生能力")
        require(not self.danger(5), "窄口附近有威胁")
        dash_trace(self.world, self.pos, reverse)
        action = ("405:lc 590:~25.6 720:-:land" if reverse else
                  "360:j 80:- 380:rj 402:rc 350:~38.5 710:-:land")
        self.m["landing"] = "reverse" if reverse else "launch"
        pre = nav.check(self.x, self.y, self.hp, True, .13, .13, .25)
        return self.emit("06 窄口", f"here={self.scene} {pre} {action}", 2)

    def descend(self, task):
        require(self.player.get("hasDash") is True and self.hp >= 6 and not self.danger(8),
                "11 回落需已学冲刺、六格生命和净空")
        for offset in (-.4, 0., .25):
            fall_trace(self.world, self.pos, task, offset=offset)
        if task == "overhang":
            start = "750:l:y<44.6 check=63.8,65.75,43.7,44.95"
        else:
            start = "550:r:x>31.13 910:-:y<14.7 check=30.55,31.65,13.78,14.91"
        self.m["landing"] = task
        pre = nav.check(self.x, self.y, self.hp, True, .13, .13, .25)
        return self.emit("11 回落", f"here={self.scene} {pre} {start},{self.hp},0 "
                         f"410:lc 480:~{LANDINGS[task][0]} 900:-:land", 2)

    def lock_response(self):
        if (self.scene in (W,C11) and self.rested and self.hp >= self.maximum and self.speed < .9
                and math.dist(self.pos,(52.51,18.56) if self.scene == W else (77.21,13.72)) < 1.6
                and any(re.search(r"(?:^|/)RestBench\|Bench Control\|Resting\s*$",f)
                        for f in self.near_fsm("RestBench",2.3))):
            return self.emit("起身", "310:l 670:-:control", 2)
        if self.before in ("track", "inspect", "pickup"):
            pattern = {"track": r"Tracking Object|Bay Cave Tracking Inspect Override",
                       "inspect": r"Inspect Region|Bay Pirate Hulk Kelp Variant",
                       "pickup": r"Wayfinder|Lodestone|Item Pickup"}[self.before]
            if any(re.search(r"\|(?:Cancelable|Wait For Input|Dialogue|Show Text)$", f, re.I)
                   for f in self.near_fsm(pattern)):
                return self.emit("本次交互确认", "67:z 880:-", 5, self.before)
        require(self.before or self.m.get("started") or self.m["step_in_room"] < 2 or
                set(self.flags) & set("B!"), "未识别的锁定或对话")
        return self.wait("等待回控", 6, self.before)

    def rescue(self):
        if not self.swim and "water_rescue" not in self.m:
            return None
        require(self.hp >= 5, "游泳恢复需要至少五格生命")
        require(self.scene in SURFACE, "非预期落水房间")
        points = (BACK if self.stone else OUT)[self.scene]
        target = points[self.m["i"]].x
        # Pass the original geometry, never the dry planner's salt-water strips.
        report = _swimmer().recovery(self.s, self.m, target_x=target)
        require(isinstance(report, dict), "游泳信号无法确认")
        stage = report.get("stage")
        self.m["rescue_stage"] = stage
        if stage == "landed":
            require(self.ground and not self.swim and not self.lock, "岸边尚未恢复站立")
            self.m.update(local={}, pending="", visits={})
            self.m.pop("landing", None)
            self.before = ""
            if self.m.pop("wet_entry",False):
                self.m["i"] = self.resume()
            return None
        command = report.get("command")
        require(stage in ("approach","escape") and command, "游泳恢复 " + report.get("reason","缺少反馈"))
        require(0 < nav.length(command.split()) <= 1800, "上岸动作时长异常")
        return self.emit("游泳恢复 " + stage, command, 3)

    def step(self):
        m = self.m
        recovery = self.rescue()
        if recovery:
            return recovery
        if self.lock:
            return self.lock_response()
        if self.scene == SUB:
            _gate(self.room, "top1")
            if self.stone and self.ground:
                require(20 <= self.x <= 28.6 and 8.05 <= self.y <= 8.75 and self.speed < 1.6,
                        "回艇后尚未站稳")
                return "DONE"
        if self.scene == W and self.ground:
            if self.goal == "wreck":
                return "DONE"
            if self.goal == "track" and any(label.startswith(W + "/") for label in m.get("clues", {})):
                return "DONE"
        if self.scene == C11:
            combat = self.arena()
            if combat:
                return combat
            if self.goal == "bench" and self.rested and self.ground:
                return "DONE"
        if self.stone and self.goal == "stone" and self.ground:
            return "DONE"
        if self.scene == C11 and self.won and not self.stone:
            points = OUT[C11][:-1] + (Point(170.37, 52.67, "pickup", .62),)
        else:
            points = (BACK if self.stone else OUT)[self.scene]
        if m.get("landing"):
            key = m["landing"]
            dest = LANDINGS[key]
            if self.ground and abs(self.x - dest[0]) <= 1.1 and abs(self.y - dest[1]) < .52:
                m.pop("landing")
                self.advance()
            elif not self.ground and not self.swim:
                return self.wait("待横冲落地", 2)
            else:
                require(self.ground and math.dist(self.pos, points[m["i"]].xy) < 1.4,
                        "横冲落点偏离，停止后续动作")
                m.pop("landing")
        if self.ground and not self.swim and not self.prompt and self.hp <= self.maximum - 3 and self.silk >= 9:
            if not self.danger(12):
                return self.emit("平台治疗", "1410:b 790:-", 2)
        if not self.swim and not self.prompt and self.ground and any(
                math.dist(self.pos, (x, y)) < 6 and name != BOSS for name, x, y, _ in self.foes):
            require(self.hp >= 5, "近敌时需要更多生命")
            return self.emit("沿途清敌", "790:!hold 190:-:control", 8)
        while m["i"] < len(points):
            if self.scene == W and self.won and not self.stone and 2 <= m["i"] < 10 and 30 < self.y < 37:
                if self.x < 51:
                    require(not _blocking(self.world,"upper"), "返场时沉船上层门未开放")
                m.update(i=10,local={},pending="",visits={})
                self.before = ""
            point = points[m["i"]]
            task = point.task
            if (task == "water" and self.ground and m["i"] > 0 and abs(self.y - point.y) < .68 and
                    (self.x - point.x) * (point.x - points[m["i"]-1].x) > 0 and
                    self.world.snap(*point.xy) == self.world.snap(*self.pos)):
                self.advance()
                continue
            if task == "bench" and (self.rested or self.won):
                self.advance()
                continue
            if task == "plank" and self.x > 39.4 and self.y < 20:
                require(not _blocking(self.world, task), "站位与木板冲突")
                self.advance()
                continue
            if not self.ground or self.swim or math.dist(self.pos, point.xy) > point.radius:
                result = self.move(point)
                if result:
                    return result
            require(self.ground and not self.swim, "未站稳")
            if (self.scene, task) in GATES:
                return self.gate(task)
            if task in BARRIERS:
                result = self.barrier(task)
            elif task in ("launch", "reverse"):
                return self.launch(task == "reverse")
            elif task in ("overhang", "shaft"):
                return self.descend(task)
            else:
                result = self.interact(task)
            if result:
                return result
            if self.goal == "track" and self.scene == W and task == "track":
                return "DONE"
            self.advance()
        raise Stop("当前阶段结束，缺少后续原生信号")


def plan(s, m):
    """Runner-compatible pure planner. Mutates only m['deepcave']."""
    try:
        goal = m.get("goal", "roundtrip")
        require(goal in GOALS, "未知海渊目标")
        data = m.setdefault("deepcave", {})
        return Route(s, data, goal).step()
    except Stop as e:
        return "STOP " + str(e)
    except (KeyError, AttributeError, ValueError, TypeError, IndexError, OverflowError, ZeroDivisionError):
        return "STOP 海渊观测缺失或数值无效"
