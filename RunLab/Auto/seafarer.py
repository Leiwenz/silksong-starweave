"""Offline planner for the inner fort. No client, session or game file access."""

from math import dist, isfinite
import re


OBSERVE = ("room near scan map bag read=respawn,hasSuperJump,HeroCorpseMoneyPool,"
           "Fort08,Seafarer,DiscoveredLocation_,defeatedBayTownAssault,"
           "UnlockedBaySubmersible,collectedPirateLodestone,Smeebug")
HALL, SHRINE, TOWER = ("Bay_Fort_" + n for n in ("12", "08", "15"))
MANSION = "DiscoveredLocation_Mansion"
MEMORY = "completedMemory_seafarer"
BATTLE = "bayFort08_battleCompleted"
MIGO = {"migo": "DiscoveredLocation_DeepCave", "armada": "DiscoveredLocation_Armada"}
GOALS = {"bench", "door", "mansion", "crest", "both", *MIGO}
MENU = re.compile(r"OptionsScreen|OptionsMenu|Remap|Quit|ExitTo|SaveProfile|Delete|"
                  r"ClearSave|MainMenu|Inventory|TitleScreen|/Controls/OptionsButton")
UP, OK = "70:u 960:-", "70:z 970:-"
WAVE_ACTOR = re.compile(r"^([-.\d]+,[-.\d]+) (?:[^|]*/)?Battle Scene/Wave ([123])/"
                        r"(Bay Pirate [^/|]+)\|Control\|([^|\r\n]+)$")


def xy(value):
    x, y = map(float, value.split(","))
    if not isfinite(x) or not isfinite(y):
        raise ValueError("invalid position")
    return x, y


def active_raiders(fsms, foes):
    """Future actors already have live=true. Match their individual control state."""
    result = []
    for line in fsms.splitlines():
        match = WAVE_ACTOR.fullmatch(line.strip())
        if not match:
            continue
        point, wave, name, action = match.groups()
        if action in ("Jump In Setup", "Fly In Ready", "Init", "Inactive"):
            continue
        pos = xy(point)
        if any(f["name"] == name and f["live"] and f["hp"] > 0
               and dist(xy(f["xy"]), pos) < 1.25 for f in foes):
            result.append((wave, name, action, pos))
    return result


def plan(s, m):
    """Return one bounded input proposal, DONE, or a reason to stop."""
    try:
        goal = m.get("goal", "both")
        if goal not in GOALS:
            return "STOP 未知堡垒目标"
        q, room, near = s["state"], s["room"], s["near"]
        scene, raw = q["scene"], q["state"]
        if scene not in (HALL, SHRINE, TOWER) or not raw.startswith(scene + " "):
            return "STOP 已离开堡垒内厅、神龛或瞭望塔"
        if (room["scene"] != scene or near["scene"] != scene or
                s["map"]["room"] != scene or dist(xy(q["xy"]), xy(near["here"])) > 1.5):
            return "STOP 房间或位置快照不一致"
        if q["connected"] is not True or q["current"] or q["remaining"] or q.get("key"):
            return "STOP 未连接或上段输入尚未结束"
        auto = (q.get("autoPaused") is True and " PAUSED/pause " in raw and
                raw.rstrip().endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
        if MENU.search(raw) or (not auto and (" PLAYING " not in raw or "/pause" in raw)):
            return "STOP 手动暂停、菜单或非游玩状态"
        if not auto and (" ok " not in raw and " lock " not in raw or q.get("autoPaused")):
            return "STOP 正在切换控制状态"
        if room["player"]["mode"] not in ("Off", "None", 0, False):
            return "STOP 不在普通模式"
        if " dead" in raw or " hazard" in raw or set(q["flags"]) & set("HS"):
            return "STOP 死亡、落水或危险重生"
        if s["progress"]["HeroCorpseMoneyPool"] != 0:
            return "STOP 先取回丝茧"
        last = str(s.get("last", "")).lower()
        if re.search(r"manual menu|safety |input timeout|wrong room|error |disconnect", last):
            return "STOP 上段输入已被中止"
        mem = m.setdefault("seafarer", {})
        if mem.get("goal", goal) != goal:
            return "STOP 改变目标时请使用新的路线记忆"
        mem["goal"] = goal
        if mem.get("scene") != scene or "route stopped" in last:
            mem["pending"] = ""
        mem["scene"] = scene
        mem["misses"] = mem.get("misses", 0) + 1 if "route stopped" in last else 0
        if mem["misses"] >= 2:
            return "STOP 连续两次未通过站位校验"
        return Route(s, mem, goal, auto).next()
    except (KeyError, AttributeError, ValueError, TypeError, IndexError, OverflowError):
        return "STOP 缺少有效的角色、地形或进度数据"


class Route:
    def __init__(self, s, mem, goal, auto):
        self.s, self.m, self.goal = s, mem, goal
        self.room, self.near, self.p = s["room"], s["near"], s["progress"]
        q = s["state"]
        self.scene, self.raw = q["scene"], q["state"]
        self.x, self.y = xy(q["xy"])
        self.pos = (self.x, self.y)
        match = re.search(r" hp(\d+)/(\d+) silk(\d+)\b", self.raw)
        self.hp, self.maximum, self.silk = map(int, match.groups())
        self.ground = "G" in q["flags"]
        self.wall = "W" in q["flags"] and "C" in q["flags"]
        self.lock = not auto and " lock " in self.raw
        self.prompt = self.near["prompt"] is True
        self.fsms = "\n".join([s["fsms"], *self.near.get("active", [])])
        self.before = mem.get("pending", "")
        self.rested = (self.p.get("respawnScene") == HALL and
                       self.p.get("respawnMarkerName") == "RestBench (1)")

    def step(self, label, keys, limit=3, pending=""):
        attempts = self.m.setdefault("tries", {})
        attempts[label] = attempts.get(label, 0) + 1
        if attempts[label] > limit or sum(attempts.values()) > 100:
            return "STOP 重试上限 " + label
        self.m.update(phase=label, pending=pending)
        return "here=" + self.scene + " " + keys

    def wait(self, label, limit=4):
        return self.step(label, "560:-", limit, self.before)

    def align(self, label, target, ms=2600):
        return self.step(label, f"{ms}:~{target} 245:-")

    def cross(self, label, name, target, entry, keys):
        if not any(g["name"] == name and g["to"] == target and g["gate"] == entry
                   and g["closed"] is False and g["door"] is False for g in self.room["gates"]):
            return "STOP 当前出口关闭或连接与预期不符"
        return self.step(label, keys, 2)

    def rise(self, label, x, y, travel, buttons):
        if self.p.get("hasSuperJump") is not True or self.silk < 1:
            return "STOP 需要已学的原生升腾及至少一丝"
        if not travel <= self.near["up"] <= 66:
            return "STOP 挂顶净空与预估不符 " + label
        for row in self.s["map"]["rows"]:
            if not (row.get("hazard") or row.get("layer") == "Hazard"):
                continue
            left, bottom, right, top = row["bounds"]
            if left-.36 < self.x < right+.36 and bottom < self.y+self.near["up"] and top > self.y:
                return "STOP 竖井路径存在伤害判定"
        check = f"check={x-.38:.2f},{x+.38:.2f},{y-.48:.2f},{y+.48:.2f},4,1"
        return self.step(label, "trace " + check + " " + buttons, 2)

    def pirates(self):
        for foe in self.room["foes"]:
            if foe["live"] and foe["hp"] > 0 and foe["name"].startswith("Bay Pirate "):
                fx, fy = xy(foe["xy"])
                if abs(fx-self.x) < 26 and abs(fy-self.y) < 11:
                    return True
        return False

    def next(self):
        if (self.goal in ("crest", "both") and self.p.get(MEMORY) is True and
                self.p.get(BATTLE) is True and (self.goal == "crest" or self.p.get(MANSION) is True)
                and not self.lock and " trans" not in self.raw):
            return "DONE"
        # The final enemy can disappear before the end scene opens the gate.
        # At two HP the empty arena still needs a neutral wait and a new read.
        if (self.scene == SHRINE and 42 < self.x < 72 and 3 < self.y < 15
                and self.p.get(MEMORY) is True and self.p.get(BATTLE) is False
                and not self.room["foes"]):
            return self.wait("等待战门结算", 18)
        if self.hp < 4:
            return "STOP 生命不足四格"
        if " trans" in self.raw:
            return self.wait("等待转场")
        if self.goal == "bench":
            if self.rested:
                return "DONE"
            if self.scene != HALL or self.y > 8:
                return "STOP 当前不在内厅长椅层"
        if self.goal == "door" and self.scene == TOWER:
            if self.lock:
                return self.wait("瞭望塔入口等待回控")
            if 26.5 <= self.x <= 33 and 3 <= self.y <= 4.4 and self.ground and not self.lock:
                return "DONE"
            if 33 < self.x < 37.5 and self.y < 12:
                return self.align("从井口靠左", 31.58, 790)
            if 26.5 <= self.x <= 33 and 3 <= self.y <= 12 and not self.ground:
                return self.wait("瞭望塔入口等待落地")
            return "STOP 已到瞭望塔，请核实入口落脚点"
        if self.goal in ("mansion", "both") and type(self.p.get(MANSION)) is not bool:
            return "STOP 缺少庄园航点标记"
        if self.goal in ("crest", "both") and any(type(self.p.get(k)) is not bool
                                                  for k in (MEMORY, BATTLE)):
            return "STOP 远航者记忆或战斗标记缺失"
        if self.goal in MIGO:
            if self.p.get(MIGO[self.goal]) is True:
                return "DONE"
            if self.scene != HALL or self.p.get(MIGO[self.goal]) is not False:
                return "STOP 先到米戈所在内厅并核实航点"
            if any(self.p.get(k) is not True for k in
                   (MEMORY, "UnlockedBaySubmersible", "defeatedBayTownAssault")):
                return "STOP 先取得泅海号、完成远航者记忆并击退纺络湾袭击"
            if self.goal == "armada" and self.p.get("DiscoveredLocation_DeepCave") is not True:
                return "STOP 先通过米戈开启溺亡海渊"
        if self.goal == "mansion" and self.p[MANSION] and not self.lock:
            return "DONE"
        if self.room["player"].get("hasDoubleJump") is not True and self.goal != "bench":
            return "STOP 当前路线需要已学二段跳"
        if self.scene == HALL:
            return self.hall()
        if self.scene == TOWER:
            return self.tower()
        return self.shrine()

    def hall(self):
        x, y = self.x, self.y
        migo = bool(re.search(r"(?:^|[ /])Bay Smeebug(?: \(Working\))?\|Dialogue\|",
                              self.fsms, re.M))
        if self.lock:
            if self.before == "bench" and 39 <= x <= 43 and y < 6:
                if self.rested and self.hp == self.maximum:
                    return self.step("离开内厅长椅", "410:l 620:-:control", 2)
                return self.wait("等待内厅长椅")
            if self.before in ("migo", "greet") and migo and 42 <= x <= 57 and 53 <= y < 57:
                return self.step("米戈对话", OK, 32, self.before)
            return self.wait("内厅过场")
        if 29 < x < 59 and 52 < y < 64 and self.pirates():
            return self.step("米戈战斗", "trace 1990:! 360:-", 14)
        if (self.wall and not self.ground and 46.02 < x < 46.54 and
                62.2 < y < 64.15 and self.goal not in MIGO):
            if self.room["player"].get("hasWalljump") is not True:
                return "STOP 需要确认蹬墙能力"
            return self.step("左墙连续蹬跳", "trace check=46,46.57,61.9,64.2,4,0 "
                             "385:lj 65:l 385:lj 1260:~35.32 790:-:control 175:-", 2)
        if not self.ground:
            return self.step("内厅等落地", "1280:-:land 160:-", 4)
        if 0 < x < 46 and 2.4 < y < 5.3:
            if not self.rested:
                if abs(x-41.03) > .55:
                    return self.align("内厅长椅", 41.03, 5450)
                if not self.prompt:
                    return self.wait("等待休息提示", 2)
                return self.step("坐内厅长椅", "check=40.4,41.7,2.4,5,4,1 98:u 2060:-", 2, "bench")
            if x > 33.86:
                return self.align("靠近内厅左侧台阶", 33.37, 1540)
            if 33.13 < x <= 33.86 and y < 4:
                return self.step("返内厅竖井", "trace 178:lj 2080:~18.74 180:-")
            if abs(x-18.74) > .28:
                return self.align("对准内厅竖井", 18.74)
            return self.rise("避开两层尖刺台", 18.74, 4.57, 51,
                             "4550:%55 1470:r:x>22.7 910:-:land 220:-")
        if 20.25 < x < 59 and 53.6 < y < 55.4:
            if self.goal in MIGO:
                if (self.goal == "armada" and self.p.get("collectedPirateLodestone") is not True
                        and not any(it["name"] == "Bay Wayfinder Stone" and it["n"] > 0
                                    for it in self.s["bag"]["items"])):
                    return "STOP 尚未核实已取得磁石"
                if abs(x-49.78) > .65:
                    return self.align("米戈", 49.78, 4100)
                if not self.prompt or not migo:
                    return self.wait("等待米戈交互提示", 3)
                return self.step("与米戈交谈", "check=49,50.6,53.5,55.5,4,1 " + UP, 3, "migo")
            if migo and self.p.get("smeebug_met") is False:
                if not 43.6 < x < 56.2:
                    return self.step("接近初见米戈", "3600:~44.12 210:-", 2, "greet")
                if self.prompt:
                    return self.step("初见米戈", "check=43.55,56.3,53.5,55.5,4,1 82:u 1260:-",
                                     2, "greet")
            if self.room["player"].get("hasWalljump") is not True:
                return "STOP 需要确认蹬墙能力"
            if abs(x-47.82) > .28:
                return self.align("对准米戈上方开口", 47.82, 3860)
            # Down + clawline at x47.17 triggered dialogue and slid west to x44.67.
            # Use the normal double-jump route observed at x47.81 instead.
            return self.step("二段跳贴左墙", "trace check=47.5,48.13,54.3,54.85,4,1 "
                             "407:j 54:- 247:j 245:lj 310:l:wall 85:l", 2)
        if self.goal in MIGO:
            return "STOP 应回到米戈所在的内厅中层"
        if 6 <= x <= 46 and 68.9 < y < 70.2:
            if abs(x-35.32) > .33:
                return self.align("第一层台沿左侧", 35.32, 3810)
            return self.step("跳上中间台", "trace check=34.9,35.7,69,70.1,4,1 "
                             "401:j 58:- 225:j 222:rj 1770:~47.06 120:-")
        if 37 <= x <= 57 and 75.9 < y < 77.2:
            if abs(x-47.06) > .33:
                return self.align("第二层台沿左侧", 47.06)
            return self.step("跳上出口层", "trace check=46.2,47.8,76.1,77,4,1 "
                             "388:j 54:- 185:j 245:rj 650:r")
        if 49 <= x <= 66 and 82 < y < 83.2:
            return self.cross("进入神龛房", "right1", SHRINE, "left1",
                              "check=49,66,82,83.2,4,1 2380:r:scene")
        return "STOP 未识别的内厅落点"

    def shrine(self):
        x, y = self.x, self.y
        to_tower = (self.goal == "door" or
                    (self.goal in ("mansion", "both") and not self.p[MANSION]))
        if 41 < x < 73 and 2.4 < y < 16:
            if self.lock:
                if (self.before == "shrine" and self.ground and abs(x-57.1) < .6 and
                        abs(y-4.57) < .42 and self.p[MEMORY] is False):
                    return self.step("确认记忆返回", "check=56.4,57.8,4.12,5,4,1 70:z 1850:-",
                                     3, "shrine")
                return self.wait("等待记忆返回", 15)
            actors = active_raiders(self.s["fsms"], self.room["foes"])
            if actors:
                return self.fight(actors)
            if self.p.get(BATTLE) is not True:
                return self.wait("等待下一波或战斗完成标记", 6)
            return "STOP 位于神龛下层，请核对记忆、庄园航点和左侧战斗门"
        if self.lock:
            if self.before == "gate" and 8.8 < x < 12.5 and 47 < y < 51:
                if self.key_count() < self.m["key_before"]:
                    return self.wait("等待钥匙门动画")
                delay = 2200 if self.m.get("tries", {}).get("确认简易钥匙") else 850
                return self.step("确认简易钥匙", f"check=8.8,12.5,47,51,4,1 70:z {delay}:-", 2, "gate")
            if self.before == "shrine" and 54 < x < 60 and 36 < y < 41:
                if self.ground and re.search(r"Crest Get Shrine\|Control\|", self.fsms):
                    return self.step("神龛缚丝", "check=56.4,57.7,37.7,39.4,7,1 3300:b 1450:-",
                                     3, "shrine")
                return self.wait("等待神龛事件", 6)
            return self.wait("神龛房过场")
        if not self.ground:
            return self.step("神龛房等落地", "1280:-:land 180:-", 4)
        if to_tower:
            return self.gate()
        if 1.8 < x < 13.4 and 47.9 < y < 49.4:
            return self.step("由钥匙门右侧返回下层", "1830:~15.24 1210:-:land 260:-", 2)
        if self.p[MEMORY]:
            return "STOP 记忆已完成，请核实战斗入口"
        if not self.rested:
            return "STOP 触发神龛前需核实内厅长椅重生点"
        if 0 < x < 18.2 and 32 < y < 33.3:
            if x < 14.98:
                return self.align("神龛第一阶", 15.24)
            return self.step("上第一阶", "211:rj 900:~22.83 570:-:land 170:-")
        if 17.7 < x < 25.2 and 34 < y < 35.3:
            if x < 22.53:
                return self.align("神龛第二阶", 22.83)
            return self.step("上第二阶", "216:rj 890:~30.58 570:-:land 170:-")
        if 24.7 < x < 33.2 and 36 < y < 37.3:
            if x < 30.29:
                return self.align("神龛第三阶", 30.58)
            return self.step("上第三阶", "219:rj 890:~37.75 570:-:land 170:-")
        if 32.7 < x < 65 and 37.7 < y < 39.4:
            if abs(x-57.05) > .48:
                return self.align("靠近远航者神龛", 57.05, 3290)
            if self.hp < 7:
                return "STOP 生命不足七格，先补给再触发神龛"
            if not self.prompt or "Crest Get Shrine" not in self.fsms:
                return self.wait("等待神龛交互提示", 3)
            bind = re.search(r"Crest Get Shrine[^\n]*\|[^|]*[Bb]ind", self.fsms)
            keys = "3300:b 1450:-" if bind else "96:u 1700:-"
            return self.step("调查远航者神龛", "check=56.4,57.7,37.7,39.4,7,1 " + keys, 2, "shrine")
        return "STOP 未识别的神龛房落点"

    def fight(self, actors):
        wave, _, _, pos = min(actors, key=lambda row: dist(self.pos, row[3]))
        dx, dy = pos[0]-self.x, pos[1]-self.y
        side = "l" if dx < 0 else "r"
        facing = ("<" if dx < 0 else ">") in self.raw.split(" _UIManager")[0]
        turn = "" if facing else f"70:{side} 56:- "
        label = "神龛战斗第" + wave + "波"
        if self.ground and self.hp <= self.maximum-3 and self.silk >= 9 and dist(self.pos, pos) > 12:
            if not any(hit.get("risk", 0) > 0 and dist(self.pos, xy(hit["xy"])) < 7
                       for hit in self.near.get("samples", [])):
                return self.step(label+"缚丝", "trace 1450:b 720:-", 2)
        if (self.ground and " Seafarer " in self.raw and self.silk >= 4
                and 1.8 < abs(dx) < 18 and abs(dy) < 5):
            keys = turn + "120:f 610:- 830:* 98:-"
        elif abs(dx) < 3.5 and dy > 1.25:
            keys = "570:*u 110:-"
        elif abs(dx) < 4.6:
            keys = turn + "720:* 93:-"
        elif self.ground:
            keys = f"420:*{side} 188:* 98:-"
        else:
            keys = "430:* 165:-"
        return self.step(label, "trace " + keys, 24)

    def key_count(self):
        return sum(item["n"] for item in self.s["bag"]["items"] if item["name"] == "Simple Key")

    def gate(self):
        x, y = self.x, self.y
        if 0 < x < 33.2 and 32 < y < 37.3:
            if abs(x-14.66) > .27:
                return self.align("对准神龛入口上方木板", 14.66)
            if 5.8 < self.near["up"] < 8.4:
                # The collider is a hypothesis about the thin board. Verify it
                # disappears and the upward ray clears before trying to rise.
                for row in self.s["map"]["rows"]:
                    if row["name"] != "Hero Solid" or row["trigger"]:
                        continue
                    left, bottom, right, _ = row["bounds"]
                    if left < x < right and 39 < bottom < 40.2:
                        return self.step("尝试上劈木板", "trace check=14.3,15,32,33.2,4,1 "
                                         "340:j 95:jua 180:- 195:uj 156:uja 800:-:land 200:-", 2)
                return "STOP 头顶有阻挡，未核实可击破的木板"
            return self.rise("登上钥匙门平台", 14.66, 32.57, 16.8,
                             "3580:%49.1 1360:l:x<10.55 760:-:land 215:-")
        if not (1.7 < x < 13.35 and 47.8 < y < 49.4):
            return "STOP 请从神龛房左侧入口或钥匙门平台开始"
        if x < 6.25:
            if abs(x-3.93) > .33:
                return self.align("对准瞭望塔入口", 3.93)
            return self.cross("跳进瞭望塔", "top1", TOWER, "bot1",
                              "check=3.5,4.4,47.8,49.4,4,1 388:j 58:- 439:j:scene "
                              "2010:-:in=Bay_Fort_15 1350:-:control")
        # From the right of the gate, an unobstructed ray past x=5
        # is stronger evidence than having spent an item.
        left = self.near["left"]
        if left == -1 or left > x-5:
            return self.align("走过已开钥匙门", 3.93, 1470)
        if not 8.75 < x-left < 9.5:
            return "STOP 钥匙门左向射线与预计门边不符"
        if abs(x-10.31) > .39:
            return self.align("对准简易钥匙锁", 10.31)
        count = self.key_count()
        if self.before == "gate":
            if count < self.m["key_before"]:
                return self.wait("钥匙已消耗，等通道打开")
            return "STOP 上次钥匙交互未确认，复核门锁提示"
        if count < 1:
            return "STOP 通道仍关闭且没有简易钥匙"
        if not self.prompt or "bay_simple_key_gate" not in self.s["shapes"].lower():
            return self.wait("等待简易钥匙门提示", 2)
        self.m["key_before"] = count
        return self.step("使用一把简易钥匙", "check=9.8,10.9,47.8,49.4,4,1 82:u 1100:-", 1, "gate")

    def tower(self):
        x, y = self.x, self.y
        if self.before == "scope" and 37 < x < 43 and 39.7 < y < 43:
            for stage in ("Cancelable", "Discover Location"):
                if "|Telescope Control|" + stage in self.fsms:
                    return self.step("望远镜 " + stage, OK, 5, "scope")
        if self.lock:
            return self.wait("望远镜过场", 8)
        returning = self.goal == "crest" or self.p[MANSION]
        if not returning and 33 < x < 37.5 and y < 11.6:
            return self.align("从井口靠左", 31.58, 790)
        if not self.ground:
            return self.step("瞭望塔等落地", "1630:-:land 160:-", 4)
        if returning:
            if 26.35 < x < 33.45 and 2.9 < y < 4.3:
                return self.cross("瞭望塔返回神龛房", "bot1", SHRINE, "top1",
                                  "1280:r:x>35.45 2600:-:in=Bay_Fort_08 1030:-:control")
            if 26.35 < x < 42 and 13.3 < y < 42.2:
                return self.step("沿瞭望塔直井下降", "1720:~31.58 2150:-:land 220:-", 4)
            return "STOP 未识别的瞭望塔回程落点"
        if 26.35 < x < 33.45 and 2.9 < y < 4.3:
            if abs(x-31.58) > .24:
                return self.align("瞭望塔直井底", 31.58)
            return self.rise("瞭望塔直井升腾", 31.58, 3.57, 37.8,
                             "4230:%41.56 2210:r:x>40.58 810:-:land 216:-")
        if 35 <= x <= 42 and 40.5 < y < 42.2:
            if abs(x-40.55) > .43:
                return self.align("庄园望远镜", 40.55)
            if not self.prompt or "|Telescope Control|" not in self.fsms:
                return self.wait("等待望远镜交互提示", 3)
            return self.step("使用庄园望远镜", "check=39.95,41.1,40.5,42.2,4,1 70:u 2540:-", 2, "scope")
        return "STOP 未识别的瞭望塔落点"
