"""Pure, one-segment submersible planner. No file, game, or controller access.

Pass a fresh snapshot and the same private dictionary on each call. An unreadable
chart terminates the run; there is no row-index, timed or progress-based submit.
"""
from dataclasses import dataclass
from math import dist, hypot, isfinite
import re


SUB = "Bay_Submersible"
FORT = "Bay_Fort_01"
LAB = "Bay_Island_Basement_03"
OBSERVE = ("room near scan map read=BaySub,DiscoveredLocation_,HeroCorpseMoneyPool,"
           "respawn,destroyedBayGalleonEngine")
GOALS = {"aboard", "rest", "helm", "exit", "sail"}


@dataclass(frozen=True)
class Port:
    key: str
    scene: str
    title: str
    hatches: tuple
    flag: str = ""
    observed_id: int | None = None


# Atlas keys are not screen order. Only three location IDs are calibrated.
PORTS = (
    Port("Bay", "Bay_01", "纺络湾", ((44.76, 8.24),)),
    Port("Twins", "Bay_Island_Twins", "双子岛", ((137.44, 6.74),)),
    Port("Tavern", "Bay_Island_Tavern", "咸壳酒馆", ((241.95, 6.74),)),
    Port("Clam", "Bay_Island_Clam", "蛤咬湾", ((283.386, 6.74),)),
    Port("Long", "Bay_Island_Test", "尖滩礁", ((244.411, 6.74),), "Reef", 5),
    Port("PirateCove", FORT, "劫掠者堡垒", ((329.082, 6.74),), "Fort", 6),
    Port("BlueIsland", "Bay_Island", "加莫加", ((197.386, 6.74),), "Blue"),
    Port("BlueIslandBasement", LAB, "加莫加地下", ((39.21, 13.377),), "", 8),
    Port("Mansion", "Bay_Mansion", "盐沫庄园", ((304.386, 6.74),), "Mansion"),
    Port("KelpCaves", "Bay_Cave_01", "溺亡海渊", ((17.005, 29.931),), "DeepCave"),
    Port("Armada", "Bay_Armada", "孵育崖舰队", ((58.386, 6.74),), "Armada"),
    Port("Pillars", "Bay_Island_Pillars", "大石柱群", ((88.09, 7.34),), "Pillars"),
    Port("TreasureIsland", "Bay_Treasure_Island", "孵育崖岛上",
         ((213.6, 6.03), (265.28, 54.64)), "Armada"),
)
BY_SCENE = {p.scene: p for p in PORTS}
BY_ID = {p.observed_id: p for p in PORTS if p.observed_id is not None}
TARGETS = {k: p for p in PORTS for k in (p.scene, p.key)}
# A physical hatch on the raft does not establish a selectable destination.
RAFT = Port("", "Bay_Raft", "捕捞者木筏", ((315.42, 6.74),))
ORIGINS = {**BY_SCENE, RAFT.scene: RAFT}
# These four human descriptions do not distinguish the actual scene on a chart.
TITLES = {p.title: p for p in PORTS if p.key not in {
    "BlueIsland", "BlueIslandBasement", "Armada", "TreasureIsland"}}
DEFAULT_WAIT = {"board": 3000, "rest": 1690, "exit": 4500}


def _xy(text):
    x, y = map(float, text.split(","))
    if not isfinite(x) or not isfinite(y):
        raise ValueError("non-finite coordinates")
    return x, y


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def calibrate(kind, rows):
    """Measure a *successful* Fort trace supplied as DictReader rows.

    Returns an observed delay and a bounded wait, never actions or coordinates.
    A simulation or another scene cannot be recognised just by CSV structure.
    Supply only the requested, independently identified input trace.
    """
    _require(kind in DEFAULT_WAIT, "未知校准类型")
    data = []
    for row in rows:
        t = int(row["ms"])
        x, y = _xy(f'{row["x"]},{row["y"]}')
        flags, key, hp = row["flags"], row["key"], int(row["hp"])
        _require(not data or data[-1][0] < t, "采样时间未递增")
        _require(hp > 0 and not set("!H") & set(flags), "样本含受伤复位")
        data.append((t, x, y, flags, key, hp))
    _require(len(data) >= 3 and -100 <= data[0][0] <= 100, "轨迹缺少起点")
    _require(all(a[-1] <= b[-1] for a, b in zip(data, data[1:])), "样本含掉血")

    def first(condition, after=-101):
        for t, x, y, flags, key, hp in data:
            if t > after and condition(x, y, flags, key, hp):
                return t
        raise ValueError("缺少预期操作或落点")

    start, x, y, flags, key, hp = data[0]
    if kind == "board":
        _require(315 <= x <= 320 and 4 < y < 6.3 and "S" in flags and key == "rj", "缺少堡垒水面起跳")
        deck = first(lambda x, y, f, k, h: 323 < x < 330 and 9 < y < 12 and "G" in f)
        hatch = first(lambda x, y, f, k, h: abs(x - 329.1) < .65 and y < 8, deck)
        end = first(lambda x, y, f, k, h: abs(x - 22) < .4 and 8 <= y <= 18, hatch)
    elif kind == "rest":
        _require(abs(x - 22) < .5 and abs(y - 8.43) < .35 and "G" in flags, "缺少艇内起点")
        start = first(lambda x, y, f, k, h: abs(x - 24) < .35 and k == "u")
        end = first(lambda x, y, f, k, h: abs(x - 23.94) < .12 and abs(y - 8.73) < .1
                    and "F" in f and h > hp, start)
    else:
        _require(abs(x - 23.94) < .2 and abs(y - 8.73) < .2 and key == "l", "缺少长椅离座记录")
        start = first(lambda x, y, f, k, h: abs(x - 22) < .4 and k == "j")
        top = first(lambda x, y, f, k, h: abs(x - 22) < .4 and y > 13.5, start)
        end = first(lambda x, y, f, k, h: abs(x - 332.8) < .75 and 9 < y < 12 and "G" in f, top)
    delay = end - start
    _require(0 < delay <= 7500, "校准时间不可信")
    return {"segment": kind, "elapsed_ms": delay, "wait_ms": max(DEFAULT_WAIT[kind], delay + 500)}


def _selected(text):
    # State() ends with the currently selected GameObject path. Never search
    # arbitrary FSM/shape names, a progress value or a highlighted row number.
    match = re.search(r"\block g[<>] ([^\r\n]+)$", text)
    if not match or not text.startswith(SUB + " PLAYING "):
        return None
    path = match[1].strip().split("/")
    if not any(part in {"BaySubTravel", "BaySubTravelLocations", "Submersible Travel"}
               for part in path[:-1]):
        return None
    return TARGETS.get(path[-1]) or TITLES.get(path[-1])


def selection(s):
    """Only accept three agreeing selected-object texts, never a stale single read."""
    try:
        rows = (s["state"]["state"], s["room"]["state"], s["near"]["status"])
        names = [_selected(text) for text in rows]
        return names[0] if names[0] and names.count(names[0]) == 3 else None
    except (AttributeError, KeyError, TypeError):
        return None


class _Trip:
    def __init__(self, s, m):
        self.s = s
        self.goal = m.get("goal", "sail")
        self.target = TARGETS.get(m.get("target"))
        _require(self.goal in GOALS, "未知航行目标")
        if self.goal in {"sail", "exit"}:
            _require(self.target, "需指定唯一港口代号或场景名，木筏未列入潜艇站表")
        self.wait = DEFAULT_WAIT.copy()
        for measurement in m.get("calibration", ()):
            tag, ms = measurement["segment"], measurement["wait_ms"]
            _require(type(ms) is int and DEFAULT_WAIT[tag] <= ms <= 8000, "校准等待值越界")
            self.wait[tag] = ms
        self.q, self.room, self.near, self.p = s["state"], s["room"], s["near"], s["progress"]
        q, room = self.q, self.room
        self.scene, self.raw, self.frame = q["scene"], q["state"], q["frame"]
        if self.scene == "Bay_01_boss":
            raise ValueError("纺络湾袭击已接管，复核事件")
        _require((self.scene in ORIGINS or self.scene == SUB)
                 and self.scene == room["scene"] == self.near["scene"] == s["map"]["room"]
                 and self.raw.startswith(self.scene + " "), "航行范围或房间观测不符")
        _require(q["connected"] is True and q["key"] == q["current"] == "" and q["remaining"] == 0,
                 "控制器离线或上次操作未结束")
        _require(not re.search(r"manual menu|wrong room|safety|disconnect|route stopped|timeout|error",
                               s.get("last", ""), re.I), "控制已中断，请复核现场")
        auto = (q["autoPaused"] is True and self.raw.startswith(self.scene + " PAUSED/pause ")
                and self.raw.endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
        _require(auto or (q["autoPaused"] is False and self.raw.startswith(self.scene + " PLAYING ")
                          and "/pause" not in self.raw), "手动暂停、过场或尚未回控")
        _require(not re.search(r"Options|Remap|Quit|ClearSave|Delete|ExitTo|SaveProfile|MainMenu|Inventory|"
                               r"\b(dead|hazard|trans)\b", self.raw, re.I), "菜单、复位或转场")
        self.x, self.y = _xy(q["xy"])
        _require(dist((self.x, self.y), _xy(self.near["here"])) <= 1.25, "位置观测过期")
        self.speed = hypot(*_xy(q["velocity"]))
        self.flags = q["flags"]
        self.ground, self.control = "G" in self.flags, " ok " in self.raw
        self.swim = "S" in self.flags and " swim" in self.raw
        self.hp, self.mx = map(int, re.search(r"\bhp(\d+)/(\d+)\b", self.raw).groups())
        self.player = room["player"]
        _require(room["movement"] == "native" and self.player["mode"] == "Off",
                 "仅覆盖普通模式原生移动")
        _require(self.p["UnlockedBaySubmersible"] is True and self.p["HeroCorpseMoneyPool"] == 0
                 and 3 <= self.hp <= self.mx and not set("!HB") & set(self.flags),
                 "先核对泅海号、生命值和丝茧")
        route = [self.goal, self.target.scene if self.target else ""]
        self.mem = m.setdefault("voyage", {"route": route, "counts": {}})
        _require(self.mem["route"] == route, "改变目标后需重新观测并使用新路线记录")
        _require(type(self.frame) is int and self.frame > self.mem.get("frame", -1), "观测帧未更新")
        self.last = self.mem.get("stage")

    def step(self, stage, cmd, limit=2):
        counts = self.mem["counts"]
        _require(counts.get(stage, 0) < limit and sum(counts.values()) < 38,
                 "已到重试上限 " + stage)
        for r in self.room["foes"]:
            if r["live"] and r["hp"] > 0:
                _require(dist(_xy(r["xy"]), (self.x, self.y)) > 7, "附近有敌人")
        for r in self.near["samples"]:
            if r["risk"] > 0:
                _require(dist(_xy(r["xy"]), (self.x, self.y)) > 4, "附近有伤害判定")
        dx, dy = (.85, .85) if self.swim else (.4, .48)
        check = (f"check={self.x-dx:.2f},{self.x+dx:.2f},{self.y-dy:.2f},{self.y+dy:.2f},"
                 f"{self.hp},{int(self.ground)}")
        counts[stage] = counts.get(stage, 0) + 1
        self.mem.update(frame=self.frame, stage=stage)
        return f"here={self.scene} normal trace {check} {cmd}"

    def gate(self, name, entry):
        rows = [g for g in self.room["gates"] if g["name"] == name]
        _require(len(rows) == 1 and rows[0]["gate"] == entry and rows[0]["door"] is False,
                 "未识别唯一的舱口")
        return rows[0]

    def berth(self, port, arrived=False):
        location = self.p["BaySubmersibleLocation"]
        _require(self.p["BaySubEnteredFromScene"] == port.scene and type(location) is int and location >= 0
                 and (port.observed_id is None or location == port.observed_id)
                 and (location not in BY_ID or BY_ID[location] == port),
                 "停靠房间与泅海号记录不符，不能从进度值判断航图选中项")
        if not arrived:
            _require(self.mem.setdefault("origin", port.scene) == port.scene,
                     "路线中途停靠港改变")

    def available(self, *, chart=True):
        if self.target.flag:
            _require(self.p.get("DiscoveredLocation_" + self.target.flag) is True,
                     "未确认目标港的发现标记 " + self.target.title)
        if self.target.key in {"Armada", "TreasureIsland"}:
            _require(self.p.get("destroyedBayGalleonEngine") is (self.target.key == "TreasureIsland"),
                     "舰队与孵育崖剧情阶段不符")
        if chart:
            _require(self.target.scene != LAB, "加莫加地下仅有首航起点记录，未证实可从菜单直达")

    def cabin(self):
        port = self.gate("top1", "bot_sub")
        _require(port["to"] in ORIGINS and port["closed"] is False
                 and dist(_xy(port["xy"]), (22, 13.5)) < .45, "顶舱目标或开关待核对")
        self.berth(ORIGINS[port["to"]])
        seated = (abs(self.x - 23.94) <= .2 and abs(self.y - 8.73) <= .18
                  and " lock air" in self.raw and not self.ground and "F" in self.flags
                  and self.speed < 1 and self.player["respawnScene"] == SUB
                  and self.p.get("respawnScene") == SUB and self.p.get("respawnMarkerName") == "RestBench")
        standing = (self.ground and self.control and self.speed < 1.6
                    and 20 <= self.x <= 28.6 and 8.05 <= self.y <= 8.75)
        _require(not self.swim and (standing or seated), "非已确认的艇内站立或休息姿态，核对截图")
        if self.goal == "aboard":
            return "DONE"
        if self.goal == "rest" or (self.goal == "sail" and self.hp < self.mx):
            if seated:
                _require(self.hp == self.mx, "长椅恢复尚未确认")
                return "DONE"
            if not 23.65 <= self.x <= 24.35:
                return self.step("靠近长椅", "1370:~24.1 290:-")
            _require(self.near["prompt"] is True, "未见长椅提示")
            return self.step("坐长椅", f"92:u {self.wait['rest']}:-", 1)
        if self.goal == "exit" or (self.goal == "sail" and port["to"] == self.target.scene):
            _require(port["to"] == self.target.scene, "顶舱出口与目标不同，不离艇")
            if self.goal == "sail":
                self.available(chart=False)
            _require(self.player["hasDoubleJump"] is True and self.hp >= 4, "先补给并核对二段跳")
            if seated or abs(self.x - 22.02) > .32:
                prefix = "385:l " if seated else ""
                return self.step("对准顶舱", prefix + "1520:~22.02 354:-")
            return self.step("跳出顶舱", f"443:j 66:- 436:j:scene {self.wait['exit']}:-:in={port['to']} "
                             "480:- 2000:-:control 175:-", 1)
        if self.goal == "sail":
            self.available()
        if seated or not 26.6 <= self.x <= 28.2:
            prefix = "362:r " if seated else ""
            return self.step("靠近驾驶台", prefix + "1660:~27.12 214:-")
        if self.near["prompt"] is not True and self.x < 27.5:
            return self.step("驾驶台微调", "450:~27.79 245:-", 1)
        _require(self.near["prompt"] is True, "未见航行提示")
        if self.goal == "helm":
            return "DONE"
        return self.step("打开航图", "65:u 144:- 1670:-", 1)

    def chart(self):
        target = self.target
        stop = "请主代理核对航图截图，目标 " + target.title + " / " + target.scene
        _require(self.scene == SUB and not self.control and self.ground and self.speed < 1
                 and 26.6 <= self.x <= 28.2 and 8 <= self.y <= 8.75, stop)
        self.available()
        gate = self.gate("top1", "bot_sub")
        _require(gate["closed"] is False and dist(_xy(gate["xy"]), (22, 13.5)) < .45, stop)
        self.berth(ORIGINS[gate["to"]])
        selected = selection(self.s)
        _require(selected is not None, stop)
        seen = self.mem.setdefault("seen", [])
        if selected != target:
            _require(self.last != "复核选中项" and selected.key not in seen, stop)
            seen.append(selected.key)
            return self.step("航图下一项", "65:d 144:- 440:-", len(PORTS) - 1)
        if self.last != "复核选中项":
            return self.step("复核选中项", "320:-", 1)
        return self.step("确认航点", "65:z 144:- 1460:-", 1)

    def outside(self):
        port = ORIGINS[self.scene]
        gate = self.gate("bot_sub", "top1")
        hx, hy = _xy(gate["xy"])
        _require(gate["to"] == SUB and type(gate["closed"]) is bool
                 and any(abs(hx - x) < .8 and (abs(hy - y) < 1.7 or
                         (port.scene == LAB and 5.7 < hy < 15.1)) for x, y in port.hatches),
                 "实际舱口与已知码头不符")
        dx, dy = self.x - hx, self.y - hy
        aboard_deck = self.control and self.ground and not self.swim and self.speed < 2 and 2.65 < dy < 4.4
        if self.target == port and self.goal in {"sail", "exit"}:
            _require(aboard_deck and 2.2 < dx < 5.4, "未在目标港艇首落稳")
            self.berth(port, arrived=True)
            if self.goal == "sail":
                self.available(chart=False)
                _require(self.p["BaySubmersibleDidFirstTravel"] is True, "未确认已完成航行")
            return "DONE"
        _require(self.last not in {"确认航点", "跳出顶舱"} and self.goal != "exit",
                 "抵达房间与目标不符，不重新登艇")
        self.berth(port)
        _require(self.last in {None, "登艇", "走入舱口"}, "意外离开艇内或航图")
        # A closed hatch outside the sensor is normal. Check the actual moving
        # detector before approaching. Never assume that pressing Down opens it.
        sensors = []
        for row in self.s["map"]["rows"]:
            if row["name"] != "Open Range" or row["layer"] != "Hero Detector" or not row["trigger"]:
                continue
            a, b, c, d = row["bounds"]
            if a < hx < c and b < hy + 3.5 < d:
                sensors.append(row)
        _require(len(sensors) == 1, "缺少唯一的移动舱盖感应区")
        wait = f"{self.wait['board']}:-:in={SUB} 1450:-:control 230:-"
        if aboard_deck and -5.7 < dx < 5.9:
            _require(abs(dx) > .35, "已在舱口，核对舱盖和截图")
            return self.step("走入舱口", f"1260:~{hx:.2f}:scene " + wait, 1)
        _require(port.scene == FORT and self.swim and 315.3 <= self.x <= 319.65
                 and 4.3 <= self.y <= 6 and self.speed <= 4.5 and " Hunter_v3 " in self.raw
                 and self.player["hasDoubleJump"] is True, "请先到当前港的艇面，其他水面起跳未校准")
        return self.step("登艇", "411:rj 65:r 402:rj 960:~329.05 680:-:land 240:- " + wait, 1)

    def next(self):
        if self.last in {"打开航图", "航图下一项", "复核选中项"}:
            return self.chart()
        if self.scene == SUB:
            _require(self.last != "确认航点", "已确认一次，待航行结束或主代理核对截图，不追加确认")
            _require(self.last != "跳出顶舱", "离艇未完成，核对顶舱")
            return self.cabin()
        return self.outside()


def plan(snapshot, memory):
    """One candidate, DONE, or terminal STOP. Only this route's memory changes."""
    try:
        prior = memory.get("voyage", {}).get("stopped")
        if prior:
            return "STOP " + prior
        return _Trip(snapshot, memory).next()
    except ValueError as exc:
        reason = str(exc) or "坐标或观测无效"
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError):
        reason = "缺少航行所需的同帧数据或有效选项"
    if isinstance(memory, dict) and isinstance(memory.get("voyage"), dict):
        memory["voyage"]["stopped"] = reason
    return "STOP " + reason
