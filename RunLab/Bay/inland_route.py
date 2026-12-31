"""Offline mainland fishing and conditional shortest room routes back to Bay.

Only public Atlas/Bay tables, supplied snapshots and local planner modules.
Never submits input, reads a session, selects a travel menu or changes game data.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import heapq
import itertools
import json
import math
import re
import sys

if __package__:
    from . import harbor_route as harbor
else:
    import harbor_route as harbor

fish, nav, pilot = harbor.fish, harbor.navigator, harbor.pilot
Field, Stop, require = harbor.Field, harbor.Stop, harbor._ensure
_folder = str(harbor.ATLAS / "Pilot")
sys.path.insert(0, _folder)
try:
    import reach
finally:
    sys.path.pop(0)

PORT, AQ, LAKE = "Bay_01", "Bellway_Aqueduct", "Aqueduct_05"
OBSERVE = harbor.OBSERVE + ",BayReturnOnewayWall,bay04_brokeReturnWall"
DEMO15 = tuple(range(1, 12)) + tuple(range(15, 19))
DEMO22 = DEMO15 + (50, 51, 52, 54, 57, 58, 59)

# location, water group, standing transform, side. Additional groups may occur in
# the same room; their species are deliberately never substituted for each other.
BANKS = {
    "lake": (LAKE, "White Lake", (198.5, 7.553), 1),
    "canal": (LAKE, "Swamp Aqueduct High", (41.5, 11.530), -1),
    "drain": ("Aqueduct_03", "Swamp Aqueduct Low", (213., 7.633), 1),
    "duct": ("Aqueduct_06", "Swamp Aqueduct High", (124., 9.453), 1),
    "grove": ("Shellwood_19", "Shellwood High", (45., 6.560), -1),
    "forest": ("Shellwood_16", "Shellwood Low", (6., 10.553), 1),
    "woods": ("Shellwood_04b", "Shellwood Low", (201.5, 7.55), -1),
    "moss": ("Bonegrave", "Bonegrave", (239., 7.553), 1),
    "cavern": ("Tut_02", "Moss", (63., 12.553), -1),
    "moor": ("Greymoor_16", "Greymoor Low", (90., 8.553), -1),
    "swamp": ("Shadow_04", "Swamp Bilewater Low", (72.5, 7.553), -1),
    "snow": ("Peak_02", "Peak Low", (51., 8.553), -1),
    "ice": ("Peak_05e", "Peak High", (61., 44.564), 1),
    "slab": ("Slab_03", "Slab", (3., 6.553), 1),
    "wisp": ("Wisp_02", "Greymoor Wisp", (120.5, 15.553), 1),
}
# Primary travel NPC projected onto a measured/expected station floor. The NPC
# may be in a non-repositioned additive layer. Actual standing support is required.
BELL = {AQ: (51.68, 22.553), "Shellwood_19": (58.11, 6.560), "Bellway_04": (69.48, 9.553),
        "Bellway_01": (71.81, 9.583), "Bellway_Shadow": (51.68, 22.553),
        "Slab_06": (44.41, 6.707)}
# Paired gates, with one approach on each side. None means a real takeoff floor
# is needed, not a licence to cross an unobserved shaft.
PAIRS = [
    (PORT, "top1", (146., 98.577), "Bay_02", (40.5, 5.553)),
    ("Bay_02", "top1", None, "Bay_05", (70.5, 5.626)),
    ("Bay_05", "left1", (4.5, 138.553), LAKE, (329.8, 16.553)),
    (LAKE, "left1", (12.5, 17.553), "Aqueduct_03", (257., 14.813)),
    ("Aqueduct_03", "left1", (3., 11.553), "Aqueduct_02", (26.5, 6.553)),
    ("Aqueduct_02", "right2", (27.5, 100.553), AQ, (38., 22.553)),
    ("Aqueduct_03", "top1", (85., 36.543), "Aqueduct_06", (20., 5.553)),
    ("Aqueduct_06", "left1", (3., 108.553), AQ, (93., 70.553)),
    ("Bellway_01", "left1", (34.5, 28.553), "Bonetown", (265.47, 7.553)),
    ("Bonetown", "left2", (9., 7.553), "Bonegrave", (306.5, 20.553)),
    ("Bonetown", "bot2", (192., 5.553), "Tut_01", None),
    # The lower pair also serves the return after dropping to the low shelf.
    ("Tut_01", "left3", (1.5, 11.553), "Tut_02", (148.5, 11.553)),
    ("Bellway_04", "bot1", (27.5, 3.553), "Greymoor_16", (157., 55.553)),
    ("Bellway_04", "left1", (1.5, 20.553), "Greymoor_05", (95.5, 5.553)),
    ("Greymoor_05", "left2", (1.5, 6.553), "Greymoor_06", (38.5, 38.553)),
    ("Greymoor_06", "top1", None, "Wisp_04", (13.5, 5.553)),
    ("Wisp_04", "left1", (1.5, 19.553), "Wisp_02", (228.5, 18.553)),
    ("Shellwood_19", "right1", (125.5, 6.553), "Shellwood_03", (1.5, 123.553)),
    ("Shellwood_03", "right3", (38.5, 12.553), "Shellwood_16", (1.5, 10.553)),
    ("Shellwood_03", "left3", (1.5, 18.553), "Shellwood_04b", (228., 7.553)),
    ("Slab_06", "left1", (1.5, 7.553), "Peak_01", (98.5, 67.553)),
    ("Peak_01", "left4", (1.5, 70.553), "Peak_02", (98.5, 10.553)),
    ("Peak_02", "left3", (1.5, 198.553), "Peak_05e", (113.5, 7.553)),
    ("Slab_06", "top1", (66., 31.70), "Slab_05", (60.5, 3.553)),
    ("Slab_05", "right1", (97., 9.547), "Slab_03", (1.5, 80.553)),
    ("Bellway_Shadow", "left1", (21., 22.553), "Shadow_04", (76.5, 7.553)),
    ("Shadow_04", "right1", (66.5, 67.553), "Shadow_04b", (63.5, 67.553)),
    ("Shadow_04b", "right1", (183.5, 57.553), "Shadow_02", (1.5, 24.553)),
    ("Shadow_02", "right3", (68.5, 72.553), "Shadow_23", (1.5, 7.553)),
    ("Shadow_23", "right1", (49., 7.553), "Bay_04", (4.5, 10.553)),
    ("Bay_04", "right1", (308.5, 9.553), "Bay_03", (1.5, 82.553)),
    ("Bay_03", "right1", (27.5, 45.553), PORT, (23.5, 34.553)),
]
SHORTCUT = frozenset(("Bay_04", "Shadow_23"))

# Additional key-route rooms are opt-in. Keep the ordinary route and its
# six-station results reproducible. Dock_05 has no usable static bank.
KEY_BANKS = {
    "journal_woods": ("Shellwood_02", "Shellwood Low", (29., 6.944), -1),
    "dock": ("Dock_05", "Lava", None, None),
    "fields": ("Bone_East_07", "Lava Fields Left", (25.5, 7.028), -1),
    "forge": ("Bone_East_01", "Lava Dock High", (24.5, 7.553), 1),
    # Optional #29 after the key. No confirmed transit to this room yet.
    "forge_mid": ("Room_Forge", "Lava Dock Mid", (107., 7.553), 1),
}
ALL_BANKS = {**BANKS, **KEY_BANKS}
HOT_SITES = frozenset(("dock", "fields", "forge", "forge_mid"))
ALL_BELL = {**BELL, "Bellway_02": (83.71, 17.553), "Bellway_03": (69.374, 9.554)}
KEY_BENCH = ("Bellway_03", (49.4, 9.553))
KEY_PAIRS = [
    ("Shellwood_16", "right1", (81.5, 10.553), "Shellwood_02", (5., 11.553)),
    ("Bellway_02", "right1", (118.5, 40.553), "Bone_East_01", (1.5, 15.553)),
    ("Bone_East_01", "right2", (43.5, 34.553), "Dock_05", (2.5, 3.553)),
    ("Bellway_03", "left1", (1.5, 9.553), "Bone_East_07", (38.5, 87.553)),
]


def _connections(pairs):
    table = {}
    for room, name, at, dest, other in pairs:
        g = harbor._gate(room, name)
        h = harbor._gate(dest, g["entry"])
        require(g["target"] == dest and h["target"] == room and h["entry"] == name,
                "门点不能双向配对 " + room + "." + name)
        table[room, dest] = (g, at)
        table[dest, room] = (h, other)
    return table


DOORS = _connections(PAIRS)
ROOMS = {a for a, _ in DOORS}
ALL_DOORS = {**DOORS, **_connections(KEY_PAIRS)}
ALL_ROOMS = {a for a, _ in ALL_DOORS}


def species(site):
    scene, group, _, _ = ALL_BANKS[site]
    if site in HOT_SITES:
        return set().union(*(fish._allowed(p, 1) for p in fish.POOLS[scene] if p["group"] == group))
    return harbor._ids(scene, group)


def _edges(stations, west, blocked, *, key=False):
    available = ALL_BELL if key else BELL
    stations = set(available if stations is None else stations)
    require(stations <= available.keys(), "未知的钟道站")
    graph = defaultdict(list)
    for src, dst in (ALL_DOORS if key else DOORS):
        if not west and {src, dst} == SHORTCUT:
            continue
        if (src, dst) not in blocked:
            graph[src].append((dst, "gate"))
    for src, dst in itertools.permutations(sorted(stations), 2):
        if (src, dst) not in blocked:
            graph[src].append((dst, "travel"))
    return graph


def _link(edges, start, end):
    """One room transition per edge. Journey selection is never issued here."""
    queue, seen = [(start, [])], {start}
    for at, path in queue:
        if at == end:
            return path
        for dest, kind in edges[at]:
            if dest not in seen:
                seen.add(dest)
                queue.append((dest, path + [dict(kind=kind, scene=at, dest=dest)]))
    raise Stop(f"当前已开航点和通路无法连接 {start} 到 {end}")


def key_circuit(variant="compact", *, stations=None, west=False, blocked=()):
    """Static comparison, after depositing the seven coastal pools and receiving lava."""
    routes = fish.key_route(variant)
    graph = _edges(stations, west, set(blocked), key=True)
    at, lure, steps = PORT, 0, []
    given = set().union(*(set(r["targets"]) for r in routes[:7]))
    known = set(given)
    for row in routes[7:]:
        if row["lure"] != lure:
            require(row["lure"] == 1 and len(given) >= 22, "换饵顺序无效")
            steps.extend(_link(graph, at, KEY_BENCH[0]))
            at, lure = KEY_BENCH[0], 1
            steps.append(dict(kind="bench", scene=at, lure=1))
        steps.extend(_link(graph, at, row["scene"]))
        at = row["scene"]
        gain = species(row["site"]) - known
        require(gain == set(row["targets"]), "钓点物种与路线不一致")
        known |= gain
        steps.append(dict(kind="fish", scene=at, site=row["site"], lure=lure,
                          targets=sorted(gain), until=36))
    steps.extend(_link(graph, at, PORT))
    return dict(variant=variant, given=sorted(given), projected=len(known),
                transitions=sum(r["kind"] in ("gate", "travel") for r in steps),
                requires_dock_observation=any(r.get("site") == "dock" for r in steps),
                steps=[*steps, dict(kind="berth", scene=PORT, dest=harbor.SUB)])


def key_journey(snapshot, *, stations, variant="compact", early_moor=False, blocked=(), max_casts=8):
    """Compute the next objective from the actual ledger. No menu or key submission."""
    require(stations is not None, "请列出实际可用的钟道，未确认时传空列表")
    objective = harbor.key_handoff(snapshot, variant=variant, early_moor=early_moor, max_casts=max_casts)
    start = snapshot["state"]["scene"]
    require(start == snapshot["room"]["scene"], "当前场景与房间观测不符")
    kind, target = objective["kind"], objective.get("scene")
    if kind == "key_ready":
        return dict(objective=objective, steps=[])
    if objective.get("executor") == "harbor_route":
        if start in (*harbor._station(objective["station"])[0], harbor.SUB):
            return dict(objective=objective, steps=[], memory=objective["memory"])
        target = PORT
    elif kind in ("deposit", "claim_lava", "claim_key"):
        if start == target:
            return dict(objective=objective, steps=[])
        target = PORT
    elif kind == "bench" and target == KEY_BENCH[0] and objective["lure"] == 1:
        pass
    elif kind != "fish" or objective.get("executor") != "inland_route":
        return dict(objective=objective, steps=[])
    steps = []
    if start == harbor.SUB:
        if target == PORT:
            return dict(objective=objective, steps=[])
        harbor._read_gate(snapshot["room"], "top1", PORT, "bot_sub")
        steps.append(dict(kind="disembark", scene=start, dest=PORT))
        start = PORT
    if start not in ALL_ROOMS:
        return dict(objective=objective, steps=[], required_port=PORT)
    p = snapshot["progress"]
    west = p.get("BayReturnOnewayWall") is True or p.get("bay04_brokeReturnWall") is True
    edges = _edges(stations, west, set(blocked), key=True)
    steps.extend(_link(edges, start, target))
    if target == PORT:
        if objective.get("port") != PORT:
            steps.append(dict(kind="berth", scene=PORT, dest=harbor.SUB))
    elif kind == "bench":
        steps.append(dict(kind="bench", scene=target, lure=1))
    else:
        steps.append(dict(kind="fish", scene=target, site=objective["site"], targets=objective["targets"],
                          lure=objective["lure"], until=22 if objective["phase"] == 1 else 36))
    result = dict(objective=objective, steps=steps)
    if steps:
        result["memory"] = dict(step=steps[0], max_casts=max_casts)
    return result


def key_review():
    """Recheck the directed routes against the complete Atlas graph, not just PAIRS."""
    load = lambda p: json.loads((harbor.ATLAS / p).read_text(encoding="utf-8-sig"))
    graph, travel = load("graph.json"), load("travel.json")["bellway"]
    stations = {row["room"] for row in travel if row["active"]} & ALL_BELL.keys()
    require(stations == ALL_BELL.keys(), "钟道元数据与路线不匹配")
    edges = defaultdict(list)
    for src, rows in graph.items():
        for row in rows:
            if row["startup"] and row["status"] == "paired" and {src,row["target"]} != SHORTCUT:
                edges[src].append((row["target"],"gate"))
    for src, dest in itertools.permutations(sorted(stations),2):
        edges[src].append((dest,"travel"))
    counts = {}
    for variant in fish.KEY_FINISH:
        circuit = key_circuit(variant)
        stops = [PORT] + [s["scene"] for s in circuit["steps"] if s["kind"] in ("fish","bench")] + [PORT]
        costs = [len(_link(edges,src,dst)) for src,dst in zip(stops,stops[1:])]
        require(sum(costs) == circuit["transitions"], "全图和分段图的最短连通数不符")
        counts[variant] = dict(stops=stops, legs=costs, transitions=sum(costs), projected=circuit["projected"])
    # A launch needs actual dry ground and an unobstructed trajectory. A
    # positive catalogue weight cannot establish either of these conditions.
    maximum = max(harbor.angler._arc(0.,12.5,1,0.,vx,vy,None)
                  for _,vx,vy in harbor.angler._RANGES)
    lava = {}
    for scene, pools in fish.POOLS.items():
        bounds = [box for p in pools if p["group"] == "Lava" for box in p["bounds"]]
        if not bounds:
            continue
        world = Field.atlas(scene)
        terrain = load("terrain/" + scene + ".json")
        left = min(x[0] for x in terrain["floors"])
        right = max(x[1] for x in terrain["floors"])
        inside = outside = 0
        for plat in world.platforms:
            for n in range(math.ceil(plat.left * 4), math.floor(plat.right * 4)+1):
                x = n/4
                for side in (-1,1):
                    if plat.margin(x) < .52 or plat.margin(x - side*2.25) < .2:
                        continue
                    if harbor._casts(world, (x,plat.y), side, bounds):
                        if left <= x <= right:
                            inside += 1
                        else:
                            outside += 1
        x_max = max(p.right for p in world.platforms)
        lava[scene] = dict(bounds=bounds, floors=[left,right], max_standing_x=x_max,
                           max_cast_x=round(x_max+maximum,3), in_room_samples=inside,
                           outside_floor_samples=outside)
    legs = [("Bellway_03", ALL_BELL["Bellway_03"], KEY_BENCH[1]),
            ("Bellway_03", KEY_BENCH[1], (1.5,9.553)),
            ("Bellway_02", ALL_BELL["Bellway_02"], ALL_DOORS["Bellway_02", "Bone_East_01"][1]),
            ("Bone_East_07", (38.5,87.553), KEY_BANKS["fields"][2]),
            ("Bone_East_01", (1.5,15.553), KEY_BANKS["forge"][2]),
            ("Shellwood_16", (1.5,10.553), (81.5,10.553)),
            ("Shellwood_02", (5.,11.553), KEY_BANKS["journal_woods"][2])]
    checks = []
    for room, origin, dest in legs:
        w = Field.atlas(room)
        for pool in fish.POOLS.get(room, ()):
            for b in pool["bounds"]:
                w.add(harbor._water(*b)["bounds"], "hazard", False, "water")
        w.platforms.clear()
        w.finish()
        for a,b in ((origin,dest),(dest,origin)):
            status, soar, n = "unresolved", 0, 0
            if w.snap(*a,.28,.35) and w.snap(*b,.28,.35):
                r = pilot.plan(w,a,b,["double","dash","wall","soar"],silk=3,limit=100)
                status = r["status"]
                if status == "candidate":
                    n = len(r["segments"])
                    soar = sum(x["action"] == "soar" for x in r["segments"])
                    if soar:
                        status = "check_roof"
            checks.append(dict(scene=room,start=a,end=b,status=status,steps=n,soar=soar))
    banks = {}
    for name in sorted(HOT_SITES - {"dock"}):
        room, group, bank, side = KEY_BANKS[name]
        w = Field.atlas(room)
        bounds = [b for p in fish.POOLS[room] if p["group"] == group for b in p["bounds"]]
        support = w.snap(*bank,.08,.18)
        shots = harbor._casts(w, bank, side, bounds) if support else []
        banks[name] = dict(scene=room, group=group, bank=bank, side=side, shots=shots,
                           targets=sorted(species(name)), local_only=room not in ALL_ROOMS)
    return dict(atlas_rooms=len(graph), circuits=counts, lava=lava, legs=checks, banks=banks)


def itinerary(known, *, start=PORT, goal=36, stations=None, exclude=(), blocked=(),
              west=False, high=False):
    """Find the least room transitions in the declared graph, then fewer stops.

    No travel duration, gate unlock or catch success is inferred. A label-setting
    search tracks actual species masks, including overlaps and alternate pools.
    """
    known, exclude = frozenset(known), set(exclude)
    require(known <= fish.ALL and start in ROOMS and 0 <= goal <= 60, "无效的起点、种数或目标")
    require(exclude <= BANKS.keys(), "未知的禁用钓站")
    graph = _edges(stations, west, set(blocked))
    sites = defaultdict(list)
    for site, (room, _, _, _) in BANKS.items():
        if site not in exclude and (site != "ice" or high):
            sites[room].append(site)
    # One room change and one confirmed bellway journey each cost one. A cast
    # location costs a secondary unit, so redundant sites cannot win a tie.
    counter = itertools.count()
    pending = [(0, 0, next(counter), start, known, ())]
    visited = set()
    best = None
    while pending:
        hops, banks, _, room, ids, steps = heapq.heappop(pending)
        if (room, ids) in visited:
            continue
        visited.add((room, ids))
        if room == PORT:
            if best is None or len(ids) > len(best[0]):
                best = ids, steps, hops, banks
            if len(ids) >= goal:
                best = ids, steps, hops, banks
                break
        if len(ids) < goal:
            for key in sites[room]:
                gain = species(key) - ids
                if gain:
                    step = dict(kind="fish", scene=room, site=key, targets=sorted(gain), until=goal)
                    heapq.heappush(pending, (hops, banks+1, next(counter), room,
                                             ids | gain, steps+(step,)))
        for dest, kind in graph[room]:
            if (dest, ids) in visited:
                continue
            step = dict(kind=kind, scene=room, dest=dest)
            heapq.heappush(pending, (hops+1, banks, next(counter), dest, ids, steps+(step,)))
    require(best is not None, "当前通路无法返回纺络湾")
    ids, steps, hops, count = best
    return dict(start=start, goal=goal, initial=len(known), projected=len(ids), gain=sorted(ids-known),
                missing=max(0, goal-len(ids)), transitions=hops, fishing_stops=count,
                stations=sorted(BELL if stations is None else stations), west=west, high=high,
                conditional=True, steps=[*steps, dict(kind="berth", scene=PORT, dest=harbor.SUB)])


def current_route(snapshot, *, stations, exclude=(), blocked=()):
    """Use actual specimen counts and available network stops, never a preset save."""
    sent, known, used = fish.inventory(snapshot["fish"])
    start = snapshot["state"]["scene"]
    require(start == snapshot["room"]["scene"], "当前房间与观测不匹配")
    cabin = start == harbor.SUB
    p = snapshot["progress"]
    if cabin:
        require(p["UnlockedBaySubmersible"] is True, "泅海号未确认解锁")
        harbor._read_gate(snapshot["room"], "top1", PORT, "bot_sub")
        start = PORT
    west = p.get("bay04_brokeReturnWall") is True or p.get("BayReturnOnewayWall") is True
    # A full net preempts fishing. Pending hand-ins do not count as deposited.
    full = used == 99
    result = itinerary(known, start=start, goal=len(known) if full else 36,
                       stations=stations, west=west, exclude=exclude, blocked=blocked,
                       high=p.get("hasSuperJump") is True)
    if cabin:
        if full or len(known) >= 36:
            result["steps"] = []
        else:
            result["steps"].insert(0, dict(kind="disembark", scene=harbor.SUB, dest=PORT))
    result.update(net=used, known=len(known), given=len(sent), free=99-used,
                  missing_for_key=max(0, 36-len(known)), deposit_due=full or len(known)>=36>len(sent))
    return result


def _waters(s, room):
    """Normalize only the unshifted White Lake overlay, never another room."""
    doc = s["waters"]
    require(doc["scene"] == room and doc["lure"] == -1 and isinstance(doc["pools"], list),
            "需要本房未按饵筛选的水面")
    rows = []
    for p in doc["pools"]:
        values = [p["Left"], p["Right"], p["Y"]]
        require(all(math.isfinite(v) and abs(v) < 5000 for v in values) and values[0] < values[1],
                "观测水面范围异常")
        if room == LAKE and p["Scene"] == LAKE + "_festival" and p["Group"] == "White Lake":
            require(all(abs(v-k) < .35 for v, k in zip(values, (189., 328., 4.1))),
                    "节庆活动层范围偏移")
            p = dict(p, Scene=room)
        require(p["Scene"] == room, "水面来自其他房间")
        rows.append(p)
    # A missing surface must not make a route over the lake bed look walkable.
    if room in fish.POOLS:
        require(rows, "没有观测到本房鱼池，无法判定干地")
    return dict(s, waters=dict(doc, pools=rows))


def _dry_view(s):
    """Augment the collision COPY with all surface lines, including inactive ones."""
    view = harbor._dry(s)
    rows = list(view["map"]["rows"])
    for p in fish.POOLS.get(s["state"]["scene"], ()):
        for left, right, height in p["bounds"]:
            rows.append(harbor._water(left, right, height))
    return dict(view, map=dict(view["map"], rows=rows))


def _safe_water(view):
    return any(p["Group"] == "White Lake" and p["Fallback"] is False and p["Lava"] is False
               and abs(p["Left"]-189.) < .35 and abs(p["Right"]-328.) < .35 and abs(p["Y"]-4.1) < .35
               for p in view["waters"]["pools"])


def _step_goal(step):
    """Only audited route keys are accepted, never arbitrary coordinates or keys."""
    kind, room = step["kind"], step["scene"]
    if kind == "fish":
        site = step["site"]
        require(site in ALL_BANKS and ALL_BANKS[site][0] == room, "钓点和房间不匹配")
        require(step.get("lure", int(site in HOT_SITES)) == int(site in HOT_SITES), "目标饵料与水域不匹配")
        ids = step.get("targets", sorted(species(site)))
        require(isinstance(ids, list) and ids and all(type(n) is int for n in ids)
                and set(ids) <= species(site), "目标不是该水面相应鱼饵的可钓种类")
        require(type(step.get("until", 60)) is int and 1 <= step.get("until", 60) <= 60, "钓站目标数量无效")
        return room
    if kind == "bench":
        require(room == KEY_BENCH[0] and step.get("lure") == 1, "未配置该长椅或鱼饵")
        return room
    dest = step["dest"]
    if kind == "gate":
        require((room, dest) in ALL_DOORS, "没有对应的双向门连接")
    elif kind == "travel":
        require(room in ALL_BELL and dest in ALL_BELL and room != dest, "不支持该钟道换乘")
    elif kind == "berth":
        require(room == PORT and dest == harbor.SUB, "返艇起点不符")
    elif kind == "disembark":
        require(room == harbor.SUB and dest == PORT, "出舱目标不符")
    else:
        raise Stop("未知路线类型")
    return dest


class _Leg(harbor._Trip):
    """Reuse checked cast accounting, movement guards and boarding from Bay."""
    def __init__(self, snapshot, memory, step, meta):
        self.a, self.step, self.port = meta, step, PORT
        self.goal = "approach" if memory.get("approach_only") is True else "trip"
        self.allow_water = memory.get("surface") is True
        self.cap = memory.get("max_casts", 4)
        require(type(self.cap) is int and 1 <= self.cap <= 24, "每池竿数需为 1–24")
        q, room, near = snapshot["state"], snapshot["room"], snapshot["near"]
        self.scene = q["scene"]
        require(self.scene == room["scene"] == near["scene"] == snapshot["map"]["room"],
                "房间、地形、近场观测不同步")
        local_site = step["kind"] == "fish" and self.scene == ALL_BANKS[step["site"]][0]
        require((self.scene in ALL_ROOMS | {harbor.SUB} or local_site) and q["state"].startswith(self.scene + " PLAYING ")
                and not q["autoPaused"] and not q.get("paused"), "菜单、暂停或场景异常")
        require(not re.search(r"Options|SaveProfile|Delete|Quit|Remap|Inventory|/pause|ClearSave| dead| hazard| trans",
                              q["state"]), "拒绝菜单、死亡或转场状态")
        require(q["connected"] is True and q["key"] == q["current"] == "" and q["remaining"] == 0
                and not re.search(r"manual menu|safety |input timeout|route stopped|wrong room|error |disconnect",
                                  snapshot.get("last", ""), re.I), "上段未完成或已中断")
        require(room["movement"] == "native" and room["player"]["mode"] == "Off"
                and snapshot["progress"]["HeroCorpseMoneyPool"] == 0, "需原生移动、普通模式并已取回丝茧")
        require(self.scene != PORT or snapshot["progress"].get("BayTownAssaultIsActive") is False,
                "需确认港口袭击已经结束")
        self.s = _waters(snapshot, self.scene)
        self.xy = nav.xy(q["xy"])
        self.x, self.y = self.xy
        require(math.dist(self.xy, nav.xy(q["state"].split()[2])) <= .25,
                "角色坐标与状态短串不一致")
        self.hp = nav.scalar("hp", q)
        require(self.hp >= 4 and self.hp >= memory.get("inland", {}).get("hp", 4), "血量过低或上段受伤")
        require(math.dist(self.xy, nav.xy(near["here"])) < .65 and isinstance(near["samples"], list)
                and isinstance(room["foes"], list), "近场位置或危险观测不可靠")
        self.world = Field.snapshot(self.s["map"])
        self.wet = "S" in q["flags"] and " swim" in q["state"]
        self.facing = -1 if " g<" in q["state"] else 1 if " g>" in q["state"] else 0
        if self.wet:
            require(self.scene == LAKE and self.allow_water and _safe_water(self.s)
                    and self.hp >= 6 and " ok " in q["state"] and 3.9 <= self.y <= 6.35
                    and 189. < self.x < 328. and not set(q["flags"]) & set("H!AJDBVR"),
                    "仅允许已核对的苍湖水面短移")
            require(math.hypot(*nav.xy(q["velocity"])) <= 10, "水面速度异常")
            self.obs = None
            self.floor = None
        else:
            self.s, self.obs = reach._snapshot(self.s, {}, True)
            self.floor = self.world.snap(self.x, self.y, .12, .28)
            require((self.obs.grounded and self.floor) or not self.obs.grounded,
                    "站立点与地图支撑不符")
            require(all(min(t.distance(self.xy), t.distance(self.xy, .45)) > 5
                        for t in nav.threats(self.obs)), "近处有敌人或活动危险，先复核")
        for obj in [*near["samples"], *room["foes"]]:
            if not (obj.get("risk", 0) or obj.get("live") and obj.get("hp", 0)):
                continue
            ox, oy = nav.xy(obj["xy"])
            w, height = nav.xy(obj.get("size") or "1,1")
            require(abs(ox-self.x) > w/2+(7 if self.wet else 1.4) or abs(oy-self.y) > height/2+2.2,
                    "脚下或行进范围有伤害判定")
        self.given, self.known, self.net = fish.inventory(self.s["fish"])
        self.missing = set()
        if step["kind"] == "fish":
            self.station = step["site"]
            self.lure = int(self.station in HOT_SITES)
            _, self.group, self.bank, self.side = ALL_BANKS[self.station]
            if self.station == "dock":
                # Never navigate toward the serialized off-map box. The only
                # way to use it is from a CURRENT support and verified live arc.
                self.bank, self.side = self.xy, self.facing
            if self.station == "lake" and not self.wet and 285.8 < self.x < 290.3 and abs(self.y-8.775) < .38:
                # The small island provides the same group before the long
                # western stretch. It is usable only when actually standing on it.
                self.bank, self.side = (287.5, 8.775), -1
            self.targets = set(step.get("targets", species(self.station)))
            self.missing = self.targets - self.known
            self.a["missing"] = sorted(self.missing)

    def surface(self, dest):
        """Only already-observed swimming. Never walk into unknown water."""
        direction = 1 if dest[0] > self.x else -1
        previous = self.a.get("swim")
        if previous is not None:
            require(previous[1] == direction and direction*(self.x-previous[0]) > .1,
                    "上段游动没有进展，停止顶墙")
        require(abs(dest[0]-self.x) > 1., "到达岸边，尚未确认站立")
        margin = min(4.5, abs(dest[0]-self.x))
        # Stop before an island, the tall eastern wall or an overhead obstruction.
        for i in range(1, 19):
            d = i * .25
            x = self.x + direction*d
            if any(self.world.window(x-.33, self.y-1.3, x+.33, self.y+.8)):
                margin = min(margin, d-.85)
                break
        require(margin >= 1., "已近岸或障碍，需实测上岸点，停止游动")
        target = self.x + direction*min(margin, 3.4)
        key = "r" if direction > 0 else "l"
        cond = ">" if direction > 0 else "<"
        self.a["swim"] = [self.x, direction]
        guard = nav.check(self.x, self.y, self.hp, False, .38, .38, .35)
        return self.issue("苍湖水面短移", f"here={LAKE} {guard} 520:{key}:x{cond}{target:.2f} 135:-", limit=52)

    def move(self, dest, tag, tolerance=.34):
        require(dest is not None, "尚未确认目标平台")
        if self.wet:
            return self.surface(dest)
        self.a.pop("swim", None)
        if self.obs.grounded and math.dist(self.xy, dest) <= tolerance:
            return None
        # Never use the long lake bed as a ground route. Approach only the
        # current bank. An island/shore crossing needs its own observation.
        if self.scene == LAKE:
            if self.x > 316 and dest[0] < 300:
                require(self.x > 318.8, "已到东岸边缘，长水道无干路，需核实入水及上岸")
                dest = (318.25, 16.553)
            elif self.x < 203 and dest[0] > 280:
                require(self.x < 200.9, "已到西岸边缘，长水道无干路，需核实入水及上岸")
                dest = (201.4, 7.553)
            elif 282 < self.x < 295 and not 282 < dest[0] < 295:
                raise Stop("苍湖中央小台与岸边不连通，需核对入水点")
        view = _dry_view(self.s)
        opts = self.a.setdefault("nav", {})
        if opts.get("to") != list(dest):
            opts.clear()
            opts.update(to=list(dest), target="platform", scene=self.scene, min_hp=4,
                        tolerance=tolerance, silk_reserve=int(bool(self.missing)), max_steps=48)
        result = reach.decide(view, opts)
        require(result["status"] == "candidate", tag + " " + result.get("reason", "尚未实测到点"))
        self.a["landing"] = result.get("end")
        return self.issue(tag, result["keys"], limit=48)

    def gate(self, dest):
        gate, at = ALL_DOORS[self.scene, dest]
        name = gate["name"]
        if {self.scene, dest} == SHORTCUT:
            p = self.s["progress"]
            require(p.get("bay04_brokeReturnWall") is True or p.get("BayReturnOnewayWall") is True,
                    "西侧回程挡板尚未确认开放")
        gates = [g for g in self.s["room"]["gates"] if g["name"] == name]
        require(len(gates) == 1, "没有观察到唯一的出口 " + name)
        actual = gates[0]
        gx, gy = nav.xy(actual["xy"])
        require(actual["to"] == dest and actual["gate"] == gate["entry"] and actual["closed"] is False
                and actual["door"] == gate["door"] and math.dist((gx, gy), (gate["x"], gate["y"])) < .4,
                "出口关闭或实际目的地与地图不符")
        if (self.scene, dest) in harbor.PASSAGES:
            return super().passage(dest)
        if self.scene == "Bone_East_07" and dest == "Bellway_03":
            # Direct floor -> y66 would exceed the navigator's six-second cap.
            # Retain the existing per-segment guard and observe at y50 first.
            reserve = 3 if self.y < 50.2 else 2 if self.y < 66.5 else 1 if self.y < 87.2 else 0
            require(not reserve or ("soar" in self.obs.skills and self.obs.silk >= reserve),
                    "远野返程需确认灵丝升腾并预留余下各段丝量")
            if self.y < 50.2:
                action = super().move((27.235,50.553), "返程第一高台", .30)
                if action:
                    self.a["landing"] = self.a["nav"]["pilot_nav"]["pending"]["end"]
                    return action
            if self.y < 66.5:
                action = self.move((28.401,66.864), "返程第二高台", .30)
                if action:
                    return action
        if self.scene == "Bonetown" and name == "left2" and self.x > 11.4:
            action = self.move((11., 7.553), "接近骸冢下门")
            if action:
                return action
        if self.scene == LAKE and dest == "Bay_05":
            if any(kind == "solid" and label in ("Breakable Wall", "Lech Wall")
                   for *_, kind, label in self.world.window(327.8, 14.6, 330.9, 20.0)):
                raise Stop("苍湖东门矿物或墙体仍在，需先核对通路")
        if at is None:
            floors = [p for p in self.world.platforms if p.margin(gx) > .5 and 1.8 < gy-p.y < 8.8]
            require(len(floors) == 1, "高门下缺少唯一可用起跳台")
            at = gx, floors[0].y
        action = self.move(at, "前往" + name, .24)
        if action:
            return action
        require(self.floor is not None and self.obs.grounded, "穿门前须站稳")
        if gate["door"]:
            # Bonetown's doorway requires a genuine local interaction. It is
            # distinct from the ordinary horizontal transition on the other side.
            require(self.s["near"]["prompt"] is True and abs(self.x-gx) < .35 and
                    any("door1" in l.lower() and "bellway" in l.lower()
                        for l in self.s.get("shapes", "").splitlines()),
                    "未确认唯一的钟道门提示，请核实入口")
            keys = "75:u"
        elif name.startswith(("left", "right")):
            sign = -1 if name.startswith("left") else 1
            require(.35 < (gx-self.x)*sign < 2.6 and gate["box"][1] < self.y < gate["box"][3]
                    and abs(self.floor.limit(gx)-gx) <= .95, "水平门前高度或支撑不符")
            self.clear(gx, self.y, name)
            keys = "530:" + ("l" if sign < 0 else "r") + ":scene"
        elif name.startswith("top"):
            require(abs(self.x-gx) < .3 and 1.8 < gy-self.y < 8.8, "上口起跳高度不符")
            self.clear(gx, gy, name)
            if gy-self.y < 5.3:
                keys = "535:j:scene"
            else:
                require("double" in self.obs.skills, "高口必须已解锁二段跳")
                keys = "405:j 65:- 430:j:scene"
        else:
            require(name.startswith("bot") and abs(self.x-gx) < 6 and 2.2 < self.y-gy < 7,
                    "下口落差或距离未确认")
            self.clear(gx, self.y, name)
            require(not any(not (kind == "gate" and label == name)
                            for *_, kind, label in self.world.window(gx-.37, gy, gx+.37, self.y+.4)),
                    "下口存在障碍或挡板")
            keys = f"1120:~{gx}:scene"
        return self.issue("穿门", keys + f" 3600:-:in={dest} 850:-:control 205:-",
                          destination=dest, limit=1)

    def hot_cast(self):
        """Separate the terminal liquid trigger from actual trajectory blockers.

        All navigation, standing safety and pickup checks use the full geometry.
        The only exception is a launch-only view of a matched trigger at the
        exact reported lava surface. A solid or unrelated hazard is never removed.
        """
        require(len(self.given) >= 22 and self.s["progress"].get("hasLavaLure") is True,
                "熔岩池需要实际交满 22 种并确认 hasLavaLure")
        require(not self.wet and self.floor and self.obs.grounded, "熔岩投线必须站在干地")
        require(self.facing in (-1, 1), "未确认熔岩池岸边朝向")
        if math.dist(self.bank, self.xy) > .58 or self.facing != self.side:
            return self.prepare()
        bounds = self.pool()
        keep = []
        for row in self.s["map"]["rows"]:
            if (row.get("trigger") is True and row.get("hazard") is True and not row.get("paths")
                    and re.fullmatch(r"Lava Box(?: \(\d+\))?", row.get("name", ""))):
                l, _, r, top = row["bounds"]
                if any(max(abs(l-a), abs(r-b), abs(top-y)) < .12 for a,b,y in bounds):
                    require(self.y - harbor.FOOT - top > .9, "熔岩表面与人物距离不足")
                    continue
            keep.append(row)
        original = self.s, self.world
        try:
            self.s = dict(self.s, map=dict(self.s["map"], rows=keep))
            self.world = Field.snapshot(self.s["map"])
            text = self.prepare()
            require(text == "DONE" or "?auto," in text, "投线专用弧线视图禁止移动或拾取")
            return text
        finally:
            self.s, self.world = original

    def run(self):
        kind = self.step["kind"]
        if kind == "fish":
            if self.a.get("rod"):
                command = self.rod()
                if command:
                    return command
            if not self.missing or len(self.known) >= self.step.get("until", 60):
                return "DONE"
            require(self.net < 99, "网已满，先回港交付")
            if self.station == "ice":
                require(self.s["progress"].get("hasSuperJump") is True, "未核实高池升腾通路")
            tools = [x for x in self.s["bag"]["tools"] if x["name"] == "Linecaster"]
            bait = self.s["progress"]["LinecasterToolState"]
            require(len(tools) == 1 and tools[0]["owned"] is True and tools[0]["equipped"] is True
                    and self.s["waters"].get("slot") in ("f", "uf", "df")
                    and type(bait) is int and bait == self.lure,
                    "先在长椅核对红槽投线器和" + fish.BAIT[self.lure])
            if self.wet:
                return self.surface(self.bank)
            require(self.obs.silk >= 1, "至少保留一丝投线")
            if self.station == "fields":
                require("soar" in self.obs.skills and self.obs.silk >= 4,
                        "远野钓点需确认灵丝升腾，除本竿外另保留三丝返程")
            return self.hot_cast() if self.lure else self.prepare()
        if kind == "bench":
            p = self.s["progress"]
            require(len(self.given) >= 22 and p.get("hasLavaLure") is True, "先交付 22 种并领熔岩饵")
            if type(p.get("LinecasterToolState")) is int and p["LinecasterToolState"] == 1:
                return "DONE"
            action = self.move(KEY_BENCH[1], "前往远野钟道长椅", .42)
            if action:
                return action
            require(self.s["near"]["prompt"] is True and "RestBench" in self.s.get("shapes", ""),
                    "未确认远野钟道长椅提示")
            return "STOP 已到远野钟道长椅，选择熔岩饵后复核 LinecasterToolState=1"
        if kind == "gate":
            return self.gate(self.step["dest"])
        if kind == "travel":
            action = self.move(ALL_BELL[self.scene], "前往钟道兽", .4)
            if action:
                return action
            require(self.s["near"]["prompt"] is True
                    and re.search(r"Bone Beast NPC/Travel Interaction(?:\||/|\s)", self.s.get("fsms", "")),
                    "需核对钟道兽是否出现、交互点是否已切换")
            self.a["transfer"] = self.step["dest"]
            return "STOP 确认钟道换乘到 " + self.step["dest"] + "，本段不选择菜单"
        require(self.s["progress"]["UnlockedBaySubmersible"] is True, "未确认泅海号已解锁")
        if kind == "disembark":
            (x, y), _ = harbor._read_gate(self.s["room"], "top1", PORT, "bot_sub")
            action = self.move((x, 8.413), "对准纺络湾顶舱", .25)
            if action:
                return action
            self.clear(x, y, "top1")
            require(3.8 < y-self.y < 5.4, "舱内起跳位置未确认")
            return self.issue("跳出顶舱", "540:j:scene 3800:-:in=Bay_01 680:-:control 170:-",
                              destination=PORT, limit=1)
        return self.board()


def plan(snapshot, memory):
    """Execute no actions. Return one step from an itinerary entry and fresh data."""
    try:
        step = memory["step"]
        dest = _step_goal(step)
        state = snapshot["state"]
        a = memory.setdefault("inland", {})
        require(not a.get("stop"), a.get("stop", "该段已停止"))
        signature = json.dumps([step, memory.get("surface"), memory.get("approach_only"), memory.get("max_casts")],
                               sort_keys=True, ensure_ascii=False, allow_nan=False)
        require(a.setdefault("request", signature) == signature, "切换路线段需要独立记录")
        require(type(state["frame"]) is int and state["frame"] > a.get("frame", -1), "观测帧未更新")
        a["frame"] = state["frame"]
        leg = _Leg(snapshot, memory, step, a)
        a["hp"] = leg.hp
        require(set(a.get("known", [])) <= leg.known, "已知物种数减少，需重新核对")
        a["known"] = sorted(leg.known)
        crossing = a.get("expected") == dest or a.get("transfer") == dest or (
            a.get("above_hatch") and dest == harbor.SUB and leg.scene == dest)
        if crossing:
            require(leg.scene == dest and not leg.wet and leg.obs.grounded and leg.floor is not None,
                    "尚未核对预期换房及落地")
            if dest == harbor.SUB:
                harbor._read_gate(leg.s["room"], "top1", PORT, "bot_sub")
            return "DONE"
        require(leg.scene == step["scene"], "当前场景与本段不符")
        return leg.run()
    except (Stop, nav.Unsafe) as exc:
        reason = str(exc)
    except (TypeError, KeyError, ValueError, IndexError, AttributeError, OverflowError, StopIteration):
        reason = "快照、图鉴或路线参数不完整"
    if isinstance(memory, dict) and isinstance(memory.get("inland"), dict):
        memory["inland"]["stop"] = reason
    return "STOP " + reason


def review():
    """Static evidence by ordered leg. Requires only the archived Atlas tables."""
    examples = {"16": (*DEMO15, 21), "17": (*DEMO15, 21, 22), "22": DEMO22}
    record = dict(examples={name: itinerary(ids) for name, ids in examples.items()},
                  sites={}, rooms={}, counts=defaultdict(int))
    record["examples"]["17-west"] = itinerary(examples["17"], west=True)
    for room in sorted(ROOMS):
        world = Field.atlas(room)
        points = {gate["name"]: stance for (source, _), (gate, stance) in DOORS.items() if room == source}
        if room in BELL:
            points["travel"] = BELL[room]
        if room == PORT:
            points["deck"] = harbor._dock(PORT)[0]
        if room == LAKE:
            points.update(east=(325., 16.553), island=(287.5, 8.775), water_edge=(318.25, 16.553))
        if room == "Bonetown":
            points["grave_approach"] = (11., 7.553)
        if room == "Bonegrave":
            points["east"] = (304., 20.553)
            points["near_pool"] = (284., 11.553)
        if room == "Tut_01":
            points["west_landing"] = (52.5, 88.553)
        if room == "Bay_02":
            points["upper"] = harbor.HIGH_LEDGE
        for site, (scene, group, pos, side) in BANKS.items():
            if scene != room:
                continue
            points[site] = pos
            pools = [p for p in fish.POOLS[room] if p["group"] == group]
            bounds = [b for p in pools for b in p["bounds"]]
            support = world.snap(*pos, .05, .18)
            record["sites"][site] = dict(scene=room, group=group, stance=pos,
                                          support=support.span() if support else None,
                                          initial=any(p["initiallyActive"] for p in pools),
                                          ids=sorted(species(site)), side=side, bounds=bounds,
                                          casts=harbor._casts(world, pos, side, bounds) if support else [])
        for p in fish.POOLS.get(room, ()):
            for box in p["bounds"]:
                world.add(harbor._water(*box)["bounds"], "hazard", False, "water")
        world.platforms.clear()
        world.finish()
        detail = dict(points=points, legs=[])
        for a, b in itertools.permutations(points, 2):
            start, end = points[a], points[b]
            status = "unresolved"
            leg = dict(start=a, end=b)
            if start and end and world.snap(*start, .27, .34) and world.snap(*end, .27, .34):
                route = pilot.plan(world, start, end, ["double", "dash", "wall", "soar"], silk=3, limit=100)
                status = route["status"]
                if status == "candidate":
                    leg["segments"] = len(route["segments"])
                    leg["soar"] = sum(t["action"] == "soar" for t in route["segments"])
                    if leg["soar"] and not (harbor.ATLAS / "clearance" / (room + ".json")).is_file():
                        status = "check_roof"
                elif route["segments"]:
                    leg["last_estimate"] = route["segments"][-1]["end"]
            leg["status"] = status
            record["counts"][status] += 1
            detail["legs"].append(leg)
        record["rooms"][room] = detail
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review", action="store_true", help="逐房检查本地离线 Atlas")
    mode.add_argument("--stdin", action="store_true", help="接收 snapshot 与 memory，打印一段候选")
    mode.add_argument("--key-review", action="store_true", help="复核 36 种路线、七种熔岩池和全图换房数")
    mode.add_argument("--key-circuit", action="store_true", help="交齐前七池的 22 种并领熔岩饵后，列第二轮路线")
    mode.add_argument("--key-stdin", action="store_true", help="从 snapshot 和 stations 重算下一钓站或交付目标")
    parser.add_argument("--variant", choices=tuple(fish.KEY_FINISH), default="compact")
    parser.add_argument("--start", choices=sorted(ROOMS), default=PORT)
    parser.add_argument("--known", nargs="*", type=int, default=DEMO15)
    parser.add_argument("--goal", type=int, default=36)
    parser.add_argument("--stations", nargs="*", choices=sorted(ALL_BELL), help="可用钟道列表，缺省假定对应路线的站点开放")
    parser.add_argument("--west", action="store_true", help="把已打开的西侧挡墙计入条件路线")
    parser.add_argument("--high", action="store_true", help="把雪灵山高池计入条件路线")
    parser.add_argument("--exclude", action="append", choices=sorted(BANKS), default=[])
    parser.add_argument("--block", action="append", default=[], help="单向禁用 起点房间/终点房间")
    args = parser.parse_args()
    if args.review:
        result = review()
    elif args.key_review:
        try:
            result = key_review()
        except FileNotFoundError as exc:
            parser.error("--key-review 需本地 Atlas 完整地形，缺少 " + str(exc.filename))
    elif args.key_circuit or args.key_stdin:
        try:
            blocked = [tuple(b.split("/")) for b in args.block]
            require(all(len(b) == 2 and set(b) <= ALL_ROOMS for b in blocked), "无效的禁用通路")
            if args.key_circuit:
                result = key_circuit(args.variant, stations=args.stations, west=args.west, blocked=blocked)
            else:
                sample = json.load(sys.stdin)
                result = key_journey(sample["snapshot"], stations=sample["stations"], variant=args.variant,
                                     early_moor=sample.get("early_moor", False), blocked=blocked,
                                     max_casts=sample.get("max_casts", 8))
        except Stop as exc:
            parser.error(str(exc))
        except (KeyError, TypeError, ValueError, AttributeError):
            parser.error("需完整的 snapshot 和实际可用的 stations 列表")
    elif args.stdin:
        sample = json.load(sys.stdin)
        result = dict(proposal=plan(sample["snapshot"], sample["memory"]), memory=sample["memory"])
    else:
        try:
            links = [tuple(pair.split("/")) for pair in args.block]
            require(all(len(p) == 2 and set(p) <= ROOMS for p in links), "无效的禁用通路")
            result = itinerary(args.known, start=args.start, goal=args.goal, stations=args.stations,
                               exclude=args.exclude, blocked=links, west=args.west, high=args.high)
        except Stop as exc:
            parser.error(str(exc))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
