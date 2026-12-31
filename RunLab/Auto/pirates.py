"""Offline Captain Blueblood route advice for 1.1.33502. No input or session access."""

from collections import deque
from functools import lru_cache
import json
import math
from pathlib import Path
import sys


OBSERVE = ("room near scan map waters journal bag read=BaySub,Seafarer,TownAssault,Fort08,DiscoveredLocation,"
           "Smeebug,Pirate,Lodestone,Galleon,Armada,respawn,HeroCorpseMoneyPool,hasSuperJump,Kelp,"
           "SaltWater,Swim,Breath,Oxygen,Drown,Bubble,DeepPearl")
ATLAS = Path(__file__).resolve().parents[1] / "Atlas"
TOWN, RAID, SUB = "Bay_01", "Bay_01_boss", "Bay_Submersible"
F1, F2, F6, F8, F12, F15 = ("Bay_Fort_" + n for n in ("01", "02", "06", "08", "12", "15"))
C1, C2, C4, C5, C6, C9, C11, WRECK = (
    "Bay_Cave_" + n for n in ("01", "02", "04", "05", "06", "09", "11", "Sub"))
S1, S2, S3, S4, S5, S6, S7, S8, S9 = ("Bay_Ship_%02d" % n for n in range(1, 10))
FLEET, ESCAPE, ISLAND = "Bay_Armada", "Bay_Ship_Escape", "Bay_Treasure_Island"
STONE, CAPTAIN, DREAD = "Bay Wayfinder Stone", "Pirate Boss", "Pirate Boss Kelp"
SUB_OK, CREST, ASSAULT = "UnlockedBaySubmersible", "completedMemory_seafarer", "defeatedBayTownAssault"
DEPTHS, CREW, TAKEN = "DiscoveredLocation_DeepCave", "defeatedKelpPirateCrew", "collectedPirateLodestone"
ARMADA, ENGINE, UPGRADE = "DiscoveredLocation_Armada", "destroyedBayGalleonEngine", "upgradedSeafarerCrest"
SEEN, MAP, BATTLE = "bayPirateBossFinalEncountered", "HasBayGalleonMap", "bayFort08_battleCompleted"
FORT = (F1, F2, F6, F12, F8, F15)
CAVE = (C1, C9, C6, WRECK, C4, C5, C2, C11)
SHIP = (FLEET, S1, S2, S4, S5, S6, S5, S9, S5, S6, S2, S7, S8)
EXIT = (S8, S2, S3, ESCAPE, ISLAND)
# Retain gates supported by the intended itinerary. The shorter F1 -> F6 and C6 -> C5
# shortcuts depend on barriers and would skip unconfirmed interactions.
WALKS = (FORT, CAVE, (C6, "Bay_Cave_03", "Bay_Cave_08"),
         (C4, "Bay_Cave_12", "Bay_Cave_07"), ("Bay_Cave_12", "Bay_Cave_10"))
LOWER_GATES = {(S2, S4): "right3", (S4, S5): "right2"}
DOCK_LABELS = {TOWN: "纺络湾", F1: "劫掠者堡垒", C1: "溺亡海渊", FLEET: "孵育崖（先到舰队）"}
CANNONS = ((178.4, 15.9), (460.1, 18.8), (702.1, 6.4))
LINKED = ("Pirate Hookshot", "Pirate Hookfly", "Pirate Fly", "Pirate Cannonball", "Pirate Crab", "Pirate Huge")


@lru_cache
def _atlas(name):
    return json.loads((ATLAS / (name + ".json")).read_bytes())


def _mark(scene, obj, action, **extra):
    return dict(scene=scene, name=obj["name"], xy=[obj["x"], obj["y"]], action=action, **extra)


def _point(scene, name, action):
    rows = [o for o in _atlas("rooms")[scene]["points"] if o["name"] == name]
    if len({(o["x"], o["y"]) for o in rows}) != 1:
        raise ValueError(f"未能唯一定位 {scene} / {name}")
    return _mark(scene, rows[0], action)


def _script(scene, target, action):
    row, = (o for o in _atlas("special")[scene] if o.get("matched") and o.get("target") == target)
    return _mark(scene, row, action, to=target, entry=row["entry"], kind="script")


def _gate(scene, target, via=None):
    via = via or LOWER_GATES.get((scene, target))
    row, = (g for g in _atlas("rooms")[scene]["gates"]
            if g["target"] == target and (not via or g["name"] == via))
    action = {
        (F1, F2): "右行至木板 (398,12.8)，破板后过门",
        (F2, F6): "攀至左上口，避开左下回港口",
        (F6, F12): "走最高右口，勿进中层右口",
        (C9, C6): "下到底，走左下口",
        (C6, WRECK): "往右下，破沉船木板",
        (C5, C2): "向右穿隐藏墙和瀑布，查 (137.26,24.03) 破墙",
        (S2, S4): "先查 y53 活门，y42 出口还需核对 x217～226 的挡板",
        (S4, S5): "沿下层右行，另有 right1 (324.5,56)",
        (S2, S7): "下层左口进炉道",
        (S8, S2): "沿逃生通路向右回中井，复核破墙和单向挡板",
        (S2, S3): "升到 y111 后走最高左口",
    }.get((scene, target), "从这里回泅海号" if target == SUB else "核对当前出口后通过")
    return _mark(scene, row, action, to=target, entry=row["entry"], kind="gate")


def _approach(start, goal):
    """Choose a room itinerary only. Walking links are explicitly curated above."""
    docks = {r["room"] for r in _atlas("travel")["sub"]} - {ISLAND}
    edges = {s: [SUB] for s in docks}
    edges[SUB] = list(DOCK_LABELS)
    for path in WALKS:
        for a, b in zip(path, path[1:]):
            edges.setdefault(a, []).append(b)
            edges.setdefault(b, []).append(a)
    queue, seen = deque([(start,)]), {start}
    while queue:
        path = queue.popleft()
        if path[-1] == goal:
            return path
        for nxt in edges.get(path[-1], []):
            if nxt not in seen:
                seen.add(nxt)
                queue.append((*path, nxt))
    return ()


def _sail(goal, room):
    doors = [d for d in room.get("gates", []) if d.get("name") == "top1"]
    if len(doors) == 1 and doors[0].get("to") == goal:
        row, = (o for o in _atlas("rooms")[SUB]["gates"] if o["name"] == "top1")
        return _mark(SUB, row, "已停靠，走上舱口", kind="gate", to=goal, entry="bot_sub")
    label = DOCK_LABELS[goal]
    if goal == FLEET:
        label += "，若因诅咒受阻先解除"
    return dict(_point(SUB, "Machine", f"核实停靠处，必要时选{label}，复核目的地再确认"),
                kind="travel", to=goal)


def _island_return(obs, scene):
    if scene == ISLAND:
        return (ISLAND,)
    if scene == SUB:
        top = [g for g in obs.get("room", {}).get("gates", []) if g.get("name") == "top1"]
        if len(top) == 1 and top[0].get("to") == ISLAND:
            return (SUB, ISLAND)
    return ()


def _bench(scene):
    name = "RestBench (1)" if scene == F12 else "RestBench"
    return _point(scene, name, "建议先坐长椅，以重生点复核")


def _at_rest(obs, scene):
    p = obs["progress"]
    marker = "RestBench (1)" if scene == F12 else "RestBench"
    player = obs.get("room", {}).get("player", {})
    return (p.get("respawnScene") == scene and p.get("respawnMarkerName") == marker
            and player.get("respawnScene", scene) == scene)


def _position(obs):
    point = None
    for raw in (obs.get("state", {}).get("xy"), obs.get("near", {}).get("here")):
        if raw is None:
            continue
        x,y = map(float, raw.split(",") if isinstance(raw,str) else raw)
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError("无效的观察位置")
        if point is not None and math.dist(point,(x,y)) >= 1.6:
            raise ValueError("同批观测的坐标不一致")
        if point is None:
            point = (x,y)
    return point


def _via(scene, target, obs):
    """Conditional landmarks before a specific exit. None are inferred completed."""
    p = obs["progress"]
    room = obs.get("room", {})
    here = obs.get("state", {}).get("scene") or room.get("scene")
    if scene == SUB:
        return [_sail(target, room if here == SUB else {})]
    if (scene, target) == (S3, ESCAPE):
        return [_script(S3, ESCAPE, "逃生阶段打破玻璃，等待剧情切换")]
    if (scene, target) == (ESCAPE, ISLAND):
        return [_script(ESCAPE, ISLAND, "剧情入口，等待自动转场，不走 bot1 回船")]
    marks = []
    if scene == F12 and target == F8 and not _at_rest(obs, F12):
        marks.append(_bench(F12))
    if (scene, target) == (WRECK, C4):
        marks.extend([
            _point(WRECK, "Bay Pirate Lever", "检查上层拉杆"),
            _point(WRECK, "Tracking Object", "调查磁石线索，追踪线断时再调查"),
            _point(WRECK, "Bay Pirate Lever (1)", "检查下层近路拉杆"),
        ])
        if not _at_rest(obs, WRECK):
            marks.append(_bench(WRECK))
    if (scene, target) in ((C4, C5), (C5, C2), (C2, C11)):
        marks.append(_point(scene, "Tracking Object (1)", "线索中断时调查圆环或残骸"))
        if scene == C2:
            marks.append(_point(scene, "Tracking Object (2)", "复查第二个追踪点"))
    if scene == FLEET and target == S1:
        position = _position(obs) if here == FLEET else None
        marks.extend(dict(scene=scene, name="Pirate_Cannon_Mounted", xy=list(xy),
                          action="沿途清甲板，核对可乘炮的提示") for xy in CANNONS
                     if not position or position[0] < xy[0]+1.25)
        marks.append(_point(FLEET, "Lever Top", "向右跨船清甲板，按现场提示乘炮，到大船开启舱盖"))
    if scene == S1 and target == S2:
        if not _at_rest(obs, S1):
            marks.append(_bench(S1))
        if p.get(MAP) is not True:
            marks.append(_point(S1, "Map Inspect", "先取无畏号地图，确认 HasBayGalleonMap"))
    if scene == S6 and target == S5:
        marks.append(dict(scene=S6, name="Plate", xy=[239.5, 75.1],
                          action="清餐厅，踩压板，查左门 (228.69,76.05) 是否开启后折返"))
    if scene == S9 and not _at_rest(obs, S9):
        marks.append(_bench(S9))
    if scene == S6 and target == S2:
        marks.append(_point(S6, "bay_ship_glow_door", "复核左门，未开则清怪并踩 (239.5,75.1) 压板"))
    via = None
    if here == scene and (scene,target) in LOWER_GATES:
        exits = [g["name"] for g in room.get("gates",[]) if g.get("to")==target and g.get("closed") is False]
        if len(exits) == 1:
            via = exits[0]
        elif scene == S4 and "right1" in exits:
            pos = _position(obs)
            if pos and pos[0] > 313 and pos[1] > 51:
                via = "right1"
    marks.append(_gate(scene, target, via))
    return marks


def _journal(j):
    """A missing entry is evidence only for a complete 33502 deficit snapshot."""
    if not isinstance(j, dict) or j.get("all") != 258 or type(j.get("complete")) is not int:
        return None
    entries = j.get("entries")
    if not isinstance(entries, list) or not 0 <= j["complete"] <= 258 or len(entries) + j["complete"] != 258:
        return None
    missing = set()
    for e in entries:
        if not isinstance(e, dict):
            return None
        name, have, want = e.get("name"), e.get("have"), e.get("want")
        if (not isinstance(name, str) or not name or name != name.strip() or name in missing
                or type(have) is not int or type(want) is not int or not 0 <= have < want
                or (name in (CAPTAIN, DREAD) and want != 1)):
            return None
        missing.add(name)
    return missing


def _item(bag, name):
    """Only a positive visible count proves possession. Absence is not proof of loss."""
    if not isinstance(bag, dict) or "items" not in bag:
        return None
    if not isinstance(bag["items"],list):
        raise ValueError("物品观测格式错误")
    matches = [i for i in bag["items"] if isinstance(i,dict) and i.get("name")==name]
    if not matches:
        return None
    if len(matches)!=1 or type(matches[0].get("n")) is not int or matches[0]["n"]<0:
        raise ValueError("物品观测重复或数量无效")
    hidden = matches[0].get("AmountWhileHidden", 0)
    if type(hidden) is not int or hidden < 0:
        raise ValueError("隐藏物品数量无效")
    return matches[0]


def _has_stone(bag):
    item = _item(bag, STONE)
    return bool(item and item["n"]>0)


def _hidden_stone(bag):
    # Pad 1.2.1 lists visible counts only. If a richer offline record explicitly
    # provides this native amount, don't silently treat it as zero or deliver it.
    item = _item(bag, STONE)
    return bool(item and item.get("AmountWhileHidden", 0) > 0 and item["n"] == 0)


def _foe(obs, name):
    """Only report a positive sighting. A disappeared actor is never a victory flag."""
    for enemy in obs.get("room", {}).get("foes", []):
        if enemy.get("name") != name or enemy.get("live") is not True or enemy.get("hp", 0) <= 0:
            continue
        x, y = map(float, enemy["xy"].split(","))
        if math.isfinite(x) and math.isfinite(y):
            return dict(scene=obs["room"]["scene"], name=name, xy=[x, y], kind="foe",
                        action="仍在场，按观测位置继续战斗，战后重新核对进度")
    return None


def _review(hint):
    return dict(status="review", phase="check", hint=hint, route=[])


def _route(obs, phase, hint, path, final=()):
    if not path:
        return _review("当前房间不在已核对的路径上。" + hint)
    route = [mark for a, b in zip(path, path[1:]) for mark in _via(a, b, obs)]
    route.extend(final)
    # A room snapshot can disprove a static route. It cannot prove a wall is open.
    gates = obs.get("room", {}).get("gates")
    exit_mark = next((m for m in route if m["scene"] == path[0] and m.get("kind") == "gate"), None)
    if gates is not None and exit_mark:
        matches = [g for g in gates if g.get("name") == exit_mark["name"]
                   and g.get("to") == exit_mark["to"] and g.get("gate") == exit_mark["entry"]]
        names = [g for g in gates if g.get("name") == exit_mark["name"]]
        if len(matches) == len(names) == 1 and matches[0].get("closed") is True:
            # Two native hatches genuinely start closed. Stop the advice at the
            # mechanism. Only the room planner can check the lever or sensor.
            key = path[0],exit_mark["name"]
            if key in ((FLEET,"bot2"),(C1,"bot_sub")) and matches[0].get("door") is False:
                x,y = map(float,matches[0]["xy"].split(","))
                a,b = exit_mark["xy"]
                local = (math.dist((x,y),(a,b)) < 1.0 if key[0] == FLEET else
                         abs(x-a) < .8 and abs(y-b) < 1.7 and obs["progress"].get("BaySubEnteredFromScene")==C1)
                if local:
                    action = ("在主舰核实顶部拉杆和下方平台，确认舱盖开启后再过门。" if key[0] == FLEET else
                              "在艇首核实唯一的 Open Range 感应区及实际舱盖位置。")
                    before = route[:route.index(exit_mark)]
                    if key[0] == C1:
                        before.append(dict(scene=C1,name="Open Range",xy=[x,y],kind="mechanism",action=action))
                    return dict(status="guide",phase=phase,hint=action,route=before)
        if len(matches) != 1 or len(names) != 1 or matches[0].get("closed") is not False:
            return dict(status="review", phase=phase, hint="当前出口未开放或与地图不符，先复核机关和房间。",
                        route=route[:route.index(exit_mark)])
    return dict(status="guide", phase=phase, hint=hint, route=route)


def _ship(obs, scene):
    p = obs["progress"]
    if scene in (S1,FLEET) and p.get("respawnScene") == S9:
        return _review("当前重生点已在 09，不能重跑 01 长椅或首登舰队流程。")
    map_item = _item(obs.get("bag"),"BayGalleonMap")
    if scene in (S1,FLEET) and p.get(MAP) is not True and map_item and (
            map_item["n"] > 0 or map_item.get("AmountWhileHidden",0)>0):
        return _review("船内地图物品可见但原生归属未确认，请先核对同批地图标记。")
    if scene == S3:
        return _route(obs, "ship", "引擎未毁，玻璃逃生尚未启用，先回中井。", (S3, S2))
    if scene not in SHIP:
        return _route(obs, "sail", "补给后前往孵育崖，先穿舰队。", _approach(scene, FLEET))
    if p.get(MAP) is not True and scene not in (FLEET, S1):
        return _review("毁引擎前先核实 HasBayGalleonMap，地图在 Bay_Ship_01 (252.67,116.47)。")
    # Repeated rooms have different exits on the two visits. The respawn room is
    # evidence of the second bench. It says nothing about the pressure plate.
    rested = _at_rest(obs, S9)
    position = _position(obs)
    if scene == S2 and rested:
        start = SHIP.index(S2, 3)
    elif scene == S5 and rested:
        start = SHIP.index(S5, 7)
    elif scene == S6 and rested:
        start = SHIP.index(S6, 7)
    elif scene == S5 and ((position and position[0] < 336 and position[1] >= 90) or
                          (obs.get("previous_scene") == S6 and not position)):
        start = SHIP.index(S5, 5)
    else:
        start = SHIP.index(scene)
    if scene in (S7, S8) and not rested:
        return _review("尚未核实第二张长椅，先检查 Bay_Ship_09 (14.73,6.12) 和当前重生点。")
    return _route(obs, "engine" if scene == S8 else "ship",
                  "毁引擎前先确认地图、两张长椅和餐厅左门。板和门须按现场复核。",
                  SHIP[start:], [dict(scene=S8, name="引擎（攻略估计）", xy=[11, 75],
                                      action="清怪，确认补给后向左击碎发光引擎，复查 " + ENGINE)])


def _meego(obs, scene, delivery):
    hint = ("交磁石，清完来袭者再对话，等 " + ARMADA if delivery
            else "查看港口心愿墙 (122.4,12.6) 的《悲恸之海》。未出现可回艇休息或直接找米戈，等 " + DEPTHS)
    variants = ["Bay Smeebug", "Bay Smeebug (Working)"]
    active = obs.get("near", {}).get("active", [])
    if scene == F12:
        if delivery:
            for enemy in obs.get("room", {}).get("foes", []):
                name = enemy.get("name", "")
                if name.startswith("Bay Pirate ") and (foe := _foe(obs, name)):
                    return _route(obs, "defend_meego", "先清米戈附近的来袭者，再对话核对航点。",
                                  (scene,), [foe])
        found = [n for n in variants if any((" " + n + "|") in line for line in active)]
        if found:
            variants = found
    return _route(obs, "deliver" if delivery else "meego", hint, _approach(scene, F12),
                  [_point(F12, n, "找场内实际出现的米戈对话（两种形态择一）") for n in variants])


def _decide(obs):
    scene = obs.get("state", {}).get("scene") or obs.get("room", {}).get("scene")
    if (not isinstance(scene, str) or not scene or
            any(obs.get(k, {}).get("scene", scene) != scene for k in ("room", "near")) or
            obs.get("map",{}).get("room",scene) != scene):
        return _review("请提供一致的房间观测。")
    p = obs["progress"]
    journal = _journal(obs.get("journal"))
    if p.get(ENGINE) is not True:
        player = obs.get("room",{}).get("player",{})
        if "respawnScene" in player and "respawnScene" in p and p["respawnScene"] != player["respawnScene"]:
            return _review("角色和进度的重生点不一致，请重取同一批观测。")
        if scene in (ESCAPE,ISLAND) or p.get(SEEN) or p.get(UPGRADE):
            return _review("已在逃生或终战阶段，先复核引擎标记，不重跑舰内前置。")
    if scene in (*SHIP,S3,ESCAPE,ISLAND) or p.get(ENGINE) or p.get(ARMADA):
        if any(p.get(k) is False for k in (SUB_OK,CREST,ASSAULT,DEPTHS,CREW,ARMADA)):
            return _review("舰队、船内或终战现场与前置观测不一致，不回退早期阶段。")
    if scene in (*SHIP,S3,ESCAPE) and (p.get(SEEN) or p.get(UPGRADE)):
        return _review("已观测到船长终战，当前船舱与晚期标记不一致，不重跑逃生。")
    if scene in CAVE and any(p.get(k) is False for k in (SUB_OK,CREST,ASSAULT,DEPTHS)):
        return _review("已在海渊，现场与前置标记不一致。")
    for k in (SUB_OK, CREST, ASSAULT, DEPTHS, CREW, TAKEN, ARMADA, ENGINE, UPGRADE, SEEN, BATTLE,
              MAP, "DiscoveredLocation_Fort", "BayTownAssaultIsActive"):
        if k in p and type(p[k]) is not bool:
            return _review("字段值无效，请复核 " + k)
    # Reject a mixed/old sample before it can claim a late milestone.
    prerequisites = ((ASSAULT, (SUB_OK, CREST)), (DEPTHS, (ASSAULT,)), (CREW, (DEPTHS,)),
                     (TAKEN, (CREW,)), (ARMADA, (DEPTHS, CREW)), (ENGINE, (ARMADA,)),
                     (SEEN, (ASSAULT, ENGINE)), (UPGRADE, (ASSAULT, SEEN, ENGINE)))
    for field, deps in prerequisites:
        for dep in deps:
            if p.get(field) and p.get(dep) is False:
                return _review(f"进度矛盾，复核 {field} 和 {dep}")
    # Check later milestones before consulting any early itinerary. Otherwise
    # old booleans could send a completed character back to the first unlock.
    if journal is not None:
        if DREAD not in journal and any(p.get(k) is False for k in (SUB_OK,CREST,ASSAULT,DEPTHS,CREW)):
            return _review("恐怖之爪已记入完整日志，早期进度不一致。")
        if CAPTAIN not in journal and (DREAD in journal or any(p.get(k) is False for k in (ARMADA,ENGINE,SEEN))):
            return _review("终战已记入完整日志，舰队或逃生进度不一致。")
    if p.get(ARMADA) is not True and (_has_stone(obs.get("bag")) or _hidden_stone(obs.get("bag"))):
        if any(p.get(k) is False for k in (SUB_OK,CREST,ASSAULT,DEPTHS,CREW)):
            return _review("磁石物品记录与早期进度不一致。")
    for field in (SUB_OK, CREST):
        if field not in p:
            return _review("缺少 " + field)
    if not p[SUB_OK]:
        return dict(status="guide", phase="sub", hint="先完成加莫加与生质拉克斯，放下并登上泅海号。",
                    route=[_point("Bay_Island_Basement_03", "bay_lever", "操作绞盘，复查 " + SUB_OK)])
    if not p[CREST]:
        if p.get("DiscoveredLocation_Fort") is False:
            return dict(status="guide", phase="reef", hint="先在尖滩礁敲钟 A A B B B C D，使用望远镜。",
                        route=[_point("Bay_Island_Test", "telescope", "确认发现堡垒")])
        return _route(obs, "crest", "到远航者祭台缚丝，战斗后复查记忆与 08 战斗标记。",
                      _approach(scene, F8), [_point(F8, "Crest Get Shrine", "缚丝，完成远航者记忆")])
    if scene == F8 and p.get(BATTLE) is not True and not p.get(ASSAULT):
        return _route(obs, "fort_battle", "先核实或完成祭台战，复查 " + BATTLE, (scene,))
    if ASSAULT not in p:
        return _review("缺少 " + ASSAULT)
    if not p[ASSAULT]:
        here = TOWN if scene == RAID else scene
        active = p.get("BayTownAssaultIsActive") or scene == RAID
        captain = _foe(obs, "Bay Pirate Boss") if here == TOWN else None
        if captain:
            return _route(obs, "assault", "港口首战，击退后继续对话。", (scene,), [captain])
        return _route(obs, "assault", ("港口袭击中。" if active else "回纺络湾查袭击叠加层。")
                      + "击退后对话，仅确认 " + ASSAULT + "，船长终战仍未完成。",
                      _approach(here, TOWN), [_point(RAID, "Bay Defeat NPC", "在 Bay_01 清波次，击退船长并对话")])
    if scene == RAID or p.get("BayTownAssaultIsActive") or (scene == TOWN and _foe(obs, "Bay Pirate Boss")):
        return _review("港口袭击标记已结算但仍有袭击现场信号，等待叠加层结束并重新核查。")
    if journal is not None and p.get(CREW) is True and DREAD in journal:
        return _review("海渊战结算与完整日志不一致，请复核当前观测。")
    if p.get(UPGRADE) or (journal is not None and CAPTAIN not in journal):
        if journal is None or CAPTAIN in journal or UPGRADE not in p:
            return _review("升级和终战证据不全或矛盾，复核完整 258 项日志和 " + UPGRADE)
        if (DREAD in journal or any(p.get(k) is False for k in (DEPTHS, CREW, ARMADA, ENGINE, SEEN))
                or (scene == ISLAND and _foe(obs, "Bay Pirate Boss"))):
            return _review("终战日志与前置或场内首领矛盾，复核同一时刻的进度。")
        if p[UPGRADE]:
            linked = [name for name in LINKED if name in journal]
            return dict(status="complete", phase="epilogue", route=[],
                        pending_linked=linked,
                        hint="猎人日志已记蓝血船长，远航者已升级。Steam 解锁需独立核对。"
                        + ("另有劫掠者联动缺项，请复核日志。" if linked else ""))
        return _route(obs, "bind", "日志已记终战，继续对话并缚丝。返场检查右侧祭台。",
                      _island_return(obs, scene),
                      [_point(ISLAND, "Final Defeat NPC", "战后对话"), _point(ISLAND, "Crest Get Shrine", "缚丝"),
                       _point(ISLAND, "Crest Get Shrine Return", "返场备选，复查 " + UPGRADE)])
    if DEPTHS not in p:
        return _review("缺少 " + DEPTHS)
    if not p[DEPTHS]:
        return _meego(obs, scene, False)
    if ARMADA not in p:
        return _review("先复核 " + ARMADA + "，交付后磁石可能已离开物品栏。")
    if not p[ARMADA]:
        boss = _foe(obs, "Bay Pirate Hulk Kelp Variant") if scene == C11 else None
        if boss and (p.get(CREW) or p.get(TAKEN) or (journal is not None and DREAD not in journal)):
            return _review("已见海渊战结算标记但恐怖之爪仍在场，请复核观测。")
        if _hidden_stone(obs.get("bag", {})):
            return _review("磁石暂时隐藏，先核对可见持有或交付状态，不重取或交付。")
        if _has_stone(obs.get("bag", {})) or p.get(TAKEN):
            if p.get(CREW) is False or (journal is not None and DREAD in journal):
                return _review("已见磁石但海渊战未结算，请复核观测。")
            return _meego(obs, scene, True)
        won = p.get(CREW)
        if journal is not None:
            if won is not None and won != (DREAD not in journal):
                return _review("恐怖之爪日志与海渊战字段矛盾，请重新核查。")
            won = DREAD not in journal
        if won is None:
            return _review("缺少 " + CREW + " 和完整猎人日志。")
        if won and TAKEN not in p:
            return _review("已胜恐怖之爪，缺少磁石领取标记 " + TAKEN)
        if won:
            if scene not in CAVE and not (scene == SUB and p.get("BaySubEnteredFromScene") == C1):
                return dict(status="review",phase="pickup",route=[],
                            hint="恐怖之爪已败，离开海渊后未确认磁石。先核查米戈、战门和隐藏物品，不重走拾取。")
            return _route(obs, "pickup", "拾取磁石，查 " + TAKEN + " 或物品栏 " + STONE,
                          _approach(scene, C11), [_point(C11, "Collectable Item Pickup Return", "检查返场拾取点")])
        if boss:
            return _route(obs, "dreadclaw", "恐怖之爪在场，战后复核海渊战和磁石两项。", (C11,), [boss])
        end = [_point(C11, "Tracking Object (1)", "复查追踪点，右侧 (58.12,13.99) 可破墙")]
        if not _at_rest(obs, C11):
            end.append(_bench(C11))
        end.append(_point(C11, "Inspect Region", "调查遗体，清两波并打恐怖之爪"))
        return _route(obs, "dreadclaw", "沿沉船追踪线找恐怖之爪，战后单独确认磁石。",
                      _approach(scene, C11), end)
    if ENGINE not in p:
        return _review("缺少 " + ENGINE)
    if not p[ENGINE]:
        return _ship(obs, scene)
    if scene == ISLAND:
        if journal is None:
            return _review("先核对完整猎人日志，区分终战和战后缚丝。")
        captain = _foe(obs, "Bay Pirate Boss")
        return _route(obs, "final", "终战已遭遇，继续战斗并复核日志。" if p.get(SEEN)
                      else "从下方登陆，登顶触发终战。", (ISLAND,),
                      [captain or _point(ISLAND, "Final Intro NPC", "终战，留意实际移动的首领")])
    if scene in EXIT:
        return _route(obs, "escape", "引擎已毁，走逃生路线。", EXIT[EXIT.index(scene):])
    if path := _island_return(obs, scene):
        return _route(obs, "return", "当前舱口已指向孵育崖，返场后复核终战和缚丝状态。", path)
    return _review("引擎已毁，先核实逃生阶段或返场航点，不能按原来航线回船。")


def next_step(observation):
    """Return JSON-compatible offline advice. Never produces controller commands."""
    try:
        return _decide(observation)
    except (AttributeError, TypeError, ValueError, KeyError, OSError, IndexError, OverflowError):
        return _review("缺少有效的观测或对应版本的离线 Atlas 数据。")


def _resume(obs):
    """Advise a fresh module and options for this room, without inheriting counters.

    Use OBSERVE for the combined input. This does not dispatch, authorize or run
    a module. A guide can have no matching planner (for example while sailing).
    """
    advice = next_step(obs)
    result = dict(advice, module=None, options={})
    if advice["status"] != "guide":
        return result
    p = obs["progress"]
    room = obs.get("room", {})
    scene = obs.get("state", {}).get("scene") or room.get("scene")

    def hold(text):
        return dict(_review(text), module=None, options={})

    q = obs.get("state",{})
    _position(obs)
    text = q.get("state","")
    if (q.get("connected") is False or q.get("current") or q.get("remaining") or q.get("key")
            or any(word in text for word in ("Menu_Title","MainMenu","Options","SaveProfile","ClearSave",
                                              "Delete","Inventory","Remap","Quit","ExitTo"))
            or (("/pause" in text or "PAUSED" in text) and not (q.get("autoPaused") is True and
                 text.endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton")))):
        return hold("当前处于手动菜单、断连或前一段未结束。")
    if scene == SUB:
        top = [g for g in room.get("gates",[]) if g.get("name")=="top1"]
        if len(top) != 1 or p.get("BaySubEnteredFromScene") != top[0].get("to"):
            return hold("停靠记录与艇内出口不一致，先确认本次航行。")
    if scene in (FLEET,S1) and advice["phase"] == "ship":
        if type(p.get(MAP)) is not bool:
            return hold("舰队接手前需确认无畏号地图标记。")
        if scene == S1 and p.get("respawnScene") == S1 and not _at_rest(obs,S1):
            return hold("首舱重生点并未确认是 RestBench。")
        result.update(module="armada", options={"armada_goal":"interior"})
    elif scene in (S2,S3,S4,S5,S6,S7,S8,S9,ESCAPE) and advice["phase"] in ("ship","engine","escape"):
        if not p.get(ENGINE) and (p.get(MAP) is not True or not any(_at_rest(obs,k) for k in (S1,S9))):
            return hold("船内接手前需确认地图和实际的 01 或 09 长椅标记。")
        result.update(module="ship", options={"goal":"island" if p[ENGINE] else "ready"})
    elif scene == ISLAND and advice["phase"] in ("final","bind"):
        result.update(module="treasure",options={"treasure_goal":"upgrade"})
    elif scene in (*CAVE,SUB) and advice["phase"] in ("pickup","dreadclaw","deliver"):
        if scene == C1 and p.get("BaySubEnteredFromScene") != C1:
            return hold("当前洞口与艇的停靠记录不一致。")
        if scene == SUB:
            tops = [g for g in room.get("gates",[]) if g.get("name") == "top1"]
            if (len(tops) != 1 or tops[0].get("to") != C1 or tops[0].get("closed") is not False
                    or tops[0].get("gate") != "bot_sub" or p.get("BaySubEnteredFromScene") != C1):
                return result
            if advice["phase"] == "deliver":
                return result
        if type(p.get(CREW)) is not bool or type(p.get(TAKEN)) is not bool:
            return hold("海渊接手必须有独立的战斗与领取标记。")
        if p[CREW] and not p[TAKEN] and not isinstance(obs.get("bag",{}).get("items"),list):
            return hold("未取得可见物品栏，不能假定磁石未领。")
        result.update(module="deepcave", options={"goal":"roundtrip"})
    return result


def resume(obs):
    """Return a room-based advisory handoff. Never run the suggested planner."""
    try:
        result = _resume(obs)
        if result.get("module") == "deepcave":
            # Optional diversions. Do not infer an uncollected pickup from an
            # inactive object or missing bag entry, or gate the main quest on it.
            p = obs["progress"]
            result["optional"] = [
                dict(scene="Bay_Cave_08",xy=[37.863,17.134],item="Bay Kelp Cave Map",
                     flag="HasBayKelpForestMap",observed=p.get("HasBayKelpForestMap")),
                dict(scene="Bay_Cave_07",xy=[41.484,65.252],item="Psalm Cylinder Bay Kelp Caves",
                     flag="collectedBayKelpPsalmCylinder",observed=p.get("collectedBayKelpPsalmCylinder")),
                dict(scene=C5,xy=[59.109,59.366],item="Rosary_Set_Huge_Pearl",flag=None,observed=None),
            ]
            for item in result["optional"]:
                if type(item["observed"]) is not bool:
                    item["observed"] = None
        return result
    except (AttributeError,TypeError,ValueError,KeyError,IndexError,OverflowError):
        return dict(_review("接手观测不完整，未选择旧路线。"),module=None,options={})


if __name__ == "__main__":
    if sys.stdin.isatty():
        raise SystemExit("请从标准输入传入一份离线观测 JSON，见 PIRATES.md。")
    if sys.argv[1:] not in ([],["--resume"]):
        raise SystemExit("用法 pirates.py [--resume]，输入为单份观测。")
    query = resume if "--resume" in sys.argv else next_step
    print(json.dumps(query(json.load(sys.stdin)), ensure_ascii=False, indent=2))
