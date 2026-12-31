"""Visit planning for Bay Smeebug. Pure decisions, with an optional Atlas guide.

No controller imports. Each call consumes a supplied observation and may return
one bounded proposal. The caller owns the per-journey memory.
"""
from math import dist, hypot
import re

from Atlas.Pilot import navigator as nav
if __package__:
    from . import assault, fort06, fort_return, pirates, seafarer, voyage
else:
    import assault, fort06, fort_return, pirates, seafarer, voyage


OBSERVE = ("room near scan map bag journal read=BaySub,HeroCorpseMoneyPool,Seafarer,Fort08,"
           "Bay_Fort_06_shortcut_progress,hasSuperJump,DiscoveredLocation_,Smeebug,"
           "TownAssault,respawn,Pirate,Lodestone,Armada,Galleon,Kelp,Boatbug")
HALL, SUB, TOWN = seafarer.HALL, voyage.SUB, pirates.TOWN
DEPTHS, ARMADA = pirates.DEPTHS, pirates.ARMADA
CREW, TAKEN = pirates.CREW, pirates.TAKEN
GOALS = {"next", "migo", "armada"}
FINISH = {"unlock", "rest", "sail"}
DESTINATIONS = {"migo": ("KelpCaves", pirates.C1), "armada": ("Armada", pirates.FLEET)}
DIALOGUE_FLAGS = ("smeebug_met", "smeebugTaskConvo", "smeebugSeafarerConvo", "smeebugCaptainConvo",
                  "smeebugOfferedQuest", "smeebugSentQuest", "smeebugRequestedLodestone", "smeebugGullLeft")
NAMES = {"Alive": "Bay Smeebug", "Working": "Bay Smeebug (Working)"}
INITIAL = "Bay Smeebug Scene/"
ACTOR = re.compile(r"Bay Pirate (?:Hookshot|Cannon|Hook Fly Variant|Bomber|Crab)(?: \(\d+\))?(?:\(Clone\))?")
WAVE = re.compile(r"(?:^|/)Battle Scene/Wave (\d+)/([^/]+)$")
CHOICE = re.compile(r"choice|yes.?no|select|offer|confirm|accept|cancel|menu|hand.?over", re.I)
SPEAKING = re.compile(r"BAY_SMEEBUG(?:_\w+)?|.*(?:Dialogue|Convo|Talk|Speak|Line \d+).*", re.I)
STANDBY = assault.STANDBY | {"Ready", "Sleep", "Hidden"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def progress(s):
    """No room navigation. Distinguish holding, having collected and unlocking."""
    p = s["progress"]
    required = (pirates.SUB_OK, pirates.CREST, pirates.ASSAULT, assault.ACTIVE, DEPTHS, CREW, TAKEN, ARMADA)
    require(all(type(p.get(k)) is bool for k in required), "缺少泅海号、港战、海渊、磁石或舰队标记")
    require(all(type(p[k]) is bool for k in DIALOGUE_FLAGS if k in p), "米戈对话标记类型错误")
    items = s["bag"]["items"]
    require(isinstance(items, list), "未取得背包明细")
    stone = [item["n"] for item in items if item["name"] == pirates.STONE]
    require(len(stone) <= 1 and all(type(n) is int and n >= 0 for n in stone), "磁石数量无效")
    held = bool(stone and stone[0] > 0)
    taken = p[TAKEN] or held
    require(not p[pirates.ASSAULT] or p[pirates.SUB_OK] and p[pirates.CREST], "港战前置与结算矛盾")
    require(not p[DEPTHS] or p[pirates.ASSAULT], "海渊航点与港战标记矛盾")
    require(not p[CREW] or p[DEPTHS], "海渊战与航点矛盾")
    require(not (taken or p[ARMADA]) or p[CREW], "磁石或舰队航点与海渊战矛盾")
    journal = pirates._journal(s.get("journal"))
    if journal is not None:
        require((pirates.DREAD not in journal) == p[CREW], "海渊战字段与完整猎人日志矛盾")
    if not p[pirates.SUB_OK] or not p[pirates.CREST]:
        phase = "prerequisites"
    elif not p[pirates.ASSAULT] or p[assault.ACTIVE]:
        phase = "port"
    elif p[ARMADA]:
        phase = "unlocked"
    elif not p[DEPTHS]:
        phase = "request"
    elif taken:
        phase = "deliver"
    elif p[CREW]:
        phase = "pickup"
    else:
        phase = "depths"
    return dict(phase=phase, held=held, collected=p[TAKEN], depths=p[DEPTHS], armada=p[ARMADA],
                visit=phase in {"request", "deliver"},
                dialogue={k: p[k] for k in DIALOGUE_FLAGS if k in p})


def advice(s):
    """Return visit order plus the existing pirates.next_step offline itinerary."""
    try:
        result = progress(s)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        return dict(phase="review", hint=str(exc))
    hints = {
        "prerequisites": "先取得泅海号并完成远航者记忆。初见或任务对白不算开图。",
        "port": "先完成纺络湾袭击与收尾。尚不需要为米戈重登堡垒。",
        "request": "已过港战，可直接回堡垒 12。核对活跃的米戈，交谈到海渊航点出现。",
        "depths": "海渊已开放，不用再找米戈。先去海渊击败恐怖之爪。",
        "pickup": "先到 Bay_Cave_11 复核磁石掉落或返场拾取点 (170.37,51.79)，暂不返堡。",
        "deliver": "回堡垒 12 核对磁石，留在同房处理来袭者及后续对白，等舰队航点。",
        "unlocked": "舰队航点已开放，先核对是否仍在战斗或对白中，不以物品栏缺石要求重取。",
    }
    result.update(hint=hints[result["phase"]], pirates=pirates.next_step(s))
    return result


def hall(s):
    """Read dynamic NPC, battle gates and the individual active controllers."""
    require(s["room"]["scene"] == HALL and s["map"]["room"] == HALL, "内厅与地图不一致")
    forms, lines, enemies, staged, uncertain = set(), [], [], [], []
    gate = False
    live = [(f["name"], nav.xy(f["xy"]), f["hp"]) for f in s["room"]["foes"]
            if f["live"] is True and f["hp"] > 0 and f["name"].startswith("Bay Pirate ")
            and not f["name"].startswith("Bay Pirate Cannonball")]
    remaining = set(range(len(live)))
    controls = list(assault.controls(s["fsms"].splitlines()))
    require(controls, "缺少内厅状态机观测")
    for pos, path, machine, state in controls:
        if path == "Bay Smeebug Scene" and machine == "State Control":
            forms.add(state)
        if machine == "Dialogue" and state:
            for form, name in NAMES.items():
                if path == INITIAL + form + "/" + name:
                    lines.append(dict(name=name, form=form, pos=pos, text=state))
        if "Battle Scene/Gates/" in path and machine == "BG Control" and "Close" in state:
            gate = True
        matched = WAVE.search(path)
        if not matched or machine != "Control" or not ACTOR.fullmatch(matched[2]):
            continue
        name = matched[2]
        matches = [(dist(pos, live[i][1]), i) for i in remaining
                   if live[i][0] == name and dist(pos, live[i][1]) <= 1.25]
        if not matches:
            if state not in STANDBY and not assault.ENDING.search(state):
                uncertain.append(name)
            continue
        _, index = min(matches)
        remaining.remove(index)
        actor = dict(wave=int(matched[1]), name=name, pos=pos, hp=live[index][2], action=state)
        if not state or state in STANDBY or assault.ENDING.search(state):
            staged.append(actor)
        else:
            enemies.append(actor)
    uncertain.extend(live[i][0] for i in sorted(remaining))
    for row in s["map"]["rows"]:
        if (not row["trigger"] and row["layer"] in {"Terrain", "Soft Terrain", "Hero Only"}
                and row["name"].startswith("Battle Gate Bay")):
            gate = True
    require(len(forms) <= 1 and len(lines) <= 1, "发现多个米戈形态，等待场景切换")
    npc = lines[0] if lines else None
    form = next(iter(forms), npc["form"] if npc else None)
    require(not npc or npc["form"] == form, "米戈形态与对白不符")
    if npc:
        x, y = npc["pos"]
        require(39 < x < 58.8 and 53 < y < 57, "米戈坐标超出内厅中层")
        # Use the live detector, never assume either static NPC point is current.
        ranges = []
        for row in s["map"]["rows"]:
            if row["name"] != npc["name"] or row["layer"] != "Hero Detector" or not row["trigger"]:
                continue
            left, bottom, right, top = row["bounds"]
            if left <= x <= right and 40 < left < right < 60 and 51 < bottom < top < 57:
                ranges.append((left, right))
        require(len(ranges) <= 1, "多个米戈交互区重叠")
        npc["range"] = ranges[0] if ranges else None
        npc["target"] = round((sum(ranges[0]) / 2) if ranges else x, 2)
    return dict(form=form, npc=npc, enemies=enemies, staged=staged, unknown=uncertain, gate=gate)


def plan(s, memory):
    """One finite segment. No journey is repeated after a stop or a goal change."""
    try:
        meta = memory.setdefault("migo", {})
        if "stop" in meta:
            return "STOP " + meta["stop"]
        result = _Journey(s, memory, meta).next()
        if result.startswith("STOP "):
            meta["stop"] = result[5:]
        return result
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "米戈路线参数或观测不完整"
        if isinstance(memory, dict) and isinstance(memory.get("migo"), dict):
            memory["migo"]["stop"] = reason
        return "STOP " + reason


class _Journey:
    def __init__(self, s, options, m):
        self.s, self.m, self.p = s, m, s["progress"]
        self.room, self.near, q = s["room"], s["near"], s["state"]
        self.scene, self.raw, self.flags = q["scene"], q["state"], q["flags"]
        self.status = progress(s)
        goal, self.finish = options.get("goal", "next"), options.get("finish", "unlock")
        require(goal in GOALS and self.finish in FINISH, "未知米戈目标或结束方式")
        route = [goal, self.finish]
        require(m.setdefault("route", route) == route, "切换目标时需使用新记录")
        default = "armada" if self.p[CREW] else "migo"
        self.target = m.setdefault("target", default if goal == "next" else goal)
        self.marker = seafarer.MIGO[self.target]
        require(self.scene == self.room["scene"] == self.near["scene"] == s["map"]["room"]
                and self.raw.startswith(self.scene + " "), "房间观测不一致")
        require(q["connected"] is True and not q["key"] and q["current"] == "" and q["remaining"] == 0,
                "控制器离线或仍有输入")
        require(type(q["frame"]) is int and q["frame"] > m.get("frame", -1), "需要新的观测帧")
        self.auto = (q["autoPaused"] is True and self.raw.startswith(self.scene + " PAUSED/pause ")
                     and self.raw.endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
        require(self.auto or (q["autoPaused"] is False and self.raw.startswith(self.scene + " PLAYING ")
                              and "/pause" not in self.raw), "手动暂停、菜单或转场")
        require(not seafarer.MENU.search(self.raw) and not re.search(r"\b(dead|trans|hazard)\b", self.raw)
                and not re.search(r"manual menu|safety|disconnect|wrong room|route stopped|timeout|error",
                                  s.get("last", ""), re.I), "手动菜单、危险或上段被中断")
        require(self.room["movement"] == "native" and self.room["player"]["mode"] == "Off"
                and self.p["HeroCorpseMoneyPool"] == 0, "请核对普通模式、原生移动与丝茧")
        self.x, self.y = self.pos = nav.xy(q["xy"])
        self.speed = hypot(*nav.xy(q["velocity"]))
        self.hp = int(re.search(r" hp(\d+)/\d+ silk\d+\b", self.raw)[1])
        require(self.hp >= 3 and not set("!HB") & set(self.flags)
                and dist(self.pos, nav.xy(self.near["here"])) <= 1.35, "生命、受击或位置异常")
        self.ground, self.lock = "G" in self.flags, not self.auto and " lock " in self.raw
        require(self.auto or self.lock or " ok " in self.raw, "角色操控状态未知")
        require(self.status["phase"] != "prerequisites", "先取得泅海号并完成远航者记忆")
        for marker in (pirates.ASSAULT, DEPTHS, ARMADA):
            require(not m.get(marker) or self.p[marker], "已确认的进度标记回退 " + marker)
            m[marker] = self.p[marker]
        m["frame"] = q["frame"]
        m["steps"] = m.get("steps", 0) + 1
        require(m["steps"] <= 450, "单次访问预算用尽")
        self.last = m.get("stage")

    def step(self, tag, cmd, cap=4):
        counts = self.m.setdefault("counts", {})
        require(counts.get(tag, 0) < cap, "重复上限 " + tag)
        counts[tag] = counts.get(tag, 0) + 1
        self.m["stage"] = tag
        return f"here={HALL} normal trace {nav.check(self.x, self.y, self.hp, self.ground)} {cmd}"

    def wait(self, tag, cap=6):
        return self.step(tag, "520:-", cap)

    def delegate(self, tag, module, **settings):
        self.m["stage"] = tag
        return module.plan(self.s, self.m.setdefault(tag, settings))

    def next(self):
        p, scene, m = self.p, self.scene, self.m
        require(scene in {TOWN, pirates.RAID, SUB, pirates.C1, pirates.FLEET, pirates.F2}
                or scene in fort_return.ROOMS, "当前房间需查船长路线，不能直接续接米戈")
        ready = p[self.marker]
        # Resolve the voyage before any room-specific branch (including F12).
        # A direct start in the hall has no pending journey and remains valid.
        if "sail_fort" in m and not m.get("arrived_fort"):
            require(not ready and scene in (SUB, pirates.C1, pirates.F1),
                    "未复核堡垒停靠，暂不跨房接续")
            answer = self.delegate("sail_fort", voyage, goal="sail", target="PirateCove")
            if answer != "DONE":
                return answer
            require(scene == pirates.F1, "未复核堡垒艇首落点")
            m["arrived_fort"] = True
        if self.target == "armada" and not ready:
            require(p[DEPTHS], "先取得海渊航点，不提前往返交石")
            require(p[CREW], "尚未确认恐怖之爪战斗结算")
            require(self.status["held"] or self.status["collected"] or
                    (scene == HALL and m.get("offered_stone")),
                    "缺少磁石领取证据，先查看 Bay_Cave_11 返场拾取点")
        if self.target == "migo" and ready and self.finish == "sail":
            require(not p[CREW] and not p[ARMADA], "海渊战已结算，先检查磁石或舰队航点，勿重走海渊")
        if (self.target == "migo" and self.finish == "rest" and scene == HALL
                and self.status["phase"] == "deliver"):
            raise ValueError("已带磁石回到内厅，先用 armada 完成交付，再回艇")
        if self.status["phase"] == "port" and scene not in (TOWN, pirates.RAID, SUB):
            require(not p[assault.ACTIVE], "未在港口却仍有袭击信号，先复核剧情")
            return self.delegate("before_port", fort_return, goal="sub")
        in_port = scene in (TOWN, pirates.RAID)
        port_return = not m.get("port_done") and "port" in m and scene == SUB
        if in_port and ready and self.finish == "unlock":
            return self.delegate("check_port", assault, goal="assault")
        if (self.status["phase"] == "port" or port_return or
                (in_port and (not ready or self.finish != "unlock"))):
            answer = self.delegate("port", assault, goal="sub_rest")
            if answer != "DONE":
                return answer
            require(scene == SUB and p[pirates.ASSAULT] and not p[assault.ACTIVE],
                    "港战和回艇尚未同时确认")
            m["port_done"] = True
        if scene == HALL:
            if m.get("to_hall") and not m.get("entered"):
                answer = fort06.through(self.s, m["to_hall"])
                if answer != "DONE":
                    return answer
                m["entered"] = True
            return self.hall_visit()
        if ready:
            return self.finish_visit()
        if scene == SUB or (scene == pirates.C1 and self.target == "armada"):
            return self.delegate("sail_fort", voyage, goal="sail", target="PirateCove")
        if scene in (pirates.F1, pirates.F2, pirates.F6):
            shortcut = p.get("Bay_Fort_06_shortcut_progress")
            mode = "06" if scene == pirates.F1 and type(shortcut) in (int, float) and shortcut == 1 else "02"
            m["stage"] = "进堡"
            return fort06.through(self.s, m.setdefault("to_hall", {"fort01_goal": mode}))
        if scene in fort_return.ROOMS:
            return self.delegate("via_shrine", fort_return, goal="hall")
        raise ValueError("未在返堡路线，先核对停靠港与任务阶段")

    def finish_visit(self):
        require(self.p[self.marker] and not self.p[assault.ACTIVE], "航点或港战结算尚未确认")
        if self.finish == "unlock":
            return "DONE"
        destination, landing = DESTINATIONS[self.target]
        if self.scene in fort_return.ROOMS and self.scene != SUB:
            return self.delegate("to_sub", fort_return, goal="sub")
        if self.finish == "rest":
            require(self.scene == SUB, "请先回艇，尚不能核准艇内座位")
            return self.delegate("rest", voyage, goal="rest")
        require(self.scene in (SUB, landing), "目标航点已开，但当前位置不是驾驶舱或目标港")
        if self.target == "armada":
            require(self.p.get(pirates.ENGINE) is False, "引擎剧情已变化或缺少状态，不重走舰队")
        return self.delegate("depart", voyage, goal="sail", target=destination)

    def hall_visit(self):
        p, m = self.p, self.m
        require(self.hp >= 4 and "S" not in self.flags, "米戈内厅需要安全站位和至少四格生命")
        evidence = hall(self.s)
        npc = evidence["npc"]
        m["form"] = evidence["form"]
        if evidence["enemies"] or evidence["gate"] or evidence["staged"] or evidence["unknown"]:
            # The stone can disappear before the post-battle conversation.
            # Staged enemies already have health and must not be chased.
            m["stable"] = 0
            if evidence["enemies"]:
                m["fought"] = True
                m.pop("pending", None)
                return self.defend(evidence["enemies"])
            if not (self.lock and m.get("pending") and npc):
                return self.wait("核对内厅战斗门与来袭者", 8)
        if self.lock and m.get("pending"):
            m["stable"] = 0
            return self.dialogue(npc)
        if p[self.marker]:
            if self.lock or not self.ground or self.auto or self.speed > 1:
                m["stable"] = 0
                return self.wait("开图后等内厅回控")
            # Never require a second visit because an auxiliary conversation
            # flag is false. The actual discovered destination is decisive.
            m.pop("pending", None)
            if not m.get("released"):
                m["stable"] = m.get("stable", 0) + 1
                if m["stable"] < 3:
                    return self.wait("复核航点与战斗收尾", 8)
                m["released"] = True
            return self.finish_visit()
        require(evidence["form"] != "Dead", "米戈场景显示 Dead，核对剧情与实际航点，不继续按对话")
        if self.y < 52 or self.y > 66:
            if self.y > 68.5:
                return self.delegate("from_upper", fort_return, goal=self.target)
            # Keep seafarer's bench, clear-column and native ascent checks.
            return self.delegate("climb", seafarer, goal=self.target)
        if self.lock or not self.ground:
            return self.wait("等待米戈层恢复控制")
        require(not self.auto and 20.3 <= self.x < 59 and 53.6 < self.y < 55.4, "偏离米戈层")
        if m.get("pending"):
            old = m.pop("pending")
            now = self.signature()
            unchanged = old["before"] == now
            m["no_change"] = m.get("no_change", 0) + 1 if unchanged else 0
            require(m["no_change"] < 2, "两轮对白没有新证据，核对任务与对话选项")
            return self.wait("对话后复核航点和来袭者", 5)
        if not npc or npc["text"] in STANDBY - {"Ready"}:
            return self.wait("等待米戈现身", 5)
        if m.get("fought") and not m.get("quiet"):
            m["quiet"] = True
            return self.wait("战后等待米戈提示", 4)
        return self.approach(npc)

    def signature(self):
        p = self.p
        return [self.status["held"], p[TAKEN], p[DEPTHS], p[ARMADA], self.m.get("form"),
                *[p.get(key) for key in DIALOGUE_FLAGS]]

    def in_reach(self, npc):
        name, point, bounds = npc["name"], npc["pos"], npc["range"]
        close = [(pos, text) for pos, path, fsm, text in assault.controls(self.near["active"])
                 if path.rsplit("/", 1)[-1] == name and fsm == "Dialogue"]
        usable = (bounds[0] + .18 < self.x < bounds[1] - .18 if bounds
                  else abs(self.x - point[0]) < 3.9)
        return (usable and dist(self.pos, point) < 4.4 and len(close) == 1
                and dist(close[0][0], point) < .8 and close[0][1] == npc["text"])

    def approach(self, npc):
        if self.in_reach(npc) and self.near["prompt"] is True and self.speed < 1:
            require(not any(r["risk"] > 0 and dist(self.pos, nav.xy(r["xy"])) < 5
                            for r in self.near["samples"]), "米戈附近出现伤害物")
            self.m["pending"] = {"name": npc["name"], "pos": list(npc["pos"]),
                                 "before": self.signature(), "confirm": 0}
            if self.target == "armada":
                self.m["offered_stone"] = True
            return self.step("与米戈交谈", seafarer.UP, 5)
        if abs(self.x - npc["target"]) < .42:
            return self.wait("等待米戈专属提示", 4)
        goal = npc["target"]
        platform = nav.Field.snapshot(self.s["map"]).snap(self.x, self.y, .28, .4)
        require(platform and platform.left <= goal <= platform.right, "米戈与角色不在已核实的同一台面")
        return self.step("靠近米戈", f"4250:~{goal}:danger 250:-", 5)

    def dialogue(self, npc):
        pending = self.m["pending"]
        require(not self.auto and npc and npc["name"] == pending["name"]
                and self.in_reach(npc) and dist(npc["pos"], pending["pos"]) < 1.25
                and 39 < self.x < 58.8 and 53 < self.y < 57, "未确认本次米戈对白仍在继续")
        state = npc["text"]
        require(not CHOICE.search(state) and not CHOICE.search(self.raw),
                "米戈可能在等待选择，核对截图，禁止盲按确认")
        if state in {"Idle", "Ready", "Meet Ready", "End", "Finished"}:
            return self.wait("等待对白动画", 4)
        require(SPEAKING.fullmatch(state), "未知米戈对白状态，核对截图")
        pending["confirm"] += 1
        require(pending["confirm"] <= 16, "单次对白未结束，核对截图")
        return self.step("推进已识别米戈对白", seafarer.OK, 36)

    def defend(self, enemies):
        require(29.5 < self.x < 59 and 53 < self.y < 65.2, "内厅战斗区外发现来袭者，复核战斗门")
        if self.lock:
            return self.wait("等待米戈战斗回控", 5)
        require(not self.near["prompt"], "米戈提示与来袭者重叠，先复核画面")
        self.m["quiet"] = False
        foe = min(enemies, key=lambda r: dist(self.pos, r["pos"]))
        wave = foe["wave"]
        dx, dy = foe["pos"][0] - self.x, foe["pos"][1] - self.y
        group = sorted([r["wave"], r["name"]] for r in enemies)
        hp = sum(r["hp"] for r in enemies)
        stuck = group == self.m.get("group") and hp >= self.m.get("enemy_hp", 0)
        misses = self.m.get("misses", 0) + 1 if stuck else 0
        require(misses < 7, "来袭者连续未掉血，核对敌人与纹章")
        self.m.update(group=group, enemy_hp=hp, misses=misses)
        tag = f"米戈战斗第{wave}波"
        if not self.ground:
            return self.step(tag, "280:* 380:-:land", 30)
        if abs(dx) > 4.3:
            side = "l:x<31.3" if dx < 0 else "r:x>56.8"
            return self.step(tag, f"345:*{side} 250:* 96:-", 30)
        if dy > 2.6:
            return self.step(tag, "260:*uj 190:*u 510:-:land", 30)
        turn = "58:l " if dx < 0 else "58:r "
        return self.step(tag, turn + "565:* 110:-", 30)
