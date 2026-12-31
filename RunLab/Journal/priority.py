"""One read-only cross-quest decision from a caller-supplied 1.1.33502 snapshot."""
from __future__ import annotations

import argparse
from collections import deque
import json
from math import isfinite
from pathlib import Path
import re
import sys

if __package__:
    from . import special_hunts as S
else:
    import special_hunts as S

# Both providers only read public route catalogues. Never import the game runner.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from Auto import pirates as P
    from Bay import fishroute as R
finally:
    sys.path.pop(0)

T, F = S.T, S.F
OBSERVE = ("room near journal bag fish waters switches read=BaySub,Seafarer,TownAssault,Fort08,"
           "DiscoveredLocation,Smeebug,Pirate,Lodestone,Galleon,Armada,respawn,HeroCorpse,"
           "Linecaster,Lure,BayMansionAttendant,BlueAngel,hasSuperJump,Boatbug,Gull,"
           "CrashedAirship,collectedFortCellKey,hitCrowCourtSwitch,nuu")
ANGEL = "Blueblood Angel"
MEMENTO = "BayMansionAttendantGaveMemento"
BLUE, LAVA, KEY = "HasLocketLure", "hasLavaLure", "BayMansionAttendantGaveKey"
FISH_CHECKS = {"verify_slot", "verify_pool", "verify_boss", "verify_access", "observe", "budget"}
COMMIT = {P.RAID, P.FLEET, *P.SHIP, *P.EXIT}


def _goal(phase, scene, hint, verify, *, status="guide", **more):
    return dict(status=status, phase=phase, scene=scene, hint=hint, verify=verify, **more)


def _review(phase, scene, hint):
    return _goal(phase, scene, hint, "取得同一时点的新快照后重新判断。", status="review")


def _scene(s):
    T.require(isinstance(s, dict) and isinstance(s.get("progress"), dict), "缺少 progress")
    room = s.get("room", {})
    st = s.get("state", {})
    here = room.get("scene") or st.get("scene")
    T.require(isinstance(here, str) and here in T.GRAPH, "未知房间")
    for key in ("room", "state", "near", "switches", "waters", "map"):
        if key in s:
            field = "room" if key == "map" else "scene"
            T.require(s[key].get(field, here) == here, key + " 与当前场景不符")
    return here


def _blocked(values):
    result = set()
    for item in values:
        if isinstance(item, str):
            item = tuple(item.split("/", 1)) if "/" in item else item
        elif isinstance(item, list):
            item = tuple(item)
        scene = item if isinstance(item, str) else item[0]
        T.require(scene in T.GRAPH and (isinstance(item, str) or len(item) == 2
                  and isinstance(item[1], str) and item[1]), "排除地点或鱼群无效")
        result.add(item)
    return result


def _summary(s, need, fish):
    groups = F.coverage(s["journal"])
    bay = {k: n for k, n in need.items() if T.RECORDS[k]["primary"].startswith("Bay_")}
    direct = {k: n for k, n in bay.items() if k not in T.PARENTS}
    journal = dict(complete=s["journal"]["complete"], missing=len(need), counts=sum(need.values()),
                   bayEntries=len(bay), bayCounts=sum(bay.values()), bayDirectEntries=len(direct),
                   bayDirectCounts=sum(direct.values()),
                   groups={k: [v["entries"], v["counts"]] for k, v in groups.items()})
    fishing = None
    if fish is not None:
        given, known, used = fish
        fishing = dict(known=len(known), given=len(given), net=used, free=99-used,
                       missing=sorted(R.ALL-known), pending=sorted(known-given),
                       toCatch=60-len(known), toSell=60-len(given),
                       toLava=max(0, 22-len(given)), toKey=max(0, 36-len(given)))
    p = s["progress"]
    return dict(journal=journal, fish=fishing, linked=S.links(s["journal"]),
                bosses=dict(captainRecorded=P.CAPTAIN not in need, dreadRecorded=P.DREAD not in need,
                            upgraded=p.get(P.UPGRADE), angelRecorded=ANGEL not in need,
                            angelFlag=p.get("defeatedBlueAngel"), fishingMemento=p.get(MEMENTO)))


def _consistency(s, here, need, fish):
    p = s["progress"]
    flags = S.flags(p)
    for k in ("hasSuperJump", "DiscoveredLocation_Reef", "DiscoveredLocation_Blue", P.SEEN,
              P.MAP, "DiscoveredLocation_Fort"):
        T.require(k not in p or type(p[k]) is bool, "进度字段无效 " + k)
    if flags.get("recoverFirst"):
        return _review("recover", here, "有未回收丝茧，先核对当前生命和丝茧位置。")
    st = s.get("state", {})
    view = st.get("state", "")
    if st.get("connected") is False or st.get("current") or st.get("remaining") or st.get("key"):
        return _review("wait", here, "连接中断或上一段输入未结束。")
    if (re.search(r"OptionsScreen|OptionsMenu|Inventory|Remap|SaveProfile|ClearSave|QuitGame|dead|hp0/|hazard", view, re.I)
            or ("PAUSED" in view or "/pause" in view) and not (
                st.get("autoPaused") is True and view.endswith("/Controls/ContinueButton"))):
        return _review("wait", here, "手动暂停、菜单或角色状态异常，暂停推进。")
    for name, flag in ((ANGEL, "defeatedBlueAngel"), (P.DREAD, P.CREW)):
        T.require(flag not in p or p[flag] == (name not in need), name + " 的日志与击败开关不一致")
    T.require(not p.get(P.UPGRADE) or P.CAPTAIN not in need, "船长日志与升级开关不一致")
    T.require(not p.get(P.ARMADA) or P.DREAD not in need, "舰队已开但恐怖之爪日志仍缺")
    if here == R.CAVE and p.get("defeatedBlueAngel"):
        T.require(not _angel_active(s), "生质迪娅已记击败却仍有战斗观测")
    if fish is not None:
        given, _, _ = fish
        for field, minimum in ((LAVA, 22), (KEY, 36), (BLUE, 36), (MEMENTO, 60)):
            T.require(not p.get(field) or len(given) >= minimum, f"{field} 与实际交售种数冲突")
    lure = p.get("LinecasterToolState")
    T.require(lure != 1 or p.get(LAVA) is True, "熔岩饵装备与持有状态不符")
    T.require(lure != 2 or p.get(BLUE) is True, "蓝血饵装备与持有状态不符")
    if s.get("waters") is not None:
        w = s["waters"]
        T.require(w["scene"] == here and w["lure"] == -1 and isinstance(w["pools"], list),
                  "需要同一房间未筛饵 waters")
        for pool in w["pools"]:
            T.require(type(pool.get("Lava")) is bool and isinstance(pool.get("Species"), list),
                      "水域物种或类型不明")
            T.require(all(x in R.BOOK for x in pool["Species"]), "鱼群存在未识别物种")
    return None


def _angel_active(s):
    return "boss-hooked" in s.get("last", "") or any(
        f.get("live") and f.get("hp", 0) > 0 and f.get("name") == "Blue Angel"
        for f in s.get("room", {}).get("foes", []))


def _captain(s, hint):
    phase = hint["phase"]
    here = _scene(s)
    marks = hint["route"]
    target = {"sub": "Bay_Island_Basement_03", "reef": "Bay_Island_Test", "crest": P.F8,
              "fort_battle": P.F8, "assault": P.TOWN, "meego": P.F12, "dreadclaw": P.C11,
              "pickup": P.C11, "deliver": P.F12, "defend_meego": P.F12, "sail": P.FLEET,
              "ship": P.S8, "engine": P.S8, "escape": P.ISLAND, "return": P.ISLAND,
              "final": P.ISLAND, "bind": P.ISLAND}.get(phase, here)
    verify = {"fort_battle": P.BATTLE, "assault": P.ASSAULT, "meego": P.DEPTHS,
              "dreadclaw": P.CREW + " 与 Pirate Boss Kelp 日志", "pickup": P.TAKEN + " 或 " + P.STONE,
              "deliver": P.ARMADA, "defend_meego": P.ARMADA, "engine": P.ENGINE, "final": P.CAPTAIN,
              "bind": P.UPGRADE + " 与劫掠者联动"}.get(phase, "复核实际门、任务标记及下一房。")
    # Only surface the next local landmark, not a whole path of proposed inputs.
    first = marks[0] if marks else None
    if hint["status"] == "review":
        return _review(phase, here, hint["hint"])
    if first and first.get("to"):
        target = first["to"]
    elif first and first["scene"] != P.RAID:
        target = first["scene"]
    return _goal(phase, target, hint["hint"], verify, landmark=first,
                 destination={"dreadclaw": P.C11, "meego": P.F12, "deliver": P.F12, "sail": P.FLEET,
                              "assault": P.TOWN, "escape": P.ISLAND, "ship": P.S8}.get(phase, target))


def _fish_goal(s, item, fish, here):
    kind, scene, tip = item["kind"], item.get("scene"), item["tip"]
    if kind in FISH_CHECKS:
        return _review(kind, scene or here, tip)
    details = {k: item[k] for k in ("lure", "group", "xy", "door", "bounds", "observed") if k in item}
    if kind in {"fish", "boss"}:
        observed = item.get("observed") is True and here == scene
        if kind == "fish":
            targets = sorted(set(item["targets"]) - fish[1])
            T.require(targets, "本次目标已入网，需重算鱼种")
            details.update(targets=targets, capacity=min(99-fish[2], len(targets)))
        if here == scene and not observed:
            return _review("verify_pool", here, "已到建议房，缺少有效水域观测。核对完整 waters、鱼群及余量。")
        if observed:
            if s["waters"].get("slot") not in ("f", "uf", "df"):
                return _review("verify_slot", here, "投线器槽位未确认。")
            st = s.get("state", {})
            match = re.search(r"\bsilk(\d+)", st.get("state", ""))
            silk = int(match[1]) if match else st.get("silk")
            if type(silk) is not int or silk < 1:
                return _review("resupply", here, "核对丝量，投线至少需要一丝。")
            if kind == "boss":
                pools = R._observed(s, here)
                if len(pools) != 1 or pools[0]["group"] != R.BOSS:
                    return _review("verify_boss", here, "需唯一的活动首领池，复核饵型与重新进房状态。")
        else:
            tip = "到场先核对水域和岸边落脚点。" + tip
    verify = {
        "fish": "拾取后查逐种 bag 或 given 增量，重复品只占网位。",
        "deposit": "交售后按逐种 given 重算，网中件数不等于交售种数。",
        "memento": MEMENTO, "claim_key": KEY, "claim_lava": LAVA, "bedroom": BLUE,
        "bench": "Linecaster 已装备，LinecasterToolState 与所选饵一致。",
        "boss": "拉起后另战生质迪娅，核对击败标记和日志。",
        "battle": "defeatedBlueAngel 与 Blueblood Angel 日志。",
        "tool": "工具栏 Linecaster.owned 和实得网具。",
    }.get(kind, "核对现场和任务标记。")
    return _goal(kind, scene, tip, verify, **details)


def _pool_goal(s, fish, here, blocked, observed, tool):
    """An active pool takes precedence over the generic order, not over a pending reward."""
    given, known, used = fish
    p = s["progress"]
    lure = p["LinecasterToolState"]
    if here not in blocked and observed and tool.get("equipped") is True:
        options = []
        for pool in observed:
            if pool["group"] == R.BOSS or pool["abundance"] == 0 or (here, pool["group"]) in blocked:
                continue
            ids = R._allowed(pool, lure) - known
            if ids:
                options.append(R._fish(here, pool, ids, lure, True))
        if options:
            return max(options, key=lambda item: (len(item["targets"]), 18 in item["targets"],
                                                  item["group"] == "Bay Reef Left"))
    if p.get(BLUE) or len(known) >= 36:
        return None

    # Rank only the outstanding species in each pool. Never rely on a stop
    # ordinal or the estimated cumulative totals from the reference itinerary.
    order = S.key_route(known, early_moor=not p.get(P.DEPTHS))
    if lure == 1:
        order.sort(key=lambda row: row["lure"] != 1)
    for row in order:
        scene, group, bait = row["scene"], row["group"], row["lure"]
        if scene == "Bay_Island_Test" and (scene, "Bay Reef Left") not in blocked:
            group = "Bay Reef Left"
        if scene in blocked or (scene, group) in blocked or not row["new"]:
            continue
        if scene == here and observed is not None:
            pools = [q for q in observed if q["group"] == group and q["abundance"] != 0]
        else:
            pools = [q for q in R.POOLS[scene] if q["group"] == group and q["initiallyActive"]]
        if not pools or (bait == 1 and not p.get(LAVA)):
            continue
        if scene.startswith("Bay_Cave_") and not p.get(P.DEPTHS):
            continue
        if scene == "Bay_Island_Test" and p.get("DiscoveredLocation_Reef") is False:
            continue
        available = R._allowed(pools[0], bait) - known
        if not available:
            continue
        if lure != bait or tool.get("equipped") is not True:
            return R._bench(here, bait)
        return R._fish(scene, pools[0], available, bait, scene == here and observed is not None)
    return None


def _fishing(s, here, fish, blocked):
    if fish is None:
        return _review("observe_fish", here, "缺少完整 60 种 fish 明细，无法判断应从哪种接着钓。")
    given, known, used = fish
    p = s["progress"]
    blocked = blocked | {"Bay_Raft", "Bay_Open_Sea", "Bay_Island_Basement", "Bay_Island_Basement_03"}
    if used == 99 or len(known) == 60 and len(given) < 60:
        return _fish_goal(s, R._deposit("鱼网已满或已凑齐 60 种"), fish, here)
    if len(given) < 36 <= len(known) or len(given) < 22 <= len(known):
        return _fish_goal(s, R._deposit("已到交售奖励节点"), fish, here)
    if len(given) == 60 and p.get(MEMENTO) is None:
        return _review("verify_rewards", R.HALL, "60 种均已交售，缺少捕捞者忆痕领取标记。")
    base = R.plan(s, blocked=blocked)
    if base["kind"] in {"observe", "battle", "assault", "done"}:
        return _fish_goal(s, base, fish, here)
    if base["kind"] in {"deposit", "tool", "unlock_manor", "claim_lava", "claim_key",
                        "bedroom", "memento"}:
        return _fish_goal(s, base, fish, here)
    if p.get("encounteredBlueAngel") and not p.get("defeatedBlueAngel"):
        return _goal("angel_retry", R.CAVE, "已触发生质迪娅，先查返场首领。不要默认需要重新投线。",
                     "核对当前首领、击败标记及日志。")
    if base["kind"] in {"verify_boss", "reenter", "boss"}:
        return _fish_goal(s, base, fish, here)
    observed = R._observed(s, here)
    if here == R.CAVE and any(pool["group"] == R.BOSS for pool in observed or ()):
        return _fish_goal(s, base, fish, here)
    rod = next(x for x in s["bag"]["tools"] if x["name"] == "Linecaster")
    T.require(type(rod.get("equipped")) is bool, "投线器装备状态缺失")
    pick = _pool_goal(s, fish, here, blocked, observed, rod) or base
    return _fish_goal(s, pick, fish, here)


def _along(s, scene, here, need, known):
    if scene not in T.GRAPH:
        return {}
    observed = scene == here and isinstance(s.get("room", {}).get("foes"), list)
    room = s["room"] if observed else None
    d = F.inspect_room(s["journal"], scene, room=room, geometry=s.get("map") if observed else None)
    targets, deferred, special = {}, {}, {}
    for k, row in d["entries"].items():
        if row["mode"] == "linked":
            deferred[k] = row["remaining"]
        elif F._counted(row["mode"]):
            if not observed and not row["markers"]:
                continue
            targets[k] = dict(label=row["label"], remaining=need[k], live=row["live"], reset=row["mode"])
        else:
            special[k] = dict(label=row["label"], remaining=need[k], restriction=row["mode"],
                              hint=S.RULES.get(T.RECORDS[k]["id"], ("", "先复核联动与剧情。"))[1])
    pools = R._observed(s, here) if scene == here else None
    ids, by_lure = None, {}
    if known is not None:
        usable = [q for q in (pools if pools is not None else R.POOLS.get(scene, ()))
                  if q.get("abundance") != 0 and q["group"] != R.BOSS]
        ids = sorted({i for q in usable for i in q["ids"]} - known)
        for lure, label in enumerate(R.BAIT):
            matches = sorted({i for q in usable for i in R._allowed(q, lure)} - known)
            if matches:
                by_lure[label] = matches
    return dict(scene=scene, ordinary=targets, special=special, deferred=deferred,
                fish=ids, byLure=by_lure, actualPools=pools is not None, liveCandidates=d["targets"])


def _cleanup(s, here, need, blocked):
    p = s["progress"]
    pending = [k for k in need if k in T.PARENTS and T.PARENTS[k] not in need]
    if pending:
        return _review("verify_linked", here, "首领已满但部分联动项仍缺，先复查 " +
                       "、".join(T.RECORDS[k]["label"] for k in pending))
    held = {x["name"] for x in s.get("bag", {}).get("items", []) if x.get("n", 0) > 0}
    for name, special in (("Gull Boss", S.bird(need, p, held)),
                          ("Flying Reelbug", S.boatbug(need, p, held, here))):
        if name in need:
            return _goal(special["phase"], special["scene"], special["hint"], name + " 日志变化",
                         status=special["status"], targets=[name])
    candidates = {k: [r for r in T.sources(k, need) if r not in blocked]
                  for k in need if k not in T.PARENTS}
    bay = {k: rs for k, rs in candidates.items() if T.RECORDS[k]["primary"].startswith("Bay_")}
    if not bay and "Crawfather" in need:
        act = S.court(need, p, here)
        return _goal(act["phase"], act["scene"], act["hint"], "核对教父与三种陪审员日志。")
    if candidates:
        available = {k: rs for k, rs in (bay or candidates).items() if rs}
        if not available:
            return _review("verify_access", here, "剩余猎物推荐房已排除，请更新通路或换来源。")
        _, stations = T.cover(available)
        scene = min(stations, key=lambda rm: (rm != here, -len(stations[rm]), rm))
        targets = stations[scene]
        return _goal("journal", scene, "按缺项选同房来源，先确认敌人实际出现与触发条件。",
                     "只按相邻完整日志的计数变化结算。", targets=targets)
    if p.get("nuuMementoAwarded") is not True:
        return _goal("visit_nuu", "Halfway_01", "日志已满，查上层 Nuu 与卷轴。", "nuuMementoAwarded")
    return _goal("complete", None, "两名海湾首领、交售与两枚忆痕的游戏内证据齐全。",
                 "平台成就仍需单独核对。", status="complete")


def _rejoin(s, here, blocked):
    """From ancillary Bay rooms, one paired exit toward a dock or quest corridor."""
    docks = {P.TOWN, P.F1, P.F2, P.F6, P.F12, P.F8, P.C1, P.C4, "Bay_Mansion", "Bay_Island_Tavern"}
    observed = s.get("room", {}).get("gates")
    queue = deque([(here, [])])
    seen = {here}
    while queue:
        room, path = queue.popleft()
        if path and room in docks:
            gate = path[0]
            return _goal("rejoin", gate["target"], "沿海湾互指门返回主线，首个候选出口为 " + gate["name"],
                         "现场复核门和阻挡，不能按静态连接推断机关已开。", destination=room,
                         landmark=dict(name=gate["name"], xy=[gate["x"], gate["y"]], to=gate["target"],
                                       action="核对实际门与对面入口 " + gate["entry"]))
        if len(path) >= 4:
            continue
        for g in T.available_gates(room):
            to = g["target"]
            if not to.startswith("Bay_") or to in seen or to in blocked or to in COMMIT:
                continue
            if not path and observed is not None and not any(
                    x.get("name") == g["name"] and x.get("to") == to and x.get("gate") == g["entry"]
                    and x.get("closed") is False for x in observed):
                continue
            seen.add(to)
            queue.append((to, path + [g]))
    return None


def _choose(s, here, need, fish, cap, angle, local, blocked, defer_hunts):
    p = s["progress"]
    phase, kind = cap["phase"], angle["phase"]
    pirate = _captain(s, cap)
    complete = cap["status"] == "complete"
    if here == R.CAVE and ANGEL in need and _angel_active(s):
        return _goal("battle", here, "生质迪娅已经出现，暂停投线和其他路线。", "击败标记与日志一致。")
    if not complete and (phase in {"fort_battle", "defend_meego", "final", "bind"} or
                         here in COMMIT or here == P.C11 and phase in {"pickup", "dreadclaw"} or
                         phase == "assault" and here in {P.TOWN, P.RAID}):
        return pirate
    if cap["status"] == "review" and not cap["hint"].startswith("当前房间不在"):
        return pirate
    if phase in {"sub", "crest", "reef", "assault", "meego", "pickup", "deliver"}:
        if (phase in {"assault", "meego"} and here in {P.F8, P.F15}
                and kind == "unlock_manor"):
            return angle
        return pirate
    if (phase == "dreadclaw" and here.startswith("Bay_Cave_") and angle["scene"] not in {R.CAVE, here}
            and kind in {"deposit", "claim_lava", "claim_key", "bedroom", "memento"}):
        return pirate
    if kind in {"claim_lava", "claim_key", "bedroom", "memento", "deposit", "battle"}:
        return angle
    if kind in {"tool", "unlock_manor"}:
        return angle
    if kind == "bench" and here in {R.HALL, R.TOP, R.SEAT, R.CAVE}:
        return angle
    if phase == "sail":
        return pirate
    if kind in {"boss", "angel_retry", "verify_boss", "reenter"} and here.startswith("Bay_Cave_"):
        return angle
    if local["liveCandidates"] and here not in blocked and not defer_hunts:
        if here == "Bay_Island_Test" and not any(
                x.get("name") == "Chime Sequence" and x.get("done") is True
                for x in s.get("switches", {}).get("rows", [])):
            return _review("check_reef", here, "未确认风铃已完成，坠船阶段也要先核对机关。")
        keys = local["liveCandidates"]
        return _goal("hunt_here", here, "途经只清一次已识别活体，避免为刷新离开本段。",
                     "重新读取日志。若目标消失未计数，暂缓该种并继续主线。",
                     targets=keys, autoRefresh=False)
    if kind == "fish" and angle["scene"] == here:
        return angle
    if not complete:
        # Fishing and hunter detours are optional. A missing shore connection
        # may still leave a valid local fishing opportunity, handled above.
        if cap["status"] == "review":
            return _rejoin(s, here, blocked) or pirate
        return pirate
    if kind != "done":
        return angle
    if fish is None or len(fish[0]) != 60 or p.get(MEMENTO) is not True or p.get("defeatedBlueAngel") is not True:
        return _review("verify_rewards", here, "查 60 种交售、捕捞者忆痕和生质迪娅。")
    return _cleanup(s, here, need, blocked)


def _limits(s, here, chosen, local, fish):
    p = s["progress"]
    limits = []
    if chosen["phase"] in {"fish", "boss"}:
        if not chosen.get("observed"):
            limits.append("仅为候选水域，先查新房 waters、槽位和丝量。")
        if len(chosen.get("targets", [])) > chosen.get("capacity", 0):
            limits.append("鱼网余位不足以一次收齐该组，重复品也占位。")
    if fish is not None:
        if fish[1] - fish[0]:
            limits.append(f"网中尚有 {len(fish[1]-fish[0])} 种未交售，不计领奖。")
        if not p.get(BLUE) and (R.ALL - fish[1]) & R.BLUE:
            limits.append("蓝血专属种需交售 36 种、领钥匙并取蓝血饵。")
    if local["deferred"]:
        limits.append("本房含首领联动项，等终战后再查，暂不专刷。")
    if here == P.C11 and not p.get(P.CREW):
        limits.append("优先核实沉船线索和 11 号房长椅，战胜后另查磁石。")
    if chosen["phase"] in {"engine", "ship", "sail"}:
        limits.append("航程和战门按当前观测核实，毁引擎前先查地图与休息点。")
    return limits


def plan(snapshot, *, blocked=(), deadline=None, defer_hunts=False):
    """Returns JSON advice, never controller text. Does not modify the snapshot."""
    result, here = {}, None
    try:
        s = snapshot
        here = _scene(s)
        need = T.deficits(s["journal"])
        fish = R.inventory(s["fish"]) if s.get("fish") is not None else None
        result = _summary(s, need, fish)
        unavailable = _blocked(blocked)
        T.require(type(defer_hunts) is bool, "defer_hunts 必须为布尔值")
        pause = _consistency(s, here, need, fish)
        if pause:
            return dict(result, **pause)
        left = None
        if deadline is not None:
            timer = s.get("room", {}).get("timer")
            T.require(all(type(x) in (int, float) and isfinite(x) and x >= 0 for x in (timer, deadline)),
                      "截止时间需与 room.timer 使用相同的绝对秒数")
            left = deadline - timer
            if left <= 0:
                return dict(result, **_review("budget", here, "已到本段时限。"))
        cap = P.next_step(s)
        angle = _fishing(s, here, fish, unavailable)
        known = fish[1] if fish is not None else None
        local = _along(s, here, here, need, known)
        chosen = _choose(s, here, need, fish, cap, angle, local, unavailable, defer_hunts)
        result["parallel"] = dict(captain=dict(phase=cap["phase"], status=cap["status"], hint=cap["hint"]),
                                  fishing=angle)
        if (chosen["scene"] in unavailable or chosen.get("destination") in unavailable
                or (chosen["scene"], chosen.get("group")) in unavailable):
            chosen = _review("verify_access", here, "建议地点被排除，复核通路后重算。")
        if left is not None and left < 43 and chosen["phase"] in {"fish", "boss"}:
            chosen = _review("budget", here, "剩余时间少于一竿的 43 秒预留。")
        result["limits"] = _limits(s, here, chosen, local, fish)
        result["along"] = [local]
        for scene in dict.fromkeys([chosen["scene"], chosen.get("destination")]):
            if scene and scene != here:
                result["along"].append(_along(s, scene, here, need, known))
        return dict(result, **chosen)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, ArithmeticError) as exc:
        return dict(result, **_review("observe", here, "快照缺失、格式错误或证据矛盾，复核 " + str(exc)[:130]))


def describe(d):
    """Short Chinese handoff. Counts remain available even if a later check blocks."""
    status = {"guide": "下一站", "review": "先复核", "complete": "游戏内证据齐全"}[d["status"]]
    lines = [f"{status}　{d['scene'] or '当前观测'}　{d['hint']}", "复查　" + d["verify"]]
    if d.get("landmark"):
        point = d["landmark"]
        lines.append(f"地标　{point['name']} {point.get('xy', '')}　{point['action']}")
    targets = d.get("targets", [])
    if d["phase"] == "fish":
        lines.append(f"钓点　{d['group']}　{R.BAIT[d['lure']]}　" +
                     "、".join(f"{i:02d} {R.BOOK[R.NAMES[i]]['zh']}" for i in targets))
    elif targets:
        lines.append("猎物　" + "、".join(T.RECORDS[k]["label"] for k in targets))
    if d.get("journal"):
        j = d["journal"]
        lines.append(f"日志　{j['complete']}/258，缺 {j['missing']} 条、{j['counts']} 个计数。"
                     f"海湾差 {j['bayEntries']} 条、{j['bayCounts']} 个计数。")
    if d.get("fish"):
        f = d["fish"]
        lines.append(f"钓获　已收录 {f['known']}/60，已交 {f['given']}/60，"
                     f"还需钓 {f['toCatch']} 种、交 {f['toSell']} 种。网余 {f['free']} 件。")
    for row in d.get("along", []):
        extra = [f"{v['label']}×{v['remaining']}" for group in ("ordinary", "special")
                 for v in row[group].values()]
        if extra:
            lines.append(f"沿途　{row['scene']}　" + "、".join(extra))
    lines.extend("限制　" + t for t in d.get("limits", []))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="从单份离线复合 JSON 判断海湾下一目标。")
    parser.add_argument("snapshot", nargs="?", type=Path, help="省略时从标准输入读取 JSON")
    parser.add_argument("--block", action="append", default=[], help="排除场景或 场景/鱼群，可重复")
    parser.add_argument("--deadline", type=float, help="与 room.timer 同单位的绝对秒数")
    parser.add_argument("--defer-hunts", action="store_true", help="这次只列途中猎物，优先任务或钓获")
    style = parser.add_mutually_exclusive_group()
    style.add_argument("--brief", action="store_true", help="精简 JSON")
    style.add_argument("--text", action="store_true", help="简体中文摘要")
    args = parser.parse_args()
    try:
        raw = args.snapshot.read_bytes() if args.snapshot else sys.stdin.buffer.read()
        s = json.loads(raw)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    output = plan(s, blocked=args.block, deadline=args.deadline, defer_hunts=args.defer_hunts)
    if args.text:
        print(describe(output))
        return
    if args.brief:
        for field in ("along", "parallel", "linked"):
            output.pop(field, None)
    print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
