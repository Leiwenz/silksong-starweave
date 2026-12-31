"""Pure planner for the submersible, the east door and the Fort 06 crane.

The caller owns all observations and may submit one bounded proposal at a time.
See FORT01.md for route goals, measured segments and unverified joins.
"""

import math
import re

SUB, DOCK, EAST, CRANE = "Bay_Submersible", "Bay_Fort_01", "Bay_Fort_02", "Bay_Fort_06"
OBSERVE = "room near scan read=BaySub,Bay_Fort_06_shortcut_progress,HeroCorpseMoneyPool"
GOALS = ("02", "sub", "06", "roundtrip")
SHORTCUT = "Bay_Fort_06_shortcut_progress"
HATCH = "774:~22.02 354:- 443:j 66:- 436:j 4500:-:in=Bay_Fort_01 480:- 2000:-:control 175:-"
EXIT = "385:l " + HATCH
ACROSS = ("330:rj 478:rc 136:r 312:rj 1580:rc:x>370 167:rj 684:rc:x>383 "
          "166:rj 420:rc 1210:*r:scene 1460:-:control 356:-")
BOARDS = "273:rj 1710:*r:scene 355:- 2860:-:control 273:-"
EAST_DOOR = "2300:r:scene 4590:-:in=Bay_Fort_02 4570:-:control 195:-"
LEVER = "1190:~324.85 85:- check=324.5,325.4,21.3,21.9,3,1 82:la 670:-"
DESCEND = "2650:~317.62 1650:-:scene 4500:-:in=Bay_Fort_01 480:- 2000:-:control 175:-"
BOARD = "411:rj 65:r 402:rj 960:~329.05 680:-:land 240:- 3000:-:in=Bay_Submersible 1150:-:control"
REST = "465:~24.1 290:- check=23.65,24.35,8.1,8.7,3,1 92:u 1690:-"
STERN = "323:lj 80:l 275:lj 735:~325.26 780:-:land 120:-"
RECOVER = "2900:r:x>319.45 415:rj 65:r 310:rj 390:~325.8 950:-:land 120:-"
LOAD = "401:j 47:- 355:j 75:lj 416:lc 1450:-"
# A separate pause after firing caused a fall below the climbable wall.
FIRE = ("92:j 720:- check=320.8,321.55,35.9,37.7,4,0 "
        + "377:rj 108:r " * 4 + "2250:-:in=Bay_Fort_06 780:-")
CLIFF = ("410:~321.3 115:- check=321,321.65,4.35,4.95,4,1 "
         "175:lj 228:j 58:- 188:j 248:rj 180:r:wall 84:r check=320.6,321.3,12.7,14.3,4,0 "
         "209:lj 180:j 65:- 262:j 154:rj 570:~320.3 730:-:land "
         "check=319.6,320.9,21.3,21.9,4,1 650:*r")
GULLS = "365:*u 2780:!hold 1160:* 390:-"
_CANNON = re.compile(
    r"^([-\d.]+),([-\d.]+) Cannon Crane Platform/Cannon Platform/Plat Collider/"
    r"Pirate_Cannon_Mounted \(5\)\|cannon_control\|([^|\r\n]+)\r?$", re.M)


class _Stop(Exception):
    pass


def _require(ok, reason):
    if not ok:
        raise _Stop(reason)


def _xy(text):
    x, y = map(float, text.split(","))
    _require(math.isfinite(x) and math.isfinite(y), "坐标或速度无效")
    return x, y


def _gate(room, name, dest, entry, hatch=False):
    # The hatch can be inactive until the hero approaches its open range.
    result = [g for g in room["gates"] if g["name"] == name and g["to"] == dest
              and g["gate"] == entry and not g["door"] and (hatch or g["closed"] is False)]
    _require(len(result) == 1, "未确认通道 " + name)
    return _xy(result[0]["xy"])


def _cannon(snapshot):
    rows = _CANNON.findall(snapshot["fsms"])
    _require(len(rows) == 1, "未识别唯一的吊炮")
    x, y, state = rows[0]
    _require(math.dist(_xy(x + "," + y), (312.52, 14.17)) < .35, "吊炮尚未放到实录位置")
    return state


class _Route:
    def __init__(self, s, memory):
        self.s, self.goal = s, memory.get("fort01_goal", "02")
        _require(self.goal in GOALS, "未知堡垒路线目标")
        q, room, near = s["state"], s["room"], s["near"]
        self.room, self.progress = room, s["progress"]
        self.scene, raw, self.frame = q["scene"], q["state"], q["frame"]
        _require(self.scene in (SUB, DOCK, EAST, CRANE) and room["scene"] == near["scene"] == self.scene
                 and raw.startswith(self.scene + " "), "房间不在路线内或观测不同步")
        _require(q["connected"] is True and q["current"] == q["key"] == "" and q["remaining"] == 0,
                 "控制器断开或仍有输入")
        auto = q["autoPaused"] is True and raw.startswith(self.scene + " PAUSED/pause ") and raw.endswith(
            "/NewPauseMenuScreen/Container/Controls/ContinueButton")
        self.auto = auto
        _require(auto or (q["autoPaused"] is False and raw.startswith(self.scene + " PLAYING ")
                         and "/pause" not in raw), "手动暂停或角色尚未就绪")
        _require(not re.search(r"Options|Remap|ClearSave|Delete|SaveProfile|Quit|Inventory| dead| hazard| trans", raw),
                 "菜单或危险状态")
        _require(not re.search(r"manual menu|input timeout|safety |disconnect|wrong room|error |route stopped",
                               s.get("last", ""), re.I), "上段输入已中止")
        self.x, self.y = _xy(q["xy"])
        _require(math.dist((self.x, self.y), _xy(near["here"])) < 1.25, "附近观测已经过期")
        self.speed = math.hypot(*_xy(q["velocity"]))
        self.flags = q["flags"]
        self.ground = "G" in self.flags
        self.swim = "S" in self.flags and " swim" in raw
        self.control = " ok " in raw
        self.hp, self.maximum = map(int, re.search(r"\bhp(\d+)/(\d+)\b", raw).groups())
        _require(3 <= self.hp <= self.maximum and not set("!HB") & set(self.flags)
                 and self.progress["HeroCorpseMoneyPool"] == 0, "生命不足、角色受伤或有遗失念珠")
        self.player = room["player"]
        _require(room["movement"] == "native" and self.player["mode"] == "Off" and " Hunter_v3 " in raw,
                 "实录只适用于原生移动的普通模式猎人三阶")
        self.meta = memory.setdefault("fort01", {"goal": self.goal})
        _require(self.meta["goal"] == self.goal, "更换目标后请使用独立路线记录")
        _require(type(self.frame) is int and self.frame > self.meta.get("frame", -1), "观测帧未更新")
        self.last = self.meta.get("stage")

    def step(self, tag, keys, limit=2):
        counts = self.meta.setdefault("attempts", {})
        _require(counts.get(tag, 0) < limit and sum(counts.values()) < 24, "动作重试达到上限 " + tag)
        counts[tag] = counts.get(tag, 0) + 1
        self.meta.update(stage=tag, frame=self.frame)
        # Guard the observed position even if a caller submits an earlier proposal.
        dx, dy = (.9, .9) if self.swim else (.38, .48)
        check = (f"check={self.x-dx:.2f},{self.x+dx:.2f},{self.y-dy:.2f},{self.y+dy:.2f},"
                 f"{self.hp},{int(self.ground)}")
        return f"here={self.scene} normal trace {check} {keys}"

    def standing(self):
        _require(self.ground and not self.swim and self.control and self.speed < 1.8, "尚未站稳或回控")

    def opened(self):
        v = self.progress[SHORTCUT]
        _require(type(v) in (float, int) and v in (0, 1), "吊炮进度未确认稳定")
        return v == 1

    def docked(self):
        _require(self.progress["UnlockedBaySubmersible"] is True
                 and self.progress["BaySubmersibleLocation"] == 6, "潜艇未确认停靠堡垒")

    def cabin(self):
        self.docked()
        _gate(self.room, "top1", DOCK, "bot_sub")
        x, y = self.x, self.y
        landed = self.ground and self.control and self.speed < 1.0 and 21.45 <= x <= 24.45 and 8.1 <= y <= 8.65
        seated = (abs(x - 23.94) < .22 and abs(y - 8.73) < .2 and not self.ground and "F" in self.flags
                  and not self.control and self.speed < 1 and self.player["respawnScene"] == SUB)
        if self.goal in ("sub", "roundtrip"):
            _require(self.last in ("登艇", "休息"), "缺少本次返艇动作")
            if self.goal == "sub":
                _require(landed, "尚未在艇内落稳")
                return "DONE"
            if self.last == "登艇":
                _require(landed and abs(x - 22) <= .35, "尚未站稳在舱口下方")
                return self.step("休息", REST, 1)
            _require(seated and self.hp == self.maximum, "没有确认长椅恢复")
        _require(self.hp >= 4 and (landed or seated), "艇内位置不符合出舱记录")
        _require(self.player["hasDoubleJump"] is True, "缺少二段跳")
        if self.goal != "02":
            _require(self.opened(), "未开放吊炮捷径")
        return self.step("出舱", EXIT if seated else HATCH, 1)

    def gulls(self):
        _require(isinstance(self.room["foes"], list), "缺少敌人观测")
        for foe in self.room["foes"]:
            _require(type(foe["live"]) is bool and type(foe["hp"]) is int, "敌人状态不完整")
            if foe["live"] and foe["hp"] > 0:
                fx, fy = _xy(foe["xy"])
                if 315 <= fx <= 342 and 17 < fy < 29:
                    return True
        return False

    def retreat(self):
        x, y = self.x, self.y
        _gate(self.room, "bot1", DOCK, "top1")
        self.standing()
        _require(319.4 <= x <= 337 and abs(y - 21.57) < .3, "未在拉杆平台")
        _require(not self.gulls(), "先清理拉杆平台附近的敌人")
        if not self.opened():
            _require("Cannon Crane Platform/Bay Pirate Lever" in self.s["shapes"], "捷径拉杆未确认")
            if x > 334:
                return self.step("靠近拉杆", "870:~332.88 160:-")
            return self.step("拉杆", LEVER, 1)
        return self.step("下落", DESCEND, 1)

    def home(self):
        _require(self.opened(), "返艇前未确认捷径")
        hx, hy = _gate(self.room, "bot_sub", SUB, "top1", hatch=True)
        _require(abs(hx - 329.1) < .55 and 5.5 < hy < 8, "潜艇舱盖与实录不符")
        _require(self.swim and 315.25 <= self.x <= 319.7 and 4.3 < self.y < 6 and self.speed < 4.5,
                 "不在已知返艇水面")
        _require(self.player["hasDoubleJump"] is True, "缺少二段跳")
        return self.step("登艇", BOARD)

    def east(self):
        self.standing()
        x, y = self.x, self.y
        if self.scene == EAST:
            _gate(self.room, "left2", DOCK, "right1")
            _require(self.last in ("跨水", "木板", "右门") and 1 <= x <= 6 and abs(y - 15.57) < .4,
                     "未确认从堡垒 01 右门进入 02")
            return "DONE"
        _require(self.scene == DOCK and self.hp >= 4, "起点不在堡垒码头或生命不足")
        _gate(self.room, "right1", EAST, "left2")
        if 332.2 <= x <= 333.3 and 9.6 < y < 11:
            _require(self.player["hasDash"] and self.player["hasDoubleJump"], "缺少跨水能力")
            return self.step("跨水", ACROSS)
        if 386.65 <= x <= 388 and abs(y - 9.57) < .3:
            return self.step("木板", BOARDS)
        if 396.6 <= x <= 400 and abs(y - 11.57) < .3:
            return self.step("右门", EAST_DOOR)
        raise _Stop("未知的堡垒码头东侧落点")

    def shortcut(self):
        _require(self.opened() and self.hp >= 4, "吊炮捷径未开放或生命不足")
        _gate(self.room, "top1", CRANE, "bot1")
        x, y = self.x, self.y
        cannon = _cannon(self.s)
        if cannon == "Ready":
            _require(math.dist((x, y), (312.52, 15.4)) <= .28 and self.speed < .8
                     and "F" in self.flags and not self.swim, "未确认进入吊炮并停稳")
            _require(self.player["hasWalljump"] is True, "缺少蹬墙能力")
            return self.step("发射", FIRE, 1)
        _require(cannon == "Idle", "吊炮状态尚未稳定")
        _require(self.player["hasDoubleJump"] and self.player["hasDash"], "缺少进入吊炮的能力")
        if self.swim and 304 <= x <= 319.7 and 4.3 < y < 6 and self.speed < 4.5:
            return self.step("回到艇尾", RECOVER)
        self.standing()
        if 332.2 <= x <= 333.4 and 9.6 < y < 11:
            return self.step("艇尾", STERN)
        if 324.65 <= x <= 326.8 and 9.55 < y < 10.95:
            if abs(x - 325.79) > .22:
                return self.step("对准吊炮", "380:~325.8 155:-")
            return self.step("入炮", LOAD, 3)
        raise _Stop("未在吊炮实录起点")

    def platform(self):
        _gate(self.room, "bot1", DOCK, "top1")
        _require(self.opened() and self.hp >= 4, "返程缺少捷径证据或血量不足")
        x, y = self.x, self.y
        if 321 <= x <= 323.65 and abs(y - 4.6) <= .3:
            self.standing()
            _require(self.player["hasDoubleJump"] and self.player["hasWalljump"], "缺少翻檐能力")
            return self.step("翻檐", CLIFF)
        _require(self.last in ("翻檐", "清场") and 319.5 <= x <= 335.9 and abs(y - 21.57) < .33,
                 "未确认回到拉杆平台")
        if self.gulls():
            _require(self.speed < 1.8 and (self.control or self.auto)
                     and (self.ground or self.flags == ""), "上层战斗起点不稳定")
            return self.step("清场", GULLS)
        self.standing()
        return "DONE"

    def next(self):
        if self.goal == "roundtrip" and not self.last:
            _require(self.scene == CRANE, "完整往返必须从 06 拉杆台出发")
        if self.scene == SUB:
            return self.cabin()
        if self.goal == "02":
            return self.east()
        returning = self.goal == "06" or (self.goal == "roundtrip"
                                          and self.meta.get("attempts", {}).get("出舱"))
        if self.scene == DOCK:
            self.docked()
            if self.goal == "roundtrip" and not returning:
                _require(self.last in ("下落", "登艇"), "没有本轮下落记录")
            return self.shortcut() if returning else self.home()
        _require(self.scene == CRANE, "当前房间不在捷径路线上")
        if not returning:
            self.docked()
            return self.retreat()
        # Starting at the original lever cannot satisfy a requested return.
        _require(self.last in ("发射", "翻檐", "清场"), "没有本轮吊炮返程记录")
        return self.platform()


def plan(s, memory):
    """Use memory['fort01_goal'] to select 02, sub, 06 or roundtrip."""
    try:
        return _Route(s, memory).next()
    except _Stop as exc:
        return "STOP " + str(exc)
    except (AttributeError, KeyError, IndexError, ValueError, TypeError, OverflowError):
        return "STOP 堡垒观测数据不完整"
