"""Offline Dauntilus inner-deck planner, build 33502.

plan(snapshot, memory) returns at most one guarded native Pad segment. No caller,
transport, file-based control, clock change or gameplay state mutation here.
"""
from __future__ import annotations

import math
from pathlib import Path
import re
import sys

_pilot = str(Path(__file__).resolve().parents[1] / "Atlas" / "Pilot")
sys.path.insert(0, _pilot)
try:
    import navigator as nav
    from field import Field, FOOT, box
finally:
    sys.path.pop(0)


OBSERVE = ("room near scan map waters bag read=Galleon,DiscoveredLocation_Armada,respawn,PirateBoss,Seafarer,"
           "HeroCorpseMoneyPool,hasSuperJump,SaltWater,Swim,Breath,Oxygen,Drown,Bubble")
S1, S2, S3, S4, S5, S6, S7, S8, S9 = tuple(f"Bay_Ship_{i:02d}" for i in range(1, 10))
CUT, ISLAND = "Bay_Ship_Escape", "Bay_Treasure_Island"
ENGINE = "destroyedBayGalleonEngine"
MAP = "HasBayGalleonMap"
STAGES = ("plate", "bench", "ready", "island")
ESCAPE = {S8, S2, S3, CUT, ISLAND}
ROOMS = ESCAPE | {S4, S5, S6, S7, S9}
CONTINUE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
DENY = re.compile("Options|Remap|Quit|ExitTo|SaveProfile|Delete|ClearSave|Inventory|MainMenu", re.I)
ABORT = re.compile(r"manual menu|safety\b|input timeout|wrong room|error\b|disconnect", re.I)

# The ordinary transition point is a separate check from an in-room obstruction.
# All numbers in this table are gate anchors; they are not player positions.
DOORS = {
    (S3, "right1"): (S2, "left1", 177.5, 111.5),
    (S2, "right3"): (S4, "left1", 220.72, 53),
    (S2, "right4"): (S4, "left2", 235.5, 42),
    (S4, "right2"): (S5, "left3", 324.5, 38.5),
    (S4, "right1"): (S5, "left2", 324.5, 56),
    (S5, "left1"): (S6, "right1", 317, 78),
    (S6, "right1"): (S5, "left1", 325.5, 78),
    (S5, "left4"): (S9, "right1", 317, 93.002),
    (S9, "right1"): (S5, "left4", 35.5, 7.38),
    (S6, "left1"): (S2, "right2", 223.5, 76),
    (S2, "left3"): (S7, "right1", 181, 42),
    (S7, "top1"): (S8, "bot1", 134, 65.5),
    (S8, "right1"): (S2, "left2", 182.5, 84),
    (S2, "left1"): (S3, "right1", 181, 111),
}
SCRIPTS = {
    S3: ("Bay Galleon Break Window", 52.445, 123.163, CUT, "door_escape"),
    CUT: ("door_escape", 733.506, 13.5, ISLAND, "door_arrive"),
}
# Lever and obstruction can have different names and positions. The pressure
# plate itself is at (239.5,75.1); player stands on its unpressed top at y77.07.
LEVER = {
    "well": (S2, 217.427, 52.93),
    "lower": (S4, 220.71, 52.75),
    "climb": (S5, 336.347, 46.87),
    "upper": (S5, 336.221, 92.72),
    "furnace": (S7, 133.95, 62.63),
    "engine": (S8, 85.8, 81.57),
    "leave": (S2, 202.57, 83.87),
    "leave_right": (S2, 208.64, 83.87),
}
# Stateful surfaces are not used as an always-present water floor. In particular,
# this ship's escape geometry includes moving crushing volumes.
BREAKS = {
    "A": (S8, 50, 93.67, r"Breakable Wall A"),
    "B": (S8, 128.84, 72.47, r"Breakable Wall B"),
    "oneway": (S8, 75.39, 81.655, r"Solid|One Way Wall|Breakable Wall"),
    "engine_exit": (S8, 180.14, 84.23, r"Solid|One Way Wall|Breakable Wall"),
    "bulkhead": (S8, 138.7, 83.5, r"Hero Solid|plank_wall"),
    "mid": (S2, 205.55, 110.6, r"Hero Solid|plank_wall"),
    "west": (S2, 184.6, 110.6, r"Hero Solid|plank_wall"),
    "window_hall": (S3, 130.4, 104.1, r"Hero Solid|plank_wall"),
}
SIDE_OBJECTS = {S2: ("Bay Chest Variant",187.8,64.3), S8: ("Pickup Range",101.7,79.9)}


class Stop(ValueError):
    pass


def require(value, why):
    if not value:
        raise Stop(why)


def _door(room, name):
    target, entry, x, y = DOORS[room["scene"], name]
    found = [g for g in room["gates"] if g["name"] == name]
    return (len(found) == 1 and found[0]["door"] is False and found[0]["closed"] is False and
            found[0]["to"] == target and found[0]["gate"] == entry and
            math.dist(nav.xy(found[0]["xy"]), (x, y)) < .4)


def _near_body(field, x, y, width=.32):
    return [o for o in field.window(x-width, y-1.2, x+width, y+.37) if o[4] in ("solid", "hazard")]


def plate_open(world, room):
    """Check the passable lower doorway itself, not the position of its switch."""
    if room["scene"] != S6 or not _door(room, "left1"):
        return False
    return (not _near_body(world, 228.69, 75.56, .68)
            and all(world.snap(x, 75.56, .32, .44) for x in (227.6, 228.69, 230)))


def elapsed_ms(line):
    return sum(int(word.split(":")[0]) for word in line.split() if ":" in word)


def plan(s, m):
    """One snapshot, one decision. Only updates m['ship']."""
    try:
        goal = m.get("goal", "island")
        require(goal in STAGES, "未知无畏号目标")
        return Ship(s, m.setdefault("ship", {}), goal).step()
    except Stop as exc:
        return "STOP " + str(exc)
    except (KeyError, IndexError, AttributeError, ValueError, OverflowError, TypeError, ZeroDivisionError):
        return "STOP 船内观测缺失或无效"


class Ship:
    def __init__(self, s, m, goal):
        self.s, self.m, self.goal = s, m, goal
        q, self.room, self.near, self.p = s["state"], s["room"], s["near"], s["progress"]
        r, n, p = self.room, self.near, self.p
        self.scene = scene = q["scene"]
        self.raw, self.flags = text, flags = q["state"], q["flags"]
        require(scene in ROOMS and text.startswith(scene + " ") and
                scene == r["scene"] == n["scene"] == s["map"]["room"], "房间或地图不同步")
        require(q["connected"] is True and q["current"] == q["key"] == "" and q["remaining"] == 0,
                "断开连接或有输入未结束")
        auto = q["autoPaused"] is True and " PAUSED/pause " in text and text.rstrip().endswith(CONTINUE)
        require(not DENY.search(text) and (auto or q["autoPaused"] is False and " PLAYING " in text
                and "/pause" not in text and re.search(r"\b(ok|lock)\b", text)), "菜单、手动暂停或非游玩状态")
        require(not ABORT.search(s.get("last", "")), "上次输入已中止")
        self.auto = auto
        self.pos = nav.xy(q["xy"])
        self.x, self.y = self.pos
        self.vx, self.vy = nav.xy(q["velocity"])
        require(math.dist(self.pos, nav.xy(n["here"])) < 1.6, "位置观测过期")
        enabled = set(r["enabledStates"])
        require(not enabled & {"dead", "hazardDeath", "transitioning", "inAcid", "hazardRespawning"}
                and not re.search(r"\b(dead|hazard|trans)\b", text) and "H" not in flags, "转场、死亡或危险复位")
        self.ground, self.swim = "G" in flags, "S" in flags or "swimming" in enabled or " swim" in text
        require(not (self.ground and self.swim), "站立和水域标记冲突")
        self.lock = (not auto and " lock " in text) or bool(set(flags) & set("!B"))
        self.hp, self.full, self.silk = map(int, re.search(r" hp(\d+)/(\d+) silk(\d+)\b", text).groups())
        require(4 <= self.hp <= self.full and p["HeroCorpseMoneyPool"] == 0, "生命不足或丝茧未取")
        self.player = dict(r["player"])
        require(r["movement"] == "native" and self.player["mode"] in ("Off", "None", 0, False),
                "仅支持普通模式原生移动")
        if p.get("hasSuperJump") is False:
            self.player["hasSuperJump"] = False
        elif p.get("hasSuperJump") is True and self.player.get("hasSuperJump", True) is True:
            self.player["hasSuperJump"] = True
        self.skills = nav.unlocked(self.player, None)
        require(p.get("DiscoveredLocation_Armada") is True and type(p.get(ENGINE)) is bool,
                "缺少舰队航点或引擎原生标记")
        for flag in ("bayPirateBossFinalEncountered","upgradedSeafarerCrest"):
            require(flag not in p or p[flag] is False, "已进入终战或标记不明，不重跑船内路线")
        self.escape = p[ENGINE]
        require(not self.m.get("escape") or self.escape, "引擎标记回退")
        self.rest = p.get("respawnScene") == S9 and p.get("respawnMarkerName") == "RestBench"
        if self.escape:
            require(scene in ESCAPE, "引擎已毁，核对实际逃生房间")
            require(goal == "island", "引擎已毁，请改用完整逃生目标")
        else:
            require(scene not in (CUT, ISLAND), "未确认引擎已毁，转场观测不符")
            require(self.player.get("respawnScene") == p.get("respawnScene"),
                    "房间和进度的重生点不一致")
            if p.get(MAP) is not True:
                require(not any(i.get("name") == "BayGalleonMap" and
                                (i.get("n",0) > 0 or i.get("AmountWhileHidden",0) > 0)
                                for i in s.get("bag",{}).get("items",[])),
                        "地图物品与船内标记冲突，禁止重新取图或启动引擎")
            require(p.get(MAP) is True, "回 01 的 (252.67,116.47) 核实船内地图")
            require(self.rest or (p.get("respawnScene") == S1 and p.get("respawnMarkerName") == "RestBench"),
                    "尚未确认 01 或 09 的长椅")
            require(not m.get("rested09") or self.rest, "09 重生点回退，不沿用旧航程")
        self.time = float(r["timer"])
        require(math.isfinite(self.time) and self.time >= 0, "游戏时间观测无效")
        self.sync(q)
        self.foes = [(e["name"], *nav.xy(e["xy"]), e["hp"]) for e in r["foes"]
                     if e.get("live") is True and e.get("hp", 0) > 0]
        self.lines = [*s.get("fsms", "").splitlines(), *n["active"]]
        self.prompt = n["prompt"] is True
        self.local = dict(s, room=dict(r, player=self.player))
        require(s["map"]["rows"], "未读到船内碰撞")
        self.w = Field.snapshot(s["map"])
        self.floor = self.w.snap(*self.pos, .5, .65) if self.ground else None
        if self.ground and not self.lock and scene != CUT:
            require(self.floor, "地面支撑与角色位置不符")
            if "floor" in n:
                require(len(n["floor"]) == 33 and abs(float(n["floor"][16])-.32-FOOT) < .7,
                        "脚下探测与观测不符")
        self.prev = m.get("phase", "")

    def sync(self, q):
        m = self.m
        require(m.get("goal", self.goal) == self.goal, "更换目标需新记忆")
        require(type(q["frame"]) is int and q["frame"] > m.get("frame", -1), "帧号重复或回退")
        require(self.time + .01 >= m.get("timer", 0), "游戏时间回退，停止旧计划")
        changed = self.scene != m.get("scene")
        if changed and "scene" in m:
            # The automatic CUT can pass entirely between two snapshots.
            skipped = m["scene"] == S3 and m.get("expect") == CUT and self.scene == ISLAND
            require(m.get("expect") == self.scene or skipped, "非计划转场，请重新核对")
        if changed or self.escape != m.get("escape"):
            m.update(arrived_from=m.get("scene"), attempts={}, stage_steps=0, trail=[],
                     pilot={}, phase="", hurt=0, misses=0)
        m.pop("expect", None)
        m["misses"] = m["misses"] + 1 if "route stopped" in self.s.get("last", "") else 0
        require(m["misses"] < 3, "连续未通过站位检查")
        m["hurt"] = m["hurt"] + 1 if self.hp < m.get("hp", 0) else 0
        require(m["hurt"] < 3, "连续受伤，核查危险区")
        m.update(goal=self.goal, scene=self.scene, frame=q["frame"], hp=self.hp,
                 timer=self.time, escape=self.escape)
        if self.rest and not self.escape:
            m["rested09"] = True
        if self.escape:
            # PlayTime is an observation clock, never an inferred countdown.
            m.setdefault("escape_start", self.time)
            m["observed_game_s"] = round(self.time - m["escape_start"], 3)

    def emit(self, name, line, tries=4, *, gate=None, precise=False):
        m = self.m
        require(m.get("steps", 0) < 240 and m["stage_steps"] < (48 if self.escape else 64),
                "抵达船内分段上限")
        counts = m["attempts"]
        counts[name] = counts.get(name, 0) + 1
        require(counts[name] <= tries, "重复尝试 " + name)
        if name not in ("餐厅战", "机舱战", "战斗间歇", "等待剧情", "等待回控", "休息", "玻璃窗"):
            trail = m["trail"]
            tile = (round(self.x * 2), round(self.y * 2))
            trail.append(list(tile))
            del trail[:-9]
            if len(trail) >= 6 and len({tuple(v) for v in trail[-6:]}) <= 2:
                raise Stop("反复滞留或往返，核查障碍")
        if not line.startswith("here="):
            pad = .17 if precise else .35 if self.ground else .78
            line = (f"here={self.scene} " + nav.check(self.x, self.y, self.hp, self.ground,
                    pad, pad, .43 if self.ground else 1.1) + " " + line)
        line = line.replace(",,c", ",0,c")
        ms = elapsed_ms(line)
        require(line.startswith("here=" + self.scene + " check=") and 0 < ms <= 6000, "缺少守卫或时长过大")
        if gate:
            m["expect"] = gate
        m.update(phase=name, steps=m.get("steps", 0)+1, stage_steps=m["stage_steps"]+1,
                 last_limit_ms=ms)
        if self.escape:
            m["escape_actions"] = m.get("escape_actions", 0) + 1
            m["escape_limit_ms"] = m.get("escape_limit_ms", 0) + ms
        return line

    def danger(self, r=5):
        return any(math.dist((x,y), self.pos) < r for _,x,y,_ in self.foes) or any(
            e.get("risk", 0) > 0 and math.dist(nav.xy(e["xy"]), self.pos) < r
            for e in self.near["samples"])

    def blockers(self, x, y, radius=.22):
        return _near_body(self.w, x, y, radius)

    def tagged(self, regex, x, y, radius):
        for line in self.lines:
            pos, sep, path = line.partition(" ")
            if sep and re.search(regex, path.split("|", 1)[0], re.I) and math.dist(
                    nav.xy(pos), (x,y)) <= radius:
                return True
        for line in self.s.get("shapes", "").splitlines():
            if not re.search(regex, line, re.I):
                continue
            pair = re.search(r" ([-.0-9]+,[-.0-9]+) ([-.0-9]+,[-.0-9]+) ", line)
            if pair:
                a,b = map(nav.xy, pair.groups())
                if math.dist(((a[0]+b[0])/2, (a[1]+b[1])/2), (x,y)) <= radius:
                    return True
        return False

    def seated(self):
        if self.scene != S9 or not self.rest or self.hp != self.full or math.hypot(self.vx,self.vy) >= .9:
            return False
        if abs(self.x-14.73) > .75 or abs(self.y-6.9) > 1.4:
            return False
        return any(re.search(r"(?: |/)RestBench\|Bench Control\|Resting\s*$", line)
                   and math.dist(nav.xy(line.split(" ",1)[0]),(14.73,6.118)) < 1.5 for line in self.lines)

    def check_side_object(self):
        """Never credit or revisit a side item solely from its serialized anchor."""
        self.m.pop("side_observation",None)
        if self.escape or self.scene not in SIDE_OBJECTS:
            return
        name,x,y = SIDE_OBJECTS[self.scene]
        bounds = (box(r["bounds"]) for r in self.s["map"]["rows"] if name in r.get("name",""))
        confirmed_shape = any(math.dist(((a+c)/2,(b+d)/2),(x,y)) < 2.3 for a,b,c,d in bounds)
        visible = self.tagged(re.escape(name),x,y,2.3) or confirmed_shape
        if not visible:
            return
        states = {line.rsplit("|",1)[-1].strip() for line in self.lines
                  if name in line.split("|",1)[0] and
                  math.dist(nav.xy(line.split(" ",1)[0]),(x,y)) < 2.3}
        self.m["side_observation"] = dict(scene=self.scene,name=name,states=sorted(states),frame=self.m["frame"])
        if self.prompt and math.dist(self.pos,(x,y)) <= 3.5:
            raise Stop("支线物件附近有提示，先确认物品，不盲按 " + name)
        # An isolated Pickup Range or the shard barrel does not identify loot.
        if self.scene == S2 and confirmed_shape and states & {"Closed","Wait For Hit","Unopened"}:
            raise Stop("02 可见未开的宝箱 (187.8,64.3)，先核实再离开")

    def gate(self, name):
        target, _, x, y = DOORS[self.scene, name]
        require(_door(self.room, name), "关闭或目标异常的门 " + name)
        require(not self.prompt, "门前仍有交互提示")
        if name == "top1":
            require(abs(self.x-x) <= 2 and self.y >= y-6.6, "炉道顶口尚未对齐")
            lead = "570:j:scene" if self.ground else "480:rj:scene"
        else:
            require(abs(self.x-x) <= 6.5 and abs(self.y-y) <= 2.05, "未到出口")
            require(not any(k in ("solid","hazard") for *_,k,_ in self.w.window(
                    min(self.x,x)-.04, self.y-1.27, max(self.x,x)+.04, self.y+.36)),
                    "门点存在，但通道仍被阻挡")
            lead = "885:" + ("r" if x > self.x else "l") + ":scene"
        return self.emit("过门 " + name, lead + f" 2900:-:in={target} 710:-:control", 2, gate=target)

    def flat(self, x, name="平地"):
        """A fast line only where the current platform spans the whole target."""
        require(self.floor is not None and self.floor.margin(x) >= -.04, "目标与脚下台面不连续")
        sign = 1 if x > self.x else -1
        dx = abs(x-self.x)
        sprint = "dash" in self.skills and dx >= 15 and self.floor.margin(x) >= 1.4
        stride = min(dx, (26 if self.escape else 31) if sprint else 14)
        u = self.x + stride*sign
        if self.near.get("floor"):
            for i in range(1, min(16, int(stride))+1):
                z = self.near["floor"][16+i*sign]
                require(z is not None and abs(self.near_y+.32-float(z)-self.floor.z) <= .95,
                        "水平通道出现落差")
        duration = math.ceil(160+stride*(96 if sprint else 135))
        key = "~" + nav.number(u) + (",0,c" if sprint else "")
        if stride > 7:
            key += ":danger"
        return self.emit(name, f"{duration}:{key} 90:-", 10)

    @property
    def near_y(self):
        return nav.xy(self.near["here"])[1]

    def move(self, x, y, name, tolerance=.54):
        if self.ground and math.dist(self.pos, (x,y)) <= tolerance:
            return None
        if self.floor and self.floor.margin(x) >= .02 and abs(self.floor.y-y) < .7:
            return self.flat(x, name)
        require(not self.escape, "逃生阶段拒绝整房搜索")
        require(not self.swim, "游泳中不使用陆地导航")
        out = nav.navigate(self.local, self.m["pilot"], x, y, expected_scene=self.scene,
                           min_hp=4, search_limit=30, max_steps=20, max_retries=3, tolerance=tolerance)
        if out == "DONE":
            return None
        require(not out.startswith("STOP"), name + " " + out.removeprefix("STOP "))
        return self.emit(name, out, 20)

    def water(self):
        require(self.hp >= 5 and self.scene in (S2, S3, S4, S5, S8), "水面或生命异常")
        if self.escape:
            target = {S8:179, S2:213 if self.y < 107 else 183, S3:76}[self.scene]
        else:
            target = {S2:183 if self.rest else 219, S3:174, S4:322, S5:332, S8:32}[self.scene]
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Bay"))
        try:
            import swimmer
            report = swimmer.recovery(self.s, self.m, target_x=target)
        except (ImportError, OSError) as exc:
            raise Stop("缺少游泳恢复模块或标定数据") from exc
        finally:
            sys.path.pop(0)
        require(isinstance(report,dict), "船内游泳观测不一致")
        stage = self.m["water_stage"] = report["stage"]
        if stage == "landed":
            require(self.ground and not self.lock and not self.swim, "未确认站稳")
            self.m.update(pilot={},trail=[])
            return None
        command = report.get("command")
        require(stage in ("approach","escape") and command and elapsed_ms(command) <= 1800,
                "船内落水 " + report.get("reason","无岸台"))
        return self.emit("船内上岸", command, 5)

    def shift(self, x, name, *, gap=False):
        """Bounded escape steering. Tolerate changes in platforms, not solid walls."""
        require(not self.swim, "游泳中不可按陆地路线转向")
        if self.floor and self.floor.margin(x) >= .02:
            return self.flat(x, name)
        sign = 1 if x > self.x else -1
        side = "r" if sign > 0 else "l"
        d = abs(x-self.x)
        require(d >= .18, "水平转向过小 " + name)
        span = min(d, 11 if gap else 4)
        a,b = sorted((self.x, self.x+sign*span))
        objects = list(self.w.window(a-.18, self.y-1.18, b+.18, self.y+.31))
        require(not any(k == "hazard" for *_,k,_ in objects), name+" 前方伤害区")
        obstruction = next((o for o in objects if o[4]=="solid"), None)
        if obstruction:
            rise = obstruction[3]+FOOT-self.y
            require(self.ground and 0 < rise < 5.35 and abs(x-self.x) < 9, name+" 前方仍有挡板")
            return self.emit(name, f"320:{side}j 550:~{nav.number(x)} 320:-:land", 3)
        if self.ground and gap and "dash" in self.skills and d >= 9:
            # Keep below the ceiling in the cross-ship tunnels.
            high = not any(k in ("solid","hazard") for *_,k,_ in
                           self.w.window(a, self.y+.31, b, self.y+6.1))
            jump = f"235:{side}j " if high else ""
            claw = (f" 74:{side} 365:{side}s" if d > 19 and self.player.get("hasHarpoonDash") is True else "")
            return self.emit(name, jump + f"406:{side}c" + claw + f" 480:~{nav.number(x)} 215:-:land", 5)
        cap = min(1200, int(d*132+175))
        return self.emit(name, f"{cap}:~{nav.number(x)} 300:-:land", 6)

    def rise(self, left, right, top, side, name):
        """A wall kick, an ordinary jump or a roof-checked native charge."""
        require(left-.9 < self.x < right+.9 and self.y < top+.8, name+" 竖井外")
        require(not self.swim, "水中不可当作井底")
        sign = 1 if side == "r" else -1
        if self.ground and self.floor and self.silk and "soar" in self.skills:
            roof = self.w.roof(self.floor, self.x)
            trigger = top - 3.7
            ray = self.near.get("up", None)
            if (roof and roof >= top+1.1 and trigger-self.y > 7.4 and
                    (ray is None or float(ray)+self.y >= top+.8)):
                wait = min(4200, int(2900+(trigger-self.y)*1000/33))
                mid = nav.check(self.x, trigger, self.hp, False, .5, .5, 1.6)
                return self.emit(name+" 蓄力", f"{wait}:%{nav.number(trigger)} {mid} "
                                 f"130:{side}j 310:{side} 490:-:control", 2, precise=True)
        if self.ground:
            if "double" in self.skills and top-self.y > 6:
                return self.emit(name+" 二跳", f"382:{side}j 68:{side} 380:{side}j 170:{side}:wall", 3)
            return self.emit(name+" 起跳", f"407:{side}j 240:{side}:wall", 3)
        if set(self.flags) & {"W", "C"}:
            require("wall" in self.skills, name+" 需要蹬墙")
            contact = [o for o in self.w.window(self.x-.65,self.y-1,self.x+.65,self.y+.32) if o[4]=="solid"]
            if not contact:
                return self.emit(name+" 贴墙", f"210:{side}:wall", 2)
            face = min(contact, key=lambda o: min(abs(o[0]-self.x),abs(o[2]-self.x)))
            require(not re.search(r"non slider|no.?clamber", face[5], re.I), name+" 当前面不可攀")
            towards = "r" if face[0] > self.x else "l"
            # The next frame confirms the new contact. No repeated jump chain
            # from a guessed air position, including in the two escape shafts.
            return self.emit(name+" 蹬墙", f"378:{towards}j 205:{towards}:wall", 8)
        require("V" not in self.flags, name+" 等待升腾取消后重新定位")
        edge = right if sign > 0 else left
        if abs(self.x-edge) <= 1.35:
            return self.emit(name+" 攀附", f"225:{side}:wall", 3)
        return self.emit(name+" 空中收束", f"315:{side}:wall 90:-:land", 4)

    def valve(self, name, action):
        scene,x,y = LEVER[name]
        require(self.scene == scene and abs(self.x-x) <= 3 and abs(self.y-y) <= 5.7 and not self.prompt,
                "未靠近舱盖开关 " + name)
        require(self.tagged(r"Lever Top|Ship_Hatch", x, y, 3.8) or
                any(o[4]=="solid" and "Platform" in o[5]
                    for o in self.w.window(x-3.8,y-2.5,x+3.8,y+3.7)), "舱盖或拉杆不在场")
        return self.emit("舱盖 "+name, action, 3)

    def break_at(self, key, action):
        """Only target an observed physical blocker with matching name/position."""
        scene,x,y,pattern = BREAKS[key]
        require(scene == self.scene, "破墙房间不符")
        found = [o for o in self.w.window(x-.75,y-.8,x+.75,y+.8)
                 if o[4] == "solid" and re.search(pattern,o[5],re.I)]
        if not found:
            return None
        bound = min(max(o[0]-self.x, self.x-o[2], 0) for o in found)
        if bound > 2.6 or abs(self.y-y) > (5.35 if key=="B" else 3.3):
            return None
        require(not self.prompt, "破墙处出现其他提示")
        return self.emit("破墙 "+key, action, 4)

    def fight(self):
        if self.escape:
            return None
        involved = [(n,x,y,h) for n,x,y,h in self.foes
                    if n.startswith("Bay Pirate ") and abs(y-self.y) < 12 and
                    math.dist(self.pos,(x,y)) <= (17 if self.scene in (S6,S8) else 5.2)]
        if not involved:
            return None
        require(self.hp >= 5 and not self.prompt, "近敌战斗条件不满足")
        data = self.m
        total = sum(e[3] for e in involved)
        data["unchanged"] = data.get("unchanged", 0)+1 if data.get("foe_hp")==total else 0
        data["foe_hp"] = total
        require(data["unchanged"] < 6, "连续六段未见敌人血量变化")
        arena = (self.scene==S6 and 274 < self.x < 314 or self.scene==S8 and 92 < self.x < 120)
        if self.scene in (S6,S8) and not arena:
            if all(math.dist(self.pos, e[1:3]) > 5.2 for e in involved):
                return None
        if self.silk >= 9 and self.hp <= self.full-3 and self.ground and not self.danger(11):
            return self.emit("战中缚丝", "1370:b 620:-", 2)
        name = {S6:"餐厅战", S8:"机舱战"}.get(self.scene, "沿途清敌")
        return self.emit(name, "1150:! 170:-" if arena else "740:!hold 190:-", 26 if arena else 6)

    def normal(self):
        x,y = self.x,self.y
        if self.scene == S2:
            return self.well()
        if self.scene == S3:
            return self.move(175,110.55,"回中井") or self.gate("right1")
        if self.scene == S4:
            if x < 219.32 and y > 48 and self.blockers(219.32,52.58):
                return self.valve("lower","82:ra 410:-")
            if x > 313 and y > 51 and _door(self.room,"right1"):
                return self.move(322,55.55,"上层舱口") or self.gate("right1")
            if x < 258 and y > 49:
                return self.move(259.8,52.55,"上层横廊")
            if y > 49 and x < 266:
                return self.shift(263.5,"下到机械舱")
            if x < 297:
                return self.move(300.5,41.55,"过低顶机械廊")
            return self.move(322,37.55,"下层舱口") or self.gate("right2")
        if self.scene == S5:
            return self.east()
        if self.scene == S6:
            return self.dining()
        if self.scene == S9:
            if self.rest:
                if self.goal == "bench" and self.ground:
                    return "DONE"
                return self.move(33,6.89,"离开休息间") or self.gate("right1")
            action = self.move(14.73,6.89,"靠近长椅",.4)
            if action:
                return action
            require(self.prompt and self.tagged(r"(?:^|/)RestBench(?:/|$)",14.73,6.118,2.2),
                    "09 长椅未见提示或本体")
            return self.emit("休息","80:u 1900:-",2)
        require(self.rest, "毁引擎前请确认 09 长椅")
        if self.scene == S7:
            return self.furnace()
        return self.engine()

    def well(self):
        x,y = self.x,self.y
        if self.rest:
            # The plate opens the dining door only. The lower left exit to
            # the furnace needs an independent open corridor observation.
            if x > 217 and y > 70:
                if self.blockers(218,75.57):
                    return self.move(214,70.4,"绕中井上沿")
                return self.shift(213.1,"回中井")
            if x >= 206 and y > 47:
                return self.move(213.1,41.56,"下到井底")
            if x > 206 and self.blockers(207.8,41.56):
                return self.wait_block("井底左侧仍有阻挡")
            return self.move(183.6,41.56,"炉道门前") or self.gate("left3")
        upper = _door(self.room,"right3")
        below = _door(self.room,"right4") and not self.blockers(221.9,41.55,4.15)
        require(upper or below, "02 下部右侧两条通道都未证实")
        # The lower opening can be behind a solid panel, even with an active
        # TransitionPoint. In that case take the higher hatch at y53.
        if (y < 48 and below) or not upper:
            return self.move(232.8,41.55,"下右口") or self.gate("right4")
        if y > 107:
            if x > 217.1:
                return self.move(216.72,110.55,"中井东沿",.35)
            if abs(x-213.15) < .4 and not self.ground:
                return self.emit("中井等待落台","570:-:land",2)
            return self.shift(213.15,"落到井台")
        if y > 76:
            return self.move(213.06,70.4,"中井下行")
        if y > 61:
            return self.move(213.06,58.55,"中井浮台")
        if y < 49 or x < 216.6:
            return self.move(217.1,52.56,"上层活门",.36)
        if self.blockers(219.5,52.56):
            return self.valve("well","87:ra 330:-")
        return self.gate("right3")

    def east(self):
        x,y = self.x,self.y
        # The first left exit goes to the plate. On returning, go higher to
        # bench 09, then back down to the same dining room, exiting left.
        # On a fresh snapshot at the 09 doorway, visit the bench first. No
        # assumption is made about the plate, which is rechecked on returning.
        at_bench_door = y >= 90 and x < 336 and _door(self.room,"left4") and self.goal != "plate"
        upper = (self.m.get("plate") or at_bench_door) and not self.rest
        if y < 54:
            if x < 327:
                return self.move(331.7,35.55,"东井底")
            if x > 335.6 and self.blockers(339.3,46.62):
                return self.valve("climb","96:ua 360:-")
            return self.move(331.85,64.58,"东井上升")
        if y < 71:
            return self.move(324.6,77.56,"攀上餐厅层")
        if upper:
            if y < 90 and 333 < x < 339 and self.blockers(337.6,92.55):
                return self.valve("upper","136:j 82:ua 760:-:land")
            return self.move(319.6,92.56,"休息间左口") or self.gate("left4")
        return self.move(319.6,77.56,"餐厅左口") or self.gate("left1")

    def wait_block(self, name):
        require(self.m["attempts"].get(name,0) < 2, name)
        return self.emit(name,"380:-",2)

    def dining(self):
        x,y = self.x,self.y
        left_clear = plate_open(self.w,self.room)
        if left_clear:
            self.m["plate"] = True
            if self.goal == "plate":
                return "DONE"
        elif self.m.get("plate"):
            # Do not trust an earlier observation after a scene reload.
            self.m["plate"] = False
        if not left_clear and x < 229:
            raise Stop("餐厅门关闭且处于门外")
        target_left = not left_clear or self.rest
        for wall in ((313.65,274.2) if target_left else (274.2,313.65)):
            ahead = (x-wall) if target_left else (wall-x)
            if ahead <= 0 or ahead > 18:
                continue
            if self.blockers(wall,77.6,.45):
                return self.wait_block("餐厅战门未开")
        if left_clear and self.rest:
            return self.move(225.8,75.56,"经压板门回井") or self.gate("left1")
        if left_clear:
            return self.move(323.2,77.56,"餐厅折返") or self.gate("right1")
        if abs(x-239.5) < .67 and self.ground and 75 <= y <= 77.8:
            # The plate can move down or disappear after the first step.
            if self.m["attempts"].get("踩压板",0) == 0 and y > 76.3:
                return self.emit("踩压板","155:j 710:-:land 205:-",1)
            return self.wait_block("复核压板左门")
        top = self.w.snap(239.5,77.07,.4,.48)
        return self.move(239.5,77.07 if top else 75.56,"踩压板前",.46)

    def furnace(self):
        x,y = self.x,self.y
        if x > 161 and y > 30:
            return self.move(169.7,21.55,"炉道东井下落")
        if x > 132 and y < 30:
            return self.move(141,38.55,"炉道中台")
        if x > 118 and y < 46:
            return self.move(113,21.56,"炉道西井")
        if y < 45:
            return self.move(111.4,51.56,"炉道西侧上升")
        if y <= 53.5 and abs(x-134) > .58:
            return self.move(134,51.56,"顶舱拉杆下",.36)
        lid = [o for o in self.w.window(132.3,63.15,135.7,64.69) if o[4]=="solid"]
        if lid and y >= 57 and y <= 63.5:
            return self.valve("furnace","96:ua 255:-")
        if y >= 60.45 and not lid:
            return self.gate("top1")
        return self.rise(132,135.9,65.5,"r","炉道顶口")

    def engine(self):
        x,y = self.x,self.y
        if x > 86:
            for wall in (119.8,92.2):
                if x > wall and x-wall < 16 and self.blockers(wall,68.6,.5):
                    return self.wait_block("机舱战门未开")
            return self.move(85.2,68.55,"机舱横穿")
        if 80.2 < x < 81.4 and y > 64:
            return self.wait_block("待机道踏板下降")
        if x > 70 and y > 64:
            return self.shift(80.82,"进入左下机道")
        if x > 52 or y < 69:
            return self.move(30.7,72.53,"机道左侧引擎台")
        require(x > 9 and 70 < y < 79, "引擎左侧位置待现场核对")
        if x > 18.5:
            return self.move(17.91,72.53,"引擎台左缘")
        if x > 15.2:
            return self.move(13.95,72.53,"靠近引擎")
        require(self.ground and self.hp >= 7 and self.silk >= 2 and not self.prompt and not self.danger(9),
                "引擎前需落地、至少七格生命与两丝并清场")
        require({"double","dash","wall"} <= self.skills, "逃生能力未核实")
        require(self.tagged(r"(?:^|/)(?:Bay |Galleon |Bay Galleon |Ship )*Engine(?: Core| Control)?(?:/|$)|"
                            r"engine_room_(?:core|engine)|reactor core|(?:^|/)Bay_break_engine$",12,74,7),
                "缺少引擎主体的现场状态机或碰撞路径，不能按攻略估计坐标直接攻击")
        if self.goal == "ready":
            return "DONE"
        require(self.goal == "island", "已过选择的阶段，不摧毁引擎")
        # No assertion of engine destruction until a new snapshot reports it.
        if self.m["attempts"].get("击引擎",0) % 2 == 0:
            return self.emit("击引擎","65:l 78:a 245:- 78:a 255:-",4)
        return self.emit("击引擎","135:j 74:la 245:- 75:a 465:-:land",4)

    def escape_engine(self):
        x,y = self.x,self.y
        # Do not walk back down to the engine when a breakable has disappeared.
        if x < 49.3:
            wall = self.break_at("A","65:ra 175:- 78:ra 175:-")
            if wall:
                return wall
            if x < 32 and self.ground:
                return self.shift(32.8,"右到机台尽头")
            if x < 39.7:
                if self.ground:
                    require("double" in self.skills and "dash" in self.skills, "离台能力不足")
                    require(not self.danger(3), "机台出口危险")
                    return self.emit("跳往逃生井","146:rj 366:rc 82:r 383:rj 370:r:wall",2)
                return self.shift(44.5,"落入逃生井")
            if y < 92.85:
                return self.rise(39.9,48.9,93.55,"r","机舱左井")
            return self.shift(53.7,"翻过 A 墙")
        if x < 66 and y > 85:
            if x < 61:
                return self.shift(61.94,"穿过上部横廊")
            if x <= 63.6 or abs(x-64.93) > .45:
                return self.shift(64.93,"上廊右落")
            return self.emit("下到单向墙","520:-:land",2)
        if x < 76.5:
            wall = self.break_at("oneway","73:ra 210:- 80:ra 180:-")
            if wall:
                return wall
            if y < 74.5:
                raise Stop("掉到逃生上廊下方，先核对水位和挡板")
            if x < 67.3:
                return self.shift(69.5,"上廊短跳")
            if x < 70.2:
                return self.shift(70.55,"靠近单向墙")
            return self.shift(80.75,"离开上廊")
        if x < 92 and y > 74:
            if x >= 85.7 and self.blockers(86.8,81.17):
                return self.valve("engine","86:la 295:-")
            if abs(x-80.72) < .62:
                return self.emit("落向下层","455:-:land",2)
            return self.shift(80.72,"中部井口")
        if x < 85 and y < 75:
            if self.ground and y < 63:
                return self.rise(77,85.1,68.55,"r","机舱中井")
            return self.shift(85.45,"下层右台")
        if x < 126.9:
            if x < 118.4:
                return self.shift(122.1,"穿过战斗甲板",gap=True)
            return self.shift(127.95,"移至 B 墙下")
        if y < 82.88 and x < 136:
            if abs(x-128.08) > .66 and self.ground:
                return self.shift(128.08,"对准右竖井")
            wall = self.break_at("B","104:j 85:ua 490:-:land")
            if wall:
                return wall
            require(not self.blockers(128.2,72.67), "右竖井上方出现未知阻挡")
            return self.rise(126.74,129.9,83.56,"r","机舱右井")
        require(77 < y < 89, "机舱右出口高度异常")
        for key in ("bulkhead","engine_exit"):
            wall = self.break_at(key,"78:ra 215:- 75:ra 195:-")
            if wall:
                return wall
        if x >= 177 and abs(y-84) <= 2:
            return self.gate("right1")
        if x < 136.2 and self.blockers(138.7,83.54):
            return self.shift(135.5,"右廊挡板")
        if x < 144.4:
            return self.shift(148.35,"前半段低顶",gap=True)
        if 155 < x < 162.4 and y < 81:
            return self.shift(164.1,"脱离后廊凹槽")
        if x < 162.4:
            return self.shift(166,"后半段低顶",gap=True)
        return self.shift(177.5,"返回中井前")

    def escape_well(self):
        x,y = self.x,self.y
        if y > 108.35:
            for key in ("mid","west"):
                wall = self.break_at(key,"77:la 210:- 78:la 170:-")
                if wall:
                    return wall
                _,wx,_,_ = BREAKS[key]
                if x > wx + 3 and self.blockers(wx,110.6):
                    return self.shift(wx+2.6,"靠近上层木板")
            if x < 186 and abs(y-111) < 2:
                return self.gate("left1")
            return self.shift(183.5,"中井顶部向左",gap=True)
        # In the live escape the middle well is capped by the hull. The
        # upper deck is reachable only after leaving the room and re-entering.
        if any(r.get("name","").endswith("Roof Collider_Basic (33)")
               and not r.get("trigger") and r.get("active") is not False
               for r in self.s["map"]["rows"]):
            raise Stop("中井船壳封顶。核对盐水后走右四门，经过 04、05、01 回 02 顶层再向左")
        if x < 199:
            return self.shift(201.4,"越过西侧缺口",gap=True)
        if x < 209.8:
            for gate_x in (203.9,207.25):
                if 0 < gate_x-x < 2.6 and self.blockers(gate_x,83.56):
                    if gate_x > 205 and x < 205.78:
                        return self.shift(205.96,"移到第二舱盖前")
                    return self.valve("leave" if gate_x < 205 else "leave_right","80:ra 235:-")
            if x < 201.75 and self.blockers(203.9,83.56):
                return self.shift(202.33,"西舱盖左缘")
            return self.shift(210.15,"进中井竖道")
        if x > 216.5 and self.ground:
            return self.shift(214.8,"移到中井西侧")
        if self.ground and 103.8 < y < 107.8 and 211.4 < x < 214.9:
            return self.emit("井顶越沿","265:j 185:lj 510:~208.8 350:-:land",2)
        # The lower ledges in the shaft change as the ship sinks.
        side = "l" if y > 95 or x < 212 else "r"
        return self.rise(208,216,110.56,side,"中井顶层")

    def escape_bridge(self):
        x,y = self.x,self.y
        if x > 132.5:
            wall = self.break_at("window_hall","78:la 220:- 78:la 155:-")
            if wall:
                return wall
            if x > 154:
                return self.shift(149,"驾驶舱入口低顶",gap=True)
            if y > 106.5:
                return self.shift(135.4,"下到横廊")
            if self.blockers(130.4,104.1):
                return self.shift(133,"接近驾驶舱挡板")
        if x >= 80:
            if self.ground and y < 102.6 and x > 102:
                return self.shift(105.9 if x > 107.5 else 100.3,"出横廊凹槽")
            if x > 115:
                return self.shift(112,"下层横廊东段",gap=True)
            if x > 86.5:
                return self.shift(85.9,"下层横廊西段",gap=True)
            return self.shift(76.55,"玻璃前竖井")
        if y < 119.7:
            return self.rise(74.1,79.25,120.56,"l","玻璃窗层")
        if not self.ground:
            return self.emit("窗台收势","385:~71.3 295:-:land" if x > 70 else "330:-:land",3)
        if x > 55.55:
            return self.shift(54.5,"接近玻璃")
        require(51.2 < x <= 55.55 and 119.7 <= y < 125 and not self.prompt,
                "未到驾驶舱玻璃前")
        _, wx, wy, _, _ = SCRIPTS[S3]
        require(self.tagged("Bay Galleon Break Window",wx,wy,5),
                "逃生玻璃尚未在场，不能凭静态锚点击打")
        require(self.ground and not self.danger(2.3), "破窗前未落稳或有伤害源")
        # End on a single slash and passive transition waits. Do not keep
        # attacking as a cutscene takes control.
        return self.emit("玻璃窗", "48:l 130:j 95:la:scene 2140:-:scene 810:-",3,gate=CUT)

    def step(self):
        if self.swim or "water_rescue" in self.m:
            recovery = self.water()
            if recovery:
                return recovery
        self.check_side_object()
        if self.scene == ISLAND:
            require(207 < self.x < 231 and 4 < self.y < 22, "未在孵育崖下方登陆点")
            require(self.m.get("arrived_from") in (S3,CUT), "缺少破窗或逃生过场的连续观测")
            if self.lock or not self.ground:
                return self.emit("等待剧情","420:-:control",7)
            return "DONE"
        if self.scene == CUT:
            return self.emit("等待剧情","1230:-:in="+ISLAND+" 360:-",9,gate=ISLAND)
        if self.lock:
            if self.seated():
                return self.emit("长椅起身","315:r 510:-:control",2)
            require(not self.prompt and (self.prev or self.m["stage_steps"] < 2 or "!" in self.flags),
                    "未知锁定或正在交互")
            return self.emit("等待回控","245:-" if self.escape else "705:-",6)
        if self.escape:
            return {S8:self.escape_engine, S2:self.escape_well, S3:self.escape_bridge}[self.scene]()
        if self.goal == "bench" and self.rest and self.ground:
            return "DONE"
        if self.goal == "plate" and (self.scene not in (S2, S4, S5, S6) or self.rest and self.scene != S6):
            raise Stop("已越过餐厅阶段，不能追认压板")
        fight = self.fight()
        if fight:
            return fight
        if self.hp <= self.full-3 and self.silk >= 9 and self.ground and not self.prompt and not self.danger(10):
            return self.emit("平台缚丝","1410:b 760:-",2)
        answer = self.normal()
        require(isinstance(answer,str) and answer, "当前位置缺少下一段支持")
        return answer
