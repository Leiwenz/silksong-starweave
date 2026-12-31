"""Pure, one-observation planner for the two cannons and rigging in Bay_Fort_06."""
from __future__ import annotations

import math
import re

from Atlas.Pilot import navigator as nav

ROOM, TARGET = "Bay_Fort_06", "Bay_Fort_12"
OBSERVE = "room near map scan read=BaySub,Bay_Fort_06_shortcut_progress,HeroCorpseMoneyPool,hasSuperJump"
# Reference points identify objects, never change the character's position.
RINGS = {
    27: (358.12, 26.66), 46: (351.87, 45.89),
    72: (353.17, 72.44), 78: (364.29, 78.42), 86: (352.10, 86.54),
    93: (360.33, 93.60), 98: (346.24, 98.03), 113: (347.47, 113.32),
    119: (342.63, 118.99), 123: (334.30, 123.82), 124: (347.50, 124.03),
    129: (339.49, 129.05),
    134: (345.02, 134.23), 137: (334.67, 136.89), 142: (330.70, 142.40),
    145: (340.43, 145.29),
}
CANNONS = {
    1: ("Pirate_Cannon_Mounted", (386., 78.23), (386., 79.46)),
    2: ("Pirate_Cannon_Mounted (2)", (375.15, 102.33), (375.15, 103.56)),
}
GATE_KEYS = "1980:r:scene 4500:-:in=Bay_Fort_12 480:- 2000:-:control 175:-"
FIRST_STEP = "368:rj 65:r 390:*r 870:~388.7 120:-"
# Each leg starts only on a newly observed, attached ring.
SWINGS = {
    # cross2 began in hazard recovery. This dismount remains a candidate only.
    27: (None, "445:rj 40:r 468:rj 315:rc 1160:r:x>374.8 1350:-:control 130:-"),
    72: (78, "445:rj 310:rs 850:-"),
    78: (86, "450:lj 50:l 380:lj 320:ls 865:-"),
    86: (93, "430:j 59:- 304:rj 270:rs 880:-"),
    93: (None, "445:rj 40:r 468:rj 315:rc 460:r 220:-"),
    113: (119, "431:j 270:ls 720:-"),
    119: (124, "431:j 315:rs 690:-"),
    124: (129, "431:j 315:ls 690:-"),
    129: (137, "430:j 54:- 345:rj 310:ls 790:-"),
    137: (145, "430:j 54:- 358:j 310:rs 810:-"),
    145: (None, "445:rj 40:r 468:rj 315:rc 1030:r:x>357.46 1320:-:control 130:-"),
}
_LINE = re.compile(r"^(-?[\d.]+),(-?[\d.]+) ([^|]+)\|([^|]+)\|([^|]+)$")
_BOX = re.compile(r"^Interactive Object\* ([\d.]+),([\d.]+) ([\d.]+),([\d.]+) [^|]*/Harpoon Ring Bay(?: \(\d+\))?$")


def _require(condition, message):
    if not condition:
        raise nav.Unsafe(message)


def _gate(room, name, target, entry):
    gates = [g for g in room["gates"] if g.get("name") == name]
    return (len(gates) == 1 and gates[0].get("to") == target and gates[0].get("gate") == entry
            and gates[0].get("closed") is False and gates[0].get("door") is False)


def _observe(s):
    o = nav.observe(s, None)
    q = s["state"]
    _require(o.scene in (ROOM, TARGET) and o.room.get("scene") == o.scene and
             o.near.get("scene") == o.scene and o.text.startswith(o.scene + " "), "观测房间不一致")
    _require(q.get("connected") is True and o.stamp and type(q.get("frame")) is int and
             q.get("key") == q.get("current") == "" and q.get("remaining") == 0, "观测帧无效或仍有输入")
    _require(q.get("velocity") and o.near.get("here") and isinstance(o.room.get("foes"), list),
             "缺少速度、邻近位置或敌人观测")
    _require(not re.search(r"Menu_Title|Options|Remap|ClearSave|SaveProfile|Delete|Quit|Inventory", o.text),
             "菜单中")
    auto = (q.get("autoPaused") is True and "PAUSED/pause" in o.text and
            o.text.rstrip().endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
    _require(auto or (" PLAYING " in o.text and not q.get("paused") and
                      (" ok " in o.text or " lock " in o.text)), "非游玩状态或手动暂停")
    _require(not set(o.flags) & set("!BH") and not o.near.get("prompt"), "正在交互、受击或复位")
    _require(o.room.get("movement") == "native" and o.player.get("mode") == "Off"
             and " Hunter_v3 " in o.text, "实录限定普通模式、原生移动和猎人三阶")
    _require(o.hp >= 4 and s["progress"]["HeroCorpseMoneyPool"] == 0, "生命不足或有遗失念珠")
    _require(not re.search("manual menu|safety |disconnect|wrong room|input timeout|error |route stopped",
                           s.get("last", ""), re.I),
             "上一段被安全机制中止")
    return o


class Rigging:
    """Match the hero state, a nearby ring FSM, and the destination's trigger."""
    def __init__(self, s, o):
        self.cannons, self.rings = {}, {}
        self.grabbing = False
        self.boxes = [tuple(map(float, m.groups())) for line in s["shapes"].splitlines()
                      if (m := _BOX.fullmatch(line.strip()))]
        for row in s["fsms"].splitlines():
            m = _LINE.fullmatch(row.strip())
            if not m:
                continue
            x, y, name, fsm, state = m.groups()
            pos = nav.xy((x, y))
            if fsm == "cannon_control":
                for num, (model, center, _) in CANNONS.items():
                    if model == name and math.dist(center, pos) < .5:
                        self.cannons[num] = state
            elif fsm == "Control" and "/Harpoon Ring Bay" in name:
                for num, center in RINGS.items():
                    if math.dist(center, pos) < .75:
                        self.rings[num] = (pos, state)
            elif name == "Hero_Hornet(Clone)" and fsm == "Harpoon Dash":
                if state == "Ring Grabbing" and math.dist(pos, o.pos) < .65:
                    self.grabbing = True

    def target(self, num):
        pos, state = self.rings.get(num, ((0, 0), ""))
        x, y = pos
        _require(state == "Idle" and any(l < x < r and b < y < t for l, b, r, t in self.boxes),
                 f"目标钩环 {num} 未就绪或缺少碰撞范围")

    def attached(self, o):
        matches = [num for num, (anchor, state) in self.rings.items()
                   if state == "Grab Idle" and math.dist(anchor, o.pos) < .65]
        _require(self.grabbing and len(matches) == 1 and "F" in o.flags and not o.grounded
                 and math.hypot(*o.velocity) < 1., "未确认角色和钩环同时挂稳")
        return matches[0]


def _step(o, meta, phase, keys, falling=False, seated=False):
    counts = meta.setdefault("counts", {})
    _require(counts.get(phase, 0) < 5 and sum(counts.values()) < 54, "分段尝试到达上限")
    repeat = meta.get("repeat", 0) + 1 if phase == meta.get("phase") else 1
    _require(repeat <= 2, "连续两次没有离开当前阶段")
    counts[phase] = counts.get(phase, 0) + 1
    meta.update(phase=phase, repeat=repeat)
    tol = .45 if falling else .22
    check = nav.check(*o.pos, o.hp, o.grounded and not seated, tol, tol, 1.55 if falling else .32)
    return f"here={ROOM} normal trace {check} {keys}"


def _hook(o, rig, num, silk=1):
    _require(o.player.get("hasHarpoonDash") is True and o.silk >= silk, "钩爪能力或可用丝不足")
    rig.target(num)


def _ambush(o):
    for foe in o.room["foes"]:
        if (foe.get("live") and foe.get("hp", 0) > 0 and
                foe.get("name", "").startswith(("Bay Pirate Hookshot", "Bay Pirate Hook Fly Variant"))):
            x, y = nav.xy(foe["xy"])
            if 332 < x < 344 and 119 < y < 126:
                return True
    return False


def _recover(o, rig, meta):
    x, y = o.pos
    vx, vy = o.velocity
    _require("F" in o.flags and -41 <= vy <= -26 and abs(vx) <= 5.5, "掉落速度与实录不符")
    if 358.9 < x < 361.55 and 74.7 < y < 76.7:
        _hook(o, rig, 78, 2)
        return _step(o, meta, "首炮回钩", "180:rs 280:- 370:lj 120:ls 470:-", True)
    if 373.1 < x < 375.3 and 30 < y < 60 and abs(vx) < 1.5:
        return _step(o, meta, "等待落回右台", "1550:-:control 680:-", True)
    if 347 < x < 350.6 and 96 <= y <= 110:
        _hook(o, rig, 86)
        return _step(o, meta, "左移回钩86", "715:l:y<87.41 check=341.3,350,85,88.3,4,0 320:rs 850:-", True)
    _require(342 <= x <= 345.5, "不在已核对的绳网回钩范围")
    if 88 <= y <= 111:
        _hook(o, rig, 86)
        return _step(o, meta, "回钩86", "890:r:y<87.4 check=342,350.7,85,88.3,4,0 320:rs 850:-", True)
    if 75 < y < 87.4:
        _hook(o, rig, 72)
        return _step(o, meta, "回钩72", "650:r:y<73.4 check=342,350,71.1,74,4,0 305:rs 840:-", True)
    raise nav.Unsafe("不在已核对的掉落高度")


def _ascent(s, o, meta):
    x, y = o.pos
    known = (o.player.get("hasSuperJump"), s.get("progress", {}).get("hasSuperJump"))
    _require(True in known and False not in known and "double" in o.skills and o.silk >= 1,
             "缺少已核实的原生升腾、二段跳或可用丝")
    world = nav.Field.snapshot(o.geometry)
    floor = world.snap(x, y, .05, .2)
    _require(floor and floor.margin(373.44) > .5 and world.snap(373.88, 103.57, .04, .2),
             "未核实底层突出平台和中炮窄台")
    if abs(x - 373.44) > .2:
        return _step(o, meta, "平底挂顶前", "1620:~373.44:danger 145:-")
    _require(o.hp >= 6 and not any(world.window(x - .29, floor.z + .025, x + .29, 99.8)),
             "生命不足或升腾轨迹有障碍")
    _require(any(k == "solid" and l + .1 < x < r - .1 and 100.55 < b < 100.8
                 for l, b, r, _, k, _ in world.window(x - .2, 100, x + .2, 101)),
             "上方缺少实测挂顶")
    return _step(o, meta, "右台升腾", "6150:%93 check=373.15,373.78,92.8,94,6,0 "
                 "140:lj 194:l 179:lj 273:rj 650:~373.88 910:-:control 210:-")


def _ground(s, o, meta, rig):
    x, y = o.pos
    _require(math.hypot(*o.velocity) < 1.5, "尚未站稳")
    for n, (_, _, seat) in CANNONS.items():
        if math.dist(o.pos, seat) < .32:
            _require(rig.cannons.get(n) == "Ready", f"{n} 号炮尚未就绪")
            if n == 1:
                _hook(o, rig, 78, 2)
                # Start the return hook at the observed fall height, not at trace end.
                return _step(o, meta, "首炮", "90:j 1680:-:y<75.9 check=358.5,361.8,73.6,77,4,0 "
                             "180:rs 280:- 370:lj 120:ls 470:-", seated=True)
            _hook(o, rig, 113)
            return _step(o, meta, "二炮", "90:j 705:- 310:ls 895:-", seated=True)
    _require(not o.locked, "角色未回控")
    if 321.06 <= x <= 327.75 and abs(y - 4.60) < .22:
        _require(o.hp >= 7 and {"double", "wall"} <= o.skills, "底层绕檐需二段跳、蹬墙和七格生命")
        if abs(x - 321.3) > .2:
            return _step(o, meta, "对齐底层左沿", "1430:~321.3:danger 115:-")
        return _step(o, meta, "底层绕檐", "175:lj 228:j 58:- 188:j 248:rj 180:r:wall 84:r "
                     "check=320.3,321.32,12,15.1,7,0 209:lj 180:j 65:- 262:j 154:rj "
                     "570:~320.3 730:-:land 130:-")
    if 319.3 <= x < 337.75 and abs(y - 21.57) < .23:
        _hook(o, rig, 27)
        _require("dash" in o.skills and o.hp >= 6, "越刺需要空中冲刺和六格生命")
        if abs(x - 336.65) > .22:
            return _step(o, meta, "越刺前", "2750:~336.65:danger 120:-")
        return _step(o, meta, "越刺挂环", "435:rj 460:rc 65:r 320:rs 840:-")
    if 371.95 <= x <= 379.55 and abs(y - 28.88) < .22:
        return _ascent(s, o, meta)
    if abs(y - 79.57) < .23 and 387 < x < 400:
        if abs(x - 388.1) > .21:
            return _step(o, meta, "炮前", "1450:~388.1:danger 160:-")
        _require(rig.cannons.get(1) == "Idle", "首炮不可进入")
        return _step(o, meta, "入首炮", "175:j 250:~385.93 760:-:land 420:-")
    if abs(y - 103.57) < .24 and 373.39 < x < 374.09:
        _require(rig.cannons.get(2) == "Idle", "二炮不可进入")
        return _step(o, meta, "入二炮", "206:j 360:~375.15 1380:-")
    raise nav.Unsafe("未识别到两座炮台的实录站位")


def _upper(s, o, meta):
    x, y = o.pos
    world = nav.Field.snapshot(o.geometry)
    _require(world.snap(x, y, .42, .25) and math.hypot(*o.velocity) < 1.6, "上层台面或站位不匹配")
    if 395.3 < x < 400 and abs(y - 159.55) < .25:
        _require(_gate(o.room, "right1", TARGET, "left1"), "上层右门未确认通往 12")
        return _step(o, meta, "right1", GATE_KEYS)
    if 359.83 <= x <= 360.13 and abs(y - 145.02) < .22:
        _require("double" in o.skills and world.snap(365.32, 153.61), "缺少二段跳或上层台面")
        return _step(o, meta, "出绳网", "390:j 56:- 137:j 286:rj 620:~365.42 910:-:control 185:-")
    if 365.15 <= x < 379.25 and abs(y - 153.61) < .22:
        _require(world.snap(x, y) == world.snap(379.5, 153.61) and world.snap(388.7, 156.62),
                 "高层横台或相邻台阶不连续")
        return _step(o, meta, "上层横台", "1840:*r:x>379.5 check=379.2,380.1,153.3,153.9,5,1 " + FIRST_STEP)
    if 379.25 <= x <= 379.95 and abs(y - 153.61) < .22:
        _require(world.snap(388.7, 156.62), "上层中间台阶不匹配")
        return _step(o, meta, "上层一级", FIRST_STEP)
    if 388.35 <= x <= 389.05 and abs(y - 156.62) < .22:
        _require(world.snap(396.4, 159.57), "上层门前台阶不匹配")
        _require(_gate(o.room, "right1", TARGET, "left1"), "上层右门未确认通往 12")
        return _step(o, meta, "right1", "350:rj 960:*r:x>396.4 check=396.15,397.2,159.3,159.8,5,1 " + GATE_KEYS)
    action = nav.navigate(s, meta, 396, 159.55, tolerance=.5, min_hp=5,
                          expected_scene=ROOM, max_steps=18, max_retries=2, combat=False)
    if not action.startswith("here="):
        return action if action.startswith("STOP") else "STOP 复核门前站位"
    meta.update(phase="上层台阶", repeat=0)
    return action.replace(f"here={ROOM} ", f"here={ROOM} normal trace ", 1)


def plan(s, memory):
    """Only the supplied memory changes. No files, process, game or session access."""
    try:
        o = _observe(s)
        meta = memory.setdefault("fort06", {})
        x, y = o.pos
        _require(s["state"]["frame"] > meta.get("frame", -1), "上一段尚无新观测")
        meta["frame"] = s["state"]["frame"]
        if o.scene == TARGET:
            _require(meta.get("phase") == "right1" and o.grounded and not o.locked and math.hypot(*o.velocity) < 1.6 and
                     0 < x < 12 and 3 < y < 8 and _gate(o.room, "left1", ROOM, "right1"),
                     "没有从 06 上门进入 12 的证据")
            return "DONE"
        _require(not any(t.distance(o.pos, dt) < 3 for t in nav.threats(o) for dt in (0., .24)),
                 "附近有敌人或飞行物")
        rig = Rigging(s, o)
        # CannonReady can be observed with or without the G flag.
        at_seat = any(math.dist(o.pos, seat) < .32 for _, _, seat in CANNONS.values())
        if not o.grounded and not rig.grabbing and not at_seat:
            _require(not o.locked or s["state"].get("autoPaused"), "坠落时尚未回控")
            return _recover(o, rig, meta)
        _require(o.hp >= 5, "生命不足，暂停继续攀爬")
        if rig.grabbing:
            num = rig.attached(o)
            _require(num in SWINGS, f"钩环 {num} 尚无已核对的下一跳")
            if num == 113 and _ambush(o):
                _require(not meta.get("counts", {}).get("迎击回环"), "上层钩索敌人仍在，请核对战况")
                _require(o.hp >= 8 and o.silk >= 2 and "double" in o.skills and
                         o.player.get("hasHarpoonDash") is True, "迎击需要足够生命、丝、二段跳和钩爪")
                return _step(o, meta, "迎击回环", "448:lj 47:l 303:lj 123:lja 345:*l:x<340.5 "
                             "730:*:y<114.5 check=339,342,112.25,115,4,0 340:rs 690:-")
            target, keys = SWINGS[num]
            if target is not None:
                _hook(o, rig, target)
            _require("double" in o.skills or keys.count("j") <= 1, "缺少二段跳")
            _require("dash" in o.skills or "rc" not in keys, "缺少空中冲刺")
            return _step(o, meta, f"钩环{num}", keys)
        if 144.7 < y < 160 and 355 < x < 400:
            _require(not o.locked, "高台尚未回控")
            return _upper(s, o, meta)
        return _ground(s, o, meta, rig)
    except nav.Unsafe as error:
        return "STOP " + str(error)
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError, ZeroDivisionError):
        return "STOP 观测数据不完整"


def through(s, memory):
    """Optional handoff from the dock or east shaft. Each call returns at most one segment."""
    if __package__:
        from . import fort01, fort02plan
    else:
        import fort01
        import fort02plan

    try:
        scene = s["state"]["scene"]
        goal = memory.get("fort01_goal", "02")
        _require(goal in ("02", "06", "roundtrip"), "通往 12 的路线目标无效")
        if scene in (fort01.SUB, fort01.DOCK) or (scene == ROOM and goal == "roundtrip"):
            start = "dock"
        elif scene == fort02plan.ROOM:
            start = "shaft"
        elif scene == ROOM:
            start = "rigging"
        else:
            start = ""
        link = memory.setdefault("fort06_link", {"goal": goal, "leg": start})
        _require(link["goal"] == goal, "本轮中途切换路线")
        frame = s["state"]["frame"]
        _require(type(frame) is int and frame > link.get("frame", -1), "上一段尚无新观测")
        link["frame"] = frame
        if link["leg"] == "dock":
            answer = fort01.plan(s, memory)
            if answer != "DONE":
                return answer
            if goal == "02":
                _require(scene == fort02plan.ROOM, "未从码头进入 02")
                link["leg"] = "shaft"
            else:
                x, y = nav.xy(s["state"]["xy"])
                _require(scene == ROOM and 319.5 <= x <= 335.9 and abs(y - 21.57) < .33,
                         "未确认吊炮路线返回拉杆台")
                link["leg"] = "rigging"
        if link["leg"] == "shaft":
            _require(goal == "02", "吊炮目标与 02 号房起点不符")
            answer = fort02plan.plan(s, memory)
            if answer != "DONE":
                return f"here={scene} " + answer if answer.startswith("normal trace ") else answer
            x, y = nav.xy(s["state"]["xy"])
            _require(scene == ROOM and 395 < x < 400 and abs(y - 79.57) < .3
                     and _gate(s["room"], "right3", fort02plan.ROOM, "left1"),
                     "未确认 02 左上门抵达 06 下层炮台")
            link["leg"] = "rigging"
        _require(link["leg"] == "rigging", "当前房间不在已接合的 06 路线上")
        return plan(s, memory)
    except nav.Unsafe as error:
        return "STOP " + str(error)
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError):
        return "STOP 交接观测不完整"
