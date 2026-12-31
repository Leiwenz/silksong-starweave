"""钢魂开局。调用方给出每轮的新快照和本次路线独占的字典，只返回一段候选文本。

默认到骸底镇停。首次传 {"goal": 19} 则尝试首钟并回到 Bone_03 上层。
直接运行仅打印离线路线。没有控制器、会话、存档、进程或计时器操作。
"""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path

if __package__:
    from . import campaign as c, guide as g
else:
    import campaign as c
    import guide as g

require = c.require
OBSERVE = ("room near map bag read=blackThreadWorld,defeatedMossMother,churchKeeperIntro,"
           "greatBoneGateOpened,bone01shortcutPlat,mosstown01_shortcut,hasSilkSpecial,"
           "encounteredBellBeast,defeatedBellBeast,silkRegenMax,bellShrineBoneForest status")
# 仅作局部导航的站立目标。没有任何按时序直接连放的跨平台操作。
STOPS = {
    2: ((89, 11.55), (65, 12.55), (28, 15.60), (34.3, 34.27),
        (54, 36.55), (68, 27.55), (105, 31.55)),
    4: ((106, 38.55), (118.34, 53.52), (122.6, 70.95), (97.6, 83.55)),
    6: ((110, 10.58), (100.5, 15.55), (93.3, 17.55), (72, 17.55)),
}
# 按候选落脚点绕去右侧。x76 到 x87.5 的直接跳高度差约十格。
LAVA = ((62, 12.55), (76, 15.55), (87.4, 12.44), (98.5, 8.55),
        (108.5, 14.60), (104, 20.87), (87.5, 25.57), (72.4, 31.55))
FIRST_BELL = g.BELL[18][0]
SAFE_PAUSE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
DANGER = {"dead", "hazardDeath", "hazardRespawning", "transitioning", "swimming", "inAcid"}


def navigate(*args, **kw):
    """支持单独离线运行 Guide，不依赖运行器预先调整模块搜索路径。"""
    pilot = str(Path(__file__).resolve().parents[2] / "Atlas" / "Pilot")
    sys.path.insert(0, pilot)
    try:
        from navigator import navigate as decide
    finally:
        sys.path.pop(0)
    return decide(*args, **kw)


def _view(s, m, *, chapter=False, swimming_rooms=()):
    q, room, near, geo = (s[k] for k in ("state", "room", "near", "map"))
    player = room["player"]
    scene = q["scene"]
    require(q["connected"] is True and q["current"] == "" and q["remaining"] == 0 and not q.get("key"),
            "控制器未连接或上一段未结束")
    require(scene == room["scene"] == near["scene"] == geo["room"], "快照跨房")
    require(isinstance(geo["rows"], list) and geo["rows"] and isinstance(room["foes"], list)
            and isinstance(near["samples"], list), "缺少地形或威胁快照")
    require(player["mode"] == "On", "未确认钢魂模式 On")
    require(room["movement"] == "native" and s["progress"].get("blackThreadWorld") is False,
            "未确认原生移动和第一幕世界")
    if chapter:
        require(all(type(player.get(k)) is bool for k in g.ROOM_FIELDS)
                and not player["hasDoubleJump"] and not player["hasHarpoonDash"], "第一幕能力组合不符")
    else:
        require(all(player.get(k) is False for k in g.ROOM_FIELDS), "开局能力组合不符")
    text = q["state"].strip()
    paused = text.startswith((scene + " PLAYING/pause ", scene + " PAUSED/pause "))
    if paused:
        require(q["autoPaused"] is True and text.endswith(SAFE_PAUSE),
                "手动暂停或未在自动保护的继续按钮")
    else:
        require(text.startswith(scene + " PLAYING ") and not q.get("paused")
                and not q.get("autoPaused") and "/pause" not in text, "不在可操作关卡")
        require(all(t.startswith(scene + " PLAYING ") and "/pause" not in t
                    and not c.UNSAFE_UI.search(t) for t in (room["state"], near.get("status", text))),
                "附近快照或房间状态仍在菜单或转场")
    water = chapter and scene in swimming_rooms and "S" in q["flags"] and "swimming" in room["enabledStates"]
    banned = set("HSV2DWP")
    if chapter:
        for flag, field in (("D", "hasDash"), ("W", "hasWalljump"), ("P", "hasBrolly")):
            if player[field]:
                banned.discard(flag)
    if water:
        banned.discard("S")
    require(not c.UNSAFE_UI.search(text.removesuffix(SAFE_PAUSE) if paused else text)
            and not re.search(r"ClearSave|Remap|QuitTo|SaveProfile|OptionsMenu|Delete|\b(dead|trans|hazard)\b",
                              text, re.I)
            and (" swim" not in text or water)
            and not set(q["flags"]) & banned
            and not (DANGER - ({"swimming"} if water else set())).intersection(room["enabledStates"]),
            "菜单、转场、危险复位或当前路线不支持的动作")
    require(type(q["frame"]) is int and q["frame"] > m.get("frame", -1), "未收到新帧")
    pos = g.xy(q["xy"])
    for other in (text, room["state"], near["here"]):
        point = g.xy(other)
        require(pos and point and math.dist(pos, point) <= .8, "观测坐标不一致")
    require(room["state"].startswith(scene + " "), "房间描述来自其他场景")
    hero = g.Snapshot(dict(room, state=text, xy=pos), s["progress"], s["bag"])
    require(not hero.issues and not hero.transition and not hero.dead, "进度或人物信息冲突")
    require(hero.crest and hero.crest == s["bag"]["CurrentCrestID"] and hero.crest.casefold() != "cursed",
            "当前纹章未知、诅咒或背包不一致")
    hp = re.search(r"\bhp(\d+)/(\d+)", room["state"])
    require(hp and hero.hp == int(hp[1]) and 3 <= hero.hp <= int(hp[2]) and hero.silk is not None,
            "生命低于三格或观测不一致")
    require(hero.clock is not None and hero.clock >= m.get("timer", 0), "缺少累计计时或计时倒退")
    for field in c.EXTRA:
        v = s["progress"].get(field)
        if type(v) is bool:
            hero.values[field] = v
    return hero


def _locate(hero, m):
    n, goal = m.get("step", 1), m.get("goal", 7)
    require(type(n) is int and type(goal) is int and goal in (7, 19)
            and 1 <= n <= goal, "仅支持骸底镇或首钟开局路线")
    old = m.get("scene")
    if old:
        require(old == g.ROUTE[n]["scene"], "记忆房间与编号不一致")
        if old != hero.scene:
            require(n < goal and m.get("exitTo") == hero.scene == g.ROUTE[n]["to"],
                    "未观察到经预定出口换房")
            n += 1
            require(math.dist(hero.position, g.entered_at(n)) <= 18, "新位置远离预定入口")
    require(g.ROUTE[n]["scene"] == hero.scene, "房间不符，需要从起点或已核对的步骤接入")
    if hero.scene == "Tut_01":
        y = hero.position[1]
        require({1: y < 22, 3: 26 <= y < 55, 5: 75 < y < 110}[n], "苔穴楼层不符")
    if n >= 7:
        require(hero.get("defeatedMossMother") is True, "未确认击败苔藓之母")
    if n >= 16:
        require(hero.get("spear") is True, "未确认丝之矛")
    if n >= 18:
        require(hero.get("defeatedBellBeast") is True and (hero.get("silkRegenMax") or 0) >= 1,
                "缺钟兽胜利或丝心证据")
    if n == 19:
        require(hero.get(FIRST_BELL) is True and hero.position[1] > 85, "未确认首钟或不在上层")
    return n, goal


def check_exit(hero, gate):
    require(gate["status"] == "listed" and gate.get("observed"), "出口目标、入口或位置未确认")
    original = next(v for v in g.ROOMS[hero.scene]["gates"] if v["name"] == gate["name"])
    actual = [item for item in hero.gates if item.get("name") == gate["name"]]
    require(len(actual) == 1 and actual[0].get("door") is original["door"], "出口类型或数量异常")
    require(math.dist(gate["xy"], original["xy"]) <= 1.25, "出口偏离原始位置")


class Opening(c.Campaign):
    def locate(self):
        return self.m["checkedStep"]

    def go(self, phase, point, tolerance=.8):
        self.m.update(phase=phase, target=list(point))
        if self.ground and math.dist(self.hero.position, point) <= tolerance:
            return ""
        value = navigate(self.s, self.m["nav"], *point, skills=tuple(self.skills), expected_scene=self.scene,
                         min_hp=3, max_retries=3, tolerance=tolerance)
        if value.startswith("STOP "):
            raise c.Stop(f"第 {self.n} 步 {phase}，{value[5:]}")
        if value == "DONE":
            return self.wait("等待站稳核对", 160)
        require(value.startswith(f"here={self.scene} check="), "导航缺少站位守卫")
        pending = self.m["nav"].get("pilot_nav", {}).get("pending")
        if pending and self.ground and self.n in (10, 14) and point[1] > self.y + 3:
            if pending["end"][1] < self.y - 1.5:
                self.m["nav"] = {}
                raise c.Stop("上层路线未连通，拒绝向底层回落")
        return value

    def wait_for(self, reason, limit=8):
        self.once(reason, limit)
        return self.wait(reason, 420)

    def recovery(self):
        if self.hero.hp > 3:
            return ""
        require(self.ground and not self.prompt and self.hero.silk >= 9
                and not self.hero.foes(radius=12), "三格血，缺乏安全缚丝条件")
        for obj in self.near["samples"]:
            if obj.get("risk") or (obj.get("hp") or 0) > 0:
                raise c.Stop("三格血，附近仍有伤害源或活动对象")
        self.once("安全缚丝", 1)
        return self.command("安全缚丝", "1400:b 700:-:control", True)

    def mother(self):
        won = self.get("defeatedMossMother")
        require(type(won) is bool, "缺苔藓之母完成标志")
        boss = self.hero.foes(g.BATTLES[6][2], 27)
        if won:
            require(not boss, "战斗仍在场，胜利标志冲突")
            if self.x >= 43.6 and self.solid("Battle Gate Mossbone", (44.1, 18.42), 1):
                return self.wait_for("等待教堂西闸打开")
            return self.gate()
        if self.x > 70.5:
            if self.x <= 76 and self.solid("Battle Gate Mossbone", (69.98, 18.42), 1):
                return self.wait_for("等待教堂东闸打开")
            if self.x > 76 or self.y < 16:
                self.v.setdefault("攀到教堂东闸", 3 if self.y >= 16 else 2 if self.y >= 14
                                  else 1 if self.y >= 9 else 0)
                cmd = self.reach("攀到教堂东闸", STOPS[6])
                if cmd:
                    return cmd
            return self.go("进入苔藓之母场地", c.ARENAS[6]) or self.wait_for("等待苔藓之母进场")
        require(43.6 < self.x and self.y > 14, "未确认进入教堂战斗区")
        if boss:
            self.v["fighting"] = True
            return self.command("苔藓之母短攻", "480:!:hit")
        if not self.v.get("fighting") and self.x > 64:
            return self.go("触发苔藓之母", c.ARENAS[6]) or self.wait_for("等待苔藓之母进场")
        return self.wait_for("等待苔藓之母胜利标志", 24)

    def spear_equipped(self):
        tools = [t for t in self.s["bag"]["tools"] if g.norm(t["name"]) == "silkspear"]
        require(len(tools) == 1 and tools[0].get("owned") is True
                and tools[0].get("equipped") is True and self.get("hasSilkSpecial") is not False,
                "丝之矛需同时确认已持有且已装配")

    def beast(self):
        won = self.get("defeatedBellBeast")
        require(type(won) is bool, "缺钟兽完成标志")
        if won:
            hearts = self.get("silkRegenMax")
            require(hearts is not None and hearts >= 0, "丝心数量未知")
            if hearts == 0:
                return self.interact("收取第一颗丝心", (86.12, 3.55), "heart")
            return self.gate()
        self.spear_equipped()
        seen = self.get("encounteredBellBeast")
        targets = [f for f in self.hero.foes(g.BATTLES[17][2], 25) if f["xy"][1] >= 2]
        if targets and (seen is True or self.v.get("seal")):
            return self.command("钟兽短攻", "480:!:hit")
        if seen is True or self.v.get("seal"):
            return self.wait_for("等待钟兽出现或战斗完成", 24)
        require(seen is False, "钟兽初见状态未知")
        cmd = self.go("靠近钟兽封印", c.ARENAS[17])
        if cmd:
            return cmd
        require(self.hero.silk >= 4, "破封的丝不足")
        self.v["seal"] = True
        return self.command("朝右用丝之矛破封", "70:r 115:rf 700:-:hit", True)

    def gate(self):
        gate = g.gate_for(self.hero, self.n)
        if gate["status"] in ("absent", "closed"):
            return self.wait_for("等待目标门启用")
        check_exit(self.hero, gate)
        if self.n == 6:
            require(self.get("defeatedMossMother") is True, "尚未确认教堂胜利")
        elif self.n == 15:
            self.spear_equipped()
        elif self.n == 18:
            require(self.get(FIRST_BELL) is True, "尚未确认敲响首钟")
            if self.solid("bellshrine_gate_curved", (31.27, 5.73), .5):
                return self.wait_for("等待钟殿右闸放行")
        return super().gate()

    def approach_bell(self):
        if self.n == 8:
            if self.x > 84 and self.y < 15 and self.get("greatBoneGateOpened") is False:
                return self.strike("开启骨门捷径", (87.58, 7.55), "170:j 130:ua 670:-:land")
            cmd = self.early()
            if not cmd and self.get("greatBoneGateOpened") is False:
                return self.strike("开启骨门捷径", (87.58, 7.55), "170:j 130:ua 670:-:land")
            return cmd
        if self.n == 10:
            if self.x < 61 and self.y > 23:
                return ""
            phase = "绕过熔岩池右侧"
            if phase not in self.v:
                # 续跑时不要从高台重新走低路。
                self.v[phase] = (min(range(len(LAVA)), key=lambda i: math.dist(self.hero.position, LAVA[i]))
                                 if self.x > 73 or self.y > 17 else 0)
            cmd = self.reach(phase, LAVA)
            if cmd:
                return cmd
            if self.solid(r"Collider Idle|Chain Plat", (66.8, 27), .6):
                return self.strike("从东侧断链", (72.4, 31.55), "55:l 130:a 350:-:hit")
        if self.n == 11 and self.y < 6 and self.x > 18:
            return self.go("靠近纵井底层左台", (17.4, 3.55))
        if self.n == 12:
            # 下层杆没有公开标志。bone01shortcutPlat 只属于上层 x118.19 处的杆。
            if self.x > 148 and self.y < 19 and self.solid(r"^Chain Plat$", (152, 19), .5):
                return self.side_switch("放下骨洞悬台", (159.3, 5.55), (157.73, 4.98),
                                        "65:l 140:la 320:-", (r"^Chain Plat$", (152, 19), .5))
            if self.x < 32:
                return self.early()
        if self.n == 14 and self.x > 68 and self.y < 16:
            return self.reach("经苔巢中层", ((84.5, 10.55), (72, 12.55)))
        if self.n == 15 and self.get("spear") is not True and self.y < 39:
            if self.solid("Vine Platform", (40, 39), .5):
                return self.strike("砍落藤台", (40, 33.55), "175:j 140:ua 560:-:land")
        return ""

    def step(self):
        if self.hero.locked or "!" in self.flags or "B" in self.flags:
            return self.wait_for("等待剧情、硬直或缚丝结束", 32)
        cmd = self.recovery()
        if cmd:
            return cmd
        if self.n == 6:
            return self.mother()
        if self.n == 17:
            return self.beast()
        if self.n in STOPS:
            if self.n == 2 and self.y >= 26:
                stage = 3 + sum(self.x >= x - .5 for x, _ in STOPS[2][3:])
                self.v.setdefault("按地形分段", stage)
            if self.n == 4:
                stage = sum(self.y >= y - .5 for _, y in STOPS[4])
                self.v.setdefault("按地形分段", stage)
            cmd = self.reach("按地形分段", STOPS[self.n])
            if cmd:
                return cmd
        if self.n == 18:
            require(type(self.get(FIRST_BELL)) is bool, "缺少首钟标志")
        return self.approach_bell() or self.objectives() or self.gate()


def plan(s, m):
    """返回候选文本、STOP 原因或 DONE。只更新 m 内的路线状态。"""
    try:
        require(isinstance(s, dict) and isinstance(m, dict), "需要快照和本次路线记忆")
        hero = _view(s, m)
        n, goal = _locate(hero, m)
        m.setdefault("startedAt", n)
        if m.get("scene") and hero.scene != m["scene"]:
            m.setdefault("crossed", []).append(n - 1)
        m.update(checkedStep=n, goal=goal, timer=hero.clock, frame=s["state"]["frame"],
                 bellBudget=1200 - hero.clock, fiveHourBudget=18000 - hero.clock)
        m.pop("exitTo", None)
        if n == goal:
            m.update(scene=hero.scene, step=n, phase="抵达骸底镇" if n == 7 else "首钟后返回骨洞上层")
            m["allTransfersSeen"] = m.get("crossed", []) == list(range(1, goal))
            return "DONE"
        actor = Opening(s, m, hero)
        cmd = actor.step()
        require(cmd.startswith(f"here={hero.scene} check="), "动作缺少房间或位置守卫")
        require(0 < sum(int(t.split(":")[0]) for t in cmd.split() if ":" in t) <= 6000,
                "动作超过六秒窗口")
        if ":scene" in cmd:
            m["exitTo"] = g.ROUTE[n]["to"]
        return cmd
    except c.Stop as exc:
        return "STOP " + str(exc)
    except ImportError:
        return "STOP 需要离线 Atlas/Pilot 模块"
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        return "STOP 缺少必要快照或数据格式错误"


def act_one():
    """按首通路线列出 108 次转移和各自的动作提示，假定首次通过。"""
    for n in range(1, 109):
        row = g.ROUTE[n]
        gate = next(v for v in g.ROOMS[row["scene"]]["gates"] if v["name"] == row["exit"])
        if row["to"] != g.ROUTE[n + 1]["scene"] or (gate["to"], gate["gate"]) != (row["to"], row["gate"]):
            raise ValueError(f"路线与门索引冲突 {n}")
        notes = [row["text"]]
        if n in g.NOTES:
            notes.append(g.NOTES[n][1])
        if n in g.BATTLES:
            notes.append(g.BATTLES[n][3])
        if n in g.BELL:
            notes.append("确认 " + g.BELL[n][0])
        yield dict(step=n, scene=row["scene"], exit=row["exit"], xy=gate["xy"],
                   to=row["to"], entry=row["gate"], action=" ".join(notes))


if __name__ == "__main__":
    for row in act_one():
        print("{step:03} {scene} {exit} {xy} → {to}/{entry}　{action}".format(**row))
