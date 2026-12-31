"""Ordinary lure, Bay rooms only. Propose one bounded segment from supplied data.

No controller, command transport, live observation, menus or player-data writes.
The CLI only reports static coverage, collision estimates or one JSON replay.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
from pathlib import Path
import re
import sys

if __package__:
    from . import angler, fishroute as fish
else:
    import angler
    import fishroute as fish

ATLAS = Path(__file__).resolve().parents[1] / "Atlas"
_pilot = str(ATLAS / "Pilot")
_inserted = _pilot not in sys.path
if _inserted:
    sys.path.insert(0, _pilot)
try:
    import navigator
    import pilot
    from field import Field, FOOT
finally:
    if _inserted:
        sys.path.pop(0)

SUB = fish.SUB
TOWN, KELP = "Bay_01", "Bay_Cave_01"
OBSERVE = fish.OBSERVE.replace("room bag", "room near map scan bag") + ",HeroCorpseMoneyPool"
TRAVEL = json.loads((ATLAS / "travel.json").read_text(encoding="utf-8-sig"))["sub"]
ROOMS = json.loads((ATLAS / "rooms.json").read_text(encoding="utf-8-sig"))

# The travel exit is above the front platform, not the middle of the hatch.
DECK = {"Bay_Mansion": "Bay Mansion", "Bay_Island_Twins": "Bay Twins",
        "Bay_Island_Clam": "Bay Clam", "Bay_Island_Test": "Bay Reef Left",
        "Bay_Island_Tavern": "Bay Tavern", "Bay_Fort_01": "Bay Fort",
        "Bay_Island_Pillars": "Bay Pillars", TOWN: "Bay Left", KELP: "Bay Kelp Entrance"}
# bank = room chain, group, [stance x, transform y], facing
BANK = {
    TOWN + ".right": ((TOWN,), "Bay Town", (62., 9.613), 1),
    KELP + ".right": ((KELP,), "Bay Kelp Upper", (79., 31.583), 1),
    "Bay_04": ((TOWN, "Bay_03", "Bay_04"), "Swamp Bilewater Low", (106., 12.553), -1),
    "Bay_05": ((TOWN, "Bay_02", "Bay_05"), "White Lake Descent", (74., 59.553), -1),
    "Bay_06": ((TOWN, "Bay_02", "Bay_06"), "Swamp Bilewater Pens Outer", (57., 10.893), -1),
}
# One known passage per directed pair. No implicit use of the other top exits.
PASSAGES = {
    (TOWN, "Bay_03"): ("left1", (23.5, 34.553)),
    ("Bay_03", "Bay_04"): ("left1", (1.5, 82.553)),
    ("Bay_04", "Bay_03"): ("right1", (308.5, 9.553)),
    ("Bay_03", TOWN): ("right1", (27.5, 45.553)),
    (TOWN, "Bay_02"): ("top1", (146., 98.577)),
    ("Bay_02", TOWN): ("bot1", (40.5, 5.553)),
    ("Bay_02", "Bay_05"): ("top1", None),  # no confirmed takeoff under this exit
    ("Bay_05", "Bay_02"): ("bot1", (70.5, 5.626)),
    ("Bay_02", "Bay_06"): ("left1", (.81, 81.553)),
    ("Bay_06", "Bay_02"): ("right1", (88.5, 23.553)),
}
PRIMARY = ("Bay_Mansion", "Bay_Island_Twins", "Bay_Island_Clam", "Bay_Island_Test")
WEST_LEDGE = (186.5, 9.553)
BREAK_WALL = (7.5, 81.553)
HIGH_LEDGE = (106.5, 127.631)


class Stop(ValueError):
    pass


def _ensure(ok, why):
    if not ok:
        raise Stop(why)


def _gate(scene, name):
    rows = [g for g in ROOMS[scene]["gates"] if g["name"] == name and g["active"]]
    _ensure(len(rows) == 1, "离线门点没有唯一对应项")
    return rows[0]


def _dock(port):
    destination = next(t for t in TRAVEL if t["room"] == port and t["active"])
    hatch = _gate(port, "bot_sub")
    _ensure(hatch["target"] == SUB and hatch["entry"] == "top1", "返艇门点不符")
    # The deck centre and rear are independently checked against terrain boxes
    # during static review. Every actual pose must still snap to the input map.
    front = destination["x"], round(destination["y"] - .167, 3)
    rear = round(2*hatch["x"] - destination["x"], 3), round(destination["y"] - .222, 3)
    return front, rear, (hatch["x"], hatch["y"])


def _station(name):
    if name in BANK:
        return BANK[name]
    _ensure(name in DECK, "需要明确指定普通饵钓站 station")
    return (name,), DECK[name], _dock(name)[0], -1


def _ids(room, group=None):
    return set().union(*(fish._allowed(p, 0) for p in fish.POOLS.get(room, ())
                         if group is None or p["group"] == group))


def coverage_bounds():
    """Pool-count upper bounds with no travel, access or RNG penalties."""
    groups = {frozenset(fish._allowed(row, 0)) for r, pools in fish.POOLS.items()
              if r.startswith("Bay_") for row in pools}
    maximal = [s for s in groups if not any(s < t for t in groups)]
    return [max(len(set().union(*picks)) for picks in itertools.combinations(maximal, k))
            for k in range(1, 8)]


def itinerary(known=(), *, goal=22, right_pool=True, deep=False):
    """Nominal order. Count only ordinary species, including already credited ones."""
    known = set(known)
    _ensure(known <= fish.ALL and goal in (22, 36), "物种编号或交付目标无效")
    order = PRIMARY + (KELP + ".right" if right_pool else KELP, "Bay_04", "Bay_05", "Bay_06")
    if deep:
        order += (fish.CAVE,)
    projected = set(known)
    stops = []
    for name in order:
        if len(projected) >= goal:
            break
        if name == fish.CAVE:
            chain, group = (KELP, fish.CAVE), "Bay Kelp Deep"
        else:
            chain, group, _, _ = _station(name)
        missing = _ids(chain[-1], group) - projected
        if not missing:
            continue
        projected.update(missing)
        stops.append(dict(station=name, port=chain[0], scene=chain[-1], group=group,
                          targets=sorted(missing), total=len(projected), has_station=name != fish.CAVE))
    sea = set().union(*(_ids(r, g) for r, g in DECK.items() if r != KELP))
    mouths = sea | _ids(KELP, DECK[KELP])
    coves = mouths | _ids(KELP)
    shallow = coves | _ids("Bay_04") | _ids("Bay_05") | _ids("Bay_06")
    bay = set().union(*(_ids(r) for r in fish.POOLS if r.startswith("Bay_")))
    return dict(goal=goal, known=len(known), stops=stops, projected=len(projected),
                shortfall=max(0, goal - len(projected)), bay_shortfall=max(0, goal - len(known | bay)),
                ceilings=dict(sea=len(sea), decks=len(mouths), ports=len(coves),
                              without_deep=len(shallow), bay=len(bay)), ordinary_bay_ids=sorted(bay))


def key_handoff(snapshot, *, variant="compact", early_moor=False, max_casts=4):
    """Translate the next key objective to one station's existing planner input."""
    objective = fish.plan(snapshot, goal="key", variant=variant, early_moor=early_moor)
    if objective.get("executor") != "harbor_route" or objective["kind"] != "fish":
        return objective
    station = objective["station"]
    chain, group, _, _ = _station(station)
    _ensure(chain[-1] == objective["scene"] and set(objective["targets"]) <= _ids(chain[-1], group),
            "海港钓站与路线目标不符")
    return dict(objective, port=chain[0], memory=dict(station=station, goal="trip",
                until=22 if objective["phase"] == 1 else 36,
                targets=objective["targets"], max_casts=max_casts))


def _casts(world, xy, side, bounds):
    """Geometric candidates. Leave .55 units on either side of the splash."""
    trials = []
    for left, right, surface in bounds:
        for key, vx, vy in angler._RANGES:
            x = angler._arc(*xy, side, surface, vx, vy, world)
            if x is not None and left + .55 < x < right - .55:
                trials.append(dict(distance=key, x=round(x, 2), y=round(surface, 2)))
    return trials


def _water(left, right, height):
    # This obstacle exists only in the planning copy. A dry perch must never
    # be reached by treating the floor below the water as a walking surface.
    return dict(name="water surface", layer="Hazard", trigger=True, hazard=True,
                bounds=[left, height-.22, right, height], paths=None, oneway=False)


def _dry(s):
    pools = s["waters"]["pools"]
    water = [_water(p["Left"], p["Right"], p["Y"]) for p in pools]
    return dict(s, map=dict(s["map"], rows=s["map"]["rows"] + water))


def review():
    """Optional local Atlas audit. Never turn a partial trace into a whole leg."""
    result = dict(route22=itinerary(), route36=itinerary(goal=36, deep=True),
                  upper_by_pool_count=coverage_bounds(), stations={}, legs=[])
    worlds = {}
    for name in (*DECK, *BANK):
        chain, group, pos, side = _station(name)
        scene = chain[-1]
        if scene not in worlds:
            worlds[scene] = Field.atlas(scene)
        w = worlds[scene]
        bounds = [b for p in fish.POOLS[scene] if p["group"] == group for b in p["bounds"]]
        stern = _dock(name)[1] if name in DECK else None
        checks = []
        for xy in (pos, stern):
            if not xy:
                continue
            platform = w.snap(*xy, .03, .12)
            line = _casts(w, xy, side, bounds) if platform else []
            checks.append(dict(stance=list(xy), support=platform.span() if platform else None, casts=line))
        result["stations"][name] = dict(scene=scene, group=group, ordinary=sorted(_ids(scene, group)),
                                        hatch=list(_dock(chain[0])[2]), side=side, checks=checks)
    for room in ("Bay_02", "Bay_03"):
        worlds[room] = Field.atlas(room)
    for scene, w in worlds.items():
        for p in fish.POOLS.get(scene, ()):
            for left, right, height in p["bounds"]:
                w.add(_water(left, right, height)["bounds"], "hazard", False, "water")
        w.platforms.clear()
        w.finish()
    # Starts just inside the entrance, after regaining control. Do not equate
    # these test poses with the actual landing generated by a scene transition.
    legs = [(TOWN, _dock(TOWN)[0], BANK[TOWN+".right"][2]),
            (TOWN, _dock(TOWN)[0], (23.5, 34.553)), ("Bay_03", (27.5, 45.553), (1.5, 82.553)),
            ("Bay_04", (308.5, 9.553), BANK["Bay_04"][2]),
            ("Bay_04", (308.5, 9.553), WEST_LEDGE),
            (TOWN, _dock(TOWN)[0], (146., 98.577)), ("Bay_02", (40.5, 5.553), (.81, 81.553)),
            ("Bay_02", (40.5, 5.553), BREAK_WALL), ("Bay_02", (40.5, 5.553), HIGH_LEDGE),
            ("Bay_02", (40.5, 5.553), None), ("Bay_05", (70.5, 5.626), BANK["Bay_05"][2]),
            ("Bay_06", (88.5, 23.553), BANK["Bay_06"][2]),
            (KELP, _dock(KELP)[0], BANK[KELP+".right"][2])]
    for scene, first, last in legs:
        skills = ["double", "dash", "wall"]
        if (ATLAS / "clearance" / (scene + ".json")).is_file():
            skills.append("soar")
        for start, end in ((first, last), (last, first)):
            rec = dict(scene=scene, start=start, end=end, status="unresolved")
            if start and end:
                plan = pilot.plan(worlds[scene], start, end, skills, silk=2, limit=100)
                rec["status"] = plan["status"]
                if plan["status"] == "candidate":
                    rec["segments"] = [dict(action=x["action"], end=x["end"]) for x in plan["segments"]]
            result["legs"].append(rec)
    return result


def _read_gate(room, name, dest, entry, *, allow_closed=False):
    expected = _gate(room["scene"], name)
    found = [g for g in room["gates"] if g["name"] == name]
    _ensure(len(found) == 1, "缺少唯一门点 " + name)
    g = found[0]
    _ensure(g["to"] == dest and g["gate"] == entry and g["door"] is False,
            "门点目标未确认，先核对停靠房间 " + dest)
    _ensure(g["closed"] is False or (allow_closed and g["closed"] is True), "门点未开放 " + name)
    xy = navigator.xy(g["xy"])
    _ensure(math.dist(xy, (expected["x"], expected["y"])) <= .36, "实际门点偏离已知位置 " + name)
    return xy, g["closed"]


class _Trip:
    def __init__(self, s, m):
        self.s = s
        self.station = m["station"]
        self.chain, self.group, self.bank, self.side = _station(self.station)
        self.port = self.chain[0]
        self.goal = m.get("goal", "approach")
        _ensure(self.goal in ("approach", "trip", "return"), "目标须为 approach、trip 或 return")
        self.a = m.setdefault("harbor", {})
        a = self.a
        _ensure(not a.get("stop"), a.get("stop", "路线已停止"))
        self.until = m.get("until", 60)
        _ensure(type(self.until) is int and 1 <= self.until <= 60, "钓站目标数量无效")
        request = [self.station, self.goal, m.get("max_casts", 3), list(m.get("targets", ())), self.until]
        _ensure(a.setdefault("request", request) == request, "更换路线参数时需重置局部记录")
        self.cap = request[2]
        _ensure(type(self.cap) is int and 1 <= self.cap <= 24, "投竿上限须为 1 至 24")
        possible = _ids(self.chain[-1], self.group)
        self.targets = set(m.get("targets", possible))
        _ensure(self.targets and self.targets <= possible and all(type(i) is int for i in self.targets),
                "目标须为该池普通饵可钓的图鉴编号")
        st, room, near = s["state"], s["room"], s["near"]
        frame = st["frame"]
        _ensure(type(frame) is int and frame > a.get("frame", -1), "观测帧未更新")
        a["frame"] = frame
        self.scene, raw = st["scene"], st["state"]
        _ensure(self.scene in (*self.chain, SUB), "偏离指定钓站通路")
        _ensure(self.scene == room["scene"] == near["scene"] == s["map"]["room"] == s["waters"]["scene"],
                "房间、近场、地图或水面观测不同步")
        _ensure(st["connected"] is True and st["current"] == "" and not st.get("key")
                and st["remaining"] == 0, "控制器断开或输入仍在进行")
        _ensure(raw.startswith(self.scene + " PLAYING ") and not st.get("autoPaused")
                and not re.search(r"/pause|Menu|Options|SaveProfile|ClearSave|Inventory|Remap|Delete|Quit", raw),
                "暂停或菜单中，不继续本段")
        _ensure(not re.search(r"manual menu|safety |input timeout|wrong room|route stopped|error |disconnect",
                              s.get("last", ""), re.I), "上一段中断，需重新检查")
        _ensure(room["movement"] == "native" and room["player"]["mode"] == "Off", "只用于原生移动和普通模式")
        _ensure(s["progress"]["UnlockedBaySubmersible"] is True and s["progress"]["HeroCorpseMoneyPool"] == 0,
                "未确认泅海号或仍有丝茧待回收")
        _ensure(self.scene != TOWN or s["progress"].get("BayTownAssaultIsActive") is False,
                "纺络湾袭击状态未确认结束")
        _ensure(s["waters"]["lure"] == -1 and isinstance(s["waters"]["pools"], list), "需未筛饵的水面快照")
        for w in s["waters"]["pools"]:
            _ensure(w["Scene"] == self.scene and w["Left"] < w["Right"] and
                    all(math.isfinite(w[k]) and abs(w[k]) < 5000 for k in ("Left", "Right", "Y")),
                    "水面位置或来源无效")
        if self.scene in fish.POOLS:
            _ensure(s["waters"]["pools"], "没有确认本房水面")
        self.obs = navigator.observe(s, None)
        self.xy = self.obs.pos
        self.x, self.y = self.xy
        self.hp = self.obs.hp
        _ensure(math.dist(self.xy, navigator.xy(near["here"])) <= .55, "近场观测偏移")
        _ensure(self.hp >= 4 and self.hp >= a.get("hp", 4), "血量不足或上一段受伤")
        a["hp"] = self.hp
        _ensure(self.obs.grounded and not self.obs.locked and " ok " in raw
                and math.hypot(*navigator.xy(st["velocity"])) < .8, "未落地站稳或角色未回控")
        _ensure(not set(st["flags"]) & set("SH!AJDBV2RFP"), "游泳、受击或仍有动作")
        _ensure(isinstance(near["samples"], list) and isinstance(room["foes"], list), "缺少附近危险观测")
        for hit in near["samples"]:
            if hit.get("risk", 0):
                ox, oy = navigator.xy(hit["xy"])
                width, height = navigator.xy(hit["size"])
                _ensure(abs(ox-self.x) > width/2 + 1.25 or abs(oy-self.y) > height/2 + 2.,
                        "当前站位接近伤害判定")
        _ensure(all(min(t.distance(self.xy), t.distance(self.xy, .45)) > 5
                    for t in navigator.threats(self.obs)), "附近有敌人或动态危险")
        self.world = Field.snapshot(s["map"])
        self.floor = self.world.snap(*self.xy, .09, .22)
        _ensure(self.floor is not None, "当前站位未找到地面支撑")
        self.facing = -1 if " g<" in raw else 1 if " g>" in raw else 0
        _ensure(self.facing, "朝向未知")
        expected = a.pop("expected", None)
        if a.pop("above_hatch", False) and self.scene == SUB:
            expected = SUB
        if expected is not None:
            _ensure(self.scene == expected, "未完成预期换房 " + expected)
            a.pop("nav", None)
        elif a.get("scene"):
            _ensure(a["scene"] == self.scene, "出现非预期换房")
        a["scene"] = self.scene
        _, self.known, self.net = fish.inventory(s["fish"])
        _ensure(set(a.get("known", ())) <= self.known, "图鉴已有种类减少，需重新核对")
        a["known"] = sorted(self.known)
        self.missing = self.targets - self.known
        a["missing"] = sorted(self.missing)

    def issue(self, phase, text, *, destination=None, limit=3):
        a = self.a
        attempts = a.setdefault("attempts", {})
        key = self.scene + "/" + phase
        _ensure(attempts.get(key, 0) < limit and sum(attempts.values()) < 140, "本段尝试次数达到上限 " + phase)
        attempts[key] = attempts.get(key, 0) + 1
        a["phase"] = phase
        if destination:
            a["expected"] = destination
        if text.startswith("here="):
            _ensure(text.startswith("here=" + self.scene + " check="), "子规划器起点守卫缺失")
            return text
        return f"here={self.scene} {navigator.check(self.x, self.y, self.hp, True, .22, .22, .28)} {text}"

    def move(self, dest, tag, tolerance=.34):
        """Use only an entirely linked dry leg. Recompute after every segment."""
        _ensure(dest is not None, "缺少已确认的起跳平台")
        if math.dist(dest, self.xy) <= tolerance:
            return None
        view = _dry(self.s)
        skills = set(self.obs.skills)
        if self.s["progress"].get("hasSuperJump") is False:
            skills.discard("soar")
        if (self.s["progress"].get("hasSuperJump") is True
                and self.obs.player.get("hasSuperJump") is not False):
            skills.add("soar")
        reserve = 1 if self.missing and self.goal != "return" else 0
        silk = min(2, max(0, self.obs.silk - reserve))
        world = Field.snapshot(view["map"])
        _ensure(world.snap(*dest, .16, .28) is not None, tag + "未确认终点平台")
        direct = pilot.plan(world, self.xy, dest, skills, silk=silk, limit=100)
        _ensure(direct["status"] == "candidate", tag + "干地路线未连通，停止在本段起点")
        cmd = navigator.navigate(view, self.a.setdefault("nav", {}), *dest, skills=skills,
                                 tolerance=tolerance, min_hp=4, max_retries=2, combat=False,
                                 silk_reserve=reserve, max_steps=48, search_limit=100,
                                 expected_scene=self.scene)
        _ensure(not cmd.startswith("STOP"), "导航中止 " + cmd[4:].strip())
        _ensure(cmd != "DONE", "导航到点与实际位置不符")
        return self.issue(tag, cmd, limit=48)

    def clear(self, x, y, gate):
        left, right = sorted((self.x, x))
        bottom, top = sorted((self.y, y))
        for _, _, _, _, kind, name in self.world.window(left-.28, bottom-FOOT+.09, right+.28, top+.54):
            _ensure(kind == "oneway" and y > self.y or kind == "gate" and name == gate,
                    "门前净空不足或包含其他触发区")
        for t in navigator.threats(self.obs):
            _ensure(t.distance((x, y)) > 4, "出口处有危险")

    def cabin(self):
        (x, y), _ = _read_gate(self.s["room"], "top1", self.port, "bot_sub")
        _ensure(19.9 <= self.x <= 28.3 and abs(self.y - 8.413) < .32, "未在艇内已知地板上")
        if self.goal == "return" or not self.missing or len(self.known) >= self.until:
            return "DONE"
        action = self.move((x, 8.413), "对准顶舱", .25)
        if action:
            return action
        self.clear(x, y, "top1")
        _ensure(3.8 < y - self.y < 5.4, "舱内跳跃高度不匹配")
        return self.issue("跳出顶舱", f"540:j:scene 3800:-:in={self.port} 680:-:control 170:-",
                          destination=self.port, limit=1)

    def passage(self, dest):
        name, perch = PASSAGES[self.scene, dest]
        gate = _gate(self.scene, name)
        (gx, gy), _ = _read_gate(self.s["room"], name, dest, gate["entry"])
        _ensure(gate["target"] == dest, "离线门点目标不符")
        if self.scene == "Bay_02" and dest == "Bay_06" and self.x > 6:
            barrier = any(kind == "solid" and "breakable wall" in label.lower()
                          for *_, kind, label in self.world.window(1.4, 80.1, 6.2, 85.7))
            if barrier:
                action = self.move(BREAK_WALL, "到达西门墙前")
                if action:
                    return action
                raise Stop("西门前可破坏墙仍在，先核对并处理挡墙")
        if perch is None:
            # The high exit in Bay_02 has no reliable platform in the static
            # survey. Only a measured takeoff directly underneath is accepted.
            candidates = [p for p in self.world.platforms if p.margin(gx) > .6 and 2 < gy-p.y < 8.6]
            if not candidates and self.y < HIGH_LEDGE[1]-.35:
                action = self.move(HIGH_LEDGE, "接近上层平台")
                if action:
                    return action
            _ensure(len(candidates) == 1, "高门下未见唯一可起跳平台")
            perch = (gx, candidates[0].y)
        approach = self.move(perch, "接近" + name, .24)
        if approach:
            return approach
        if name.startswith(("left", "right")):
            direction = "l" if name.startswith("left") else "r"
            _ensure(abs(self.y-gy) < 1 and abs(self.x-gx) < 2.7, "水平出口距离异常")
            _ensure(abs(self.floor.limit(gx) - gx) <= .91, "出口前地面有缺口")
            self.clear(gx, self.y, name)
            keys = f"530:{direction}:scene"
        elif name.startswith("top"):
            _ensure(abs(self.x-gx) < .32 and 1.8 < gy-self.y < 9., "顶门起跳点不符")
            self.clear(self.x, gy, name)
            if gy-self.y < 5.35:
                keys = "540:j:scene"
            else:
                _ensure("double" in self.obs.skills, "顶门需要已解锁二段跳")
                keys = "405:j 65:- 430:j:scene"
        else:
            _ensure(abs(self.x-gx) < 4 and 2.5 < self.y-gy < 7, "下口位置不符")
            self.clear(gx, self.y, name)
            # Check the vertical shaft separately from the approach platform.
            _ensure(not any(not (k == "gate" and label == name)
                            for *_, k, label in self.world.window(gx-.38, gy, gx+.38, self.y+.4)),
                    "下口通道有挡板、平台或危险")
            keys = f"850:~{gx}:scene"
        return self.issue("通过" + name, keys + f" 3300:-:in={dest} 920:-:control 230:-",
                          destination=dest, limit=1)

    def board(self):
        (hx, hy), closed = _read_gate(self.s["room"], "bot_sub", SUB, "top1", allow_closed=True)
        front, rear, _ = _dock(self.port)
        if abs(self.x-hx) > 5.3 or abs(self.y-front[1]) > .35:
            action = self.move(front, "回到艇顶")
            if action:
                return action
        _ensure(rear[0]-1.15 < self.x < front[0]+1.15 and abs(self.y-hy-3.35) < .34,
                "未确认站在艇顶")
        if abs(self.x-hx) > .34:
            self.clear(hx, self.y, "bot_sub")
            # The opening may appear before reaching the centre. A gap outside
            # the observed hatch is never treated as an invitation to drop.
            for i in range(21):
                x = self.x + (hx-self.x)*i/20
                if abs(x-hx) > 1.73 or closed:
                    _ensure(self.world.snap(x, self.y, .32, .17), "返艇路径穿过未确认空隙")
            self.a["above_hatch"] = True
            return self.issue("走到舱口", f"980:~{hx}:scene 1150:-:control 240:-", limit=2)
        _ensure(not closed, "舱盖仍关着，未看到可用返艇门")
        _ensure(self.s["near"]["prompt"] is False, "舱口有其他交互提示，不按下")
        _ensure(any("hatch collider" in row.get("name", "").lower()
                    and row["bounds"][0] < hx < row["bounds"][2]
                    and abs(row["bounds"][3]+FOOT-self.y) < .2 for row in self.s["map"]["rows"]),
                "未确认脚下为舱盖")
        return self.issue("下舱", "65:d 144:- 3600:-:in=Bay_Submersible 810:-:control 230:-",
                          destination=SUB, limit=1)

    def pool(self):
        lava = getattr(self, "lure", 0) == 1
        candidates = [w for w in self.s["waters"]["pools"] if w["Group"] == self.group
                      and w["Fallback"] is False and w["Lava"] is lava and w.get("Abundance", -1) != 0]
        _ensure(candidates, "未见可核对的目标鱼群或余量为零")
        bounds = []
        for w in candidates:
            ids = {fish.BOOK[n]["id"] for n in w["Species"]}
            expected = (set().union(*(fish._allowed(p, 1) for p in fish.POOLS[self.scene]
                                      if p["group"] == self.group)) if lava else _ids(self.scene, self.group))
            _ensure(self.missing <= ids and ids - fish.BLUE == expected,
                    "目标物种与现场鱼群不符")
            if "Needed" in w:
                _ensure({fish.BOOK[n]["id"] for n in w["Needed"]} == ids - self.known,
                        "鱼群和鱼网采样不一致")
            bounds.append((w["Left"], w["Right"], w["Y"]))
        return bounds

    def prepare(self):
        bounds = self.pool()
        if self.scene == "Bay_04" and self.x > WEST_LEDGE[0]+.4:
            action = self.move(WEST_LEDGE, "抵达长水道东岸")
            if action:
                return action
        if self.station in DECK:
            front, rear, _ = _dock(self.port)
            self.bank = min((front, rear), key=lambda pt: math.dist(pt, self.xy))
        if math.dist(self.bank, self.xy) > .58:
            action = self.move(self.bank, "前往钓位")
            if action:
                return action
        _ensure(self.floor.margin(self.x) >= .27, "台面边缘没有转身余量")
        _ensure(self.s["near"]["prompt"] is False, "钓位附近有交互提示")
        if self.facing != self.side:
            _ensure(self.floor.margin(self.x+self.side*.49) > .08, "转身方向缺少连续地面")
            self.clear(self.x+self.side*.49, self.y, "")
            return self.issue("面向水池", "38:" + ("l" if self.side < 0 else "r") + " 235:-", limit=2)
        shots = _casts(self.world, self.xy, self.side, bounds)
        _ensure(shots, "当前朝向没有净空充足的落点")
        self.a["bank"] = dict(scene=self.scene, xy=list(self.xy), group=self.group, side=self.side,
                              targets=sorted(self.missing), casts=shots)
        if self.goal == "approach":
            return "DONE"
        _ensure(self.a.get("casts", 0) < self.cap, "本次投竿上限，需核对余种")
        self.a["rod"] = dict(single_cast=True, targets=sorted(self.missing), min_hp=4, max_casts=1)
        return self.rod(first=True)

    def rod(self, first=False):
        rod = self.a["rod"]
        text = angler.plan(self.s, rod)
        run = rod.get("angler", {})
        if first:
            _ensure(not text.startswith("STOP"), text[5:])
            aim = run.get("aim", {})
            _ensure("?auto," in text and aim.get("side") == self.side
                    and aim.get("pool", "").startswith(self.group + "@")
                    and any(c["distance"] == aim["range"] and abs(c["x"] - aim["landing_x"]) <= .05
                            for c in self.a["bank"]["casts"]), "单竿策略未对准已验证水面")
            self.a["casts"] = self.a.get("casts", 0) + 1
            return self.issue("投线", text, limit=self.cap)
        if text == "DONE" or text.startswith("STOP"):
            # A single cast stops at its own boundary even when it caught
            # something valid but did not finish the entire requested pool.
            item = run.get("report", {}).get("confirmed")
            _ensure(item in fish.BOOK and run.get("outcome") in ("new", "duplicate")
                    and "pending" not in run and (text == "DONE" or text.startswith("STOP 单竿结束")),
                    text[5:] if text.startswith("STOP") else "单竿未核实拾取")
            self.a.setdefault("catches", []).append(fish.BOOK[item]["id"])
            self.a.pop("rod")
            return None
        return self.issue("核对单竿", text, limit=24)

    def run(self):
        if self.a.get("rod"):
            action = self.rod()
            if action:
                return action
        outbound = self.goal != "return" and bool(self.missing) and len(self.known) < self.until
        if outbound:
            _ensure(self.net < 99, "鱼网已满，先回庄园交付")
            _ensure(self.obs.silk >= 1, "投线需要 1 丝")
            bait = self.s["progress"]["LinecasterToolState"]
            _ensure(type(bait) is int and bait == 0, "需先在长椅装备普通饵")
            tools = [t for t in self.s["bag"]["tools"] if t["name"] == "Linecaster"]
            _ensure(len(tools) == 1 and tools[0]["owned"] is True and tools[0]["equipped"] is True
                    and self.s["waters"].get("slot") in ("f", "uf", "df"), "没有确认投线器红槽")
        if self.scene == SUB:
            return self.cabin()
        if self.scene == self.port:
            _read_gate(self.s["room"], "bot_sub", SUB, "top1", allow_closed=True)
        index = self.chain.index(self.scene)
        if outbound:
            if index < len(self.chain)-1:
                return self.passage(self.chain[index+1])
            return self.prepare()
        if self.goal == "approach":
            return "DONE"
        if index:
            return self.passage(self.chain[index-1])
        return self.board()


def plan(snapshot, memory):
    """Return one normal input proposal, DONE or a latched STOP. Never submit it."""
    try:
        return _Trip(snapshot, memory).run()
    except (Stop, navigator.Unsafe) as exc:
        reason = str(exc)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, OverflowError, StopIteration):
        reason = "快照、鱼网或规划参数不完整"
    if isinstance(memory, dict) and isinstance(memory.get("harbor"), dict):
        memory["harbor"]["stop"] = reason
    return "STOP " + reason


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", action="store_true", help="核对本地 Atlas 水域、平台和双向通路")
    mode.add_argument("--stdin", action="store_true", help="从标准输入接收 snapshot 和 memory，输出单段候选")
    parser.add_argument("--goal", type=int, choices=(22, 36), default=22)
    parser.add_argument("--known", type=int, nargs="*", default=[])
    parser.add_argument("--left-only", action="store_true", help="海渊只计入口左池")
    parser.add_argument("--deep", action="store_true", help="额外计入隐藏池上限，不生成该段移动")
    args = parser.parse_args()
    if args.review:
        result = review()
    elif args.stdin:
        doc = json.load(sys.stdin)
        result = dict(proposal=plan(doc["snapshot"], doc["memory"]), memory=doc["memory"])
    else:
        result = itinerary(args.known, goal=args.goal, right_pool=not args.left_only, deep=args.deep)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
