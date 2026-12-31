"""Offline 1.1.33502 journal progress and route hints. No game or controller I/O."""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
from functools import cache
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
HANDOFF = ROOT.parent / "proof/live/handoff-fort02-journal.json"


def load(path):
    return json.loads(Path(path).read_bytes())


INDEX = load(ROOT / "journal-route.json")
RECORDS = {e["name"]: e for e in INDEX["entries"]}
LINKS = load(ROOT / "relations.json")
PARENTS = {key: boss for boss, keys in LINKS.items() for key in keys}
GRAPH = load(ROOT / "../Atlas/graph.json")
FISH = load(ROOT / "../Bay/reelbugs.json")
LURES = {e["id"]: e["lure"] for e in FISH.values()}
POOLS = load(ROOT / "../Bay/reelbugs-by-scene.json")
STOPS = load(ROOT / "joint-stops.json")["stops"]
HINTS = {
    "Rosary Pilgrim": "一次性，查 Shadow_23 旧营地和 Bonegrave 教堂右侧。",
    "Maggots": "Bay_04 左半绿水用爆燃囊或电枢球，右半清水无效。",
    "Sand Centipede": "对有虫的流沙投爆燃囊或机轮刃。",
    "Coral Judge Child": "织忆弦针引出后立刻放丝之矛，或由上方洞口投爆燃囊。",
    "Crawfather": "先取传唤令，在审判庭交令，清五波后战教父。",
    "Pirate Boss": "仅孵育崖终战，港口袭击是前置。",
    "Gull Boss": "狩猎祈愿、酒馆屋顶击退与回话后，到大石柱群终战。",
    "Flying Reelbug": "船长终战后救船虫，在 Bay_01 对话进入小游戏，复核击落计数。",
    "Jelly Giant": "用丝技或爆燃囊，注意死后盐爆。",
    "Lifeblood Fly": "坐标为生质茧，破茧后追击飞籽。",
    "Blueblood Angel": "交售 36 种后取蓝血饵。普通饵先钓 21、22，换蓝血饵再进最深池。",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def deficits(snapshot):
    """SilkPad exports only incomplete required entries, identified by internal key."""
    require(isinstance(snapshot, dict), "日志必须是完整对象")
    total, done, entries = (snapshot.get(k) for k in ("all", "complete", "entries"))
    require(type(total) is int and total == INDEX["journalTotal"], "日志总数与 33502 不符")
    require(type(done) is int and isinstance(entries, list) and done + len(entries) == total,
            "日志缺项数与完成数不符")
    missing = {}
    for e in entries:
        require(isinstance(e, dict), "无效日志行")
        key, have, want = (e.get(k) for k in ("name", "have", "want"))
        require(isinstance(key, str) and key in RECORDS and key not in missing,
                f"未知或重复的日志键 {key}")
        item = RECORDS[key]
        require(type(want) is int and want == item["want"], f"{key} 目标数不符")
        require(type(have) is int and item["have"] <= have < want, f"{key} 计数越界或低于初始快照")
        missing[key] = want - have
    return {key: missing[key] for key in RECORDS if key in missing}


def catches(snapshot):
    if snapshot is None:
        return None, set()
    require(isinstance(snapshot, dict) and isinstance(snapshot.get("fish"), list), "缺少逐鱼明细")
    seen, caught, sold = set(), set(), set()
    for e in snapshot["fish"]:
        require(isinstance(e, dict), "无效鱼种行")
        name, bag, given = (e.get(k) for k in ("name", "bag", "given"))
        require(isinstance(name, str) and name in FISH and name not in seen, f"未知或重复的鱼种 {name}")
        require(type(bag) is int and bag >= 0 and type(given) is bool, f"{name} 数量或交售标记无效")
        seen.add(name)
        if given:
            sold.add(FISH[name]["id"])
        if given or bag:
            caught.add(FISH[name]["id"])
    require(seen == FISH.keys() and type(snapshot.get("count")) is int and snapshot["count"] == len(caught),
            "鱼种明细不全或汇总数不符")
    require(sum(e["bag"] for e in snapshot["fish"]) <= 99, "鱼网数量超出容量")
    return {"caught": len(caught), "sold": len(sold), "pending": sorted(caught - sold)}, caught


def supports(pool, ids, lure):
    return ((pool["water"] == "lava") == (lure == 1) and set(ids) <= set(pool["ids"])
            and all(LURES[n] != "蓝血饵" or lure == 2 for n in ids))


def fish_groups(route, caught):
    """Accept the local 25 stops or a Bay/fishroute.py reference itinerary."""
    require(isinstance(route, list), "钓点路线必须是数组")
    groups = []
    for stop in route:
        require(isinstance(stop, dict), "钓点格式错误")
        if stop.get("kind", "fish") != "fish":
            continue
        scene = stop.get("scene", stop.get("room"))
        ids = stop.get("targets", stop.get("ids"))
        lure = stop.get("lure")
        if isinstance(lure, str):
            lure = {"普通饵": 0, "熔岩饵": 1, "蓝血饵": 2}.get(lure)
        require(isinstance(scene, str) and scene in POOLS and isinstance(ids, list) and ids
                and all(type(n) is int for n in ids) and type(lure) is int and lure in (0, 1, 2)
                and any(supports(pool, ids, lure) for pool in POOLS[scene]),
                f"钓点、鱼种或饵型与当前表不符 {scene}")
        if set(ids) - caught:
            groups.append(dict(original=scene, ids=sorted(set(ids) - caught), lure=lure))
    return groups


def combine(options, groups, merge):
    """Preserve each catch group and lure. Substitute only eligible pools."""
    originals = {g["original"] for g in groups}
    candidates = originals | {s["room"] for s in STOPS}
    candidates.update(r for rooms in options.values() for r in rooms)
    candidates.difference_update({"Bay_Open_Sea", "Bay_Raft"})
    alternatives = {}
    for i, group in enumerate(groups):
        original = group["original"]
        possible = [original]
        if merge:
            possible = [r for r in sorted(candidates, key=lambda s: (s != original, s))
                        if any((p["initiallyActive"] or r == "Bay_Cave_10")
                               and supports(p, group["ids"], group["lure"])
                               for p in POOLS.get(r, []))]
            require(possible, f"无适合的启用水域 {original}")
        alternatives[f"#{i}"] = possible
    selected = cover(options | alternatives)[1] if merge else originals
    stops = defaultdict(set)
    mapped = []
    for i, group in enumerate(groups):
        scene = next(r for r in alternatives[f"#{i}"] if r in selected)
        mapped.append(dict(group, room=scene))
        stops[scene].update(group["ids"])
    return {scene: sorted(ids) for scene, ids in stops.items()}, mapped


def sources(key, missing):
    # One suggested source per record, with repeat visits if needed. Exclude
    # expended set pieces, and distinguish the minigame from its start prompt.
    if key == "Flying Reelbug":
        return ["Bay_Open_Sea"]
    if key == "Maggots":
        return ["Bay_04"]  # Two forced regions. Other pools depend on the scene.
    return [room for room in RECORDS[key]["preferredRooms"] if room != "Bay_Raft"
            and ("Blueblood Whale" in missing or not room.startswith("Bay_Island_Basement"))]


def cover(options, scheduled=()):
    """Exact set cover, minimizing extra unique scenes then selected scenes.

    Every cover of the residual records includes a scene for the most constrained
    record. Branch on every such scene, removing all its covered records. No
    selected scene can recur. Equal-cost branches keep the original source order.
    """
    rooms = defaultdict(set)
    for key, candidates in options.items():
        require(candidates, f"无可用来源 {key}")
        for scene in candidates:
            rooms[scene].add(key)
    scheduled = set(scheduled)

    @cache
    def solve(todo):
        if not todo:
            return 0, ()
        key = min(todo, key=lambda k: (len(options[k]), k))
        best = None
        for room in options[key]:
            cost, tail = solve(todo - rooms[room])
            result = cost + (room not in scheduled), (room,) + tail
            if best is None or (result[0], len(result[1])) < (best[0], len(best[1])):
                best = result
        return best

    extra, selected = solve(frozenset(options))
    assignments = {room: [] for room in selected}
    for key, candidates in options.items():
        room = next(r for r in candidates if r in assignments)
        assignments[room].append(key)
    return extra, assignments


def available_gates(scene):
    for g in GRAPH[scene]:
        if (g["startup"] and g["status"] == "paired" and g["target"] in GRAPH
                and g["x"] >= -3 and g["y"] >= -3
                and any(p["active"] and p["x"] >= -3 and p["y"] >= -3 for p in g["arrivals"])):
            yield g


def nearby(scene, options):
    """Nearest *other* suggested room via initially active paired gates only."""
    targets = defaultdict(list)
    for key, candidates in options.items():
        for room in candidates:
            targets[room].append(key)
    todo = deque([(scene, [])])
    seen = {scene}
    while todo:
        room, via = todo.popleft()
        if via and room in targets:
            return {"room": room, "via": via, "targets": targets[room]}
        for gate in available_gates(room):
            dest = gate["target"]
            if dest in seen:
                continue
            seen.add(dest)
            step = dict(room=room, gate=gate["name"], x=gate["x"], y=gate["y"], to=dest)
            todo.append((dest, via + [step]))
    return None


def analyze(snapshot, *, since=None, room=None, fish=None, fish_route=None, merge=False):
    missing = deficits(snapshot)
    prior = deficits(since) if since is not None else {k: e["remaining"] for k, e in RECORDS.items()}
    require(all(n <= prior.get(k, 0) for k, n in missing.items()), "日志回退或已完成项再次出现")
    fish_counts, caught = catches(fish)
    groups = fish_groups(STOPS if fish_route is None else fish_route, caught)
    delayed = {k: PARENTS[k] for k in missing if PARENTS.get(k) in missing}
    orphan = [k for k in missing if k in PARENTS and k not in delayed]
    options = {k: sources(k, missing) for k in missing if k not in delayed}
    minimum, solo = cover(options)
    scheduled, mapped = combine(options, groups, merge)
    extra, joint = cover(options, scheduled)
    records = {}
    for key, count in missing.items():
        item = RECORDS[key]
        records[key] = dict(id=item["id"], label=item["label"], kind=item["kind"],
                            remaining=count, want=item["want"], linkedTo=delayed.get(key),
                            sources=options.get(key, []), hint=HINTS.get(key))
    boss = {b: {k: missing[k] for k in keys if k in delayed} for b, keys in LINKS.items() if b in missing}
    result = dict(
        all=snapshot["all"], complete=snapshot["complete"], missing=len(missing),
        zero=sum(n == RECORDS[k]["want"] for k, n in missing.items()), remaining=sum(missing.values()),
        linked=len(delayed), linkedCounts=sum(missing[k] for k in delayed),
        direct=len(options), directCounts=sum(missing[k] for k in options),
        newlyComplete=[k for k in prior if k not in missing],
        gained=sum(prior.values()) - sum(missing.values()), boss=boss, checkAfterBoss=orphan,
        records=records, minimum=minimum, solo=solo, extra=extra, joint=joint,
        fishCounts=fish_counts, fishRooms=scheduled, groups=mapped, combined=len(scheduled) + extra,
    )
    if room is not None:
        require(isinstance(room, str) and room in GRAPH, "房间名不在当前图中")
        local = {}
        for key in options:
            points = RECORDS[key]["rooms"].get(room, [])
            if points or room in options[key]:
                local[key] = [[p["x"], p["y"], p["state"]] for p in points]
        result["here"] = dict(room=room, targets=local,
                              linked=[k for k in delayed if room in RECORDS[k]["rooms"]],
                              fish=sorted({i for p in POOLS.get(room, []) for i in p["ids"]} - caught))
        ready = {k: rs for k, rs in options.items() if k not in orphan}
        if "Pirate Boss" in missing:
            ready.pop("Flying Reelbug", None)
        if "Pirate Boss Kelp" in missing:
            ready.pop("Pirate Boss", None)
        if not fish_counts or fish_counts["sold"] < 36:
            ready.pop("Blueblood Angel", None)
        result["nearby"] = nearby(room, ready)
    return result


def describe(data, full=False):
    def label(key):
        return RECORDS[key]["label"]

    def brief(keys):
        return "、".join(f"{label(k)}×{data['records'][k]['remaining']}" for k in keys)

    print(f"离线日志 {data['complete']}/{data['all']}，缺 {data['missing']} 条（零计数 {data['zero']}），"
          f"差 {data['remaining']} 个计数。较对照增加 {data['gained']}。")
    if data["newlyComplete"]:
        print("新增满额　" + "、".join(map(label, data["newlyComplete"])))
    for boss, group in data["boss"].items():
        if group:
            print(f"待核对联动　{label(boss)} → {brief(group)}（共 {sum(group.values())}）")
    if data["checkAfterBoss"]:
        print("警告　首领满额后仍缺，须复核　" + brief(data["checkAfterBoss"]))
    if not data["missing"]:
        print("日志计数已满。回 Halfway_01 核对 Nuu、nuuMementoAwarded 与 Steam JOURNAL_FULL。")
    else:
        print(f"另需 {data['direct']} 条、{data['directCounts']} 个计数。最少 {data['minimum']} 个候选来源房。")
    fish = data["fishCounts"]
    print(f"钓获或交售 {fish['caught']}/60，已交售 {fish['sold']}/60。" if fish else "未提供钓获快照，仅列候选水域。")
    print(f"沿 {len(data['fishRooms'])} 个钓点房同行，另需 {data['extra']} 个来源房，合计 {data['combined']} 个。"
          "不含途经、回访、剧情或领奖，未验证实际可达。")
    if "here" in data:
        here = data["here"]
        print(f"{here['room']}　同房水生虫编号 {here['fish']}")
        for key, points in here["targets"].items():
            coords = "、".join(f"({x},{y}) {s}" for x, y, s in points[:6]) or "动态场景"
            print("  ", brief([key]), coords + (f" 等 {len(points)} 处" if len(points) > 6 else ""))
            if key in HINTS:
                print("    ", HINTS[key])
        if here["linked"]:
            print("暂缓专刷　" + brief(here["linked"]))
        near = data["nearby"]
        if near:
            path = [f"{s['room']}.{s['gate']} ({s['x']},{s['y']})" for s in near["via"]]
            print("邻近候选　" + " → ".join(path + [near["room"]]) + "　" + brief(near["targets"]))
        else:
            print("未找到经静态互指门相连的其他推荐房。")
    if full:
        for group in data["groups"]:
            if group["original"] != group["room"]:
                print(f"钓点合并　{group['original']} → {group['room']}　{group['ids']}")
        print("来源分配表（无先后顺序，余量可能需要多次刷新或换点）")
        for scene in sorted(data["joint"].keys() | data["fishRooms"].keys()):
            keys = data["joint"].get(scene, [])
            ids = data["fishRooms"].get(scene)
            print(f"{scene}　{brief(keys)}" + (f"　钓 {ids}" if ids else ""))


def main():
    parser = argparse.ArgumentParser(description="只分析离线快照，按第三幕候选来源房计算最少房间数。")
    parser.add_argument("snapshot", nargs="?", type=Path, default=HANDOFF, help="SilkPad 离线日志 JSON")
    parser.add_argument("--since", type=Path, help="同一进度的较早日志，默认使用路线表初始值")
    parser.add_argument("--room", help="所在房间，显示同房与附近候选")
    parser.add_argument("--fish", type=Path, help="离线鱼种明细 JSON")
    parser.add_argument("--fish-route", type=Path, help="Bay/fishroute.py --reference 导出的 JSON 数组")
    parser.add_argument("--merge", action="store_true", help="允许整组鱼种换到相同饵型的同行水域")
    parser.add_argument("--full", action="store_true", help="列出所有分配到的猎物来源")
    parser.add_argument("--json", action="store_true", help="输出完整 JSON")
    args = parser.parse_args()
    try:
        data = analyze(load(args.snapshot), since=load(args.since) if args.since else None,
                       room=args.room, fish=load(args.fish) if args.fish else None,
                       fish_route=load(args.fish_route) if args.fish_route else None, merge=args.merge)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        describe(data, args.full)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
