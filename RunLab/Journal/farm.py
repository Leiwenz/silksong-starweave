"""Offline journal analysis and one bounded planning step. Never sends input."""
from __future__ import annotations

import argparse
from collections import Counter
from math import dist, isfinite
from pathlib import Path
import json
import re
import sys

if __package__:
    from . import hunts as H, tracker as T
else:
    import hunts as H
    import tracker as T


OBSERVE = H.OBSERVE
BASELINE = T.HANDOFF.with_name("fort06-164-journal.json")
_DORMANT = " _UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"
_BLOCKED = re.compile(r"^(Bay_Raft|Bay_Pirate_Intro|Bay_Ship|Bay_Open_Sea|Bay_Armada|Bay_Treasure|Bay_Submersible)")


def _delta(before, after):
    T.require(all(n <= before.get(k, 0) for k, n in after.items()), "日志回退或换档，停止比较")
    gain = {k: n - after.get(k, 0) for k, n in before.items() if after.get(k, 0) < n}
    done = [k for k in gain if k not in after]
    # A simultaneous change is consistent with completeOthers, but prior wave
    # kills in the same interval cannot be attributed to the boss individually.
    return dict(gain=gain, completed=done, total=sum(gain.values()),
                sameInterval={k: T.PARENTS[k] for k in gain if T.PARENTS.get(k) in done},
                review=[k for k in after if k in T.PARENTS and T.PARENTS[k] not in after])


def compare(before, after):
    return _delta(T.deficits(before), T.deficits(after))


def _mode(key, scene, remaining):
    if key in T.PARENTS:
        return "linked" if T.PARENTS[key] in remaining else "review"
    if H._NO_ENTRY.search(scene) or _BLOCKED.search(scene):
        return "story"
    if not H._eligible(key) or T.RECORDS[key]["id"] in {12, 27, 35, 37, 43, 98}:
        return "manual"
    points = H._candidate(key, scene)
    if any(p.get("respawnComponent") for p in points):
        return "respawner"
    if any(p.get("persistentBoolItem") == "semi" for p in points):
        return "bench"
    return "door" if points else "visibleOnly"


def _counted(mode):
    return mode in {"door", "bench", "respawner", "visibleOnly"}


def coverage(journal):
    """Partition outstanding records without counting a key twice across rooms."""
    need = T.deficits(journal)
    groups = dict(ordinary={}, special={}, linked={}, review={})
    for key, amount in need.items():
        if key in T.PARENTS:
            group = "linked" if T.PARENTS[key] in need else "review"
        else:
            repeatable = any(_counted(_mode(key, room, need)) for room in T.RECORDS[key]["rooms"])
            group = "ordinary" if repeatable else "special"
        groups[group][key] = amount
    return {name: dict(entries=len(rows), counts=sum(rows.values()), remaining=rows)
            for name, rows in groups.items()}


def _links(scene, s=None):
    return [g for g in H._links(scene, s) if g["x"] >= -3 and g["y"] >= -3
            and not _BLOCKED.search(g["target"])
            and any(a["active"] and min(a["x"], a["y"]) >= -3 for a in g["arrivals"])]


def _seats(scene, view, pos, hops):
    choices = []
    for room, path in H._places(view, scene, pos, hops):
        if any(_BLOCKED.search(g["target"]) for _, g in path):
            continue
        for xy in H._bench_list(room):
            first = (path[0][1]["x"], path[0][1]["y"]) if path else xy
            choices.append((len(path), dist(pos, first), room, xy))
    return sorted(choices)


def inspect_room(journal, scene, *, room=None, geometry=None):
    """Cross-reference one historical room and a journal. No implied simultaneity."""
    need = T.deficits(journal)
    T.require(scene in H._ROOMS, "未收录场景")
    T.require(room is None or room.get("scene") == scene and isinstance(room.get("foes"), list),
              "房间观测不匹配")
    T.require(geometry is None or geometry.get("room") == scene and isinstance(geometry.get("rows"), list),
              "地图场景不匹配")
    view = dict(room=room, map=geometry, near={})
    seen = H._foes(view, scene) if room else []
    present = Counter(k for k, p, hp in seen)
    items = {}
    for key in H._BY_ROOM[scene]:
        if key not in need:
            continue
        mode = _mode(key, scene, need)
        near = [list(pt) for k, pt, hp in seen if k == key]
        risky = sum(H._risk(view, p, .25) for p in near) if geometry else None
        projected = min(need[key], present[key]) if _counted(mode) and room else None
        items[key] = dict(label=H._label(key), remaining=need[key], mode=mode,
                          live=present[key] if room else None, positions=near, hazardOverlap=risky,
                          possible=projected, passesAtSameCount=(need[key]+projected-1)//projected if projected else None,
                          markers=len(H._candidate(key, scene)), linkedTo=T.PARENTS.get(key))
    picked = [k for k, x in items.items() if _counted(x["mode"]) and present[k]]
    forecast = sum(min(need[k], present[k]) for k in picked)
    links = _links(scene, view if room else None)
    return dict(scene=scene, entries=items, targets=picked, possible=forecast if room else None,
                liveAlreadyFull=[k for k in present if k not in need],
                gates=[dict(name=g["name"], to=g["target"], back=g["entry"]) for g in links],
                benches=[list(p) for p in H._bench_list(scene)],
                benchRooms=[dict(hops=hops, room=rm, xy=list(xy))
                            for hops, _, rm, xy in _seats(scene, view if room else None, (0, 0), 2)],
                decision=("needObservation" if room is None else "clear" if picked else
                          "verifySpawn" if any(_counted(x["mode"]) for x in items.values()) else "skip"))


def _prepare(s):
    state = s["state"]
    text = state["state"]
    scene = state["scene"]
    H._require(state.get("connected") is True and type(state.get("frame")) is int, "缺少连接或状态帧")
    H._require(state.get("current") in ("", None) and state.get("remaining") == 0, "仍有输入待处理")
    H._require(text.startswith(scene + " "), "状态行与房间不匹配")
    H._require(type(s["near"].get("prompt")) is bool and isinstance(s["near"].get("samples"), list),
               "缺少交互提示或周边观测")
    H._require(not re.search(r"OptionsMenu|OptionsScreen|Remap|SaveProfile|ClearSave|QuitTo|Delete|ExitTo",
                            text, re.I), "菜单或设置中")
    # A playing state can include Unity's last selected button. Ignore only the
    # exact inert ContinueButton suffix; paused states still use hunts' guards.
    if text.startswith(scene + " PLAYING ") and text.endswith(_DORMANT) and not state.get("autoPaused"):
        state = dict(state, state=text[:-len(_DORMANT)])
        s = dict(s, state=state)
    H._require(not re.search(r"route stopped|safety|wrong room|manual menu|disconnect|timeout",
                             str(s.get("last", "")), re.I), "上一段已中止")
    H._require(scene in H._ROOMS and not _BLOCKED.search(scene) and not H._NO_ENTRY.search(scene),
               "剧情、交通或高风险房间")
    H._require(s["map"]["rows"] and isinstance(s["room"]["foes"], list), "缺少地形或敌人明细")
    H._require(s["switches"].get("scene") == scene and isinstance(s["switches"].get("rows"), list),
               "需要同房机关快照")
    H._require(all(r.get("done") is True for r in s["switches"]["rows"]), "还有未完成的节奏机关")
    if scene == "Bay_Island_Test":
        H._require(any(r.get("name") == "Chime Sequence" for r in s["switches"]["rows"]),
                   "没有尖滩礁风铃完成证据")
    return s


def _start(s, m, need):
    scene = s["state"]["scene"]
    request = H._explicit(m)
    cfg = dict(min_hp=H._integer(m.get("min_hp", 4), 3, 30),
               max_hops=H._integer(m.get("max_hops", 2), 0, 3),
               max_rounds=H._integer(m.get("max_rounds", 6), 0, 20),
               max_attacks=H._integer(m.get("max_attacks", 4), 1, 8),
               max_steps=H._integer(m.get("max_steps", 120), 1, 500),
               max_idle=H._integer(m.get("max_idle", 30), 3, 80),
               auto_refresh=m.get("auto_refresh", True), reset_empty=m.get("reset_empty", False))
    H._require(all(type(cfg[k]) is bool for k in ("auto_refresh", "reset_empty")), "刷新选项应为布尔值")
    signature = [request, cfg, m.get("home")]
    if "farm" in m:
        f = m["farm"]
        H._require(f["signature"] == signature, "目标或配置改变，请新建一轮")
        H._require(not f.get("stop"), "上轮已停，请新建一轮")
        return f
    H._require(not m.get("home") or m["home"] == scene, "本轮必须从指定来源房开始")
    report = inspect_room(s["journal"], scene, room=s["room"], geometry=s["map"])
    goals = request or report["targets"]
    H._require(goals, "当前没有值得专刷的已识别活体，核对联动、特殊条件或刷新")
    for k in goals:
        if k not in need:
            continue
        row = report["entries"].get(k)
        H._require(row, H._label(k) + " 不在本房候选范围")
        if not _counted(row["mode"]):
            raise H._Stop(H._label(k) + " 需联动或专门流程 " + row["mode"])
    f = dict(home=scene, signature=signature, goals=goals, previous=need, gained={},
             actions=0, idle=0, rounds=0, empty=0, skipped={}, log=[],
             worker=dict(cfg, targets=goals, area=scene, skills=m.get("skills")))
    m["farm"] = f
    return f


class _Cycle(H._Episode):
    """Keep one home and one set of goals through all swaps and resets."""

    def __init__(self, s, f):
        super().__init__(s, f["worker"])
        self.f = f
        if "phase" not in self.h:
            self.h.update(home=f["home"], phase="hunt", rounds=0, trail=[], visited=[],
                          patrolled=False, attacks=0)
        if "timer" in s["room"]:
            t = s["room"]["timer"]
            H._require(type(t) in (float, int) and isfinite(t) and t >= f.get("timer", 0), "房间时间倒退")
            f["timer"] = t
        H._require(self.hp > self.minimum, "低于狩猎保留血量")

    def event(self, what, **data):
        self.f["log"].append(dict(frame=self.st["frame"], scene=self.scene, event=what, **data))
        self.f["log"] = self.f["log"][-24:]

    def focus(self, key):
        if self.h.get("focus") != key:
            self.h.update(focus=key, attacks=0, repeats=0)
            self.h.pop("lastFoe", None)
            self.m["nav"] = {}
        self.key, self.e = key, H._ENTRIES[key]
        self.h["remaining"] = self.missing[key]

    def select(self):
        f, h = self.f, self.h
        change = _delta(f["previous"], self.missing)
        f.update(previous=self.missing, lastDiff=change)
        gained = {k: n for k, n in change["gain"].items() if k in f["goals"]}
        if change["total"]:
            self.event("journal", **change)
        if gained:
            f.update(idle=0, empty=0)
            at_home = self.scene == f["home"] and h["phase"] == "hunt" and not h.get("gate")
            if at_home:
                f["visitGain"] = True
            h.update(attacks=0, patrolled=False, repeats=0)
            for k, n in gained.items():
                f["gained"][k] = f["gained"].get(k, 0) + n
                f["skipped"].pop(k, None)
            if at_home and f.get("cycle", {}).get("returned") and not f["cycle"].get("credited"):
                f["cycle"]["credited"] = True
                self.event("resetCredit", mode=f["cycle"]["mode"], gain=gained)
        left = [k for k in f["goals"] if k in self.missing]
        if not left:
            H._require(self.scene == f["home"] and h["phase"] == "hunt" and not h.get("gate"),
                       "日志已满但刷新途中状态未确认")
            f["confirmed"] = f["goals"].copy()
            f.pop("pending", None)
            h["phase"] = "done"
            return False
        H._require(f["actions"] < self.m["max_steps"] and f["idle"] < self.m["max_idle"],
                   "本轮已达动作或无进度上限")
        f["hurt"] = f.get("hurt", 0) + 1 if self.hp < f.get("hp", self.hp) else 0
        f["hp"] = self.hp
        H._require(f["hurt"] < 2, "连续两段受伤")
        self.left = left
        self.focus(h["focus"] if h.get("focus") in left else left[0])
        return True

    def wait(self, what):
        H._require(not self.s["near"].get("prompt") and not H._risk(self.s, self.pos, .6),
                   "交互点或危险区不等待")
        H._require(not any(x.get("live") and x.get("hp", 0) > 0 and dist(self.pos, H._xy(x["xy"])) < 3.2
                           for x in self.s["room"]["foes"]), "近处有敌人，停止原地复核")
        return self.issue("1050:-", what)

    def reconcile(self, count):
        f = self.f
        p = f.get("pending")
        if not p:
            return None
        key = p["key"]
        # Only an observed deficit reduction pays down the target. HP, object
        # disappearance, party effects and generic kill counters never do.
        if self.missing.get(key, 0) < p["before"] or count[key] >= p["live"]:
            f.pop("pending")
        elif not p.get("checked"):
            p["checked"] = True
            return self.wait("verify-credit")
        else:
            self.event("uncredited", key=key, remaining=self.missing[key])
            f["skipped"][key] = self.missing[key]
            f.pop("pending")
        return None

    def hunt(self):
        f, h = self.f, self.h
        H._require(self.scene == f["home"], "未返回来源房")
        count = Counter(k for k, _, _ in self.alive)
        cycle = f.get("cycle")
        if cycle and not cycle.get("returned"):
            cycle["returned"] = True
            cycle["observed"] = {k: count[k] for k in self.left if count[k]}
            self.event("return", **cycle)
        wait = self.reconcile(count)
        if wait:
            return wait
        if not h["trail"] or dist(h["trail"][-1], self.pos) > 6:
            h["trail"] = (h["trail"] + [list(self.pos)])[-12:]
        choices = []
        for key, point, hp in self.alive:
            if key not in self.left or key in f["skipped"]:
                continue
            dx, dy = abs(point[0] - self.x), point[1] - self.y
            close = dx <= 5.1 and -2.2 <= dy <= 4.2
            score = (not close, dx + abs(dy) * 1.7, self.missing[key], key)
            choices.append((score, key, point, hp))
        if not choices:
            H._require(not f["skipped"], "活体消失后日志仍未变化，停止专刷并复查变种或结算")
            H._require(f.get("visitGain") or f["rounds"] or self.m["reset_empty"],
                       "还没有本房有效计数，不以空场为由直接刷新")
            if f["empty"] == 0:
                f["empty"] = 1
                return self.wait("verify-clear")
            return self.refresh()
        f["empty"] = 0
        for score, key, point, hp in sorted(choices):
            self.focus(key)
            if score[0]:
                goal = H._stand(self.s, point, self.pos, "foe")
                if H._risk(self.s, goal, .35):
                    continue
                cmd = self.move(goal, "approach")
                if cmd:
                    return cmd
            # Do not let auto-aim chase an unrelated nearby actor.
            other = any(x.get("live") and x.get("hp", 0) > 0 and H._journal_name(x, self.scene) != key
                        and dist(H._xy(x["xy"]), self.pos) <= dist(point, self.pos) + .5
                        for x in self.s["room"]["foes"])
            cmd = self.attack(point, hp, hidden=other)
            f["pending"] = dict(key=key, before=self.missing[key], live=count[key])
            return cmd
        raise H._Stop("可见目标附近缺少安全落脚点")

    def travel(self, destination, *, specific=None):
        path = next((p for rm, p in H._places(self.s, self.scene, self.pos, self.hops)
                     if rm == destination), None)
        H._require(path and all(not _BLOCKED.search(g["target"]) for _, g in path),
                   "刷新没有可复核的往返路线")
        dest = destination if specific else path[0][1]["target"]
        name = specific or path[0][1]["name"]
        H._require(any(g["target"] == dest and g["name"] == name for g in _links(self.scene, self.s)),
                   "横向门未开放或不能确认返回入口")
        H._require(not any(x.get("live") and x.get("hp", 0) > 0 and dist(H._xy(x["xy"]), self.pos) < 3.3
                           for x in self.s["room"]["foes"]), "换房路径有近敌")
        return super().travel(dest, specific=name)

    def rest(self):
        H._require(not any(x.get("live") and x.get("hp", 0) > 0 and dist(H._xy(x["xy"]), self.pos) < 5.8
                           for x in self.s["room"]["foes"]), "长椅路径附近有敌人")
        return super().rest()

    def seated(self):
        H._require(self.st.get("velocity") is not None, "缺少坐椅静止证据")
        H._require(self.s.get("progress", {}).get("respawnScene", self.scene) == self.scene,
                   "重生场景不匹配")
        return super().seated()

    def refresh(self):
        f, h = self.f, self.h
        H._require(self.m["auto_refresh"], "本轮不允许主动刷新")
        H._require(f["rounds"] < self.m["max_rounds"], "本轮刷新次数已用完")
        stale = f.get("cycle", {}).get("mode") if not f.get("visitGain") else None
        H._require(stale not in {"bench", "patrol"}, "完成刷新仍无有效计数，改查其他来源")
        modes = {_mode(key, self.scene, self.missing) for key in self.left}
        H._require(modes != {"visibleOnly"}, "仅见条件生成点，不假设可反复刷新")
        gates = sorted(_links(self.scene, self.s), key=lambda g: dist(self.pos, (g["x"], g["y"])))
        benches = _seats(self.scene, self.s, self.pos, self.hops)
        trail = [p for p in h["trail"] if 24 <= dist(p, self.pos) <= 80 and not H._risk(self.s, p, .35)]
        prefer_bench = benches and (benches[0][0] == 0 or modes & {"bench", "respawner"})
        if self.hops and gates and not stale and "door" in modes and not prefer_bench:
            gate = gates[0]
            mode, target = "door", gate["target"]
            h.update(phase="leave", neighbor=target, exitGate=gate["name"], returnGate=gate["entry"])
        elif benches:
            _, _, target, xy = benches[0]
            mode = "bench"
            h.update(phase="bench", bench=dict(room=target, xy=list(xy)))
            h.pop("returnGate", None)
        elif "respawner" in modes and trail and not stale:
            mode, target = "patrol", self.scene
            h.update(phase="patrol", backtrack=min(trail, key=lambda p: dist(p, self.pos)), patrolled=True)
        else:
            raise H._Stop("没有可验证的低风险刷新点，请换来源或另行确认休息")
        f.update(cycle=dict(mode=mode, target=target, returned=False, credited=False),
                 rounds=f["rounds"] + 1, empty=0, visitGain=False)
        h.update(rounds=f["rounds"], trail=[], attacks=0)
        self.event("reset", mode=mode, target=target)
        return self.return_loop()


def plan(s, m):
    """One guarded proposal. Keep the same JSON memory for one home only."""
    try:
        H._require(isinstance(s, dict) and isinstance(m, dict), "需要完整快照与独立策略内存")
        view = _prepare(s)
        need = T.deficits(view["journal"])
        f = _start(view, m, need)
        cycle = _Cycle(view, f)
        result = cycle.run()
        if result != "DONE":
            f.update(actions=f["actions"] + 1, idle=f["idle"] + 1,
                     lastAction=cycle.h.get("lastAction"), focus=cycle.h["focus"])
        return result
    except (H._Stop, ValueError, KeyError, TypeError, ArithmeticError, IndexError, AttributeError) as exc:
        if isinstance(m, dict) and isinstance(m.get("farm"), dict):
            m["farm"].setdefault("stop", str(exc)[:180])
        return "STOP " + str(exc)[:180]


def main():
    parser = argparse.ArgumentParser(description="离线核对两份猎人记录与房间可刷目标。只输出统计。")
    parser.add_argument("journal", nargs="?", type=Path, default=BASELINE)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--room", type=Path, help="已导出的房间 JSON")
    parser.add_argument("--map", type=Path, help="同一房间的地形 JSON")
    parser.add_argument("--scene", help="仅用静态场景，或要求与房间一致")
    parser.add_argument("--bay", action="store_true", help="附海湾候选房")
    parser.add_argument("--coverage", action="store_true", help="附普通、特殊、终战联动及异常明细")
    args = parser.parse_args()
    try:
        journal = T.load(args.journal)
        need = T.deficits(journal)
        linked = {k for k in need if T.PARENTS.get(k) in need}
        result = dict(complete=journal["complete"], missing=len(need), remaining=sum(need.values()),
                      linked=len(linked), linkedCounts=sum(need[k] for k in linked),
                      direct=len(need) - len(linked), directCounts=sum(n for k, n in need.items() if k not in linked))
        if args.before:
            result["change"] = compare(T.load(args.before), journal)
        if args.coverage:
            result["coverage"] = coverage(journal)
        if args.room or args.scene or args.map:
            room = T.load(args.room) if args.room else None
            geometry = T.load(args.map) if args.map else None
            scene = args.scene or (room or {}).get("scene") or (geometry or {}).get("room")
            result["room"] = inspect_room(journal, scene, room=room, geometry=geometry)
        if args.bay:
            result["bay"] = {}
            for scene, keys in sorted(H._BY_ROOM.items()):
                if not scene.startswith("Bay_"):
                    continue
                items = {H._label(k): need[k] for k in keys if k in need
                         and _counted(_mode(k, scene, need)) and H._candidate(k, scene)}
                if items:
                    result["bay"][scene] = items
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
