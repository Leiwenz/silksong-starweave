"""Offline decisions after the Seafarer shrine. Receives decoded observations only."""

from __future__ import annotations

import math
import re

from Atlas.Pilot import navigator as nav
from Atlas.Pilot.arcs import dash_displacement
if __package__:
    from . import fort06, seafarer
else:
    import fort06
    import seafarer


OBSERVE = seafarer.OBSERVE + ",Bay_Fort_06_shortcut_progress,BaySubEnteredFromScene"
F1, F5, F6, F8, F10, F12, F13 = ("Bay_Fort_%02d" % i for i in (1, 5, 6, 8, 10, 12, 13))
SUB = "Bay_Submersible"
F14 = "Bay_Fort_14"
ROOMS = {F1, F5, F6, F8, F10, F12, F13, F14, SUB}
GOALS = {"sub", "hall", "migo", "armada", "migo_sub", "armada_sub"}
LEVER_X = 325.05
RINGS_13 = {1: (86.55, 29.59), 2: (116.20, 26.85)}
# Sampled transform positions bound a swept-body check. The initial rise
# ends just below its intended sloping ceiling, not against its contact tile.
AIR_13 = {
    "spire": ((68.53,12.59), (68.53,38.34), (71.81,34.99), (78.92,30.43), (86.53,29.58)),
    "bridge": ((86.53,29.58), (88.97,34.71), (93.29,38.34), (98.48,36.74),
               (102.33,25.77), (102.39,21.54)),
    "lastrung": ((105.26,21.54), (108.19,26.71), (109.38,27.01), (116.17,26.85)),
    "plank": ((116.17,26.85), (118.59,31.89), (122.42,35.05), (127.55,33.38),
              (129.7,28.51), (129.72,14.57)),
}


def require(condition, reason):
    if not condition:
        raise nav.Unsafe(reason)


def check_air_13(world, name):
    path = [(x, y-nav.FOOT) for x, y in AIR_13[name]]
    require(world.name == F13 and not nav.hits(path, world.objects, .035),
            "13 号房飞行路径碰到地形、敌人或危险物")
    require(any(k == "hazard" and "Spike" in n for _,_,_,_,k,n in world.window(82,4,84,10)),
            "未核实 13 号房刺床轮廓")
    for x, y in ((68.53,12.59), (102.39,21.54), (105.26,21.54), (129.72,14.57)):
        floor = world.snap(x, y, .04, .12)
        require(floor and floor.margin(x) > .42, "未确认跨刺路线的起跳台或落脚台")


def ring_13(snapshot, index, *, attached):
    """Look up the exact root-level ring, not its Pirate Enemy Info component."""
    label = re.escape(f"Harpoon Ring Bay ({index})")
    states = re.findall(r"^([-\d.]+,[-\d.]+) (?:[^|\r\n]*/)?"+label+r"\|Control\|([^|\r\n]+)\r?$",
                        snapshot["fsms"], re.M)
    require(len(states) == 1, "没有唯一的 13 号房目标钩环")
    center, state = nav.xy(states[0][0]), states[0][1]
    require(math.dist(center, RINGS_13[index]) < .5, "实际钩环偏离记录")
    boxes = re.findall(r"^Interactive Object\* ([\d.]+),([\d.]+) ([\d.]+),([\d.]+) "
                       r"(?:[^|\r\n]*/)?"+label+r"\r?$", snapshot["shapes"], re.M)
    require(any(a < center[0] < c and b < center[1] < d and 1.5 < c-a < 2.6
                and 1.5 < d-b < 2.6 for a,b,c,d in (map(float, box) for box in boxes)),
            "缺少钩环触发区")
    if not attached:
        require(state == "Idle", "目标钩环还未就绪")
        return
    q = snapshot["state"]
    hero = re.findall(r"^([-\d.]+,[-\d.]+) Hero_Hornet\(Clone\)\|Harpoon Dash\|Ring Grabbing\r?$",
                      snapshot["fsms"], re.M)
    require(state == "Grab Idle" and "F" in q["flags"] and "G" not in q["flags"] and
            math.dist(center, nav.xy(q["xy"])) < .52 and math.hypot(*nav.xy(q["velocity"])) < 1.
            and len(hero) == 1 and math.dist(nav.xy(hero[0]), center) < .55,
            "未能同时确认角色、钩环和挂稳速度")


def gate(room, name, to, entry, *, hatch=False):
    """The sub hatch is initially inactive. Its proximity sensor opens it."""
    matches = [g for g in room["gates"] if g["name"] == name and g["to"] == to
               and g["gate"] == entry and g["door"] is False]
    require(len(matches) == 1 and (hatch or matches[0]["closed"] is False),
            f"未确认通向 {to} 的 {name} 口")
    return matches[0]


def flight_path(start, floor, *, ring, terminal, speed, dash=False):
    """Predicted feet only. Extend the short-jump model to the long observed fall."""
    x, y = start
    z = y - nav.FOOT
    ys = nav.profile("dash", 16) if dash else nav.profile("double", 18)
    trace = [(x, z)]
    falling = False
    dz = 0.
    for tick in range(1, 316):
        if not falling and tick < len(ys):
            dz = ys[tick] - ys[tick-1]
            falling = dz <= -.591
        else:
            dz = max(-terminal * nav.DT, dz - 60 * nav.DT**2)
        z = max(floor, z + dz)
        if not dash:
            # The first ~0.12s on the observed hook release had no horizontal motion.
            dx = max(0, tick-(6 if ring else 2)) * nav.DX
        elif tick <= 16:
            dx = tick * nav.DX
        else:
            dx = 16 * nav.DX + dash_displacement((tick-16) * nav.DT)
        trace.append((max(LEVER_X, x - dx*speed), z))
        if z == floor:
            break
    return trace


def check_flight(world, pos, *, ring, dash=False):
    """Sweep the complete shape, including live spike outlines and frozen hurtboxes."""
    landing = world.snap(LEVER_X, 21.57, .05, .08)
    require(landing and landing.margin(LEVER_X) > 1, "未确认下方拉杆平台")
    if ring:
        require(math.dist(pos, (347.47, 113.32)) < .55, "未挂在已核实的 113 钩环")
    else:
        takeoff = world.snap(*pos, .05, .12)
        takeoff_x = 364.54 if dash else 363.98
        require(takeoff and takeoff.margin(pos[0]) > .44 and
                math.dist(pos, (takeoff_x, 153.59)) < .39, "未站在 06 顶层左台")
        pos = (pos[0], takeoff.y)
    blockers = list(world.window(LEVER_X-1, landing.z-.02, pos[0]+1, pos[1]+12))
    require(any(kind == "hazard" and "spike" in name.lower()
                for _, _, _, _, kind, name in world.window(339, 12, 352, 25)),
            "缺少堡垒底部尖刺轮廓")
    for terminal in (30., 39.2, 41.):
        for speed in (.94, 1., 1.08):
            path = flight_path(pos, landing.z, ring=ring, terminal=terminal, speed=speed, dash=dash)
            u, z = path[-1]
            require(z == landing.z and LEVER_X <= u < 328.5 and landing.margin(u) >= .44,
                    "预测落点未覆盖拉杆右侧")
            require(not nav.hits(path, blockers, .045), "返程抛物线碰到地形、伤害物或敌人")


def check_shaft(world):
    """Validate a two-part drop only after the lever floor has physically opened."""
    dest = world.snap(56.43, 93.58, .05, .12)
    require(dest and dest.margin(56.43) >= .55, "缺少下方 y93.58 平台")
    blockers = list(world.window(52.8, 91.96, 57.2, 142.4))
    for offset in (-.22, 0, .22):
        # Wait to clear the sloping roof at (56.01,130.92). Model the
        # 1.57-unit horizontal correction before reaching the spiked lure.
        trace = [(54.86+offset, 140), (54.86+offset, 127.45),
                 (56.43+offset, 116.45), (56.43+offset, dest.z)]
        require(not nav.hits(trace, blockers, .04), "拉杆门尚未打开或钉刺挡住下落路径")


def _state(s, m, *, need_sub=True):
    q, room, near = s["state"], s["room"], s["near"]
    raw, scene = q["state"], q["scene"]
    require(scene in ROOMS and scene == room["scene"] == near["scene"] == s["map"]["room"]
            and raw.startswith(scene+" ") and s["map"]["rows"], "场景或碰撞数据不符")
    pos = nav.xy(q["xy"])
    require(math.dist(pos, nav.xy(near["here"])) < 1.5, "位置观测已过期")
    require(q["connected"] is True and q["current"] == q["key"] == "" and q["remaining"] == 0,
            "控制器离线或仍有输入")
    valid_auto = (q["autoPaused"] is True and raw.startswith(scene+" PAUSED/pause ")
                  and raw.rstrip().endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
    active = (q["autoPaused"] is False and raw.startswith(scene+" PLAYING ") and
              "/pause" not in raw and (" ok " in raw or " lock " in raw))
    require((active or valid_auto) and not seafarer.MENU.search(raw), "菜单或手动暂停")
    require(room["player"]["mode"] in ("Off", "None", 0, False), "只用于普通模式")
    require(not re.search(r"\b(dead|hazard|trans)\b", raw) and "H" not in q["flags"],
            "转场、阵亡或危险重生")
    require(not re.search("manual menu|safety |disconnect|wrong room|input timeout|error ",
                          s.get("last", ""), re.I), "上一段已中止")
    p = s["progress"]
    require(p["HeroCorpseMoneyPool"] == 0, "应先取回遗失念珠")
    require(p[seafarer.MEMORY] is True and p[seafarer.BATTLE] is True, "神龛记忆和战斗须均已完成")
    if need_sub:
        require(p["UnlockedBaySubmersible"] is True, "尚未取得泅海号")
    hp = int(re.search(r"\bhp(\d+)/\d+ silk\d+", raw).group(1))
    if hp in (2, 3) and scene in (F8, F13, F10, F14):
        require(not any(item.get("risk", 0) and math.dist(pos, nav.xy(item["xy"])) < 6
                        for item in near["samples"]), "低生命时附近有危险")
        require(not any(foe["live"] and foe["hp"] > 0 and math.dist(pos, nav.xy(foe["xy"])) < 12
                        for foe in room["foes"]), "低生命时先处理附近的敌人")
    else:
        require(hp >= (3 if scene in (SUB, F1) else 4), "先脱险并补给")
    goal = m.get("goal", "sub")
    require(goal in GOALS, "未知返程目标")
    meta = m.setdefault("fort_return", {})
    require(meta.get("goal", goal) == goal, "改变目标后须用新的路线记忆")
    stamp = [q["id"], q["frame"]]
    require(isinstance(q["frame"], int) and stamp != meta.get("stamp"), "尚无新观测")
    count = meta.get("count", 0) + 1
    require(count <= 160, "本轮返程已达动作上限")
    misses = meta.get("misses", 0)+1 if "route stopped" in s.get("last", "") else 0
    require(misses < 3, "连续未通过站位校验")
    if meta.get("scene") != scene:
        meta.pop("walk", None)
    meta.update(goal=goal, stamp=stamp, count=count, misses=misses, scene=scene)
    return meta, pos, hp, valid_auto


def plan(s, m):
    """One proposal for the next normal button segment. No input or files."""
    try:
        meta, pos, hp, auto = _state(s, m)
        return Return(s, meta, pos, hp, auto).next()
    except nav.Unsafe as error:
        return "STOP " + str(error)
    except (AttributeError, KeyError, ValueError, TypeError, IndexError, OverflowError, ZeroDivisionError):
        return "STOP 返程观测不完整"


class Return:
    def __init__(self, s, meta, pos, hp, auto):
        self.s, self.m, self.q = s, meta, s["state"]
        self.room, self.near, self.p = s["room"], s["near"], s["progress"]
        self.scene, self.goal = self.q["scene"], meta["goal"]
        self.pos, self.hp = pos, hp
        self.x, self.y = pos
        self.ground = "G" in self.q["flags"]
        self.lock = not auto and " lock " in self.q["state"]
        self.world = nav.Field.snapshot(s["map"])
        self.back = self.goal == "sub"

    def step(self, label, keys, limit=3, check=True):
        times = self.m.setdefault("attempts", {})
        times[label] = times.get(label, 0)+1
        require(times[label] <= limit, "返程重试上限 " + label)
        self.m["phase"] = label
        self.m.pop("walk", None)
        guard = nav.check(*self.pos, self.hp)+" " if check else ""
        return f"here={self.scene} {guard}{keys}"

    def go(self, label, x, y, tolerance=.32):
        """Use the existing swept-body planner with the actual map of this visit."""
        self.m["phase"] = label
        # The memory equips Seafarer automatically. Use only distances that
        # do not rely on Hunter_v3's inherited dash, including in room 10.
        skills = nav.unlocked(self.room["player"], None) & {"double", "wall"}
        result = nav.navigate(self.s, self.m.setdefault("walk", {}), x, y, tolerance=tolerance,
                              min_hp=min(4, self.hp), max_retries=3, combat=self.hp >= 4,
                              skills=skills, max_steps=38, search_limit=85, expected_scene=self.scene)
        require(result != "DONE", "核对接续平台 " + label)
        return result

    def clear(self, start, end, *, ignore_gate=False):
        obstacles = [o for o in self.world.objects if not (ignore_gate and o[4] == "gate")]
        return not nav.hits([start, end], obstacles, .025)

    def exit_left(self, to, entry, height):
        gate(self.room, "left1" if self.scene != F10 else "left2", to, entry)
        if self.x > 3.5:
            return self.go("向左出口", 2.62, height, .45)
        require(self.ground and abs(self.y-height) < .33 and
                self.clear((self.x, height-nav.FOOT), (.22, height-nav.FOOT), ignore_gate=True),
                "左门前地面或净空不符")
        return self.step(self.scene+"左门", f"900:l:scene 2690:-:in={to} 980:-:control", 2)

    def next(self):
        if self.scene == SUB:
            gate(self.room, "top1", F1, "bot_sub")
            require(self.goal == "sub" or self.goal.endswith("_sub"), "目标并非泅海号")
            if self.goal != "sub":
                require(self.p[seafarer.MIGO[self.goal[:-4]]] is True, "米戈航点尚未确认")
            if not self.ground or self.lock:
                return self.step("舱内等站稳", "1100:-:control", 4, False)
            return "DONE"
        if self.goal == "hall" and self.scene == F12:
            if self.ground and not self.lock:
                return "DONE"
            return self.step("进入内厅后等落地", "1080:-:control", 3, False)
        task = self.goal.removesuffix("_sub")
        if task in seafarer.MIGO:
            require(self.p["defeatedBayTownAssault"] is True, "须先回纺络湾打完袭击")
            if self.p[seafarer.MIGO[task]] is True:
                if self.goal == task:
                    return "DONE"
                self.back = True
            elif self.scene == F12:
                if 68.5 < self.y < 84 and self.ground and not self.lock:
                    return self.go("从顶层回米戈层", 47.63, 54.56)
                return seafarer.plan(self.s, self.m.setdefault("talk", dict(goal=task)))
        if self.scene == F1:
            require(self.back, "从码头返回米戈需要先重登堡垒")
            return self.board()
        if self.scene == F12:
            require(self.back, "尚未在内厅站稳")
            return self.leave_hall()
        if self.scene == F6:
            return self.fort()
        if self.scene == F13 and not self.ground and self.x >= 69.58:
            return self.over_spikes()
        if self.lock or set(self.q["flags"]) & set("!B"):
            return self.step("等待回控", "730:-:control", 5, False)
        if not self.ground:
            return self.step("等待过门落地", "1160:-:land 180:-", 6, False)
        if self.scene == F8:
            return self.after_battle()
        if self.scene == F13:
            return self.planks()
        if self.scene == F14:
            gate(self.room, "right1", F10, "left4")
            require(30 < self.x < 51 and abs(self.y-5.56) < .45, "需从 14 号房长椅右侧地面开始")
            if self.x < 48.55:
                return self.go("从 14 长椅走到右门", 49, 5.56)
            return self.step("从 14 返回 10", "710:r:scene 2380:-:in=Bay_Fort_10 1020:-:control", 2)
        if self.scene == F10:
            return self.lever()
        require(self.scene == F5 and 4.9 < self.y < 11.5, "未识别的返程落点")
        return self.exit_left(F6, "right2", 5.57)

    def after_battle(self):
        x, y = self.pos
        if 0 < x < 18 and 32 < y < 33:
            return self.exit_left(F12, "right1", 32.57)
        require(27 < x < 72 and abs(y-4.56) < .35, "需要在神龛战斗区下层站稳")
        gate(self.room, "bot1", F13, "top1")
        require(self.clear((x, 3.01), (27.7, 3.01)),
                "神龛战门或伤害物仍挡住西侧走廊")
        if x > 29.4:
            return self.go("战后左行", 28.8, 4.56)
        require(self.clear((25.1, 3.02), (25.1, -.2), ignore_gate=True), "下口仍有阻挡")
        return self.step("下到 13", "830:l:x<25.1 3160:-:in=Bay_Fort_13 1450:-:land", 2)

    def east_ready(self):
        require(" Seafarer " in self.q["state"] and
                self.s.get("bag", {}).get("CurrentCrestID", "Seafarer") == "Seafarer" and
                self.room.get("movement") == "native", "跨刺节奏仅核对过远航者与原生移动")
        player = self.room["player"]
        require(all(player.get(skill) is True for skill in ("hasDoubleJump", "hasDash", "hasHarpoonDash")),
                "跨刺需要二段跳、冲刺和钩爪")
        require(self.hp >= 4 and not set(self.q["flags"]) & set("!BHVS"), "状态不适合跨刺")

    def over_spikes(self):
        """There is no safe floor at x83. Never wait for ground over the spike bed."""
        self.east_ready()
        x, y = self.pos
        if 98.75 < x < 105.85 and 21.39 < y < 30:
            require(not self.lock and self.world.snap(x, 21.54, .05, .12)
                    and self.clear((x, y-nav.FOOT), (x, 19.98)), "中台上方有危险")
            return self.step("等中台落稳", "850:-:land 150:-", 3, False)
        index = next((n for n, pt in RINGS_13.items() if math.dist(self.pos, pt) < .52), None)
        require(index is not None, "不在两处已核对的钩环或中台上方，停止跨刺")
        ring_13(self.s, index, attached=True)
        check_air_13(self.world, "bridge" if index == 1 else "plank")
        start = nav.check(x, y, 4, False, .43, .43, .48)
        if index == 1:
            return self.step("首环跳到中台", f"trace {start} 430:rj 70:r 410:rj 225:rc "
                             "770:r:x>102.18 925:-:land 175:-", 2, False)
        return self.step("末环跳到木板台", f"trace {start} 435:rj 55:r 365:rj 225:rc "
                         "490:r:x>129.47 1460:-:land 155:-", 2, False)

    def first_ring(self):
        self.east_ready()
        if self.x < 68.27 or self.x > 68.77:
            return self.go("对准刺床西侧挂顶", 68.53, 12.59, .19)
        require(self.p.get("hasSuperJump") is True and nav.scalar("silk", self.q) >= 3,
                "需原生升腾和两次钩爪的用丝")
        require(26.25 < self.near["up"] < 27.65, "刺床西侧上方净空与实测不符")
        ring_13(self.s, 1, attached=False)
        check_air_13(self.world, "spire")
        return self.step("升腾冲刺接首环", "trace check=68.26,68.78,12.35,12.84,4,1 "
                         "4050:%37.55 check=68.12,69.15,37.2,39.35,4,0 "
                         "1350:r:y<34.65 230:rc 125:r 255:rs 820:-", 2)

    def middle(self):
        self.east_ready()
        require(self.world.snap(self.x, 21.54, .06, .12), "未在中台站稳")
        flyer = [enemy for enemy in self.room["foes"] if enemy["live"] and enemy["hp"] > 0 and
                 enemy["name"].startswith("Bay Pirate Hook Fly")]
        silk = nav.scalar("silk", self.q)
        if flyer:
            require(len(flyer) == 1 and silk >= 5, "须先处理飞行劫掠者并保留末环用丝")
            if not 100.05 < self.x < 103.1:
                return self.go("中台对准飞敌", 101.45, 21.54, .32)
            fx, fy = nav.xy(flyer[0]["xy"])
            require(1.8 < fx-self.x < 18 and 22 < fy < 31 and " g>" in self.q["state"],
                    "飞行劫掠者偏离实测施法方向")
            return self.step("中台跳起施法", "trace 260:j 142:f 1280:-:land 185:-", 2)
        require(silk >= 1, "需要一丝勾末环")
        if abs(self.x-105.26) > .24:
            return self.go("靠近中台右沿", 105.26, 21.54, .20)
        ring_13(self.s, 2, attached=False)
        check_air_13(self.world, "lastrung")
        return self.step("中台跳挂末环", "trace check=105,105.52,21.32,21.8,4,1 "
                         "363:rj 260:rs 880:-", 2)

    def planks(self):
        x, y = self.pos
        require(22 < x < 135.5 and 4.7 < y < 42.5, "未识别 13 号房落点")
        if 98.2 <= x < 106.44 and abs(y-21.54) < .24:
            return self.middle()
        if x < 40 and y > 16:
            # On the platform at y26.91 the right edge is directly over
            # spikes. Keep the three individually observed turns R/L/R.
            for label, left, right, h, tx, ty, limit in (
                    ("上层向右下台", 23.2, 31.69, 40.57, 33.27, 26.91, 1760),
                    ("带刺台改向左下", 31.83, 35.5, 26.91, 29.47, 18.59, 1180),
                    ("折返向右下台", 26.3, 35.1, 18.59, 38.55, 12.59, 1980)):
                if left <= x <= right and abs(y-h) < .2:
                    stand = self.world.snap(tx,ty,.06,.12)
                    require(stand and stand.margin(tx) > .4 and
                            self.clear((x,h-nav.FOOT),(tx,h-nav.FOOT)) and
                            self.clear((tx,h-nav.FOOT),(tx,stand.z)),
                            "折返台支撑或下方净空与记录不符")
                    return self.step(label, f"trace {limit}:~{tx} 1190:-:land 156:-", 2)
            return self.go("沿折返台下楼", 38.55, 12.59)
        if 29.7 < x <= 69.62 and abs(y-12.59) < .26:
            hook = [e for e in self.room["foes"] if e["live"] and e["hp"] > 0
                    and e["name"].startswith("Bay Pirate Hookshot")]
            if hook:
                if x < 49:
                    return self.go("接近西侧钩索劫掠者", 51.7, 12.59)
                require(self.hp >= 4 and x < 61.8 and len(hook) == 1, "先清理钩索劫掠者再向右")
                fx, fy = nav.xy(hook[0]["xy"])
                require(abs(fx-x) < 12 and abs(fy-y) < 6, "钩索劫掠者已偏离交战位置")
                if " Seafarer " in self.q["state"] and nav.scalar("silk", self.q) >= 4 and (
                        (" g>" in self.q["state"]) == (fx > x)):
                    return self.step("处理钩索劫掠者", "trace 145:f 660:-", 3)
                return self.step("平台上近身挥针", "trace 840:!hold 235:-", 4)
            return self.first_ring()
        require(124.02 < x < 135.15 and abs(y-14.56) < .35, "未落在已核实平台，不能向刺床寻路")
        gate(self.room, "right1", F10, "left1")
        if self.clear((x, 13.01), (134.76, 13.01), ignore_gate=True):
            return self.step("过右门到 10", "2190:r:scene 2600:-:in=Bay_Fort_10 980:-:control", 2)
        if x < 129:
            return self.go("靠近木板", 129.58, 14.56)
        require(129 <= x < 131.4 and any(k == "solid" and n == "Hero Solid" and 131 < l < 132
                for l, _, _, _, k, n in self.world.window(131, 13.4, 132.2, 16.5)),
                "右口关闭，未匹配 13 号房木板")
        if " Seafarer " in self.q["state"] and " g>" in self.q["state"]:
            return self.step("向右连续破板", "trace 1430:* 220:-", 2)
        return self.step("右劈木板", "92:ra 700:-", 3)

    def ten_upper(self):
        x, y = self.pos
        if x < 7 and y > 160:
            require(self.clear((x, 160.01), (8, 160.01)), "13 木板对应的入口挡板尚未消失")
        if " Seafarer " in self.q["state"] and self.room.get("movement") == "native":
            if 1.25 < x < 3.35 and abs(y-161.57) < .26:
                trace = [(x,160.017), (13.42,160.017), (16.5,155.607), (23.6,155.607),
                         (27.1,151.017), (28.7,151.017)]
                require(self.world.snap(28.7,152.57,.06,.14) and
                        not nav.hits(trace,self.world.objects,.035), "10 顶层西侧两阶有阻挡")
                return self.step("沿顶层右下两阶", "trace 3780:~28.7 225:-", 2)
            if 23.36 < x < 30.16 and abs(y-152.57) < .26:
                if abs(x-28.7) > .2:
                    return self.go("对准顶层挡块", 28.7, 152.57, .16)
                trace = [(x,151.017), (29.9,153.747), (30.05,155.217), (30.87,156.367),
                         (32.48,155.917), (34.21,152.897), (35.93,151.017), (40.34,151.017)]
                require(self.world.snap(40.34,152.57,.06,.14) and
                        not nav.hits(trace,self.world.objects,.035), "顶层挡块附近净空不足")
                return self.step("跳过顶层挡块", "trace 418:rj 1470:~40.33 285:-", 2)
            if 39.65 <= x <= 50.5 and abs(y-152.57) < .26 and self.hp >= 5:
                require(self.world.snap(53.77,152.57,.08,.12), "顶层前进路段未确认")
                return self.step("顶层向右挥针", "trace 1950:*r:x>53.7 230:-:land", 2)
            if 50.5 < x < 75.8 and abs(y-152.57) < .26:
                nearby = any(e["live"] and e["hp"] > 0 and
                             math.dist(self.pos,nav.xy(e["xy"])) < 7 for e in self.room["foes"])
                if nearby:
                    require(self.hp >= 4 and x < 71, "顶层边缘有近敌，先脱险")
                    return self.step("顶层应对来敌", "trace 1240:!hold 260:-:land", 4)
                trace = [(x,151.017), (76.45,151.017), (76.65,140.027)]
                if self.world.snap(76.63,141.58,.06,.14) and not nav.hits(trace,self.world.objects,.035):
                    return self.step("从东沿落至拉杆层", "trace 3730:~76.6:danger 1130:-:land 188:-", 2)
        return self.go("越过顶层障碍再从右侧回折", 59.56, 141.57)

    def approach_lever(self):
        """Handle the observed recoil without mistaking it for a new approach."""
        x, y = self.pos
        require(55.85 < x < 99 and abs(y-141.57) < .42, "未落在拉杆右侧")
        if x > 61.25 or x < 58.75:
            if x < 80.7 and self.clear((x,140.025),(59.56,140.025)):
                return self.step("沿台走到拉杆", "trace 2990:~59.56:danger 145:-")
            return self.go("拉杆右侧站稳", 59.56, 141.57)
        if self.clear((54.86,140.04),(54.86,138.2)):
            return None
        door = [o for o in self.world.window(52,139.2,55,139.9)
                if o[4] == "solid" and 50.8 < o[0] < 51.45 and 55.5 < o[2] < 56]
        require(door, "未匹配 10 号房拉杆控制的吊门")
        if abs(x-59.56) > .32:
            return self.step("对准拉杆", "650:~59.56 145:-", 2)
        if " g<" in self.q["state"] and "song_trap_door|Control|Idle" in self.s["fsms"]:
            return self.step("面朝左挥针拨杆", "trace 530:* 1130:-", 2)
        return self.step("朝左挥针拨杆", "90:la 1180:-", 2)

    def lever(self):
        x, y = self.pos
        require(0 < x < 99 and 80 < y < 164, "偏离 10 号房上半段")
        if y < 100:
            return self.exit_left(F5, "right1", 93.57)
        if x < 21.18 and abs(y-137.56) < .35:
            if x < 19.9:
                return self.go("从长椅回到竖井西沿", 20.34, 137.56)
            end = self.world.snap(25.5, 121.56, .05, .11)
            require(end and end.margin(25.5) > .18 and
                    self.clear((21.3, 136.), (25.49, 130.)) and
                    self.clear((25.49, 130.), (25.49, end.z)),
                    "竖井东沿和下方横洞台面未确认")
            return self.step("回到窄平台", "trace 1120:~25.48 1050:-:land 210:-", 2)
        if 25.15 < x < 42.1 and abs(y-121.56) < .36:
            if x < 39.7:
                require(self.clear((x, 120.018), (40.3, 120.018)), "横洞右侧尚未畅通")
                return self.step("穿过横洞", "2460:~40.3 210:-", 2)
            return self.go("由横洞右侧落回 93 层", 47.56, 93.58)
        if y > 146:
            return self.ten_upper()
        approach = self.approach_lever()
        if approach:
            return approach
        check_shaft(self.world)
        return self.step("拉杆下口避刺", "trace 650:~59.56 145:- check=59.2,59.92,141.2,141.9,4,1 "
                         "980:~54.86 1050:-:y<129 "
                         "check=54.6,55.1,127.5,129.4,4,0 600:~56.43 2530:-:land 180:-", 2)

    def leave_hall(self):
        x, y = self.pos
        if self.lock:
            started = self.m.get("talk", {}).get("seafarer", {}).get("pending")
            if started == "migo" and 42 < x < 57 and 53 < y < 57 and "Bay Smeebug" in self.s["fsms"]:
                return self.step("米戈收尾", "70:z 1020:-", 4)
            return self.step("等内厅回控", "740:-:control", 4, False)
        if not self.ground:
            return self.step("内厅等落地", "1680:-:land 175:-", 3, False)
        if 68.5 < y < 84:
            return self.go("从神龛入口下至米戈层", 47.63, 54.56)
        if 20.35 < x < 59 and abs(y-54.56) < .35:
            if x > 21.7:
                return self.go("米戈层左沿", 21.12, 54.56)
            bottom = self.world.snap(18.74, 4.57, .05, .1)
            require(bottom and bottom.margin(18.74) > .5, "直井底未找到落脚点")
            for u in (18.54, 18.94):
                require(self.clear((u, 53), (u, bottom.z)), "直井下方有尖刺或阻挡")
            return self.step("从米戈层落回底层", "trace 680:~18.74 2340:-:land 182:-", 2)
        require(y < 6, "偏离内厅直井")
        return self.exit_left(F6, "right1", 4.57)

    def fort(self):
        x, y = self.pos
        o = nav.observe(self.s, None)
        rig = fort06.Rigging(self.s, o)
        if 376 < x < 400 and abs(y-103.57) < .36 and self.ground:
            require(not self.lock, "尚未恢复操作")
            if abs(x-377.17) > .27:
                return self.go("二号炮右侧", 377.17, 103.57, .21)
            require(rig.cannons.get(2) == "Idle", "二号炮未就绪")
            return self.step("从右侧入二号炮", "trace 206:j 470:~375.15 1320:-", 2)
        if not self.back:
            return fort06.plan(self.s, self.m.setdefault("climb", {}))
        if 373.3 < x < 376 and abs(y-103.57) < .36:
            return fort06.plan(self.s, self.m.setdefault("climb", {}))
        if rig.grabbing:
            require(rig.attached(o) == 113 and "double" in o.skills and self.hp >= 5,
                    "须在 113 钩环，已学二段跳且至少五格生命")
            check_flight(self.world, self.pos, ring=True)
            return self.step("钩环向左落到拉杆", "trace check=346.9,348.04,112.7,113.94,5,0 "
                             "450:lj 50:l 380:lj 2630:l:x<325.05 2780:-:land 180:-", 2, False)
        require(self.ground and not self.lock, "未在已核实的炮座、钩环或平台上")
        if 363.14 < x < 400 and 153 < y < 160.3:
            dash = " Hunter_v3 " in self.q["state"] and "dash" in o.skills
            launch = 364.54 if dash else 363.98
            if math.dist(self.pos, (launch, 153.59)) > .3:
                return self.go("顶层向左回撤", launch, 153.59, .24)
            require(self.hp >= 5 and (dash or "double" in o.skills), "顶层回撤需要移动能力和至少五格生命")
            check_flight(self.world, self.pos, ring=False, dash=dash)
            if not dash:
                return self.step("顶层向左二段跳", "trace 360:lj 60:l 400:lj "
                                 "4670:l:x<325.05 1480:-:land 168:-", 2)
            return self.step("顶层左跳接空冲", "trace 320:lj 410:lc 4120:l:x<325.05 "
                             "2490:-:land 178:-", 2)
        require(318.8 < x < 338.1 and abs(y-21.57) < .35, "未识别的 06 返程起点")
        if any(foe.distance(self.pos) < 5.4 for foe in nav.threats(o)):
            return self.step("清理拉杆附近敌人", "1470:!hold 213:-", 6)
        shortcut = self.p["Bay_Fort_06_shortcut_progress"]
        require(type(shortcut) in (float, int) and 0 <= shortcut <= 1, "缺少吊车进度")
        if shortcut < 1.:
            if 0 < shortcut < 1:
                return self.step("等吊车降到底", "1310:-", 8)
            if abs(x-LEVER_X) > .26:
                return self.go("吊车拉杆", LEVER_X, 21.57, .19)
            return self.step("向左挥针拨吊车拉杆", "80:la 1600:-", 2)
        gate(self.room, "bot1", F1, "top1")
        if x > 326.5 or x < 320:
            return self.go("靠近返艇下口", LEVER_X, 21.57)
        require(self.clear((x, 20.016), (317.76, 20.016)) and
                self.clear((317.76, 20.016), (317.76, -.05), ignore_gate=True),
                "拉杆西侧下口仍被阻挡")
        return self.step("落向停泊处", "trace 1530:l:x<317.8 3730:-:in=Bay_Fort_01 "
                         "2150:-:water 135:-", 2)

    def board(self):
        x, y = self.pos
        g = gate(self.room, "bot_sub", SUB, "top1", hatch=True)
        hx, hy = nav.xy(g["xy"])
        require(328.5 < hx < 329.7 and 5.7 < hy < 7.9 and 304 < x < 337,
                "不在堡垒泅海号停泊处")
        if self.lock:
            return self.step("等待舱口过场", "880:-", 4, False)
        swim = "S" in self.q["flags"]
        if swim:
            require(3.5 < y < 6.8 and x < 323.9, "不在实测的艇尾水面")
            if x < 315.5:
                return self.step("沿艇尾向右游", "3850:r:x>315.9", 3, False)
            require(self.room["player"]["hasDoubleJump"] is True, "从水面登艇需要二段跳")
            return self.step("水面跳上艇尾", "trace check=315.25,323.95,3.5,6.8,3,0 "
                             "411:rj 65:r 402:rj 960:~329.05 680:-:land 240:-", 3, False)
        if self.ground:
            require(323.5 < x < 336 and 9.2 < y < 11, "不在艇壳上")
            if abs(x-329.05) > .33:
                return self.step("走向艇顶舱盖", "1260:~329.05 1610:-:in=Bay_Submersible", 2)
            return self.step("等待舱盖自动打开", "1280:-:in=Bay_Submersible", 3)
        if 314 < x < 322 and 5 < y < 56:
            return self.step("等落水", "2210:-:water", 2, False)
        if 327 < x < 331 and 5 < y < 12:
            return self.step("等进入舱内", "1520:-:in=Bay_Submersible", 2, False)
        return "STOP 需要复核艇尾落点"
