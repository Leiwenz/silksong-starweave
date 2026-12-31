"""Offline decisions for the Bay_01 pirate attack, NOT the island finale.

The caller supplies all observations. No controller imports, file or game I/O.
"""
from math import dist, hypot, isfinite
import re

from Atlas.Pilot import navigator as nav
if __package__:
    from . import voyage
else:
    import voyage


TOWN, OVERLAY, SUB = "Bay_01", "Bay_01_boss", voyage.SUB
OWN, MEMORY = "UnlockedBaySubmersible", "completedMemory_seafarer"
DEFEATED, ACTIVE = "defeatedBayTownAssault", "BayTownAssaultIsActive"
OBSERVE = voyage.OBSERVE + ",TownAssault,Seafarer,bayPirateBoss,Boatbug"
GOALS = {"assault", "greeter", "wishwall", "town_rest", "sub", "sub_rest"}
NPC = "Bay Defeat NPC"
CAPTAIN = "Bay Pirate Boss"
CONFLICTS = {"Final Defeat NPC", "Final Intro NPC", "Crest Get Shrine"}
ROW = re.compile(r"^([\d.,-]+) ([^|]+)\|([^|]+)\|([^|]*)$")
PIRATE = re.compile(r"Bay Pirate (Boss|Cannon|Hookshot|Hook Fly Variant)(?: \(\d+\))?(?:\(Clone\))?")
WAVE = re.compile(r"(?:^|/)Battle Scene/Wave ([1-4])/([^/]+)$")
STANDBY = {"Jump In Setup", "Fly In Ready", "Init", "Inactive", "Dormant", "Disabled",
           "Waiting", "Wait", "Standby", "Jump In Ready"}
ENDING = re.compile(r"\b(?:Death|Dead|Defeat|Defeated|Intro|Outro|Despawn|Dialogue|End Scene)\b", re.I)
BAD = re.compile(r"Options|Remap|Quit|ClearSave|Delete|ExitTo|SaveProfile|Inventory|MainMenu|"
                 r"\b(?:dead|hazard|trans|swim)\b", re.I)


def xy(text):
    x, y = map(float, text.split(","))
    if not isfinite(x) or not isfinite(y):
        raise ValueError("无效位置")
    return x, y


def require(ok, why):
    if not ok:
        raise ValueError(why)


def controls(lines):
    for line in lines:
        match = ROW.fullmatch(line.strip())
        if match:
            point, path, machine, state = match.groups()
            yield xy(point), path, machine, state.strip()


def actors(fsms, foes):
    """Pair the exact active Control instance to a living health component.

    A staged enemy may already be live. The same name can occur twice at
    different positions, or even be shared by coincident staged objects.
    """
    living = [(f["name"], xy(f["xy"]), f["hp"]) for f in foes
              if f["live"] is True and f["hp"] > 0 and PIRATE.fullmatch(f["name"])]
    active, staged, ending, undecided = [], [], [], []
    taken = set()
    for pos, path, machine, action in controls(fsms.splitlines()):
        hit = WAVE.search(path)
        if not hit or machine != "Control" or not PIRATE.fullmatch(hit[2]):
            continue
        wave, name = int(hit[1]), hit[2]
        options = [(dist(pos, here), i, hp) for i, (who, here, hp) in enumerate(living)
                   if i not in taken and who == name and dist(pos, here) <= 1.25]
        if not options:
            if ENDING.search(action):
                ending.append(name)
            elif action and action not in STANDBY:
                undecided.append(name)
            continue
        _, index, hp = min(options)
        taken.add(index)
        row = dict(wave=wave, name=name, action=action, pos=pos, hp=hp)
        if not action or action in STANDBY:
            staged.append(row)
        elif ENDING.search(action):
            ending.append(name)
        elif (name.startswith(CAPTAIN)) != (wave == 4):
            undecided.append(name)
        else:
            active.append(row)
    undecided += [name for i, (name, _, _) in enumerate(living) if i not in taken]
    undecided += [f["name"] for f in foes if f["live"] and f["hp"] > 0
                  and f["name"].startswith("Bay Pirate ") and not PIRATE.fullmatch(f["name"])
                  and not f["name"].startswith("Bay Pirate Cannonball")]
    return dict(actors=active, staged=staged, ending=ending, unknown=undecided)


def dock(s):
    """Return the measured hatch if both the scene and berth agree."""
    room, p = s["room"], s["progress"]
    gates = [g for g in room["gates"] if g["name"] == "bot_sub"]
    if (room["scene"] != TOWN or p.get("BaySubEnteredFromScene") != TOWN or len(gates) != 1
            or p.get(OWN) is not True):
        return None
    g = gates[0]
    if (g["to"] != SUB or g["gate"] != "top1" or g["door"] is not False
            or type(g["closed"]) is not bool):
        return None
    x, y = xy(g["xy"])
    if abs(x - 44.76) > .8 or abs(y - 8.24) > 1.7:
        return None
    location = p.get("BaySubmersibleLocation")
    if type(location) is not int or location < 0 or location in voyage.BY_ID:
        return None
    return x, y


def assess(s):
    """Summarise one room scan. 'clear' still requires a second unlocked frame."""
    room, p, fsms = s["room"], s["progress"], s["fsms"]
    scene = room["scene"]
    require(scene in (TOWN, OVERLAY), "不在纺络湾，不能据此判断港战")
    require(all(type(p.get(key)) is bool for key in (OWN, MEMORY, DEFEATED, ACTIVE)),
            "港战字段缺失或类型错误")
    require(p[OWN] and p[MEMORY], "未确认泅海号和远航者记忆")
    require(isinstance(fsms, str) and fsms.strip() and isinstance(room["foes"], list),
            "缺少完整的状态机或敌人观测")
    require(s["map"]["room"] == scene and s["map"]["rows"], "缺少同房间碰撞图")
    result = actors(fsms, room["foes"])
    npcs, conflicts = {}, []
    blocked = False
    parsed = list(controls(fsms.splitlines()))
    require(parsed, "无可解析的场景状态机")
    for pos, path, machine, action in parsed:
        name = path.rsplit("/", 1)[-1]
        if machine == "BG Control" and "Battle Scene/Gates/" in path and "Close" in action:
            blocked = True
        if action in STANDBY or action in {"End Dialogue", "Finished", "Complete", "Done"} or not action:
            continue
        if (name == NPC and machine in {"Dialogue", "Control"}
                and path.endswith("Battle Scene/Wave 4/Bay Pirate Boss/" + NPC)):
            npcs[pos] = action
        if name in CONFLICTS:
            conflicts.append((name, pos))
    for row in s["map"]["rows"]:
        if (row["name"].startswith(("Battle Gate Bay", "Boss Blocker"))
                and not row["trigger"] and row["layer"] in {"Terrain", "Hero Only", "Soft Terrain"}):
            blocked = True
    shown = bool(result["actors"] or result["unknown"] or result["staged"])
    if p[DEFEATED]:
        phase = ("settling" if p[ACTIVE] or scene == OVERLAY or blocked or shown
                 or result["ending"] or npcs else "clear")
    elif npcs and (len(npcs) > 1 or conflicts or result["actors"] or result["unknown"]):
        phase = "ambiguous"
    elif npcs:
        phase = "outro"
    elif result["actors"]:
        phase = "captain" if any(r["wave"] == 4 for r in result["actors"]) else "wave"
    elif result["unknown"]:
        phase = "unmatched"
    elif p[ACTIVE] or scene == OVERLAY or blocked or result["staged"] or result["ending"]:
        phase = "waiting"
    else:
        phase = "approach"
    point = next(iter(npcs), None)
    result.update(phase=phase, npc=point, dialogue=npcs.get(point), blocked=blocked,
                  dock=dock(s), conflicts=conflicts)
    return result


def plan(s, memory):
    """Return a single bounded native-input proposal or a terminal status."""
    try:
        goal = memory.get("goal", "assault")
        require(goal in GOALS, "未知港战目标")
        m = memory.setdefault("assault", {"goal": goal, "counts": {}})
        if m.get("stop"):
            return "STOP " + m["stop"]
        require(goal == m["goal"], "切换目标后请使用新路线记录")
        answer = _Route(s, m).next()
        if answer.startswith("STOP "):
            m["stop"] = answer[5:]
        return answer
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError) as exc:
        why = str(exc) if isinstance(exc, ValueError) else "港战观测或选项不完整"
        if isinstance(memory, dict) and isinstance(memory.get("assault"), dict):
            memory["assault"]["stop"] = why
        return "STOP " + why


class _Route:
    def __init__(self, s, m):
        self.s, self.m, self.goal = s, m, m["goal"]
        self.room, self.near, self.p, q = s["room"], s["near"], s["progress"], s["state"]
        self.scene, self.raw = q["scene"], q["state"]
        require(self.scene in (TOWN, OVERLAY, SUB) and self.raw.startswith(self.scene + " ")
                and self.room["scene"] == self.near["scene"] == s["map"]["room"] == self.scene,
                "仅支持港口本体、港战叠加层与艇内的同一房间观测")
        require(q["connected"] is True and q["current"] == q["key"] == "" and q["remaining"] == 0,
                "输入未结束或未连接")
        auto = (q["autoPaused"] is True and self.raw.startswith(self.scene + " PAUSED/pause ")
                and self.raw.endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
        require(auto or (q["autoPaused"] is False and self.raw.startswith(self.scene + " PLAYING ")
                         and "/pause" not in self.raw), "手动暂停、菜单或转场")
        require(not BAD.search(self.raw) and not set("!HSB") & set(q["flags"])
                and not re.search(r"manual menu|safety|timeout|wrong room|route stopped|disconnect|error",
                                  s.get("last", ""), re.I), "菜单、危险或上段中断")
        require(self.room["movement"] == "native" and self.room["player"]["mode"] == "Off",
                "只支持普通模式原生移动")
        require(self.p["HeroCorpseMoneyPool"] == 0 and self.p[OWN] is True and self.p[MEMORY] is True
                and all(type(self.p[k]) is bool for k in (DEFEATED, ACTIVE)),
                "请先核对丝茧、泅海号、远航者记忆和港战标记")
        require(not m.get("defeated_seen") or self.p[DEFEATED], "港战结算标记回退，需核对新观测")
        m["defeated_seen"] = self.p[DEFEATED]
        self.x, self.y = self.pos = xy(q["xy"])
        self.speed = hypot(*xy(q["velocity"]))
        require(dist(self.pos, xy(self.near["here"])) < 1.35, "附近观测过期")
        self.hp, self.mx, self.silk = map(int, re.search(r" hp(\d+)/(\d+) silk(\d+)\b", self.raw).groups())
        require(3 <= self.hp <= self.mx, "低血或生命读数异常")
        require(type(q["frame"]) is int and q["frame"] > m.get("frame", -1), "没有新观测帧")
        m["frame"] = q["frame"]
        self.ground, self.control = "G" in q["flags"], auto or " ok " in self.raw
        self.previous = m.get("stage")
        self.autopause = auto

    def step(self, tag, cmd, limit=4):
        counts = self.m["counts"]
        require(counts.get(tag, 0) < limit and sum(counts.values()) < 110, "已达重试上限 " + tag)
        counts[tag] = counts.get(tag, 0) + 1
        self.m["stage"] = tag
        check = nav.check(self.x, self.y, self.hp, self.ground)
        return f"here={self.scene} normal trace {check} {cmd}"

    def wait(self, tag, limit=6):
        return self.step(tag, "510:-", limit)

    def vessel(self, inbound):
        if inbound:
            settings = self.m.setdefault("inbound", {"goal": "sail", "target": "Bay"})
        else:
            goal = "rest" if self.goal == "sub_rest" else "aboard"
            settings = self.m.setdefault("return", {"goal": goal})
        return voyage.plan(self.s, settings)

    def move(self, x, y):
        require(self.ground and self.control, "未站稳，暂不跨平台")
        # Staged units are not targets. Leave the real map and observed damage
        # samples intact, even when the navigation goal is close to their spawn.
        staged = self.report["staged"]
        foes = [f for f in self.room["foes"] if not any(
            row["name"] == f["name"] and dist(row["pos"], xy(f["xy"])) < 1.25 for row in staged)]
        view = dict(self.s, room=dict(self.room, foes=foes))
        cmd = nav.navigate(view, self.m, x, y, min_hp=4, tolerance=.44, max_retries=3,
                           combat=False, skills={"double", "dash"}, expected_scene=self.scene,
                           max_steps=15, search_limit=70)
        require(cmd != "DONE", "接近地标后仍未识别下一段")
        self.m["stage"] = "接近 " + str(x)
        return cmd

    def crossing(self, home):
        """Replan against the supplied geometry, including moving platforms."""
        x, y = self.pos
        if home:
            gate = self.report["dock"]
            require(gate, "未确认泅海号停靠纺络湾，不能向左跳水")
            if 39 <= x <= 50.65 and 2.65 < y - gate[1] < 4.4:
                return self.vessel(False)
            if 56.6 <= x <= 67.4 and 9 <= y <= 10.4:
                return self.move(round(gate[0] + 3.71, 2), round(gate[1] + 3.4, 2))
            if 73.1 <= x <= 82.5 and 13 <= y <= 14.2:
                return self.move(61.5, 9.61)
            if 92 <= x < 158 and 9 <= y <= 11.2:
                if x > 98:
                    return self.move(95.8, 10.55)
                return self.move(77.6, 13.57)
        else:
            if 39 <= x < 52 and 9.5 <= y <= 13.6:
                require(self.report["dock"], "未确认艇面或停靠关系")
                return self.move(61.5, 9.61)
            if 56.6 <= x <= 67.4 and 9 <= y <= 10.4:
                return self.move(77.6, 13.57)
            if 73.1 <= x <= 82.5 and 13 <= y <= 14.2:
                return self.move(95.8, 10.55)
        if 85.8 <= x <= 94 and 14 <= y <= 27:
            require(self.speed < .8, "升降台仍在移动，核对落点")
            return self.move(77.6, 13.57) if home else self.move(95.8, 10.55)
        raise ValueError("港口未知平台，先复核水面、船舱与升降台")

    def nearby_object(self, name, point):
        for pos, path, _, state in controls(self.near["active"]):
            if (path.rsplit("/", 1)[-1] == name and state not in STANDBY and state
                    and dist(pos, point) < 1.3):
                return True
        for line in self.s.get("shapes", "").splitlines():
            match = re.fullmatch(r"Hero Detector\* ([\d.,-]+) ([\d.,-]+) (.+)", line)
            if not match or name not in match[3].split("/"):
                continue
            left, bottom = xy(match[1])
            right, top = xy(match[2])
            if left <= self.x <= right and bottom - .55 < self.y < top + 1.55:
                return True
        return False

    def outro(self):
        npc = self.report["npc"]
        require(not self.autopause, "自动暂停后复核战后对白")
        require(94 < npc[0] < 153 and 8 < npc[1] < 17, "收尾 NPC 不在已知广场范围")
        if not self.control:
            require(self.previous in ("发起收尾", "继续收尾") and dist(npc, self.pos) <= 4,
                    "请核对自动剧情和对话截图")
            line = self.report["dialogue"]
            require(line in {"BAY_ASSAULT_OUTRO_1", "BAY_ASSAULT_OUTRO_2"},
                    "无法核准战后对话文字，检查截图")
            require(line not in self.m.setdefault("dialogues", []), "该句已确认，请先核对截图")
            self.m["dialogues"].append(line)
            return self.step("继续收尾", "70:z 1050:-", 2)
        if abs(self.x - npc[0]) > .75:
            return self.move(npc[0], 10.55 if npc[0] < 136 else 9.56)
        require(self.ground and self.speed < 1 and self.near["prompt"] is True
                and dist(self.pos, npc) < 3.8 and self.nearby_object(NPC, npc),
                "没有唯一的港战收尾提示")
        require(not any(self.nearby_object(name, npc) for name in CONFLICTS),
                "同坐标有其他首领交互物，核对截图")
        return self.step("发起收尾", "70:u 920:-", 1)

    def attack(self):
        rows = self.report["actors"]
        closest = min(rows, key=lambda r: dist(r["pos"], self.pos))
        dx, dy = closest["pos"][0] - self.x, closest["pos"][1] - self.y
        health = sum(r["hp"] for r in rows)
        group = sorted([r["wave"], r["name"]] for r in rows)
        same = self.m.get("group") == group and health >= self.m.get("hp", 0)
        stale = self.m.get("stale", 0) + 1 if same else 0
        self.m.update(group=group, hp=health, stale=stale)
        require(stale <= 6, "同一组敌人连续未掉血，复核实际攻击范围")
        require(self.hp >= 4 and 92.1 < self.x < 155 and 9 <= self.y < 27, "战斗边缘或低血，先复核")
        require(not self.near["prompt"] and not self.report["conflicts"],
                "可交互目标与战斗重叠，核对画面")
        tag = "港战第" + str(closest["wave"]) + "波"
        if not self.ground:
            return self.step(tag, "360:* 285:-:land", 28)
        side = "r" if dx > 0 else "l"
        if abs(dx) > 4.2:
            limit = max(95.4, min(151, closest["pos"][0] + (-2.8 if dx > 0 else 2.8)))
            require((limit - self.x) * dx > 0, "敌人已离开可追击地面")
            # Avoid long automated pursuit. Only cross space on a verified floor.
            platform = nav.Field.snapshot(self.s["map"]).snap(self.x, self.y, .25, .38)
            require(platform, "阵地脚下无可核对支撑")
            edge = platform.limit(limit)
            if abs(edge - self.x) < .6:
                require(134 < self.x < 138 and dx < 0, "追击受平台边界阻挡")
                return self.step(tag, "186:lj 180:*l 560:-:land", 28)
            condition = "x>" if dx > 0 else "x<"
            return self.step(tag, f"380:*{side}:{condition}{edge:.2f} 240:* 80:-", 28)
        if dy > 3.2 and abs(dx) <= 3.25:
            return self.step(tag, "280:*uj 225:*u 510:-:land", 28)
        if dy > 1.25 and abs(dx) < 3.5:
            return self.step(tag, "530:*u 105:-", 28)
        turn = f"55:{side} 50:- " if 94.1 <= self.x <= 152 else ""
        return self.step(tag, turn + "610:* 90:-", 28)

    def post(self):
        self.m["clean"] = self.m.get("clean", 0) + 1
        if self.m["clean"] < 2:
            return self.wait("复核港口结算", 3)
        if self.goal == "assault":
            return "DONE"
        if self.in_chair:
            if self.goal == "town_rest":
                require(self.hp == self.mx, "港口椅子尚未恢复生命")
                return "DONE"
            return self.step("离开港口长椅", "370:l 700:-:control", 1)
        if self.goal in {"sub", "sub_rest"}:
            return self.crossing(True)
        if self.x < 92:
            return self.crossing(False)
        tag, point = {"greeter": ("Hermit Man", (113.18, 10.63)),
                      "wishwall": ("Quest_Board Bay Variant", (122.36, 12.63)),
                      "town_rest": ("RestBench", (103.22, 9.8))}[self.goal]
        if abs(point[0] - self.x) > .65:
            return self.move(point[0], 10.55)
        require(abs(self.y - 10.55) < .55 and self.speed < 1 and self.near["prompt"] is True
                and self.nearby_object(tag, point), "未确认对应的交互提示 " + tag)
        if self.goal == "town_rest":
            return self.step("坐港口长椅", "80:u 2280:-", 1)
        # These two goals end at the correct prompt. Neither chooses a wish.
        return "DONE"

    def next(self):
        p = self.p
        if self.scene == SUB:
            if p[DEFEATED] and not p[ACTIVE] and self.goal in {"sub", "sub_rest"}:
                require(p["BaySubEnteredFromScene"] == TOWN, "艇内重生点与港口停靠处不同")
                return self.vessel(False)
            require(not p[ACTIVE], "港战仍在收尾，核对现场")
            require(not (p[DEFEATED] and self.goal == "assault"), "艇内不能代替港口结算观测")
            return self.vessel(True)
        self.report = assess(self.s)
        phase = self.report["phase"]
        self.m["phase"] = phase
        if phase != "clear":
            self.m["clean"] = 0
        self.in_chair = (self.scene == TOWN and not self.control and not self.ground and self.speed < .8
                         and abs(self.x - 103.22) < .35 and 9.6 < self.y < 11.6 and self.hp == self.mx
                         and p.get("respawnScene") == self.room["player"].get("respawnScene") == TOWN
                         and p.get("respawnMarkerName") == "RestBench"
                         and self.nearby_object("RestBench", (103.22, 9.8)))
        if phase == "settling":
            return self.wait("等待袭击层与对话结束")
        if phase == "ambiguous":
            raise ValueError("多个战后对象或敌人同时存在，核对截图")
        if phase == "outro":
            return self.outro()
        if not self.control and not self.in_chair:
            self.m["clean"] = 0
            return self.wait("等待港口回控", 4)
        if phase == "clear":
            require(self.in_chair or (self.control and self.ground and not self.autopause),
                    "需在港口站稳后复核结算")
            return self.post()
        if self.hp < self.mx - 2 and self.silk >= 9 and self.ground and self.control and not self.near["prompt"]:
            safe = (not self.report["actors"] and not self.report["unknown"]
                    and all(r["risk"] <= 0 or dist(self.pos, xy(r["xy"])) >= 8 for r in self.near["samples"]))
            if safe and phase in ("approach", "waiting"):
                return self.step("空档缚丝", "1450:b 790:-", 3)
        if self.x < 92 or (self.x < 94 and 14 < self.y < 27):
            return self.crossing(False)
        require(92 <= self.x < 158 and 9 <= self.y <= 27, "未在港口广场")
        if self.report["actors"]:
            return self.attack()
        if phase == "unmatched":
            return self.wait("等待敌人与波次同步", 3)
        if self.x < 107.8 and not self.report["ending"] and not self.m.get("group"):
            return self.move(108.5, 10.55)
        if self.x < 117.4 and not self.report["ending"] and not self.m.get("group"):
            return self.move(118, 10.55)
        if self.x > 139 and phase == "approach":
            return self.move(130.5, 10.55)
        return self.wait("等待下一波或港战收尾 NPC", 8)
