"""Pure, bounded route suggestions for Bay_Fort_02 on the native Hunter_v3.

Individual jumps were measured in fort02-*.csv. The checks and the joins between
the recordings still need a continuous playthrough. No game or controller I/O.
"""

import math
import re

OBSERVE = "room near read=HeroCorpseMoneyPool,hasSuperJump"
ROOM = "Bay_Fort_02"
EXIT = "Bay_Fort_06"

# During a wall jump, steering back towards the same wall gives about +5.3 y.
# The lower shaft timings are estimates from the CSV, including two rebounds.
LOWER = (
    "1610:~10.64 163:- check=10.35,10.91,15.3,15.8,4,1 "
    "4270:%45.05 731:r 192:rj 627:lj 148:l check=11.2,11.9,46,51,4,0 "
    + "379:lj 94:l " * 7
    + "check=11.2,11.9,72,78.8,4,0 366:rj 735:r 588:~21.1 800:-:land"
)
SMALL = (
    "1800:~26.49 146:- check=26.16,26.82,75.32,75.82,4,1 "
    "392:j 65:- 426:rj 625:~30.52 620:-:land 270:-"
)
LEFT = (
    "395:lj 63:l 435:lj 520:l:wall 105:l check=20.65,21.2,87.5,91.7,4,0 "
    + "380:lj 105:l " * 3
)
# At y104 a rightward jump clears the lip at x28.58. The spikes underneath
# reach y106.84, and the spikes above the left wall begin at y114.26.
MIDDLE = "check=20.65,21.2,103.8,107.9,4,0 389:rj 66:r 419:rj 550:~31.12 1230:-:land 120:-"
RIGHT = (
    "391:rj 66:r 410:rj 298:r:wall 88:r check=37.4,38,116.6,119.1,4,0 "
    "380:rj 105:r 380:rj 105:r"
)
# F at x37.72 y128.10 was followed by a native ledge climb to x38.65.
LEDGE = "check=37.35,39.5,127.8,130,4,0 780:-:land 112:-"
TOP = (
    "950:~44.42 135:- check=43.7,45,129.2,130.1,7,1 "
    "392:j 65:- 275:j 173:lj 720:~40.7 760:-:land "
    "check=39.7,41.4,137.3,137.9,4,1 755:*l"
)
FIGHT = "305:lj 85:l 1600:!hold 2400:*l:x<11 1250:!hold 100:-"
CROSS = "2200:l:scene 4500:-:in=Bay_Fort_06 480:- 2000:-:control 175:-"


def _xy(value):
    x, y = map(float, value.split(","))
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError
    return x, y


def _choose(s, x, y, flags, hp, silk):
    ground = "G" in flags
    wall = "C" in flags or "W" in flags
    room = s["room"]
    enemies = [_xy(f["xy"]) for f in room["foes"] if f["live"] and f["hp"] > 0]
    if not ground:
        if wall and 20.65 <= x <= 21.2 and 103.8 <= y <= 107.9:
            return "middle", MIDDLE
        if 37.35 <= x <= 39.5 and 127.8 <= y <= 130:
            return "ledge", LEDGE
        return "air", "STOP 悬空位置不在已知接力点"
    if 1 <= x <= 10.91 and 15.3 <= y <= 15.8:
        if not silk or s["progress"].get("hasSuperJump") is not True:
            return "lower", "STOP 缺少蓄力升腾能力或丝"
        return "lower", LOWER
    if 15.3 <= x <= 33.8 and 75.32 <= y <= 75.82:
        if any(14 <= fx <= 35 and 72 <= fy <= 81 for fx, fy in enemies):
            return "platform-fight", "1560:!hold 700:-:land"
        return "small", SMALL
    if 29.65 <= x <= 31.95 and 82.85 <= y <= 83.32:
        if abs(x - 30.45) > .18:
            return "align-left", "405:~30.45 135:-"
        return "left", LEFT + MIDDLE
    if 28.9 <= x <= 33.3 and 109.04 <= y <= 109.54:
        if abs(x - 31.05) > .22:
            return "align-right", "530:~31.05 135:-"
        return "right", RIGHT + " " + LEDGE
    if 38.25 <= x <= 46.7 and 129.3 <= y <= 129.9:
        if hp < 7:
            return "heal", "1400:b 850:-" if silk >= 9 else "STOP 上层战斗前血量与丝不足"
        return "top", TOP
    if 0 <= x <= 42.3 and 137.3 <= y <= 137.9:
        if any(134 < fy < 146 for _, fy in enemies):
            if 32.5 <= x <= 35.4:
                return "fight", FIGHT
            return "fight", "1720:! 725:-:land"
        if any(g["name"] == "left1" and g["to"] == EXIT and not g["closed"]
               for g in room["gates"]):
            if x > 16:
                return "exit-approach", "4120:~11.76 135:-"
            return "exit", CROSS
        return "exit", "STOP 未确认左上出口"
    return "unknown", "STOP 位置超出堡垒二号房的已知落点"


def plan(s, m):
    """Return a finite next segment, DONE on observed arrival, or a reason to stop."""
    try:
        q, room, near = s["state"], s["room"], s["near"]
        scene, raw = q["scene"], q["state"]
        if room["scene"] != scene or near["scene"] != scene or not raw.startswith(scene + " "):
            return "STOP 观测房间不一致"
        if scene == EXIT:
            return "DONE"
        if scene != ROOM:
            return "STOP 未在堡垒二号房"
        if not q["connected"] or q["current"] or q["remaining"]:
            return "STOP 控制器断开或仍有未完成输入"
        if any(k in str(s.get("last", "")).lower() for k in
               ("manual menu", "safety ", "input timeout", "disconnect", "wrong room", "error ")):
            return "STOP 上段输入已中止"
        paused = "PAUSED" in raw or "/pause" in raw
        if paused and not (q["autoPaused"] and raw.endswith(
                "/NewPauseMenuScreen/Container/Controls/ContinueButton")):
            return "STOP 手动暂停或正在操作菜单"
        if (not paused and " PLAYING " not in raw) or re.search(
                r"Remap|OptionsScreen|OptionsMenu|Quit|ClearSave|SaveProfile|Delete|Inventory", raw):
            return "STOP 非游玩状态"
        if any(k in raw for k in (" dead", " hazard", " swim", " trans")) or (not paused and " ok " not in raw):
            return "STOP 角色失去控制"
        flags = q["flags"]
        hp, silk = map(int, re.search(r"\bhp(\d+)/\d+ silk(\d+)\b", raw).groups())
        if hp < 4 or any(k in flags for k in "H!S") or s["progress"]["HeroCorpseMoneyPool"] != 0:
            return "STOP 血量不足、受伤或存在待回收丝茧"
        player = room["player"]
        if (room["movement"] != "native" or " Hunter_v3 " not in raw or player["mode"] != "Off"
                or not player["hasWalljump"] or not player["hasDoubleJump"]):
            return "STOP 角色配置不符合堡垒实录"
        x, y = _xy(q["xy"])
        if math.dist((x, y), _xy(near["here"])) > 1:
            return "STOP 附近观测与当前位置不一致"
        tag, action = _choose(s, x, y, flags, hp, silk)
        if action.startswith("STOP"):
            return action
        attempts = m.setdefault("fort02", {})
        attempts[tag] = attempts.get(tag, 0) + 1
        if attempts[tag] > 3:
            return "STOP 同一段已尝试三次"
        return "normal trace " + action
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
        return "STOP 观测数据不足"
