"""Offline journal requirements, event checks and fishing milestones for 1.1.33502."""
from __future__ import annotations

import argparse
from itertools import combinations
import json
from pathlib import Path
import sys

if __package__:
    from . import farm as F, tracker as T
else:
    import farm as F
    import tracker as T


ROOT = Path(__file__).resolve().parent
BY_ID = {x["id"]: x for x in T.RECORDS.values()}
PINS = {scene: [dict(x=row["x"], y=row["y"], initiallyActive=row["active"]) for row in rows
                if row["obj"].startswith("craw_court_summons_pin")]
        for scene, rows in T.load(ROOT / "anchors.json").items()
        if any(row["obj"].startswith("craw_court_summons_pin") for row in rows)}
# IDs are stable ordinals in the 98-row local index, not game journal numbers.
# This adds the three conditional ordinary targets to the 21 non-farm targets.
RULES = {
    8: ("随机组", "教堂左两组互斥，换房、坐椅再查。Coral_33 仅在加蒙德事件允许时作备选。"),
    12: ("一次性", "伟大的格洛战后从 Shadow_02 进旧营地，另查 Bonegrave 教堂右。已杀个体不刷新。"),
    25: ("审判庭", "先查上层机关与传唤令，进入下层打五波及教父，核对三种陪审员。"),
    26: ("特殊攻击", "左半两片翻蛆绿水投爆燃囊或电枢球。清水及普通捞鱼不算。"),
    27: ("动态生成", "在岸边引出沼蛆，蓄力或丝技迎击。水中 53 号幼虫另计。"),
    35: ("伪装", "敲醒假矿再击杀，核对日志。普通矿不能代替。"),
    36: ("特殊攻击", "投爆燃囊或机轮刃打流沙，普通针与丝技不作有效手段。"),
    37: ("演奏引出", "Coral_35 右上暗道，底层弹织忆弦针，露头时放丝之矛，或上方投爆燃囊。"),
    42: ("演奏首领", "从 Coral_23 左上进入，弹织忆弦针唤醒，战后复核。"),
    43: ("触发虫群", "第三幕到书库上方开阔区，未出现可换房重试，忆廊备选涉及剧情状态。"),
    61: ("条件生成", "第三幕查书库墙面、顶棚及回访组，隐藏预设不代表活体数量。"),
    69: ("两场追猎", "接 Giant Gull Hunt，查酒馆格莉、屋顶击退和回话。大石柱群顶部终战后验日志。"),
    70: ("特殊攻击", "鼓风蚌张口时下劈或投爆燃囊。同点再生后复核。"),
    72: ("小游戏", "坠船战后取牢房钥匙救船虫，回港开海上小游戏，以日志增量计数。"),
    82: ("首领终战", "港口击退、米戈与磁石、舰队、无畏号、孵育崖终战。再对话缚丝并核对六种劫掠者。"),
    85: ("特殊攻击", "丝技或爆燃囊，避开盐爆。06 与 12 各四只候选，普通针不作有效手段。"),
    86: ("任务首领", "先到沉船查线索，11 号房调查遗体后清波次。战后另查磁石拾取。"),
    87: ("动态生成", "先破生质茧，再追飞出的个体。实验室坍塌后改查岛面、Crawl_09、Crawl_03 或 Bonegrave。"),
    88: ("感染组", "仅感染后的蓝色幼虫，Crawl_09 有四个候选，可同时查生质茧。"),
    92: ("岛下首领", "加莫加三转轮、山顶取钥匙、底部开锁并调查石碑。坍塌后不重复前置。"),
    93: ("特殊投线", "普通饵先补 21、22，卧房取蓝血饵，长椅换饵后重进深池，核对首领鱼群。"),
    94: ("高风险区域", "Abyss_12 右口到 05。两处普通爬虫预设。保守策略会停在深渊外。"),
    95: ("高风险区域", "与阴影爬虫一同补，另可查 04、06。无专用攻击要求的证据。"),
    96: ("动态生成", "守下段虫群通道，贴边引出，按日志累计。节点个数不能当作敌人数。"),
    97: ("攻击方向", "上段侧下方出手，避开背甲，等替补飘入。"),
    98: ("距离刷新", "无名镇右端靠近后迅速出手，拉远折返，避免钻沙。"),
}

# Four normal-lure island pools + three normal-lure coastal pools. The fourth
# member of each of Greymoor Low and Shellwood Low is the SAME species (#49).
KEY_ROUTE = (
    ("Bay_Mansion", 4), ("Bay_Island_Twins", 1), ("Bay_Island_Clam", 11),
    ("Bay_Island_Test", 8), ("Bay_Cave_01", 18), ("Bay_04", 50), ("Bay_05", 57),
    ("Greymoor_16", 35), ("Shellwood_02", 38), ("Dock_05", 26),
)


def ordinary(pool):
    return frozenset(i for i in pool["ids"] if T.LURES[i] != "蓝血饵")


def key_route(caught=(), *, early_moor=False):
    """Ten pools reaching 36 species. All outcomes are upper bounds before actual sales."""
    known = set(caught)
    T.require(all(type(n) is int and 1 <= n <= 60 for n in known), "钓物编号无效")
    route = list(KEY_ROUTE)
    if early_moor:
        route[4], route[7] = route[7], route[4]
    steps = []
    for scene, witness in route:
        pool = next(p for p in T.POOLS[scene] if p["initiallyActive"] and witness in p["ids"])
        ids = ordinary(pool)
        lava = pool["water"] == "lava"
        T.require(not lava or len(known) >= 22, "熔岩池之前的普通饵覆盖不足")
        new = ids - known
        known.update(ids)
        steps.append(dict(scene=scene, group=pool["group"], lure=1 if lava else 0, new=sorted(new),
                          upper=len(known), bounds=pool["bounds"][0]))
    return steps


def check_pool_bound():
    """An upper bound for ANY nine pools before owning the blue lure."""
    pools = {ordinary(p) for rows in T.POOLS.values() for p in rows}
    largest = {p for p in pools if p and not any(p < q for q in pools)}
    big = [p for p in largest if len(p) > 4]
    four = [p for p in largest if len(p) == 4]
    T.require(len(big) == 1 and len(big[0]) == 7, "鱼群配置改变，需重算下界")
    # At most this many size-four groups can add *four new* species each.
    disjoint = max(k for k in range(len(four) + 1)
                   if any(len(set().union(*c)) == 4 * k for c in combinations(four, k)))
    return {"largest": len(big[0]), "disjointFour": disjoint,
            "nineUpper": 7 + disjoint * 4 + (8 - disjoint) * 3,
            "sixOrdinaryUpper": disjoint * 4 + (6 - disjoint) * 3}


def catalogue(journal):
    missing = T.deficits(journal)
    groups = F.coverage(journal)
    result = []
    for idx, (mechanism, action) in RULES.items():
        row = BY_ID[idx]
        key = row["name"]
        if key not in missing:
            continue
        room = row["primary"]
        points = row["rooms"][room]
        result.append(dict(id=idx, key=key, label=row["label"], remaining=missing[key],
                           group="special" if key in groups["special"]["remaining"] else "conditional",
                           mechanism=mechanism, room=room, at=row["positionHint"], action=action,
                           sources=sorted({p["source"] for p in points}), reset=row["resetHint"]))
    T.require({r["key"] for r in result if r["group"] == "special"} == groups["special"]["remaining"].keys(),
              "新增未分类特殊目标，请核对初始版本或改用 164 项以后的日志")
    return result


def links(journal):
    missing = T.deficits(journal)
    output = []
    for boss, names in T.LINKS.items():
        pending = {k: missing[k] for k in names if k in missing}
        status = "clear" if not pending else "wait" if boss in missing else "review"
        output.append(dict(boss=boss, status=status, remaining=sum(pending.values()), children=pending))
    return output


FLAGS = set("""
UnlockedBaySubmersible BaySubmersibleDidFirstTravel completedMemory_seafarer
bayFort08_battleCompleted defeatedBayTownAssault BayTownAssaultIsActive
DiscoveredLocation_DeepCave defeatedKelpPirateCrew collectedPirateLodestone
DiscoveredLocation_Armada destroyedBayGalleonEngine upgradedSeafarerCrest
DiscoveredLocation_Mansion DiscoveredLocation_Pillars bayHugeGullChasedFromTavern
bayHugeGullAttackingTavern defeatedBayGull bayCrashedAirshipBattleCompleted
collectedFortCellKey BoatbugReturned encounteredBlueAngel defeatedBlueAngel
BayMansionAttendantGaveKey BayMansionAttendantGaveMemento hasLavaLure
HasLocketLure hitCrowCourtSwitch defeatedGreyWarrior nuuIsHome nuuMementoAwarded
""".split())


def flags(progress):
    """Keep only understood evidence. Absent and false are different states."""
    T.require(isinstance(progress, dict), "进度快照必须是对象")
    result = {k: progress[k] for k in sorted(FLAGS & progress.keys())}
    T.require(all(type(v) is bool for v in result.values()), "进度开关必须为布尔值")
    if "LinecasterToolState" in progress:
        lure = progress["LinecasterToolState"]
        T.require(type(lure) is int and lure in (0, 1, 2), "未知饵型")
        result["LinecasterToolState"] = lure
    if "HeroCorpseMoneyPool" in progress:
        n = progress["HeroCorpseMoneyPool"]
        T.require(type(n) is int and n >= 0, "丝茧观测异常")
        result["recoverFirst"] = n > 0
    return result


def bag_items(bag):
    if bag is None:
        return set(), None
    T.require(isinstance(bag, dict) and isinstance(bag.get("items"), list)
              and isinstance(bag.get("tools"), list), "背包明细不完整")
    held = set()
    for x in bag["items"]:
        T.require(isinstance(x, dict) and isinstance(x.get("name"), str)
                  and type(x.get("n")) is int and x["n"] >= 0, "背包条目无效")
        if x["n"]:
            held.add(x["name"])
    rods = [x for x in bag["tools"] if x.get("name") == "Linecaster"]
    if not rods:
        return held, None
    T.require(len(rods) == 1 and type(rods[0].get("owned")) is bool and
              type(rods[0].get("equipped")) is bool, "投线器证据不明")
    return held, rods[0]


def step(phase, scene, hint, status="guide"):
    return dict(phase=phase, scene=scene, hint=hint, status=status)


def captain(need, p, held, scene):
    get = p.get
    if "Pirate Boss" not in need:
        if get("upgradedSeafarerCrest") is not True:
            return step("afterBattle", "Bay_Treasure_Island", "日志已记船长，复查战后对话、缚丝和升级状态。")
        return step("captainRecorded", "Bay_Treasure_Island", "船长日志与升级已确认，复核联动和平台回执。", "recorded")
    if get("upgradedSeafarerCrest"):
        return step("verifyCaptain", "Bay_Treasure_Island", "已升级但日志仍缺船长，重新核对同批观测。", "review")
    if get("BayTownAssaultIsActive"):
        return step("assaultActive", "Bay_01", "港口袭击进行中，先击退并对话，首战不计船长。")
    if get("DiscoveredLocation_Armada"):
        if get("destroyedBayGalleonEngine") is True:
            return step("finalIsland", "Bay_Treasure_Island", "破窗逃生后登顶终战，复核船长日志与升级。")
        return step("armada", "Bay_Armada", "核对引擎。未毁时过舰队和无畏号，先查船图与长椅。")
    if get("defeatedKelpPirateCrew") is True and "Pirate Boss Kelp" in need:
        return step("verifyClaw", "Bay_Cave_11", "恐怖之爪标记与日志不一致，重新核对。", "review")
    if get("collectedPirateLodestone") or "Bay Wayfinder Stone" in held:
        return step("giveStone", "Bay_Fort_12", "先查孵育崖航点。未开则交磁石、清来袭者并再和米戈对话。")
    if "Pirate Boss Kelp" not in need:
        return step("pickStone", "Bay_Cave_11", "核实未交付时，在返场点 (170.37,51.79) 查磁石与物品栏。")
    if get("DiscoveredLocation_DeepCave"):
        return step("claw", "Bay_Cave_11", "海渊 01→09→06→Sub→04→05→02→11，查遗体、两波与恐怖之爪。")
    if get("defeatedBayTownAssault"):
        return step("meego", "Bay_Fort_12", "查心愿墙或找米戈开通溺亡海渊。")
    if get("UnlockedBaySubmersible") is False:
        return step("sub", "Bay_Island_Basement_03", "先核对泅海号取得和登艇。")
    if get("completedMemory_seafarer") is False:
        return step("shrine", "Bay_Fort_08", "核对祭台并缚丝，记忆与战斗是两个标记。")
    if scene == "Bay_Fort_08" and get("bayFort08_battleCompleted") is not True:
        return step("fortBattle", scene, "仍在本房，先确认封门战、实际出口和丝茧。记忆已完成时不要重复缚丝。")
    if (get("completedMemory_seafarer") and (get("UnlockedBaySubmersible") or get("BaySubmersibleDidFirstTravel"))
            and get("defeatedBayTownAssault") is False):
        return step("harbor", "Bay_01", "回港触发叠加袭击。庄园、投线器及阿伯沙姆不是这里的已知前置。")
    return step("checkHarbor", "Bay_01", "核实泅海号、祭台记忆、港口击退与海渊航点。", "review")


def bird(need, p, held):
    if "Gull Boss" not in need:
        return step("gullRecorded", "Bay_Island_Tavern_Interior", "日志已满，若持 Giant Gull Remains 可交还格莉。", "recorded")
    if p.get("defeatedBayGull") or "Giant Gull Remains" in held:
        return step("verifyGull", "Bay_Island_Pillars", "有击败或遗物证据，但日志仍缺，复核同批快照。", "review")
    if p.get("DiscoveredLocation_Pillars"):
        return step("pillars", "Bay_Island_Pillars", "查顶端终战 (109.85,175.11)，战后取遗物。")
    if p.get("bayHugeGullChasedFromTavern"):
        return step("gullReport", "Bay_Island_Tavern_Interior", "屋顶已击退，回格莉对话，复核大石柱群航点。")
    if p.get("bayHugeGullAttackingTavern"):
        return step("gullRoof", "Bay_Island_Tavern", "查酒馆屋顶巨鸟与格莉受惊分支，击退后回话。")
    return step("gullHunt", "Bay_01", "建议港口战后查 Giant Gull Hunt，再去酒馆找格莉。与 Bay Gull Eggs 分开。")


def boatbug(need, p, held, scene):
    if "Flying Reelbug" not in need:
        return step("skippersRecorded", "Bay_01", "跃水飞鳞已满，不需重复小游戏。", "recorded")
    if scene == "Bay_Open_Sea" or p.get("BoatbugReturned"):
        return step("skippers", "Bay_Open_Sea", "从港口摊位进小游戏，按跃水飞鳞日志差额核对。")
    if "Fort Cell Key" in held or p.get("collectedFortCellKey"):
        return step("rescue", "Bay_Fort_11", "核对牢门 (75.41,12.26) 与船虫 (95.33,10.04)，已开门则直接查船虫。")
    if p.get("bayCrashedAirshipBattleCompleted"):
        return step("brigKey", "Bay_Island_Test", "核对坠船战后掉落 (704.64,8.43) 与钥匙是否已用。")
    if "Pirate Boss" not in need:
        return step("wreck", "Bay_Island_Test", "回访堡垒，查坠船 (704.76,9.97)。若未出现，再核对酒馆事件及对话。")
    return step("checkWreck", "Bay_Island_Test", "途经先补叉隐士、翼隐士与钓物，按实际坠船状态决定是否开战。", "review")


def angel(need, p, rod, counts, caught):
    hall, top = "Bay_Mansion_Interior", "Bay_Mansion_Interior_top"
    if "Blueblood Angel" not in need:
        return step("angelRecorded", "Bay_Cave_10", "首领日志已满，另查深海珍珠与平台回执。", "recorded")
    if p.get("defeatedBlueAngel"):
        return step("verifyAngel", "Bay_Cave_10", "击败标记与日志不一致，重新核对。", "review")
    if p.get("encounteredBlueAngel"):
        return step("angelRetry", "Bay_Cave_10", "已触发，先查实际首领状态，再决定是否需要重投。")
    if p.get("DiscoveredLocation_Mansion") is False:
        return step("telescope", "Bay_Fort_15", "查堡垒 08 左上锁和 15 望远镜。")
    if not rod or not rod["owned"]:
        return step("rod", hall, "核对 Linecaster、网、饵及庄园任务，避免只凭见过管家推断已领工具。",
                    "review" if rod is None else "guide")
    if p.get("HasLocketLure") is not True:
        if p.get("BayMansionAttendantGaveKey"):
            return step("bedroom", top, "查卧房钥匙门 (390.10,84.61) 和蓝血饵 (410.44,84.73)。")
        if counts is None:
            return step("checkSales", hall, "缺 60 行物种明细，先核对实际交售数量和是否已有蓝血饵。", "review")
        if counts["sold"] >= 36:
            return step("claimKey", hall, "已交够 36 种，复查卧房钥匙是否已领取。")
        if counts["caught"] >= 36 or counts["sold"] < 22 <= counts["caught"]:
            return step("deposit", hall, "带着未交种类回庄园交售，再查 22 和 36 两档奖励。")
        if counts["sold"] >= 22 and not p.get("hasLavaLure"):
            return step("lava", hall, "查熔岩饵，可转去深坞一池补 25–31。普通饵路线也能凑齐 36。")
        return step("moreSpecies", None, "收集不同物种并交售，网中已有与已交分开计数。")
    if p.get("DiscoveredLocation_DeepCave") is not True:
        return step("deepAccess", "Bay_Fort_12", "复核溺亡海渊航点，必要时先处理港口与米戈。")
    if counts is not None and not {21, 22} <= caught and p.get("LinecasterToolState") == 0:
        return step("ordinaryDeep", "Bay_Cave_10", "若兼收全 60 种，先用普通饵钓 21、22。这两种不单独卡首领。")
    if not rod["equipped"] or p.get("LinecasterToolState") != 2:
        return step("blueBait", "Bay_Cave_07", "长椅上装备投线器，选择蓝血饵并复核工具状态为 2。")
    return step("angelPool", "Bay_Cave_10", "经 12 重进 10，核对唯一活动池 Bay Kelp Deep Boss 后投线。")


def court(need, p, scene):
    if "Crawfather" not in need:
        return step("courtRecorded", "Room_CrowCourt_02", "教父日志已满，复核三种陪审员。", "recorded")
    if scene == "Room_CrowCourt_02":
        return step("courtFight", scene, "前五波后第六波教父。普通鸦虫分开计数。")
    if p.get("hitCrowCourtSwitch") is not True:
        return step("courtLever", "Room_CrowCourt", "先查屋内上层机关与下层入口。已持令则直接尝试交令。")
    if scene == "Room_CrowCourt":
        return step("courtDoor", scene, "先到 (52.12,10.77) 查传唤令交付，缺令再沿途找钉签。")
    pin_room = scene if scene in PINS else "Belltown"
    places = "、".join(f"({p['x']},{p['y']})" for p in PINS[pin_room])
    return step("summons", pin_room, "若无传唤令，查第三幕初始目标与椅旁钉签 " + places + "，换房后再试。")


def report(journal, progress=None, *, scene=None, bag=None, fish=None):
    p = flags(progress if progress is not None else {})
    return _report(journal, p, scene, bag, fish)


def _report(journal, p, scene, bag, fish):
    if scene is not None:
        T.require(scene in T.GRAPH, "房间未收录")
    need = T.deficits(journal)
    held, rod = bag_items(bag)
    counts, caught = T.catches(fish)
    groups = F.coverage(journal)
    branches = {
        "captain": captain(need, p, held, scene),
        "gull": bird(need, p, held),
        "boatbug": boatbug(need, p, held, scene),
        "angel": angel(need, p, rod, counts, caught),
        "court": court(need, p, scene),
    }
    if p.get("nuuMementoAwarded"):
        nuu = step("checkPlatform", None, "已见赠礼标记，独立核对 JOURNAL_FULL，不推断未满项全部必需。", "review")
    elif need:
        nuu = step("journal", None, "先按必需标记保守补缺，满额后核对 Nuu、赠礼及平台。")
    else:
        nuu = step("visitNuu", "Halfway_01", "核对 Nuu (25.15,20.85)、卷轴、赠礼与平台回执。")
    branches["nuu"] = nuu
    priority = []
    if p.get("recoverFirst"):
        priority.append(step("recover", scene, "这份观测有未回收丝茧，先核对当前生命、丝茧所在房与回收状态。", "review"))
    for name in ("captain", "angel", "gull", "boatbug", "court", "nuu"):
        target = branches[name]
        if target["status"] != "recorded":
            priority.append(target)
    by_room = {}
    for k, n in need.items():
        if k in T.PARENTS:
            continue
        for rm in T.RECORDS[k]["preferredRooms"]:
            if rm.startswith("Bay_") and rm != "Bay_Raft" and not rm.startswith("Bay_Island_Basement"):
                by_room.setdefault(rm, {})[T.RECORDS[k]["label"]] = n
    stops = []
    if not p.get("HasLocketLure") and not p.get("BayMansionAttendantGaveKey") and len(caught) < 36:
        for stop in key_route(caught, early_moor=p.get("DiscoveredLocation_DeepCave") is False):
            if stop["new"]:
                stops.append(stop)
            if stop["upper"] >= 36:
                break
    return dict(complete=journal["complete"], missing=len(need), remaining=sum(need.values()),
                counts={k: [v["entries"], v["counts"]] for k, v in groups.items()},
                priority=priority, branches=branches, evidence=p,
                special=catalogue(journal), links=links(journal), fish=counts,
                routeToKey=stops, bayCandidates=by_room, summonsPins=PINS if "Crawfather" in need else {})


def archived(root=None):
    """Summarize only exported records from the 164 baseline onward.

    Progress captures contain different field filters. Keep their provenance
    visible rather than silently treating them as a simultaneous observation.
    """
    root = Path(root) if root else F.BASELINE.parent
    base = root / F.BASELINE.name
    journal = T.load(base)
    T.require(journal["complete"] == 164 and sum(T.deficits(journal).values()) == 695,
              "fort06-164 基线与预期不一致")
    timeline = [dict(file=base.name, complete=164, remaining=695, gain={})]
    p, provenance, scene = {}, {}, None
    files = [f for f in root.glob("*.json") if f.name.endswith(("-journal.json", "-progress.json"))
             and f != base and f.stat().st_mtime_ns >= base.stat().st_mtime_ns]
    for file in sorted(files, key=lambda x: (x.stat().st_mtime_ns, x.name)):
        data = T.load(file)
        if file.name.endswith("-journal.json"):
            change = F.compare(journal, data)
            journal = data
            timeline.append(dict(file=file.name, complete=data["complete"],
                                 remaining=sum(T.deficits(data).values()), gain=change["gain"]))
        else:
            observed = flags(data)
            p.update(observed)
            provenance.update({k: file.name for k in observed})
        sibling = file.with_name(file.name.rsplit("-", 1)[0] + "-room.json")
        if sibling.is_file():
            scene = T.load(sibling).get("scene")
            provenance["scene"] = sibling.name
    result = _report(journal, p, scene, None, None)
    return dict(scope="历史观测，字段采集时点不一。未读取实时游戏。", timeline=timeline, scene=scene,
                provenance=provenance, **result)


def main():
    parser = argparse.ArgumentParser(description="只读已导出的猎人日志、任务开关和钓获明细。")
    parser.add_argument("journal", nargs="?", type=Path, default=None)
    parser.add_argument("--archive", action="store_true", help="回放 fort06-164 之后的本机离线记录")
    parser.add_argument("--progress", type=Path)
    parser.add_argument("--scene")
    parser.add_argument("--bag", type=Path)
    parser.add_argument("--fish", type=Path)
    parser.add_argument("--brief", action="store_true", help="只看汇总和优先清单")
    args = parser.parse_args()
    try:
        if args.archive:
            T.require(not any((args.journal, args.progress, args.scene, args.bag, args.fish)),
                      "离线回放不能混入额外观测")
            data = archived()
        else:
            data = report(T.load(args.journal or F.BASELINE),
                          T.load(args.progress) if args.progress else None, scene=args.scene,
                          bag=T.load(args.bag) if args.bag else None, fish=T.load(args.fish) if args.fish else None)
        if args.brief:
            data = {k: v for k, v in data.items() if k in
                    {"scope", "timeline", "scene", "complete", "missing", "remaining", "counts", "priority"}}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
