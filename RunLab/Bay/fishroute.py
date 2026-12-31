"""Offline, observation-driven route for the 60 reelbugs and Plasmidia.

plan(snapshot) returns one objective, never input commands. Only static catalogues
next to this module are read. The CLI accepts a decoded snapshot via stdin.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parent
BOOK = json.loads((ROOT / "reelbugs.json").read_text(encoding="utf-8-sig"))
POOLS = json.loads((ROOT / "reelbugs-by-scene.json").read_text(encoding="utf-8-sig"))
NAMES = {r["id"]: k for k, r in BOOK.items()}
ALL = frozenset(range(1, 61))
BLUE = frozenset(v["id"] for v in BOOK.values() if v["lure"] == "蓝血饵")
LAVA = frozenset(v["id"] for v in BOOK.values() if v["lure"] == "熔岩饵")
DEEP = frozenset({21, 22})
KELP = frozenset(range(15, 21))
ISLAND = frozenset({12, 13, 14})
OUTER = ALL - BLUE - LAVA - DEEP - KELP
BAIT = ("普通饵", "熔岩饵", "蓝血饵")
HALL, TOP = "Bay_Mansion_Interior", "Bay_Mansion_Interior_top"
SUB, CAVE, SEAT = "Bay_Submersible", "Bay_Cave_10", "Bay_Cave_07"
BOSS = "Bay Kelp Deep Boss"
BENCH = {TOP: [358.076, 67.14], SUB: [23.94, 7.55], SEAT: [99.25, 40.393],
         "Bay_Cave_Sub": [52.51, 17.77], "Bay_Cave_11": [77.21, 12.67],
         "Bellway_City": [67.677, 11.603], "Bellway_Aqueduct": [83.563, 23.032],
         "Dock_01": [19.21, 65.042], "Bay_Fort_12": [41.03, 2.892],
         "Bellway_03": [49.4, 10.035]}
OBSERVE = ("room bag fish waters read=LinecasterToolState,hasLavaLure,HasLocketLure,"
           "BayMansionAttendant,defeatedBlueAngel,DiscoveredLocation,hasSuperJump,"
           "completedMemory_seafarer,UnlockedBaySubmersible,BaySubmersibleDidFirstTravel,"
           "BayTownAssault")

# The IDs below are witnesses, not lists of catches. No static pool holds two
# witnesses. The catalogue supplies every target, lure constraint and water box.
OUTSIDE = (
    ("Bay_Mansion", 4), ("Bay_Island_Twins", 1), ("Bay_Island_Clam", 5),
    ("Bay_Island_Test", 8), ("Bay_04", 50), ("Bay_06", 53),
    ("Aqueduct_05", 58), ("Aqueduct_05", 55), ("Bonegrave", 23),
    ("Weave_07", 40), ("Sprintmaster_Cave", 32), ("Greymoor_16", 34),
    ("Wisp_02", 36), ("Shellwood_16", 37), ("Slab_03", 45),
    ("Peak_05e", 46), ("Arborium_09", 60), ("Hang_09", 41),
)
BOTTOM = ((CAVE, 21),)
LOWER = ((SEAT, 15),)
BLUE_ISLAND = (("Bay_Island", 13),)
HOT = (("Dock_05", 26), ("Under_13", 43))
# Smaller lava groups with individually checkable dry banks. These also
# restore #29 for a player who got the bedroom key via the compact circuit.
SPLIT_HOT = (("Bone_East_07", 31), ("Bone_East_01", 26), ("Room_Forge", 29), ("Under_13", 43))
STOPS = OUTSIDE + BOTTOM + LOWER + BLUE_ISLAND + HOT

# One catalogue for the three planners. The journal variant is a set-cover
# witness. Dock_05 has no static launch point near its serialized lava box.
KEY_START = (("Bay_Mansion", 4, None), ("Bay_Island_Twins", 1, None),
             ("Bay_Island_Clam", 11, None), ("Bay_Island_Test", 8, None),
             ("Bay_Cave_01", 18, None), ("Bay_04", 50, None), ("Bay_05", 57, None))
_MOOR = ("Greymoor_16", 35, "moor")
_DOCK = ("Dock_05", 26, "dock")
KEY_FINISH = {
    "journal": (_MOOR, ("Shellwood_02", 38, "journal_woods"), _DOCK),
    "ten": (_MOOR, ("Shellwood_16", 37, "forest"), _DOCK),
    "compact": (("Aqueduct_05", 55, "canal"), ("Shellwood_19", 38, "grove"), _MOOR,
                ("Bone_East_07", 31, "fields"), ("Bone_East_01", 26, "forge")),
}
DOCK_WARNING = "静态熔岩池在全房可站台以外，不得按水域坐标寻路，需独立验证实际投线弧"


def _group(scene, witness):
    return max((p for p in POOLS[scene] if witness in p["ids"]), key=lambda p: len(p["ids"]))


def _allowed(pool, lure):
    if (pool["water"] == "lava") != (lure == 1):
        return set()
    return set(pool["ids"]) - (BLUE if lure != 2 else set())


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inventory(doc):
    """Validate an entire fish observation. The net limit is on specimens."""
    counts, given = {}, set()
    for row in doc["fish"]:
        key, n, sent = row["name"], row["bag"], row["given"]
        _require(key in BOOK and key not in counts, "未知或重复的物品名")
        _require(type(n) is int and n >= 0 and type(sent) is bool, "网中数量或交付标记无效")
        counts[key] = n
        if sent:
            given.add(BOOK[key]["id"])
    _require(counts.keys() == BOOK.keys(), "需完整的 60 项 fish 明细")
    known = given | {BOOK[k]["id"] for k, n in counts.items() if n}
    _require(type(doc["count"]) is int and doc["count"] == len(known), "fish 总数与明细不符")
    used = sum(counts.values())
    _require(used <= 99, "鱼网数量超过 99，需核对版本及明细")
    return given, known, used


def _goal(kind, scene, tip, **attrs):
    return dict(kind=kind, scene=scene, tip=tip, **attrs)


def _bench(here, lure):
    if here in BENCH:
        scene = here
    elif here.startswith("Bay_Cave_"):
        scene = SEAT if here in (CAVE, "Bay_Cave_12") else "Bay_Cave_Sub"
    elif here.startswith("Bay_Mansion"):
        scene = TOP
    elif here.startswith(("Under_", "Hang_", "Arborium_")):
        scene = "Bellway_City"
    elif here.startswith("Dock_"):
        scene = "Dock_01"
    elif here.startswith("Bay_"):
        scene = SUB
    else:
        scene = "Bellway_Aqueduct"
    return _goal("bench", scene, "在长椅装入红槽并选择" + BAIT[lure] + "，再核对装备和饵",
                 lure=lure, xy=list(BENCH[scene]))


def _cave_gate(progress):
    if progress.get("DiscoveredLocation_DeepCave") is True:
        return None
    if progress.get("UnlockedBaySubmersible") is False:
        return _goal("unlock_sub", "Bay_Island_Basement_03", "放下泅海号并完成首航")
    if progress.get("BaySubmersibleDidFirstTravel") is False:
        return _goal("first_voyage", SUB, "使用泅海号驾驶台完成首次航行")
    if progress.get("completedMemory_seafarer") is False:
        return _goal("unlock_crest", "Bay_Fort_08", "完成远航者纹章记忆")
    if progress.get("defeatedBayTownAssault") is False:
        return _goal("assault", "Bay_01", "回港击退袭击，复核剧情进度")
    if progress.get("DiscoveredLocation_DeepCave") is False:
        return _goal("migo", "Bay_Fort_12", "找米戈谈到泅海号开放溺亡海渊", xy=[47, 55])
    return _goal("observe", None, "缺少 DiscoveredLocation_DeepCave，需确认海渊航点")


def _observed(s, here):
    """Use unfiltered pools. Never infer collection from stale Needed arrays."""
    waters = s.get("waters")
    if waters is None:
        return None
    _require(waters["scene"] == here and waters["lure"] == -1, "房间不同或水域已筛饵，请重新观察完整 waters")
    _require(isinstance(waters["pools"], list), "水域列表无效")
    result = []
    for p in waters["pools"]:
        scene = p.get("Scene", here)
        if scene == "Aqueduct_05_festival" and here == "Aqueduct_05":
            scene = here
        if scene != here or p.get("Fallback"):
            continue
        left, right, y = p["Left"], p["Right"], p["Y"]
        _require(all(math.isfinite(x) for x in (left, right, y)) and left < right, "水域边界无效")
        result.append(dict(group=p["Group"], water="lava" if p["Lava"] else "water",
                           ids=[BOOK[k]["id"] for k in p["Species"] if k in BOOK],
                           bounds=[[left, right, y]], initiallyActive=True,
                           abundance=p.get("Abundance", -1)))
    return result


def _fish(scene, pool, ids, lure, seen):
    tip = "只钓本次缺种，拾取后刷新 fish。水域范围仅供核对落点"
    if not pool["initiallyActive"]:
        tip = "条件水面，到场先核对 waters 的实际鱼群"
    if 60 in ids:
        tip = "优先忆廊翠庭展区实景，拾取后核对 60 号是否入网"
    return _goal("fish", scene, tip, group=pool["group"], targets=sorted(ids),
                 lure=lure, bounds=[list(b) for b in pool["bounds"]], observed=seen)


def key_route(variant="compact", *, early_moor=False):
    """Species targets for two separate visits to Scratch. No progress is assumed."""
    _require(variant in KEY_FINISH, "未知的卧房钥匙路线")
    groups = list(KEY_START + KEY_FINISH[variant])
    if early_moor:
        # Do the deferred offshore stop before entering the mainland circuit.
        groups.remove(_MOOR)
        delayed, groups[4] = groups[4], _MOOR
        groups.insert(len(KEY_START), delayed)
    rows, ids = [], set()
    for n, (scene, witness, site) in enumerate(groups, 1):
        pool = _group(scene, witness)
        if scene == "Bay_Island_Test":
            pool = next(p for p in POOLS[scene] if p["group"] == "Bay Reef Left")
        lure = int(pool["water"] == "lava")
        available = _allowed(pool, lure)
        row = _fish(scene, pool, available - ids, lure, False)
        ids.update(available)
        row.update(index=n, phase=1 if n <= 7 else 2, cumulative=len(ids), pool_ids=sorted(available))
        if site:
            row.update(executor="inland_route", site=site)
        else:
            row.update(executor="harbor_route", station=scene + (".right" if scene == "Bay_Cave_01" else ""))
        if site == "dock":
            row.update(requires_live_arc=True, tip=DOCK_WARNING)
        rows.append(row)
    _require(rows[6]["cumulative"] == 22 and len(ids) == 36, "静态鱼群已变，需复查两次交付")
    return rows


def _key_target(here, p, tool, given, known, observed, blocked, variant, early_moor):
    if len(known) >= 36 or len(given) < 22 <= len(known):
        return _deposit("已凑齐本阶段所需种类")
    rows = key_route(variant, early_moor=early_moor)
    for row in rows:
        scene = row["scene"]
        remaining = sorted(set(row["pool_ids"]) - known)
        if not remaining:
            continue
        if scene in blocked or (scene, row["group"]) in blocked:
            return _goal("verify_access", None, "选定路线缺少必要水面，请重算备选钓站", targets=remaining)
        if scene == "Bay_Cave_01":
            gate = _cave_gate(p)
            if gate:
                return gate
        if scene == "Bay_Island_Test" and p.get("DiscoveredLocation_Reef") is False:
            return _goal("unlock_reef", "Bay_Island_Twins", "先确认尖滩礁已开放", xy=[264, 96])
        if row["lure"] == 1 and not (len(given) >= 22 and p["hasLavaLure"]):
            return _goal("observe", HALL, "需确认 22 种已交付且已领熔岩饵")
        if tool.get("equipped") is not True or p["LinecasterToolState"] != row["lure"]:
            return _bench("Bellway_03" if row["lure"] else here, row["lure"])
        # Other pools may already have supplied enough species for the first
        # reward. Never stop a resumed phase-two visit at the old 22 threshold.
        row.update(targets=remaining, variant=variant, phase=1 if len(given) < 22 else 2,
                   cumulative=len(known) + len(remaining))
        if scene == here and observed is not None:
            valid = [w for w in observed if w["group"] == row["group"] and w.get("abundance") != 0
                     and set(remaining) <= _allowed(w, row["lure"])]
            if not valid:
                return _goal("verify_pool", here, "目标鱼群不可用，不能计为已收录", targets=remaining)
            row.update(observed=True, bounds=[b for w in valid for b in w["bounds"]])
        return row
    return _goal("observe", None, "参考路线耗尽，复核逐种明细")


def _select(stops, need, lure, here, observed, blocked):
    """Prefer any local pool that subsumes a remaining stop, then the itinerary.

    If a preferred pool is unavailable, try to retain its entire target set in
    one alternative. Only split the set when no one-pool substitute exists.
    """
    wanted = []
    for scene, witness in stops:
        preferred = _group(scene, witness)
        ids = _allowed(preferred, lure) & need
        if ids:
            wanted.append((scene, preferred["group"], ids))
    options = []
    for scene, rows in POOLS.items():
        if scene == "Aqueduct_05_festival" or scene in blocked:
            continue
        seen = here == scene and observed is not None
        for pool in (observed if seen else rows):
            if (scene, pool["group"]) in blocked or pool.get("abundance") == 0:
                continue
            possible = _allowed(pool, lure) & need
            if not possible:
                continue
            for index, (goal, group, ids) in enumerate(wanted):
                match = possible & ids
                if not match:
                    continue
                # On a visit, catch other needed species from the same pool too.
                full = ids <= possible
                canonical = scene == goal and group == pool["group"]
                local = scene == here and full and (seen or canonical)
                score = (not local, index, not full, -len(match), not canonical,
                         not pool["initiallyActive"], scene.split("_")[0] != goal.split("_")[0],
                         scene not in ("Bay_05", "Bay_Island_Tavern", "Dock_08", "Under_18", "Peak_06"))
                options.append((score, scene, pool, possible, seen))
    if not options:
        return _goal("verify_pool", here, "未找到可核对的候选水面，检查禁用项、鱼群、余量或重进",
                     targets=sorted(need), lure=lure)
    _, scene, pool, ids, seen = min(options, key=lambda x: x[0])
    result = _fish(scene, pool, ids, lure, seen)
    if pool["group"] == "Lava":
        warning = DOCK_WARNING if scene == "Dock_05" else "七种熔岩池缺少已验证的岸边和落点"
        result.update(tip=warning, requires_live_arc=True)
    return result


def _deposit(why):
    return _goal("deposit", HALL, why + "，与斯克拉奇结算后复查逐种 given", xy=[361.08, 42.62])


def _boss(observed):
    return _goal("boss", CAVE, "蓝血饵进房，核对首领池后钓起并击败生质迪娅，战后拾取深海珍珠",
                 lure=2, group=BOSS, bounds=[list(_group(CAVE, 21)["bounds"][0])], observed=observed)


def _next(s, here, given, known, used, blocked, goal, variant, early_moor):
    p = s["progress"]
    missing = ALL - known
    if here == CAVE and p.get("defeatedBlueAngel") is False and "boss-hooked" in s.get("last", ""):
        return _goal("battle", CAVE, "已拉起生质迪娅，转战斗并复核 defeatedBlueAngel")
    if here in ("Bay_01", "Bay_01_boss") and p.get("BayTownAssaultIsActive") is True:
        return _goal("assault", "Bay_01", "港口袭击仍在进行，先完成战斗及对话")
    if goal == "key" and len(given) >= 36 and (p.get("BayMansionAttendantGaveKey") is True
                                               or p.get("HasLocketLure") is True):
        return _goal("key_ready", TOP, "已确认卧房钥匙或蓝血饵，转入后续流程")
    if goal == "full" and not missing and len(given) < 60:
        return _deposit("已收齐 60 种")
    if goal == "full" and len(given) == 60:
        if p.get("BayMansionAttendantGaveMemento") is not True:
            return _goal("memento", HALL, "继续对话并复核 BayMansionAttendantGaveMemento", xy=[361.08, 42.62])
        if p.get("defeatedBlueAngel") is True:
            return _goal("done", None, "已交 60 种，忆痕和击败生质迪娅标记均已确认")
    if used == 99:
        return _deposit("鱼网已满，重复品也占位")
    if here == HALL and used and (len(known) >= 22 or 99 - used < len(missing)):
        return _deposit("已在大厅，顺路交付并腾出网位")
    tools = [x for x in s["bag"]["tools"] if x["name"] == "Linecaster"]
    _require(len(tools) == 1 and type(tools[0]["owned"]) is bool, "需核对投线器是否已取得")
    if not tools[0]["owned"]:
        if p.get("DiscoveredLocation_Mansion") is False:
            return _goal("unlock_manor", "Bay_Fort_15", "经堡垒 08 的钥匙通道，用望远镜发现庄园", xy=[41, 42])
        return _goal("tool", HALL, "与斯克拉奇对话，取得投线器、鱼饵与网", xy=[361.08, 42.62])

    for key in ("hasLavaLure", "HasLocketLure", "BayMansionAttendantGaveKey", "defeatedBlueAngel"):
        _require(type(p.get(key)) is bool, "缺少布尔进度 " + key)
    lava, blue = p["hasLavaLure"], p["HasLocketLure"]
    key, beaten = p["BayMansionAttendantGaveKey"], p["defeatedBlueAngel"]
    lure = p["LinecasterToolState"]
    _require(type(lure) is int and lure in (0, 1, 2), "当前饵料无效")
    _require((lure != 1 or lava) and (lure != 2 or blue), "已装备饵与持有状态冲突")
    _require(not lava or len(given) >= 22, "熔岩饵与已交种数冲突，需重新核对")
    _require(not (key or blue) or len(given) >= 36, "卧房钥匙或蓝血饵与已交种数冲突")
    if len(given) >= 22 and not lava:
        return _goal("claim_lava", HALL, "继续对话至取得熔岩饵，复核 hasLavaLure")
    if len(given) >= 36 and not (blue or key):
        return _goal("claim_key", HALL, "继续对话取卧房钥匙，复核 BayMansionAttendantGaveKey")
    if goal == "key":
        return _key_target(here, p, tools[0], given, known, _observed(s, here), blocked, variant, early_moor)
    if key and not blue:
        return _goal("bedroom", TOP, "在卧房开门，拾取蓝血饵后复核 HasLocketLure",
                     door=[390.10, 84.61], xy=[410.44, 84.73])

    observed = _observed(s, here)
    boss_pool = here == CAVE and any(w["group"] == BOSS for w in observed or ())
    if boss_pool and (lure != 2 or beaten):
        return _goal("reenter", "Bay_Cave_12", "首领池与饵或战斗标记不符，出房重进前核对状态")
    if here == CAVE and not beaten and missing & DEEP and lure != 0:
        return _bench(here, 0)
    if boss_pool and tools[0]["equipped"] is True:
        return _boss(True)

    def target(stops, need, bait):
        excluded = blocked | {CAVE} if bait == 2 and not beaten else blocked
        if stops == HOT and ("Dock_05" in blocked or ("Dock_05", "Lava") in blocked):
            stops = SPLIT_HOT
            excluded = excluded | {(room, "Lava") for room in POOLS}
        item = _select(stops, need, bait, here, observed, excluded)
        if item["kind"] != "fish":
            return item
        if item["scene"] == "Bay_Island_Test" and p.get("DiscoveredLocation_Reef") is False:
            return _goal("unlock_reef", "Bay_Island_Twins", "先在塔顶用望远镜发现尖滩礁", xy=[264, 96])
        if item["scene"] == "Bay_Island" and p.get("DiscoveredLocation_Blue") is False:
            return _goal("unlock_island", "Bay_Island_Clam", "先在左高塔用望远镜发现加莫加", xy=[290, 185])
        if item["scene"].startswith("Bay_Cave_"):
            gate = _cave_gate(p)
            if gate:
                return gate
        if tools[0]["equipped"] is not True or lure != bait:
            return _bench(here, bait)
        return item

    outer = missing & OUTER
    high = set() if p.get("hasSuperJump") is True else {32, 48} & outer
    outer = outer - high
    hot = missing & LAVA
    if 25 in outer and lava and (lure == 1 or hot and 23 not in outer):
        hot = hot | {25}
        outer = outer - {25}
    if hot and lure == 1:
        return target(HOT, hot, 1)
    if not blue:
        if len(known) >= 36 and (here == HALL or not outer):
            return _deposit("合并领取 22、36 种奖励")
        if outer:
            pick = target(OUTSIDE, outer, 0)
            if pick["kind"] != "verify_pool" or len(known) < 36:
                return pick
            return _deposit("已凑齐卧房钥匙所需种类")
        if len(known) >= 22 and not lava:
            return _deposit("先交付以解锁熔岩饵")
        if missing & DEEP:
            return target(BOTTOM, missing & DEEP, 0)
        if missing & (KELP - BLUE):
            return target(LOWER, missing & (KELP - BLUE), 0)
        if hot:
            return target(HOT, hot, 1)
    elif lure == 2 and missing & ISLAND and here in ("Bay_Island", "Bay_Island_Basement", "Bay_Island_Basement_03"):
        return target(BLUE_ISLAND, missing & ISLAND, 2)
    elif missing & DEEP:
        # Before the boss, entering with lure 2 replaces the normal fish group.
        return target(BOTTOM, missing & DEEP, 2 if beaten and lure == 2 else 0)
    elif missing & KELP:
        return target(LOWER, missing & KELP, 2)
    elif not beaten:
        gate = _cave_gate(p)
        if gate:
            return gate
        if lure != 2 or tools[0]["equipped"] is not True:
            return _bench(here, 2)
        if here == CAVE and not boss_pool:
            return _goal("verify_boss", CAVE, "未确认首领池，检查是否已进入重战或需重新进房")
        return _boss(False)
    elif missing & ISLAND:
        return target(BLUE_ISLAND, missing & ISLAND, 2)
    elif outer:
        return target(OUTSIDE, outer, 2 if lure == 2 else 0)
    elif hot:
        return target(HOT, hot, 1)
    if high:
        return _goal("verify_access", None, "核对第三幕灵丝升腾或高处池通路", targets=sorted(high))
    return _goal("observe", here, "剩余条件无法核对，请刷新进度及完整图鉴")


def plan(snapshot, *, blocked=(), deadline=None, goal="full", variant="compact", early_moor=False):
    """Return one JSON objective. blocked accepts scene names or (scene, group).

    deadline, if provided, uses the same absolute seconds as room.timer. A
    43-second reserve is a planning choice, not a predicted catch duration.
    """
    try:
        given, known, used = inventory(snapshot["fish"])
        room = snapshot.get("room", {})
        state = snapshot.get("state", {})
        here = state.get("scene", room.get("scene"))
        _require(isinstance(here, str) and here and room.get("scene", here) == here, "房间信息缺失或不一致")
        blocked = set(blocked)
        _require(goal in ("full", "key") and variant in KEY_FINISH, "未知路线或阶段")
        item = _next(snapshot, here, given, known, used, blocked, goal, variant, early_moor)
        if item["kind"] == "bench" and item["scene"] in blocked:
            alternatives = ("Bay_Cave_Sub", SEAT, SUB) if here.startswith("Bay_Cave_") else (SUB, TOP, "Bellway_Aqueduct")
            alt = next((a for a in alternatives if a not in blocked), None)
            if alt:
                item = _bench(alt, item["lure"])
        if item["kind"] not in ("observe", "verify_pool", "battle") and (
                item["scene"] in blocked or (item["scene"], item.get("group")) in blocked):
            item = _goal("verify_access", None, "必要地点已被排除，需先核对通路")
        if deadline is not None and item["kind"] != "done":
            timer = room.get("timer")
            _require(all(type(n) in (float, int) and math.isfinite(n) and n >= 0
                         for n in (deadline, timer)), "需有效的 room.timer 和绝对截止秒数")
            left = deadline - timer
            if left <= 0 or (item["kind"] in ("fish", "boss") and left < 43):
                item = _goal("budget", here, "到达截止时间或不足一竿预留时间，暂停本轮计划", seconds_left=left)
        if item["kind"] in ("fish", "boss") and item["observed"]:
            silk = re.search(r"\bsilk(\d+)", state.get("state", ""))
            if snapshot["waters"].get("slot") not in ("f", "uf", "df"):
                item = _goal("verify_slot", here, "未核实投线器红槽，刷新装备和水域")
            elif not silk and "silk" not in state:
                item = _goal("observe", here, "需核对当前丝量")
            elif (int(silk[1]) if silk else state["silk"]) < 1:
                item = _goal("resupply", here, "投线至少需要 1 丝")
            elif item["kind"] == "fish" and not item.get("requires_live_arc"):
                item["angler"] = dict(targets=list(item["targets"]), max_casts=min(24, 99 - used))
        item["counts"] = dict(given=len(given), known=len(known), net=used, free=99-used)
        return item
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError) as exc:
        reason = str(exc) if type(exc) is ValueError else "快照字段缺失或格式错误"
        return _goal("observe", None, reason)


def reference_route():
    """A static coverage witness. It never reads a player's state."""
    route = [_goal("tool", HALL, "领投线器、鱼饵和网"), _bench(TOP, 0)]
    covered = set()

    def collect(stops, bait):
        for scene, witness in stops:
            pool = _group(scene, witness)
            targets = _allowed(pool, bait) - covered
            covered.update(targets)
            route.append(dict(_fish(scene, pool, targets, bait, False), cumulative=len(covered)))

    collect(OUTSIDE, 0)
    route.extend([_deposit("普通饵阶段收齐 " + str(len(covered)) + " 种"),
                  _goal("claim_lava", HALL, "核对熔岩饵，保留普通饵"),
                  _goal("claim_key", HALL, "核对卧房钥匙"),
                  _goal("bedroom", TOP, "取蓝血饵，暂时保留普通饵")])
    collect(BOTTOM, 0)
    route.append(_bench(SEAT, 2))
    collect(LOWER, 2)
    route.append(_boss(False))
    collect(BLUE_ISLAND, 2)
    route.append(_bench(SUB, 1))
    collect(HOT, 1)
    route.extend([_deposit("收齐 " + str(len(covered)) + " 种"), _goal("memento", HALL, "领取捕捞者忆痕")])
    _require(covered == ALL, "候选路线未覆盖 60 种")
    return route


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reference", action="store_true", help="静态 60 种覆盖路线")
    mode.add_argument("--key-route", action="store_true", help="两轮交付的 36 种静态候选")
    mode.add_argument("--stdin", action="store_true", help="从标准输入接收一份 JSON 快照")
    parser.add_argument("--deadline", type=float, help="room.timer 绝对截止秒数")
    parser.add_argument("--block", action="append", default=[], help="避开场景或 场景/鱼群，可重复")
    parser.add_argument("--goal", choices=("full", "key"), default="full")
    parser.add_argument("--variant", choices=tuple(KEY_FINISH), default="compact")
    parser.add_argument("--early-moor", action="store_true", help="先钓灰沼，海渊留到第二轮")
    args = parser.parse_args()
    if args.key_route:
        result = key_route(args.variant, early_moor=args.early_moor)
    elif args.reference:
        if args.deadline is not None or args.block:
            parser.error("动态限制只适用于 --stdin")
        result = reference_route()
    else:
        blocked = [tuple(b.split("/", 1)) if "/" in b else b for b in args.block]
        result = plan(json.load(sys.stdin), blocked=blocked, deadline=args.deadline,
                      goal=args.goal, variant=args.variant, early_moor=args.early_moor)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
