"""Offline Saltbreak Manor route. Only the caller's short-lived memory is mutable.

No controller imports or I/O. One observation yields at most one proposed
segment. Unresolved geometry, menus and choices deliberately return STOP.
"""
from math import dist, isfinite
import re


OBSERVE = ("room near scan map bag waters read=DiscoveredLocation_Mansion,"
           "UnlockedBaySubmersible,HeroCorpseMoneyPool,BayMansion,"
           "Linecaster,Lure,respawn")
TOWER, SHRINE, HALL, RAMPART, DOCK = ("Bay_Fort_" + i for i in ("15", "08", "12", "06", "01"))
SUB = "Bay_Submersible"
OUT = "Bay_Mansion"
UPPER, MAIN, CELLAR = OUT + "_Interior_top", OUT + "_Interior", OUT + "_Basement"
ROOMS = {TOWER, SHRINE, HALL, RAMPART, DOCK, SUB, OUT, UPPER, MAIN, CELLAR}
GOALS = {"ship", "bench", "rod", "ready", "locket"}
LURES = ("普通", "熔岩", "蓝血")
SLOTS = {"f", "uf", "df"}

# Gate anchors, not player positions. The return at the submarine's top hatch
# depends on the current berth and is deliberately absent.
GATES = {
    (TOWER, "bot1"): (35.5, -.5, SHRINE, "top1"),
    (SHRINE, "left1"): (-.5, 33, HALL, "right1"),
    (HALL, "left1"): (-.5, 5, RAMPART, "right1"),
    (RAMPART, "bot3"): (295.81, -.5, DOCK, "top1"),
    (RAMPART, "bot1"): (318, -.5, DOCK, "top1"),
    (DOCK, "bot_sub"): (329.082, 6.74, SUB, "top1"),
    (OUT, "bot_sub"): (304.386, 6.74, SUB, "top1"),
    (OUT, "right1"): (333.04, 77.2, UPPER, "left1"),
    (OUT, "right2"): (339.5, 60, UPPER, "left2"),
    (OUT, "right3"): (336.5, 43, MAIN, "left1"),
    (OUT, "right4"): (349.5, 11, MAIN, "left2"),
    (OUT, "left1"): (400.5, 60, UPPER, "right1"),
    (OUT, "left2"): (388, 27.362, MAIN, "right1"),
    (OUT, "bot1"): (359, 86, UPPER, "top1"),
    (UPPER, "left1"): (316, 86, OUT, "right1"),
    (UPPER, "left2"): (325, 69, OUT, "right2"),
    (UPPER, "right1"): (418, 69, OUT, "left1"),
    (UPPER, "top1"): (358, 101, OUT, "bot1"),
    (UPPER, "bot1"): (393, 62, MAIN, "top1"),
    (MAIN, "left1"): (328.5, 41, OUT, "right3"),
    (MAIN, "left2"): (342.5, 11, OUT, "right4"),
    (MAIN, "right1"): (407.5, 27, OUT, "left2"),
    (MAIN, "top1"): (393, 60.5, UPPER, "bot1"),
    (MAIN, "bot1"): (402, .5, CELLAR, "top1"),
    (CELLAR, "top1"): (97, 60.5, MAIN, "bot1"),
}


def _xy(value):
    x, y = map(float, value.split(","))
    if not (isfinite(x) and isfinite(y)):
        raise ValueError("non-finite position")
    return x, y


def _contains(path, x, y):
    # A terrain chunk's bounding box often spans both sides of a shaft.
    inside = False
    for (a, b), (c, d) in zip(path, path[1:] + path[:1]):
        if (b > y) != (d > y) and x < a + (y - b) * (c - a) / (d - b):
            inside = not inside
    return inside


def _tool(s):
    tools = [v for v in s["bag"]["tools"] if v["name"] == "Linecaster"]
    if len(tools) != 1 or any(type(tools[0][k]) is not bool for k in ("owned", "equipped")):
        raise ValueError("incomplete tool observation")
    tool = tools[0]
    if tool["equipped"] and not tool["owned"]:
        raise ValueError("inconsistent tool observation")
    return tool


def equipment(s, lure=0):
    """Return the verified live binding or STOP with the missing evidence.

    waters.lure echoes the requested filter, even with no equipped tool.
    A null slot can also mean that the game's tool cache is still updating.
    """
    try:
        if type(lure) is not int or lure not in range(3):
            return "STOP 鱼饵编号应为 0、1 或 2"
        tool, p, water = _tool(s), s["progress"], s["waters"]
        if not s["state"]["scene"] or water["scene"] != s["state"]["scene"]:
            return "STOP 工具槽观测与场景不符"
        if not tool["owned"]:
            return "STOP 尚未确认取得投线器"
        if lure == 1 and p.get("hasLavaLure") is not True:
            return "STOP 未确认熔岩饵，核对已交 22 种奖励"
        if lure == 2 and p.get("HasLocketLure") is not True:
            return "STOP 未确认蓝血饵，核对卧房拾取"
        if not tool["equipped"]:
            return "STOP 在长椅将投线器装入红色工具槽"
        if water.get("slot") not in SLOTS:
            return "STOP 离开长椅和工具菜单后复核实际投线器槽位"
        current = p.get("LinecasterToolState")
        if type(current) is not int or current not in range(3):
            return "STOP 无有效的 LinecasterToolState，不能推断鱼饵"
        if current != lure:
            return "STOP 在长椅把投线器换为" + LURES[lure] + "饵"
        return water["slot"]
    except (KeyError, TypeError, ValueError, AttributeError):
        return "STOP 缺少可核对的投线器数据"


class _Stop(Exception):
    pass


def plan(s, m):
    """Return a finite native-input candidate, DONE, or STOP and a reason."""
    try:
        return _Route(s, m).next()
    except _Stop as exc:
        return "STOP " + str(exc)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        return "STOP 庄园路线所需快照或选项不完整"


class _Route:
    def __init__(self, s, m):
        self.s, self.m = s, m
        self.goal, self.lure = m.get("goal", "rod"), m.get("lure", 0)
        if self.goal not in GOALS or type(self.lure) is not int or self.lure not in range(3):
            raise _Stop("不支持的庄园目标或饵料")
        q, self.room, self.near = s["state"], s["room"], s["near"]
        self.scene, raw = q["scene"], q["state"]
        if self.scene not in ROOMS or not raw.startswith(self.scene + " "):
            raise _Stop("超出堡垒回程与庄园路线")
        self.x, self.y = _xy(q["xy"])
        self.p, self.rows = s["progress"], s["map"]["rows"]
        if (self.room["scene"] != self.scene or self.near["scene"] != self.scene
                or s["map"]["room"] != self.scene or s["waters"]["scene"] != self.scene
                or dist((self.x, self.y), _xy(self.near["here"])) > 1.5
                or not isinstance(self.rows, list) or not self.rows):
            raise _Stop("场景、碰撞或位置观测不一致")
        if (q["connected"] is not True or q["current"] or q["remaining"] or q.get("key")
                or re.search(r"manual menu|safety|wrong room|input timeout|route stopped|error|disconnect",
                             str(s.get("last", "")), re.I)):
            raise _Stop("输入尚未结束、刚被中止或已断开")
        if re.search(r"Options|Remap|Quit|ExitTo|SaveProfile|Delete|ClearSave|MainMenu|Inventory|TitleScreen", raw, re.I):
            raise _Stop("处于菜单")
        paused = (q.get("autoPaused") is True and raw.startswith(self.scene + " PAUSED/pause ")
                  and raw.rstrip().endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
        if not paused and (not raw.startswith(self.scene + " PLAYING ") or "/pause" in raw or q.get("autoPaused")):
            raise _Stop("手动暂停或尚未恢复游玩")
        flags = q["flags"]
        if (re.search(r"\b(dead|hazard|trans|swim)\b", raw) or any(f in flags for f in "!HSB")
                or self.room["player"]["mode"] != "Off" or self.p["HeroCorpseMoneyPool"] != 0):
            raise _Stop("请先核对普通模式、受击、转场、水域及丝茧")
        hp, mx = map(int, re.search(r"\bhp(\d+)/(\d+)\b", raw).groups())
        if not 4 <= hp <= mx:
            raise _Stop("生命不足或异常")
        if self.p.get("DiscoveredLocation_Mansion") is not True or self.p.get("UnlockedBaySubmersible") is not True:
            raise _Stop("先核对庄园望远镜和泅海号解锁标记")
        if "G" not in flags:
            raise _Stop("空中位置须按当前地形单独复核")
        frame = q.get("frame")
        if type(frame) is not int or frame <= m.get("frame", -1):
            raise _Stop("庄园观测帧未更新，不能核实新物品或动作")
        m["frame"] = frame
        self.locked = not paused and " ok " not in raw
        self.tool = _tool(s)

    def step(self, tag, proposal, limit=3):
        attempts = self.m.setdefault("attempts", {})
        key = self.scene + "/" + tag
        if attempts.get(key, 0) >= limit or sum(attempts.values()) >= 85:
            raise _Stop("重试上限，复核" + tag)
        for sample in self.near["samples"]:
            if sample["risk"] > 0 and dist(_xy(sample["xy"]), (self.x, self.y)) < 4:
                raise _Stop("附近有伤害判定，复核" + tag)
        for foe in self.room["foes"]:
            if foe["live"] and foe["hp"] > 0 and dist(_xy(foe["xy"]), (self.x, self.y)) < 6:
                raise _Stop("附近有敌人，复核" + tag)
        attempts[key] = attempts.get(key, 0) + 1
        self.m["phase"] = tag
        return "here=" + self.scene + " " + proposal

    def walk(self, x, tag, wait=240):
        ms = min(6200, int(600 + abs(self.x - x) * 160))
        return self.step(tag, f"{ms}:~{x}:danger {wait}:-")

    def gate(self, name, keys):
        gx, gy, dest, entry = GATES[self.scene, name]
        candidates = [g for g in self.room["gates"] if g["name"] == name]
        if len(candidates) != 1:
            raise _Stop("无法确认当前门 " + name)
        gate = candidates[0]
        if (gate["to"] != dest or gate["gate"] != entry or gate["closed"] is not False
                or dist(_xy(gate["xy"]), (gx, gy)) > 1.5):
            raise _Stop("门未开放或目标变化 " + name)
        return self.step("过门 " + name, keys + " 1460:-", 2)

    def solid(self, x, y):
        for row in self.rows:
            if row["trigger"] or row["layer"] not in {"Terrain", "Soft Terrain", "Hero Only"}:
                continue
            l, b, r, t = row["bounds"]
            paths = row.get("paths")
            if (l <= x <= r and b <= y <= t
                    and (not paths or any(_contains(path, x, y) for path in paths))):
                return True
        return False

    def next(self):
        scene, p = self.scene, self.p
        if self.locked:
            if scene == SUB:
                raise _Stop("在航图核对盐沫庄园高亮，不能根据站点序号确认")
            if scene == MAIN:
                raise _Stop("核对斯克拉奇对话、捕捞者仪式选项及领取提示")
            raise _Stop("剧情、交互或菜单中，先核对画面")
        if self.goal == "ship" and scene == SUB:
            return "DONE"
        if self.goal == "rod" and self.tool["owned"]:
            return "DONE"
        if self.goal == "locket" and p.get("HasLocketLure") is True:
            return "DONE"
        if self.goal == "locket" and p.get("BayMansionAttendantGaveKey") is not True:
            raise _Stop("先交 36 种并向斯克拉奇领取卧房钥匙")
        if self.goal == "ready" and equipment(self.s, self.lure) in SLOTS:
            return "DONE"
        if scene in (TOWER, SHRINE, HALL, RAMPART, DOCK):
            return self.fort()
        if self.goal == "ship":
            raise _Stop("回艇目标仅适用于堡垒返程")
        if scene == SUB:
            if not 19 <= self.x <= 29 or not 6 <= self.y <= 10:
                raise _Stop("驾驶舱位置待核对")
            if self.goal == "ready" and self.tool["owned"]:
                if abs(self.x - 23.94) > .5:
                    return self.walk(23.94, "艇内长椅")
                return equipment(self.s, self.lure)
            if any(g["name"] == "top1" and g["to"] == OUT for g in self.room["gates"]):
                raise _Stop("已停靠庄园，核对 x22 顶舱出口")
            if abs(self.x - 27.6) > .6:
                return self.walk(27.6, "驾驶台")
            if not self.near["prompt"]:
                raise _Stop("未见航行提示")
            return self.step("仅打开航图", "check=27,28.2,6,10,4,1 70:u 1850:-", 1)
        if scene == OUT:
            return self.outside()
        if scene == UPPER:
            return self.upper()
        if scene == MAIN:
            return self.interior()
        raise _Stop("地下室为支线，沿左井回到右上出口 (97,60.5)")

    def fort(self):
        x, y = self.x, self.y
        if self.scene == TOWER:
            if 26.35 <= x <= 42 and 13.3 <= y <= 42:
                return self.walk(31.6, "瞭望塔下井", 2110)
            if 26 <= x <= 33.4 and 3 <= y <= 4.3:
                return self.gate("bot1", "1370:~35.1:scene")
        elif self.scene == SHRINE:
            if 2 <= x <= 13 and 48 <= y <= 49.5:
                if self.solid(7.8, 49.5) or self.solid(14.4, 41):
                    raise _Stop("08 钥匙门或薄板仍挡住回路")
                return self.walk(14.6, "下到左门走廊", 1150)
            if 0 <= x <= 17.7 and 32 <= y <= 33.5:
                return self.gate("left1", "2870:l:scene")
        elif self.scene == HALL:
            if 49 <= x <= 66 and 82 <= y <= 83.5:
                return self.walk(47.4, "下到第二层", 800)
            if 37 <= x <= 57 and 76 <= y <= 77.5:
                return self.walk(35.4, "下到第三层", 800)
            if 6 <= x <= 46 and 69 <= y <= 70.5:
                return self.walk(47.65, "向右下到米戈层", 1100)
            if 12 <= x <= 59 and 12 < y <= 55.4 and (x < 24 or y > 54):
                return self.walk(18.65, "避开底刺直落左井", 2260)
            if 33 <= x <= 46 and 3 <= y <= 4.3:
                return self.step("长椅左阶", "2590:~33.7 240:- check=33,34.2,3,4.3,4,1 246:lj 480:~30.7 740:-:control")
            if 0 <= x < 33 and 4 <= y <= 5.5:
                if x > 6:
                    return self.walk(3.5, "左下门前")
                return self.gate("left1", "1190:l:scene")
        elif self.scene == RAMPART:
            if 366 < x <= 400 and 152.9 <= y <= 160.6:
                if x > 367:
                    return self.walk(366.6, "回到高台左缘", 710)
            raise _Stop("06 出外墙后钩爪、开伞向左，核对 x296 的 bot3 后再落下")
        elif self.scene == DOCK:
            if 323.5 <= x <= 335 and 9 <= y <= 12:
                if abs(x - 329.1) > .42:
                    return self.walk(329.1, "舱口", 1280)
                return self.gate("bot_sub", "70:d 1900:-:scene")
        raise _Stop("堡垒回程未知落点，按 MANOR.md 复核")

    def outside(self):
        x, y = self.x, self.y
        if 306.8 <= x <= 309.6 and 9 <= y <= 11.8:
            if abs(x - 308.78) > .3:
                return self.walk(308.78, "艇首")
            return self.step("跳上左岸", "480:rj 550:r:x>316.64 170:~316.64:land 740:-:control")
        if 315 <= x <= 345.4 and 8 <= y <= 9.7:
            if abs(x - 335.75) > .48:
                return self.walk(335.75, "外墙调查处")
            raise _Stop("核对调查提示和挂物位置，沿外墙借力到左檐 x304..310、y54.6")
        if 303 <= x <= 314.8 and 54 <= y <= 56.1:
            if x < 309.9:
                return self.walk(310.3, "左檐起跳点")
            return self.step("左檐台阶", "60:j 420:rj 940:~316.04 820:-:control")
        if 315 <= x <= 331 and 56 < y <= 57:
            if x < 330:
                return self.walk(330.34, "上层门前台阶")
            return self.step("越一级台阶", "180:j 60:rj 430:~332.64 780:-:control")
        if 331 <= x <= 339.5 and 57 < y <= 59:
            return self.gate("right2", "1490:r:scene")
        if 325.5 <= x <= 336.5 and 42 < y <= 43.7:
            return self.gate("right3", "1780:r:scene")
        if 400.5 <= x <= 417.45 and 56 <= y <= 59:
            if x < 415:
                return self.walk(415.6, "右檐")
            raise _Stop("远跳避开右檐尖刺，左游至 x404，复核两段竖隙")
        if 391 <= x <= 413 and 26 <= y <= 28:
            if x > 393.25:
                return self.walk(392.2, "右侧单向墙")
            if self.solid(390.45, 27):
                return self.step("从右侧破墙", "80:la 420:-", 2)
            return self.gate("left2", "1190:l:scene")
        raise _Stop("外墙或水路需根据挂物、刺和实时地形复核")

    def upper(self):
        x, y = self.x, self.y
        if self.goal == "locket" and y > 69:
            return self.bedroom()
        if not (325 <= x <= 418 and 65.9 <= y <= 68.5):
            raise _Stop("先下到长椅所在层")
        if x < 351:
            if x < 350:
                return self.walk(350.34, "长椅左阶")
            return self.step("从左上一级", "280:j 200:rj 390:~352.64 800:-:control")
        if self.tool["owned"] or self.goal in {"bench", "locket"}:
            if x > 395.1 and not self.solid(393, 64.5):
                raise _Stop("活板已打开，须跳过 x391..395 缺口")
            if x > 365:
                if x > 366:
                    return self.walk(365.7, "长椅右阶")
                return self.step("从右上一级", "280:j 200:lj 390:~363.35 800:-:control")
            if self.goal == "locket":
                return self.bedroom()
            if abs(x - 358.08) > .55:
                return self.walk(358.08, "长椅")
            if self.goal == "bench" and self.near["prompt"]:
                return "DONE"
            if self.goal == "ready":
                return equipment(self.s, self.lure)
            raise _Stop("核对长椅交互提示")
        if x < 365 and self.room["player"].get("respawnScene") != UPPER:
            if abs(x - 358.08) > .55:
                return self.walk(358.08, "首次靠近长椅")
            raise _Stop("先坐长椅，复核 respawnScene 后向右")
        if x < 389.9:
            return self.walk(390.2, "活板左侧")
        if x < 395 and not self.solid(393, 64.5):
            return self.gate("bot1", "710:~393:scene 1250:-:scene")
        if x < 414:
            return self.walk(415, "上层右出口")
        return self.gate("right1", "990:r:scene")

    def interior(self):
        x, y = self.x, self.y
        returning = self.goal in {"bench", "locket"} or self.tool["owned"]
        if 387.8 <= x <= 407.5 and 26 <= y <= 28:
            if abs(x - 388.91) > .25:
                return self.walk(388.91, "右井底")
            return self.step("右翻上第一台", "695:rj:lock 1100:-:control 100:-", 2)
        if 390.3 <= x <= 395.95 and 33.6 <= y <= 35:
            if returning:
                if abs(x - 393.31) > .27:
                    return self.walk(393.31, "第一台右边")
                return self.step("向右翻上第二台", "695:rj:lock 1100:-:control 100:-", 2)
            if abs(x - 390.66) > .27:
                return self.walk(390.66, "第一台左边")
            return self.step("左翻至大厅", "695:lj:lock 1100:-:control 100:-", 2)
        if 338.4 <= x <= 387.55 and 39.85 <= y <= 41.4:
            if returning:
                if x < 386.8:
                    return self.walk(387.08, "大厅回右井")
                return self.step("向右落到第一台", "610:r:x>391.39 760:-:control 85:-", 2)
            if abs(x - 361.08) > .55:
                return self.walk(361.08, "斯克拉奇")
            if not self.near["prompt"] or not any(
                    re.match(r"^361\.\d+,42\.\d+ Bay Mansion Attendant\|", line)
                    for line in self.near["active"]):
                raise _Stop("核对废墟事件及斯克拉奇提示，背景 NPC 不算")
            return self.step("仅发起斯克拉奇对话", "check=360.5,361.7,39.8,41.5,4,1 70:u 930:-", 1)
        if 395 <= x <= 398.6 and 39.85 <= y <= 41.4:
            if not returning:
                return self.walk(393.31, "从右台下到第一台", 850)
            if x > 395.45:
                return self.walk(395.18, "右台左边")
            return self.step("左翻至踏板下层", "695:lj:lock 1100:-:control 100:-", 2)
        if 387.6 <= x <= 391.3 and 46.3 <= y <= 47.7:
            if not returning:
                return self.walk(393.31, "从左台下到第一台", 1060)
            if abs(x - 389.1) > .26:
                return self.walk(389.1, "顶门踏板前")
            return self.step("右翻上踏板", "695:rj:lock 1100:-:control 100:-", 2)
        if 390.2 <= x <= 395.8 and 52.8 <= y <= 54.6:
            if not returning:
                return self.walk(397, "从顶门下到右台", 1120)
            if abs(x - 393.18) > .33:
                return self.walk(393.18, "踩顶门踏板", 750)
            if self.solid(393, 57.3):
                raise _Stop("踏板上方活板仍关闭")
            if self.room["player"].get("hasDoubleJump") is not True:
                raise _Stop("上层通道需要二段跳")
            return self.gate("top1", "406:j 72:- 430:j:scene")
        raise _Stop("大厅下层和地下室为支线，复核 MANOR.md")

    def bedroom(self):
        x, y = self.x, self.y
        if 351 <= x <= 365 and 67 <= y <= 68.4:
            if abs(x - 362.51) > .2:
                return self.walk(362.51, "长椅右侧竖缝")
            if (self.room["player"].get("hasDoubleJump") is not True
                    or any(self.solid(x + dx, y0) for dx in (-.26, .26) for y0 in range(70, 80))):
                raise _Stop("无法确认竖缝净空和二段跳能力")
            return self.step("竖缝顶端偏左", "check=362.29,362.73,67.2,67.9,4,1 400:j 65:- 365:j 275:~360.4 850:-:control", 2)
        if 354.3 <= x <= 361.8 and 76.3 <= y <= 77.6:
            if x < 361.2:
                return self.walk(361.49, "卧房层下方")
            return self.step("向右翻上卧房层", "695:rj:lock 1100:-:control 100:-", 2)
        if 363.5 <= x < 391.5 and 83 <= y <= 84.7:
            if x < 389.1:
                return self.walk(389.5, "卧房门锁")
            if self.solid(390.5, 84.2):
                raise _Stop("确认卧房钥匙提示，解锁后重新观测")
            return self.walk(394, "穿过卧房门")
        if 391.5 <= x <= 417.4 and 83 <= y <= 84.7:
            if abs(x - 410.44) > .54:
                return self.walk(410.44, "蓝血饵")
            raise _Stop("核对 Mansion Locket 拾取提示，等待 HasLocketLure")
        raise _Stop("卧房在上层右侧，先核对高度")
