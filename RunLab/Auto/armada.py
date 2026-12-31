"""Bay_Armada and the first cabin of the Dauntilus. Pure snapshot planner.

Returns one candidate, STOP or DONE. Does not deliver commands or read any files.
The ships move. Atlas coordinates identify areas, never a guaranteed landing.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

from Atlas.Pilot import motion, navigator as nav

FLEET, CABIN, SHAFT = "Bay_Armada", "Bay_Ship_01", "Bay_Ship_02"
OBSERVE = ("room near map scan read=DiscoveredLocation_Armada,destroyedBayGalleonEngine,"
           "HasBayGalleonMap,respawn,HeroCorpseMoneyPool")
GOALS = ("cabin", "bench", "map", "interior")
MAP = "HasBayGalleonMap"
CANNONS = ((178.4, 15.9), (460.1, 18.8), (702.1, 6.4))
# Two deck lips have a hull below them. Only a measured vertical edge,
# never the bounds of a curved hull, may be used for a wall contact.
HULLS = {82: (77.424,23.45), 349: (342.654,22.11)}
# Nominal standing positions. Never count the sail/bounce collider as a deck.
DECKS = ((82, 23.45), (116.6, 21.36), (142.4, 19.24), (161.4, 16.08),
         (175.85, 16.08), (224, 23.97), (236.9, 21.07), (277, 25.23),
         (291, 12.89), (303.5, 12.89), (323, 8.27), (349, 22.11),
         (377.4, 40.23), (391, 17.4), (411, 18.84), (425, 20.02),
         (441, 20.02), (457.55, 20.02), (508.2, 25.5), (519, 8.27),
         (541, 11.21), (553, 8.27), (579, 12.66), (614, 13.63),
         (702.1, 11.21), (726.2, 17), (733.05, 20.41), (745.5, 36.41), (759, 32.68),
         (775, 29.71), (794, 29.71), (811, 32.32), (826, 29.71),
         (845, 29.71), (863, 29.71), (878.5, 34.45), (895.54, 36.23))
HATCH = (898.21, 35.55)
BENCH = (366.85, 119.83)
PICKUP = (252.67, 116.47)
MAP_TAKEOFF = 257.05
MAP_JUMP = "323:j 80:- 275:j 625:~253.28 930:-:land 160:-"
GLIDE = "425:rj 72:r 455:rj 65:r 432:rc 56:r 464:rs"
# Horizontal offset and height sampled from the unobstructed gamorga-glide run.
# The rightward steering key is held through dash, clawline and glide.
GLIDE_OFFSETS = ((0, 0), (.27, .30), (1.65, 3.2), (2.47, 4.56), (3.57, 5.44),
                 (4.67, 5.04), (4.95, 4.78), (5.22, 4.94), (5.5, 5.58),
                 (6.6, 7.76), (7.42, 8.71), (7.97, 9.01), (9.37, 8.72), (13.07, 8.7),
                 (18.42, 8.7), (20.16, 8.59), (26.45, 8.59), (29.39, 8.57),
                 (30.63, 8.28), (33.44, 8.21), (35.99, 7.53), (38.54, 6.27),
                 (40.24, 5.12), (41.94, 3.93), (43.64, 2.73), (45.34, 1.53),
                 (46.47,.73), (47.89,-.27), (49.30,-1.27), (50.72,-2.27), (52.14,-3.28),
                 (54.97,-5.28), (57.81,-7.28), (60.64,-9.28), (63.47,-11.28))
# A lower, untested splice: the fort06-cross1 launch up to the clawline,
# followed by the unobstructed tail of gamorga-glide. The latter was recorded
# 5.63 units further ahead and 3.43 higher when the clawline accelerated.
LOW_GLIDE = "435:rj 460:rc 65:r 464:rs"
LOW_OFFSETS = (((0.,0.), (1.44,3.04), (2.29,4.5), (3.16,5.33), (3.61,5.49),
                (4.33,5.57), (11.22,5.57), (13.33,5.50), (14.53,5.16))
               + tuple((round(x-5.63,2), round(y-3.43,2)) for x,y in GLIDE_OFFSETS if x > 20.16))
# The short double jump in fort01-bow. Delay lateral input to rise beside
# the map shelf. Ground contact is computed from the actual platform height.
SHELF_HEIGHT = ((0, 0), (.19, 3.1), (.34, 4.89), (.415, 4.75), (.52, 4.2),
                (.60, 5.72), (.65, 6.56), (.675, 6.92), (.702, 7.15),
                (.778, 6.99), (.856, 6.43), (.911, 5.85), (.965, 5.09))
_FSM = re.compile(r"^(-?[\d.]+),(-?[\d.]+) ([^|]+)\|([^|]+)\|([^|\r\n]+)\r?$", re.M)
_SHAPE = re.compile(r"^.+? (-?[\d.]+),(-?[\d.]+) (-?[\d.]+),(-?[\d.]+) (.+?)\r?$", re.M)


def require(ok, reason):
    if not ok:
        raise nav.Unsafe(reason)


def gate(room, name, destination, arrival, allow_closed=False):
    gs = [g for g in room["gates"] if g["name"] == name]
    require(len(gs) == 1 and gs[0]["to"] == destination and gs[0]["gate"] == arrival
            and gs[0]["door"] is False and (gs[0]["closed"] is False or allow_closed),
            f"未确认 {name} 通往 {destination}/{arrival}")
    return gs[0]


def interpolate(points, at):
    for (a, u), (b, v) in zip(points, points[1:]):
        if a <= at <= b:
            return u + (v-u) * (at-a) / (b-a)
    raise nav.Unsafe("动作超出实录范围")


def clear(world, path, width=.04):
    xs, zs = zip(*path)
    walls = list(world.window(min(xs)-.65, min(zs)-.02, max(xs)+.65, max(zs)+nav.HEIGHT+.08))
    return not nav.hits(path, walls, width)


def shelf_safe(world, x, y, shelf):
    """Test nine perturbations of the delayed left turn beside the map."""
    for trial in motion.TRIALS:
        path = []
        for i in range(98):
            t = i / 100
            px = x + trial.dx - 8.25 * max(t - .695 - trial.timing, 0.)
            z = y - nav.FOOT + interpolate(SHELF_HEIGHT, t) + trial.height * min(1., t/.68)
            if t > .705 and z <= shelf.z:
                if shelf.margin(px) < .15:
                    return False
                path.append((px, shelf.z))
                break
            path.append((px, z))
        else:
            return False
        if not clear(world, path):
            return False
    return True


def glide_safe(world, x, y, target, dest, low=False):
    """Check the swept body and a vertical landing after releasing the glider."""
    distance = dest - x
    profile = LOW_OFFSETS if low else GLIDE_OFFSETS
    lo, hi = (24.9, 39.5) if low else (30.5, 63.)
    if not (lo <= distance <= hi and target.margin(dest) >= 1.05):
        return False
    # The independent leftward gamorga-return trace glides up to 1.14
    # higher at equal distance. Sweep both descent profiles.
    for trial, extra in ((trial, k) for trial in motion.TRIALS for k in (0, 1)):
        path = []
        for i in range(math.ceil(distance/.15)+1):
            d = min(distance, i*.15)
            h = interpolate(profile, d) + trial.height * min(d/5, 1.)
            tail = d + (5.63 if low else 0)
            h += extra * max(0., min(1.2, .15*(tail-32)))
            px = x + d + trial.dx + trial.dash * min(d/17, 1.)
            path.append((px, y-nav.FOOT+h))
        px, z = path[-1]
        if z < target.z+.35 or target.margin(px) < .2:
            return False
        path.append((px, target.z))
        if not clear(world, path):
            return False
    return True


@dataclass(frozen=True)
class Cast:
    """Relative offset at the clawline button edge, before automatic targeting."""
    dx: float
    dy: float
    keys: str
    double: bool = False
    dash: bool = False
    from_ring: bool = True


# Offsets of attested release styles, not hard-coded fleet ring locations.
CASTS = (
    Cast(0, 5.16, "431:j"), Cast(2.55, 5.16, "445:rj"),
    Cast(.2, 8.4, "430:j 54:- 358:j", True),
    Cast(2.6, 7.9, "430:j 59:- 304:rj", True),
    Cast(6.2, 8.55, "450:rj 50:r 380:rj", True),
    Cast(0., 5.38, "398:j", from_ring=False),
    Cast(3.4, 5.43, "418:rj", from_ring=False),
    Cast(0., 8.8, "392:j 65:- 426:j", True, from_ring=False),
    Cast(7.2, 8.8, "392:rj 65:r 426:rj", True, from_ring=False),
    Cast(13.21, 5.5, "435:rj 460:rc 65:r", False, True, False),
    Cast(17.98, 8.91, "385:rj 65:r 455:rj 417:rc 99:r", True, True, False),
)


class Equipment:
    """Pair interactive state machines with geometry in the current observation."""
    def __init__(self, s):
        self.boxes = [(nav.coords(tuple(map(float, row[:4]))), row[4])
                      for row in _SHAPE.findall(s["shapes"])]
        self.rings, self.cannons, self.grab, self.items = [], {}, [], []
        for x, y, path, fsm, value in _FSM.findall(s["fsms"]):
            point = nav.xy((x, y))
            name = path.split("/")[-1]
            self.items.append((point, path, fsm, value))
            if fsm == "Harpoon Dash" and name.startswith("Hero_Hornet") and value == "Ring Grabbing":
                self.grab.append(point)
            if fsm == "Control" and name.startswith("Harpoon Ring"):
                if any("Harpoon Ring" in who and a < point[0] < c and b < point[1] < d
                       for (a,b,c,d),who in self.boxes):
                    self.rings.append((point, value))
            if fsm == "cannon_control" and name.startswith("Pirate_Cannon_Mounted"):
                for n, center in enumerate(CANNONS):
                    if abs(center[0]-point[0]) < 2. and abs(center[1]-point[1]) < 3.:
                        require(n not in self.cannons, "同一炮位出现多个炮台，需重新观察")
                        self.cannons[n] = point, value

    def object_at(self, fragment, point, tolerance=1.4):
        if any(fragment in path and math.dist(pos, point) < tolerance for pos,path,_,_ in self.items):
            return True
        return any(fragment in name and a-tolerance < point[0] < c+tolerance
                   and b-tolerance < point[1] < d+tolerance for (a,b,c,d),name in self.boxes)

    def hanging(self, o):
        if not self.grab:
            return False
        require(len(self.grab) == 1 and math.dist(self.grab[0], o.pos) < .65 and
                "F" in o.flags and not o.grounded and math.hypot(*o.velocity) < 1. and
                sum(v == "Grab Idle" and math.dist(p, o.pos) < .65 for p,v in self.rings) == 1,
                "角色、钩环和触发范围没有共同确认挂稳")
        return True


def _cast_path(world, start, anchor, cast, hanging):
    """Require a free launch, a nearly horizontal hook and an unobstructed line."""
    x, y = start
    # A hook release first detaches the hero. The offset of the dash cast
    # was measured from ground, unlike the first five styles on attached rings.
    if cast.from_ring != hanging:
        return False
    for dx, dy in ((0., 0.), (-.25, -.25), (.25, .25)):
        end = x+cast.dx+dx, y+cast.dy+dy
        if not (2.7 <= anchor[0]-end[0] <= 10.2 and -1.65 <= anchor[1]-end[1] <= 1.0):
            return False
        z = y-nav.FOOT
        path = [(x, z)]
        if cast.double:
            before_dash = 7.3 if cast.dash else cast.dx
            path += [(x + before_dash*.40, z+5.1), (x + before_dash*.56, z+4.5)]
        if cast.dash:
            path.append((x+(7.3 if cast.double else 3.4), end[1]-nav.FOOT))
        path += [(end[0], end[1]-nav.FOOT), (anchor[0], anchor[1]-nav.FOOT)]
        if not clear(world, path):
            return False
    return True


def hull_edge(rows, world, deck):
    center, height = HULLS[deck]
    p = world.snap(deck, height, .3, 2.45)
    if not p:
        return None
    edges = set()
    for row in rows:
        if row.get("layer") != "Terrain" or row.get("trigger") or row.get("name", "").lower() != "shell collider":
            continue
        for path in row.get("paths") or ():
            for (x,y),(u,v) in zip(path, path[1:]+path[:1]):
                if abs(x-center) > 1.65 or abs(x-u) > .004 or abs(v-y) < 2.:
                    continue
                if not (1.1 < x-p.left < 2.8 and 0 < p.z-max(v,y) < 2.5):
                    continue
                if any(f.side == 1 and abs(f.edge-x) < .01 for f in motion.faces(world,x-.265,p.z,.09)):
                    edges.add(round(x,3))
    return (edges.pop()-.265, p) if len(edges)==1 else None


class Route:
    def __init__(self, s, memory):
        self.s = s
        self.goal = memory.get("armada_goal", "interior")
        require(self.goal in GOALS, "未知舰队目标")
        q = s["state"]
        self.o = o = nav.observe(s, None)
        self.scene, self.x, self.y = o.scene, *o.pos
        self.flags = o.flags
        self.p = s["progress"]
        self.auto = (q["autoPaused"] is True and o.text.startswith(o.scene+" PAUSED/pause ")
                     and o.text.rstrip().endswith("/NewPauseMenuScreen/Container/Controls/ContinueButton"))
        require(self.scene in (FLEET, CABIN, SHAFT) and o.near["scene"] == o.room["scene"] == o.scene
                and o.stamp and type(q["frame"]) is int, "场景或观测帧不匹配")
        require(q["connected"] is True and not q["remaining"] and q["current"] == q["key"] == ""
                and q["velocity"] and math.dist(nav.xy(o.near["here"]), o.pos) <= 1.2,
                "输入未完成、正在移动或观测不完整")
        require(self.auto or (q["autoPaused"] is False and o.text.startswith(o.scene+" PLAYING ")
                            and "/pause" not in o.text and (" ok " in o.text or " lock " in o.text)),
                "玩家暂停或角色尚未就绪")
        require(not re.search(r"Remap|Options|SaveProfile|Delete|ClearSave|Quit|Inventory|Menu_Title", o.text)
                and not re.search(r"manual menu|route stopped|input timeout|safety |disconnect|wrong room|error ",
                                  s.get("last", ""), re.I), "已进入菜单或上段输入中止")
        require(o.room["movement"] == "native" and o.player["mode"] == "Off" and " Hunter_v3 " in o.text,
                "仅使用已校准的普通模式猎人三阶原生移动")
        require(self.p["DiscoveredLocation_Armada"] is True and self.p["destroyedBayGalleonEngine"] is False,
                "舰队未开放或引擎已毁")
        require(self.p["HeroCorpseMoneyPool"] == 0 and o.hp >= 4 and not set(self.flags) & set("!BHS"),
                "生命不足、正在受伤或有遗失念珠")
        require(isinstance(o.room["foes"], list) and isinstance(o.near["prompt"], bool)
                and o.geometry["rows"], "缺少动态地图、交互或敌人观测")
        self.m = memory.setdefault("armada", {"goal": self.goal, "counts": {}})
        require(self.m["goal"] == self.goal and q["frame"] > self.m.get("frame", -1),
                "目标已变或没有新观测")
        self.m["frame"] = q["frame"]
        self.last = self.m.get("phase", "")
        self.gear = Equipment(s)
        self.foes = nav.threats(o)
        self.world = nav.scene_field(o, self.foes)
        self.floor = self.world.snap(self.x, self.y, .28, .45) if o.grounded else None

    def record(self, label, limit=3):
        counts = self.m["counts"]
        # Bound retries even if the moving ship changes the exact landing point.
        count = counts.get(label, 0) + 1
        repeat = self.m.get("repeat", 0)+1 if label == self.last else 1
        require(repeat <= limit and count <= max(6, limit*2) and sum(counts.values()) < 180,
                "本段重试达到上限 " + label)
        self.m.update(phase=label, repeat=repeat)
        counts[label] = count

    def step(self, label, keys, limit=3, tol=.28):
        require(0 < nav.length(keys.split()) <= 9000, "按键段过长")
        self.record(label, limit)
        check = nav.check(self.x, self.y, self.o.hp, self.o.grounded, tol, tol, .55)
        return f"here={self.scene} normal trace {check} {keys}"

    def move(self, label, x, y, tolerance=.47):
        """Keep Pilot's take-off checks. Re-plan from the next observation."""
        proposal = nav.navigate(self.s, self.m, x, y, expected_scene=self.scene, tolerance=tolerance,
                                min_hp=4, max_steps=14, max_retries=2, combat=False,
                                skills={"dash", "wall", "double"})
        prefix = f"here={self.scene} "
        require(proposal.startswith(prefix+"check="), label + " " + proposal)
        self.record(label, 9)
        return prefix + "normal trace " + proposal[len(prefix):]

    def still(self):
        require(self.o.grounded and self.floor and (not self.o.locked or self.auto)
                and math.hypot(*self.o.velocity) <= 1.65, "未确认站稳及回控")

    def fight(self):
        if not self.o.grounded or self.o.locked or self.o.near["prompt"]:
            return None
        close = [enemy for enemy in self.foes if min(enemy.distance(self.o.pos, dt)
                                                    for dt in (0., .28)) < 9.5]
        if close:
            require(self.floor and self.floor.margin(self.x) >= .8 and self.o.hp >= 5,
                    "台沿或低血量遇敌，暂停复核")
            return self.step("守台"+str(int(self.x//12)), "1680:!hold 720:-:control 115:-", 4)
        if self.o.hp <= self.o.player["maxHealth"]-3 and self.o.silk >= 9 and self.floor:
            return self.step("补血", "1400:b 820:-", 2)
        return None

    def cabin(self):
        o, x, y = self.o, self.x, self.y
        rested = (self.p["respawnScene"] == o.player["respawnScene"] == CABIN
                  and self.p["respawnMarkerName"] == "RestBench")
        owned = self.p[MAP]
        require(type(owned) is bool, "缺少明确的无畏号地图状态")
        if self.scene == SHAFT:
            gate(o.room, "right1", CABIN, "left1")
            self.still()
            require(self.last == "中井左门" and 227 < x < 235.5 and 108 < y < 114 and rested and owned,
                    "未确认从首舱进入中井或地图与长椅未完成")
            return "DONE"
        if self.goal == "cabin":
            gate(o.room, "top1", FLEET, "bot2", allow_closed=True)
            self.still()
            return "DONE"
        if self.goal == "bench" and rested:
            return "DONE"
        if self.goal == "map" and rested and owned and not o.locked and o.grounded:
            self.still()
            return "DONE"
        if o.locked and not self.auto:
            if rested and abs(x-BENCH[0]) < .75 and abs(y-BENCH[1]) < 2 and any(
                    "RestBench" in path and fsm == "Bench Control" and event == "Resting"
                    for _,path,fsm,event in self.gear.items):
                return self.step("离开长椅", "395:l 1100:-:control 130:-", 2)
            return self.step("等待首舱回控", "820:-:control 150:-", 4)
        self.still()
        combat = self.fight()
        if combat:
            return combat
        if not rested:
            require(x > 313 and y >= 119, "尚未坐椅且已下到单向通道")
            if abs(x-BENCH[0]) > .5 or abs(y-120.61) > .65:
                return self.move("靠近首舱长椅", BENCH[0], 120.61)
            require(self.gear.object_at("RestBench", BENCH), "缺少首舱长椅观测")
            if not o.near["prompt"]:
                return self.step("等待长椅提示", "450:-", 2)
            return self.step("休息", "92:u 2140:-", 2)
        if not owned:
            return self.pickup()
        if x >= 226.7:
            return self.move("沿左廊前进", 226.06, 110.55)
        require(225 < x < 226.7 and abs(y-110.55) < .6, "中井入口位置不匹配")
        gate(o.room, "left1", SHAFT, "right1")
        return self.step("中井左门", "1150:l:scene 3600:-:in=Bay_Ship_02 1320:-:control 160:-", 1)

    def pickup(self):
        x, y = self.x, self.y
        if 247 < x < 256.45 and 116.2 < y < 117.15:
            if abs(x-PICKUP[0]) > .82:
                return self.move("对准地图", 253.22, 116.65, .22)
            require(self.gear.object_at("Map Inspect", PICKUP), "地图拾取物未在本次观测中激活")
            if not self.o.near["prompt"]:
                return self.step("等地图提示", "480:-", 2)
            return self.step("调查地图", "80:u 1260:-", 2)
        if x > 309 or y < 110 or x > 257.38 or x < 256.75:
            return self.move("穿过首舱下廊", MAP_TAKEOFF, 110.55, .14)
        require(abs(y-110.55) < .24, "地图下方站位不明")
        if abs(x-257.0) > .08:
            side = "l:x<257.05" if x > 257 else "r:x>256.96"
            return self.step("微调地图起点", f"95:{side} 160:-")
        shelf = self.world.snap(253.28, 116.65, .12, .35)
        require(shelf and "double" in self.o.skills and shelf_safe(self.world, x, self.floor.y, shelf),
                "地图台沿、顶部或起跳净空不足")
        return self.step("延迟向左登台", MAP_JUMP, 2, .08)

    def mount(self, n):
        require(n in self.gear.cannons, f"第 {n+1} 组炮缺少本次状态机")
        (x, y), mode = self.gear.cannons[n]
        require(mode == "Idle" and self.gear.object_at("Pirate_Cannon_Mounted", (x,y+3.45), .32),
                "炮口未就绪或缺少入炮范围")
        require(self.floor and self.floor.margin(x-2.55) > .13
                and 0 < y+4.96-self.y < 5.23, "没有确认炮口左侧助跳位置")
        if abs(self.x-(x-2.55)) > .20:
            return self.move("贴近炮口", x-2.55, self.floor.y, .2)
        require(not self.o.near["prompt"], "炮口出现未知交互")
        return self.step(f"跳入炮{n+1}", f"145:j 248:rj 445:~{x:.2f} 1280:-", 2)

    def fire(self):
        for n, (point, mode) in self.gear.cannons.items():
            x, y = point
            if math.dist(self.o.pos, (x, y+1.23)) > .48:
                continue
            require(mode == "Ready" and math.hypot(*self.o.velocity) < .95 and
                    ("F" in self.flags or self.o.grounded), "未确认吊炮 Ready 和角色入座")
            require(self.o.hp >= 6, "乘炮前生命偏低")
            # Fort shots had different velocities. Measure this shot before steering.
            self.m["shot"] = n
            return self.step(f"发射{n+1}", "92:j 465:-", 1)
        return None

    def hull(self, deck, attached):
        edge = hull_edge(self.o.geometry["rows"], self.world, deck)
        if not edge or "wall" not in self.o.skills:
            return None
        wall_x, top = edge
        if attached:
            require(self.auto and "W" in self.flags and "C" in self.flags
                    and abs(self.x-wall_x) < .12 and abs(self.o.velocity[0]) < .45,
                    "尚未确认贴稳船体")
            goal, kind, expected = (wall_x+2.8, top.y), "platform", "kick-turn-double"
        else:
            goal, kind, expected = (wall_x, self.floor.y+8.96), "wall", "attach"
        result = motion.recommend(self.s, *goal, target=kind, min_hp=6, max_kicks=0)
        if result.get("action") != expected or result["status"] != "candidate":
            return None
        prefix = f"here={FLEET} "
        require(result["keys"].startswith(prefix+"check="), "船体动作没有起跳保护")
        if not attached:
            self.m["hull"] = deck
        self.record(("翻上甲板" if attached else "贴船侧")+str(deck), 2)
        return prefix+"normal trace "+result["keys"][len(prefix):]

    def air(self):
        deck = self.m.pop("hull", None)
        if deck in HULLS and self.last == "贴船侧"+str(deck):
            proposal = self.hull(deck, True)
            require(proposal, "船侧落差或檐下净空与反蹬候选不符")
            return proposal
        n = self.m.get("shot")
        require(n in (0, 1, 2) and self.last == f"发射{n+1}" and self.auto,
                "未确认挂环或发射后的保护暂停")
        gx, gy = ((224,23.97), (508.2,25.5), (726.2,17))[n]
        p = self.world.snap(gx, gy, 1., 2.45)
        vx, vy = self.o.velocity
        require(p and 5 < vx < 70 and abs(vy) < 40 and self.x > CANNONS[n][0]+1.,
                "炮弹方向、速度或落点未确认")
        # fort06-shot retained about 92% of horizontal speed per 20 ms after
        # launch control ended. Test that slowdown as well as unbraked flight.
        landings = []
        trials = [(scale, decay) for scale in (.94, 1., 1.06) for decay in (.90, .92, .94, 1.)]
        for factor, decay in trials:
            path = [(self.x, self.y-nav.FOOT)]
            u, v = vx*factor, vy
            for _ in range(90):
                v = max(-39.2, v-1.2)
                x = path[-1][0]+u*.02
                u *= decay
                z = path[-1][1]+v*.02
                if v < 0 and z <= p.z:
                    if path[-1][1] >= p.z and p.margin(x) > .4 and clear(self.world, path+[(x,p.z)]):
                        landings.append(x)
                    break
                path.append((x,z))
        if len(landings) == len(trials):
            return self.step("随炮落台", "1970:-:land 170:-", 1, .56)
        if self.o.player.get("hasHarpoonDash") and self.o.silk >= 1 and -13 <= vy <= 4:
            # Compare with fort06-ring4. Only select a forward ring whose
            # interactive bounds and Idle state were both observed after firing.
            for point, state in sorted(self.gear.rings):
                delta = point[0]-self.x
                path = [(self.x, self.y-nav.FOOT), (point[0], point[1]-nav.FOOT)]
                if (state == "Idle" and 4 < delta <= 10.5 and -2.1 < point[1]-self.y < .9
                        and clear(self.world, path)):
                    self.m["ring"] = list(point)
                    return self.step("炮后挂环", "315:rs 855:-", 1, .56)
        raise nav.Unsafe(f"第 {n+1} 炮速度无法确认落台，复核空中位置与现场钩环")

    def hook(self, hanging):
        o = self.o
        if not o.player.get("hasHarpoonDash") or o.silk < 1:
            return None
        options = []
        for target, state in self.gear.rings:
            if state != "Idle" or not self.x + 2.5 < target[0] < self.x+29:
                continue
            for c in CASTS:
                if (c.double and "double" not in o.skills) or (c.dash and "dash" not in o.skills):
                    continue
                if not _cast_path(self.world, o.pos, target, c, hanging):
                    continue
                cost = abs(target[1]-self.y-c.dy) + .06*abs(target[0]-self.x-c.dx-6)
                options.append((cost, target, c))
        if not options:
            return None
        _, target, cast = min(options, key=lambda v: v[0])
        self.m["ring"] = list(target)
        return self.step("挂环"+str(round(target[0])), cast.keys+" 315:rs 855:-", 2)

    def dismount(self):
        require({"dash","double"} <= self.o.skills, "缺少脱环所需能力")
        # Sampled from fort06-platform, relative to the ring, ending at about +19.6 x.
        offsets = ((0,0), (.79,3.14), (2.74,5.18), (4,5.01), (5.94,8.48),
                   (7.42,9.06), (15.32,9.07), (17.15,8.55), (18.69,6.55),
                   (19.48,3.09), (19.72,.79), (19.64,-.24))
        p = self.world.snap(self.x+19.64, self.y-.24, .03, .68)
        require(p and p.margin(self.x+19.64) > 1., "钩环前没有与实录落差相符的平台")
        for side in (-1, 0, 1):
            path = [(self.x+dx+side*.55*min(dx/16,1), self.y-nav.FOOT+dy) for dx,dy in offsets[:-1]]
            path.append((self.x+19.64+side*.55, p.z))
            require(clear(self.world, path), "脱环路径净空不足")
        return self.step("脱环落台", f"445:rj 40:r 468:rj 315:rc 1030:r:x>{self.x+17:.2f} 1420:-:land 130:-", 2)

    def long_jump(self, p, target, *, launch=None):
        if not (self.floor and self.o.silk and self.o.player.get("hasHarpoonDash") and
                self.o.player.get("hasBrolly") and {"dash","double"} <= self.o.skills):
            return None
        # Only search within the current deck. Use an earlier takeoff when the
        # clawline's measured minimum reach would otherwise overshoot a short gap.
        start = self.floor
        if p.left < start.right+.5 or p.margin(target) < 1.05:
            return None
        # The small second sail sits above the high arc. The two lower
        # launches are retained only where the entire local sweep passes.
        low = 75 < self.x < 120 and (115 < target < 119 or 139 < target < 146)
        if low:
            target = 116.6 if target < 119 else 144.
        if launch is not None:
            distances = (target-launch,)
        elif low:
            distances = (38.4,) if target < 119 else (25.8,)
        else:
            distances = (32., 31., 33., 30.55, 35., 37., 39., 41., 43.)
        for d in distances:
            sx = max(start.left+.44, min(start.right-.48, target-d))
            if start.margin(sx) < .36 or abs(sx-self.x) > 18:
                continue
            if any(sx+(11 if low else 16) < r[0] < sx+31 and
                   abs(r[1]-self.y-(5.2 if low else 8.7)) < 2.7 for r,_ in self.gear.rings):
                continue
            if not glide_safe(self.world, sx, start.y, p, target, low):
                continue
            if abs(sx-self.x) > .19:
                return self.move("滑翔起点"+str(round(target)), sx, start.y, .18)
            if not glide_safe(self.world, self.x, start.y, p, target, low):
                return None
            hold = 4530 if target-sx > 44 else 3490
            return self.step(("单跳滑翔" if low else "二段滑翔")+str(round(target)),
                             f"{LOW_GLIDE if low else GLIDE} {hold}:rj:x>{target-.23:.2f} "
                             f"530:~{target:.2f} 1610:-:land 155:-", 2, .18)
        return None

    def hatch(self):
        g = gate(self.o.room, "bot2", CABIN, "top1", allow_closed=True)
        require(math.dist(nav.xy(g["xy"]), (898.23,32.98)) < 1., "未知舰队舱口")
        closed = any(kind == "solid" and l < HATCH[0] < r and t >= 34.25
                     for l,b,r,t,kind,_ in self.world.window(898,33.45,898.45,34.75))
        if closed:
            require(self.gear.object_at("Lever Top", HATCH), "舱口关闭，缺少顶部拉杆")
            if abs(self.x-895.54) > .27:
                return self.move("靠近舱盖", 895.54, 36.23, .25)
            require(abs(self.y-36.23) < .85, "未站在舱盖旁的上层甲板")
            return self.step("敲舱盖拉杆", "92:ra 940:-", 2)
        require(g["closed"] is False and abs(self.y-36.23) < 1. and 893.6 < self.x < 902.2,
                "舱盖或下方通道未确认打开")
        return self.step("进入首舱", "980:~898.21 3750:-:in=Bay_Ship_01 1550:-:control 185:-", 1)

    def fleet(self):
        o = self.o
        seated = self.fire()
        if seated:
            return seated
        if self.gear.hanging(o):
            target = self.m.pop("ring", None)
            require(target is None or math.dist(target, o.pos) < 1., "误挂到其他钩环")
            return self.hook(True) or self.dismount()
        if not o.grounded:
            return self.air()
        self.still()
        self.m.pop("shot", None)
        self.m.pop("ring", None)
        self.m.pop("hull", None)
        combat = self.fight()
        if combat:
            return combat
        require(o.hp >= 6 and not o.near["prompt"], "跨船前需要补给或检查交互提示")
        if self.x >= 893.6:
            return self.hatch()
        # Clear the high platform from below. A second, lower bypass of
        # the next sail is considered only when the second cannon is absent.
        if 340 < self.x < 359 and abs(self.floor.y-22.11) < 1.8:
            dest = self.world.snap(391,17.4,.15,1.85)
            if dest:
                bypass = self.long_jump(dest,391,launch=355.)
                if bypass:
                    return bypass
        if 447 < self.x < 459.3 and 1 not in self.gear.cannons and abs(self.floor.y-20.02) < 1.55:
            dest = self.world.snap(516,8.27,.15,1.35)
            if dest:
                bypass = self.long_jump(dest,516,launch=454.5)
                if bypass:
                    return bypass
        for n, (cx, cy) in enumerate(CANNONS):
            if cx-3.5 < self.x < cx+1.25 and abs(cy-self.y) < 3.5:
                return self.mount(n)
        for dx, dy in DECKS:
            if dx <= self.x+.53:
                continue
            p = self.world.snap(dx, dy, 1.25, 2.5)
            if not p:
                continue
            dest = p.limit(dx)
            label = "甲板"+str(round(dx))
            if p == self.floor:
                if dx == 82:
                    continue
                return self.move(label, dest, p.y)
            if abs(dest-self.x) < 30:
                candidate = motion.recommend(self.s, dest, p.y, target="platform", min_hp=6)
                if candidate["status"] == "candidate":
                    prefix = f"here={FLEET} "
                    require(candidate["keys"].startswith(prefix+"check="), "跨船缺少起跳检查")
                    self.record(label)
                    return prefix+"normal trace "+candidate["keys"][len(prefix):]
            air = self.hook(False) or self.long_jump(p, dest)
            if air:
                return air
            if dx in HULLS:
                attach = self.hull(dx, False)
                if attach:
                    return attach
            trial = nav.plan(self.world, o.pos, (dest,p.y), {"double","dash","wall"} & o.skills, limit=35)
            if trial["status"] == "candidate":
                return self.move(label, dest, p.y)
            if self.x < self.floor.right-1.45 and self.floor.right < p.left:
                return self.move("接近船沿", self.floor.right-.95, self.floor.y)
            raise nav.Unsafe(f"{label} 缺少可达落点，重新观察升降船、钩环和弹跳物")
        raise nav.Unsafe("找不到前方甲板或舱盖")


def plan(s, memory):
    """Select armada_goal as cabin, bench, map or interior (default)."""
    try:
        route = Route(s, memory)
        if route.scene == FLEET:
            return route.fleet()
        return route.cabin()
    except nav.Unsafe as exc:
        return "STOP " + str(exc)
    except (ValueError, TypeError, AttributeError, KeyError, IndexError, OverflowError, ZeroDivisionError):
        return "STOP 舰队房间、角色或碰撞观测不完整"
