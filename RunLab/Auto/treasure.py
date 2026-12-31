"""Offline planner for the final Captain encounter and Seafarer upgrade.

Input is a single decoded SilkPad observation. No command submission, session
access, inventory writes or achievement API. See TREASURE.md for evidence limits.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

from Atlas.Pilot import motion, navigator as nav
if __package__:
    from . import pirates
else:
    import pirates

ROOM = pirates.ISLAND
OBSERVE = ("room near map scan journal bag read=BaySub,Seafarer,TownAssault,Fort08,"
           "DiscoveredLocation,Pirate,Lodestone,Galleon,Armada,respawn,hasSuperJump,HeroCorpse")
GOALS = ("summit", "defeat", "upgrade")
REQUIRED = (pirates.SUB_OK, pirates.CREST, pirates.ASSAULT, pirates.DEPTHS,
            pirates.CREW, pirates.ARMADA, pirates.ENGINE)
INTRO, DEFEAT = "Final Intro NPC", "Final Defeat NPC"
SHRINE, RETURN = "Crest Get Shrine", "Crest Get Shrine Return"
BOSS = "Bay Pirate Boss"
CANNONS = ("Bay Pirate Cannon A", "Bay Pirate Cannon B")
TARGETS = (BOSS, *CANNONS)
_NPC = (INTRO, DEFEAT, SHRINE, RETURN)
_LINE = re.compile(r"^(-?[\d.]+),(-?[\d.]+) ([^|]+)\|([^|]+)\|([^|\r\n]+)\r?$", re.M)
_BLOCKED = re.compile(r"Menu_Title|Options|Remap|ClearSave|Delete|SaveProfile|Quit|ExitTo|Inventory|MainMenu")
_ABORT = re.compile(r"manual menu|safety |input timeout|disconnect|wrong room|error |route stopped", re.I)
_CONTINUE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
_SUFFIX = re.compile(r"(?:\s*\((?:Clone|\d+)\))+$")


def require(condition, reason):
    if not condition:
        raise nav.Unsafe(reason)


def _actors(room):
    found = []
    require(type(room["foes"]) is list, "缺少首领和炮手观测")
    for row in room["foes"]:
        require(type(row["live"]) is bool and type(row["hp"]) is int, "敌人状态不完整")
        if not row["live"] or row["hp"] <= 0:
            continue
        name = _SUFFIX.sub("", row["name"].strip())
        if name in TARGETS:
            pos = nav.xy(row["xy"])
            require(270 < pos[0] < 314 and 49 < pos[1] < 88, "首领或炮手不在崖顶活动区")
            found.append((name, row["hp"], pos))
    require(len({a[0] for a in found}) == len(found), "首领或炮手重复，核对场景切换")
    return found


@dataclass(frozen=True)
class Evidence:
    seen: bool
    beaten: bool
    upgraded: bool
    linked: tuple


def evidence(s):
    """Compare the same native fields and complete deficit list as pirates.py."""
    p = s["progress"]
    require(all(s[k]["scene"] == ROOM for k in ("room", "state", "near")), "未在孵育崖")
    for key in REQUIRED:
        require(p.get(key) is True, "缺少进化路线前置证据 " + key)
    require(p.get("BayTownAssaultIsActive", False) is False, "港口袭击仍在进行")
    seen, upgraded = p[pirates.SEEN], p[pirates.UPGRADE]
    require(type(seen) is bool and type(upgraded) is bool, "遭遇或升级字段无效")
    missing = pirates._journal(s["journal"])
    require(missing is not None, "猎人日志缺少有效的 258 项缺项汇总")
    require(pirates.DREAD not in missing, "恐怖之爪日志与海渊结算矛盾")
    beaten = pirates.CAPTAIN not in missing
    require(not beaten or seen, "终战日志与首次遭遇标记矛盾")
    require(not beaten or not _actors(s["room"]), "终战日志与在场首领或炮手矛盾")
    require(not upgraded or beaten, "远航者已升级但终战日志未核实")
    return Evidence(seen, beaten, upgraded, tuple(k for k in pirates.LINKED if k in missing))


def _roles(s):
    """Trust activated objects only. Three interactions share the same atlas point."""
    roles = {}
    lines = "\n".join((s["fsms"], *s["near"]["active"]))
    for x,y,path,fsm,event in _LINE.findall(lines):
        name = _SUFFIX.sub("", path.split("/")[-1].strip())
        if name not in _NPC or fsm not in ("Control", "Dialogue", "Interact"):
            continue
        pos = nav.xy((x,y))
        if not (275 <= pos[0] <= 308 and 54 < pos[1] < 62):
            continue
        if name in roles:
            require(math.dist(pos, roles[name][0]) < .5, "同名交互物出现多个位置")
        entry = roles.setdefault(name, (pos, {}))
        require(entry[1].get(fsm,event) == event, "交互状态在观测中变化")
        entry[1][fsm] = event
    return roles


# Partial trajectory from the Fort 02 roof. Coordinates are relative to the
# right-hand edge and underside of a level roof, using the hero transform.
PEEL = ((-.647,-1.01),(-.477,-.55),(-.387,-.53),(-.197,-.56),(.073,-.65),
        (.353,-.82),(.623,-1.05),(1.173,-1.71),(1.453,-2.06),(1.723,-1.42),
        (2.003,-.78),(1.903,-.17),(1.633,.38),(1.353,.85),(1.083,1.26),
        (.803,1.61),(.533,1.88),(.273,2.10),(.263,2.24),(.263,2.32))


def upper_geometry(world, start):
    """Check the active summit slab, not an assumed Storm/Sink variant."""
    top = world.snap(304.2,56.55,.08,.55)
    require(top and top.margin(304.2) > 1.2, "没有当前崖顶支撑")
    edge = top.right + nav.PAD
    require(306.7 < edge < 307.3, "顶层右沿与候选位置不符")
    x = edge - .647
    require(start.margin(x) > .45, "上段起跳点缺少支撑")
    roof = world.roof(start,x)
    require(roof is not None and 47.8 < roof < 53.4, "上段缺少安全挂顶面")
    faces = motion.faces(world,edge+motion.CONTACT,roof+.8,.09)
    require(any(f.side == -1 and abs(f.edge-edge) < .015 and abs(f.high-top.z) < .055
                and f.allows(world, roof+2.25) for f in faces), "右沿没有连续可攀侧壁")
    # Remove only the known contact slab from the sweep. The original recording
    # touches its underside and edge. Nearby spikes and other solids stay in it.
    blocks = list(world.window(edge-1.25,roof-4.15,edge+2.7,top.z+3.6))
    contact = [b for b in blocks if b[4] == "solid" and abs(b[1]-roof) < .035
               and abs(b[2]-edge) < .024 and b[0] < x-.32 and abs(b[3]-top.z) < .055]
    require(len(contact) == 1, "顶层接触面不唯一")
    blocks.remove(contact[0])
    for dx in (-.11,0.,.11):
        for dy in (-.18,0.,.18):
            path = [(edge+u+dx, roof+v-nav.FOOT+(dy if u>.3 else 0.)) for u,v in PEEL]
            require(not nav.hits(path,blocks,.055), "上段出檐回跳会触碰障碍")
    return x, roof, edge+motion.CONTACT


class Route:
    def __init__(self, s, memory):
        self.s, self.goal = s, memory.get("treasure_goal","upgrade")
        require(self.goal in GOALS, "未知孵育崖目标")
        q, room, p = s["state"], s["room"], s["progress"]
        self.p, self.q = p, q
        self.player = dict(room["player"])
        self.player["hasSuperJump"] = p.get("hasSuperJump") is True and self.player.get("hasSuperJump",True) is True
        self.local = dict(s,room=dict(room,player=self.player))
        self.o = o = nav.observe(self.local,None)
        self.auto = (q["autoPaused"] is True and o.text.startswith(ROOM+" PAUSED/pause ")
                     and o.text.rstrip().endswith(_CONTINUE))
        require(self.auto or (q["autoPaused"] is False and o.text.startswith(ROOM+" PLAYING ")
                               and "/pause" not in o.text and (" ok " in o.text or " lock " in o.text)),
                "手动暂停、转场或不在孵育崖")
        require(not _BLOCKED.search(o.text) and not _ABORT.search(s.get("last","")), "菜单或上段输入被中止")
        require(q["connected"] is True and q["current"] == q["key"] == "" and q["remaining"] == 0
                and type(q["frame"]) is int and o.stamp and q["velocity"], "输入未结束或缺少新帧")
        require(room["movement"] == "native" and self.player["mode"] == "Off", "仅支持普通模式、原生移动")
        require(o.geometry["rows"] and type(o.near["prompt"]) is bool and math.dist(nav.xy(o.near["here"]),o.pos)<1.1,
                "缺少本次碰撞或交互观测")
        require(p["HeroCorpseMoneyPool"] == 0 and 3 <= o.hp <= self.player["maxHealth"]
                and not set(o.flags) & set("H!S"), "生命不足、受击、落水或有遗失念珠")
        self.facts = facts = evidence(s)
        self.actors, self.roles = _actors(room), _roles(s)
        self.foes = nav.threats(o)
        self.world = nav.scene_field(o,self.foes)
        self.x, self.y = o.pos
        self.lock = o.locked and not self.auto
        self.floor = self.world.snap(*o.pos,.48,.65) if o.grounded else None
        self.m = m = memory.setdefault("treasure", {"goal":self.goal,"counts":{}})
        require(m["goal"] == self.goal and q["frame"] > m.get("frame",-1), "目标已改变或重复观测")
        require(not (m.get("seen") and not facts.seen or m.get("beaten") and not facts.beaten
                     or m.get("upgraded") and not facts.upgraded), "已确认的终战进度回退")
        timer = float(room["timer"])
        require(math.isfinite(timer) and timer >= m.get("time",0)-.01, "游戏计时回退或不可用")
        self.last, self.pending = m.get("phase",""), m.get("pending","")
        m.update(frame=q["frame"],time=timer,seen=facts.seen,beaten=facts.beaten,
                 upgraded=facts.upgraded,linked_missing=list(facts.linked))

    def track(self, phase, limit=4, pending=""):
        m = self.m
        count = m["counts"].get(phase,0)+1
        same = m.get("same",0)+1 if self.last == phase else 1
        require(same <= limit and count <= 2*limit and sum(m["counts"].values()) < 185,
                "尝试上限 " + phase)
        m["counts"][phase] = count
        m.update(phase=phase,same=same,pending=pending)

    def step(self, phase, keys, limit=4, pending="", tolerance=.32):
        require(0 < nav.length(keys.split()) <= 7200, "动作时长不在范围内")
        self.track(phase,limit,pending)
        pre = nav.check(self.x,self.y,self.o.hp,self.o.grounded,tolerance,tolerance,.45)
        return f"here={ROOM} normal trace {pre} {keys}"

    def wait(self, phase="等待控制", limit=5):
        return self.step(phase,"640:-",limit,self.pending)

    def moving(self, phase, answer):
        prefix = f"here={ROOM} "
        require(answer.startswith(prefix+"check=") and 0 < nav.length(answer.split()) <= 6500,
                phase+" "+answer)
        self.track(phase,10)
        return prefix + "normal trace " + answer[len(prefix):]

    def walk(self, phase, x, y, tolerance=.27, soar=False):
        require(self.floor and not self.lock, "当前位置没有可控支撑")
        abilities = {"dash","double","wall"}
        if soar:
            abilities.add("soar")
        result = nav.navigate(self.local,self.m,x,y,skills=abilities,expected_scene=ROOM,
                              tolerance=tolerance,min_hp=4,max_steps=16,max_retries=2,combat=False)
        if ":%" in result:
            require(soar and self.lower_ready(), "地面与实际挂顶条件尚未匹配")
        return self.moving(phase,result)

    def check_roof(self, roof):
        require("soar" in self.o.skills and self.o.silk > 0, "未确认升腾能力或可用丝")
        require(roof is not None and abs(float(self.o.near["up"])+self.y-roof) < .37,
                "当前向上测距与挂顶面不一致")
        require(not any(k == "hazard" for *_,k,_ in self.world.window(
            self.x-.44,self.y-nav.FOOT+.04,self.x+.44,roof+.28)), "升腾通道存在伤害判定")

    def lower_ready(self):
        require(279.32 < self.x < 280.55 and 9.4 < self.y < 10.4, "未在下层竖井起点")
        roof = self.world.roof(self.floor,self.x)
        self.check_roof(roof)
        return 37.5 < roof < 38.5

    def upper(self):
        aim,roof,wall = upper_geometry(self.world,self.floor)
        if abs(self.x-aim) > .12:
            return self.walk("对准右侧屋檐",aim,self.floor.y,.1)
        self.check_roof(roof)
        require("double" in self.o.skills and "wall" in self.o.skills, "右檐需要二段跳和蹬墙")
        self.m["wall"] = [wall,roof]
        # At the lip the recorded flight continued to the roof, paused, then
        # let the first right input take effect. Re-observe before kicking.
        keys = (f"4300:%{roof-1.01:.2f} "
                f"check={aim-.28:.2f},{aim+.46:.2f},{roof-1.55:.2f},{roof-.13:.2f},{self.o.hp},0 "
                "731:r 192:rj 627:lj 88:l")
        return self.step("右檐回跳",keys,2,tolerance=.12)

    def wall(self):
        require(self.last == "右檐回跳" and self.auto and "W" in self.o.flags and "C" in self.o.flags,
                "未确认出檐后贴稳右壁")
        wall,roof = self.m["wall"]
        require(abs(self.x-wall) < .12 and roof+.65 < self.y < roof+2.56, "贴壁位置超出检查范围")
        proposal = motion.recommend(self.local,304.2,56.55,target="platform",expected_scene=ROOM,min_hp=5)
        require(proposal["status"] == "candidate" and proposal["action"] in ("kick-turn-double","vault"),
                "没有通过扰动检查的崖顶回跳")
        return self.moving("翻上崖顶",proposal["keys"])

    def ascend(self):
        o, x, y = self.o, self.x, self.y
        require(o.grounded and self.floor and math.hypot(*o.velocity)<1.6 and not o.near["prompt"],
                "登顶起点未站稳或有其他交互")
        if 207 < x < 316 and 4 < y < 14:
            require(o.hp >= 5, "升腾前需要补给")
            if abs(x-279.65) > .135:
                return self.walk("从海滩到下层竖井",279.65,9.87,.12)
            require(self.lower_ready(), "下层竖井上方地形变化")
            return self.walk("升至中层",282.55,29.55,.4,soar=True)
        if 280.7 < x < 315 and 26.95 < y < 30.3:
            require(o.hp >= 5, "翻檐前需要补给")
            if y > 28.3:
                return self.walk("沿中层向右",306.35,27.57,.14)
            return self.upper()
        if 258 < x < 276.3 and 54.5 < y < 60.5:
            # The return sub is on the high sea surface. Do not descend to
            # the coordinates of the first visit's submarine.
            return self.walk("从返场艇到崖顶",280.6,56.55)
        raise nav.Unsafe("不在已核对的登陆点、平台或返场艇附近")

    def nearby(self, radius):
        return any(t.distance(self.o.pos, dt) < radius for t in self.foes for dt in (0.,.28))

    def combat(self):
        o = self.o
        require(self.facts.seen and not self.facts.beaten and self.actors, "未确认崖顶终战")
        require(not o.near["prompt"] and not self.lock, "战斗时出现交互或控制锁")
        if not o.grounded:
            return self.step("空中防守","305:* 510:-:land 85:-",4)
        # Moving hit boxes can split the floor around the hero. Check actual
        # supporting terrain separately before giving any horizontal direction.
        ground = nav.Field.snapshot(dict(room=ROOM,rows=[
            row for row in o.geometry["rows"] if row["layer"] not in ("Enemies","Enemy Attack","Projectiles")
        ])).snap(self.x,self.y,.18,.4)
        require(ground and 275.5 <= self.x <= 307.3 and abs(self.y-56.55)<.78,
                "战斗站位不在崖顶支撑面")
        hp = sum(row[1] for row in self.actors)
        stale = self.m.get("stale",0)+1 if hp == self.m.get("foe_hp") else 0
        self.m.update(foe_hp=hp,stale=stale)
        require(stale < 10, "连续多段没有观察到敌方血量变化")
        name,_,(fx,fy) = min(self.actors,key=lambda e: math.dist(o.pos,e[2])+(0 if e[0]==BOSS else 3.))
        dx,dy = fx-self.x, fy-self.y
        side, facing = ("r",">") if dx>0 else ("l","<")
        room = ground.right-self.x if dx>0 else self.x-ground.left
        if abs(dx) < 3.5 and dy > 3.8:
            return self.step("跃起上挑","245:j 250:*uj 330:*u 820:-:land 85:-",9)
        if abs(dx) < 3.5 and dy > 1.2:
            return self.step("近身上挑","475:*u 105:-",12)
        if abs(dx)>7.5 and room>2.2 and not self.nearby(2.5):
            amount = min(2.25, room-1.25, abs(dx)-5.)
            dest = self.x + (amount if dx>0 else -amount)
            return self.step("跟进"+name, f"310:*{side}:x{facing}{dest:.2f} 385:* 85:-",12)
        prefix = "" if room<1.18 or ("g"+facing) in o.text else f"65:{side} 42:- "
        return self.step("迎击"+name,prefix+"575:* 96:-",20)

    def interaction(self, name):
        pos,states = self.roles[name]
        control = states.get("Control","")
        active = states.get("Dialogue",states.get("Interact",""))
        dist = math.dist(pos,self.o.pos)
        shrine = name in (SHRINE,RETURN)
        if self.lock:
            # On a memory return Hornet and the shrine can be at different
            # coordinates. Only the observed return gate can disambiguate it.
            at_return = (shrine and control == "Crest Msg" and self.o.grounded
                         and abs(self.x-291.76) < .7 and abs(self.y-56.55) < .7
                         and any(g.get("name") == "door_memoryEnd" and
                                 math.dist(nav.xy(g["xy"]),(291.76,55.88)) < .5
                                 for g in self.o.room["gates"]))
            require(self.pending == name and (dist < 2.3 or at_return),
                    "只有本轮发起且仍在交互位置的事件可以继续")
            if shrine:
                if control == "Crest Msg" and self.last in ("神龛缚丝","等待神龛","确认纹章消息"):
                    return self.step("确认纹章消息","70:z 1170:-",3,name)
                if (self.last == "调查神龛" and self.o.grounded and "B" not in self.o.flags and
                        (control == "Idle" or re.search(r"\bbind\b",control,re.I))):
                    return self.step("神龛缚丝","3300:b 1450:-",2,name)
                return self.wait("等待神龛",10)
            if active and active.lower() not in ("idle","inactive","finished","end","meet ready"):
                return self.step("对话"+name,"70:z 860:-",20,name)
            return self.wait("等待对话",6)
        require(self.floor and self.o.grounded, "交互时未站稳")
        if abs(pos[0]-self.x) > .44 and not (self.o.near["prompt"] and dist < 1.85):
            return self.walk("靠近"+name,pos[0],self.floor.y,.36)
        require(dist < 2.3, "交互物高度与当前平台不符")
        if not self.o.near["prompt"]:
            return self.wait("等待"+name+"提示",3)
        if shrine:
            require(self.facts.beaten, "首领日志未完成，暂不缚丝")
            if re.search(r"\bbind\b",control,re.I):
                return self.step("神龛缚丝","3300:b 1450:-",2,name)
            require(control == "Idle", "神龛不在待调查状态")
            return self.step("调查神龛","96:u 1400:-",2,name)
        return self.step("交谈"+name,"78:u 860:-",2,name)

    def summit(self):
        o = self.o
        if self.goal == "summit" and o.grounded and self.floor and not self.lock and abs(self.y-56.55)<.8:
            return "DONE"
        if self.facts.beaten:
            if self.goal == "defeat":
                return "DONE"
            if DEFEAT in self.roles and not self.m.get("defeat_closed"):
                return self.interaction(DEFEAT)
            if RETURN in self.roles and SHRINE in self.roles:
                raise nav.Unsafe("初次和返场神龛同时可见，等待场景稳定")
            for name in (RETURN,SHRINE):
                if name in self.roles:
                    return self.interaction(name)
            return self.wait("等待战后交互",7)
        if INTRO in self.roles and not self.facts.seen:
            return self.interaction(INTRO)
        if self.facts.seen and DEFEAT in self.roles and not self.actors:
            return self.interaction(DEFEAT)
        if self.facts.seen and self.actors:
            return self.combat()
        if not self.facts.seen and self.floor and abs(self.x-295.)>.6 and not o.near["prompt"]:
            return self.walk("接近终战区域",295.,self.floor.y,.5)
        return self.wait("等待首领或日志",7)

    def next(self):
        o = self.o
        if self.facts.upgraded:
            result = pirates.next_step(self.s)
            require(result["status"] == "complete" and result["phase"] == "epilogue",
                    "主线阶段查询未确认终战与升级")
            if self.lock or "B" in o.flags:
                if (self.pending in (SHRINE,RETURN) and self.pending in self.roles
                        and self.roles[self.pending][1].get("Control") == "Crest Msg"):
                    return self.interaction(self.pending)
                return self.wait("等待升级回控",8)
            return "DONE"
        on_top = 275.4 < self.x < 307.5 and 55.7 < self.y < 70
        if self.lock:
            if on_top and self.pending in self.roles:
                return self.interaction(self.pending)
            return self.wait("过场等待",9)
        if self.pending == DEFEAT and self.facts.beaten:
            finished = {"End","End 2","Inactive","Finished","Done","Complete"}
            if DEFEAT not in self.roles or set(self.roles[DEFEAT][1].values()) <= finished:
                self.m["defeat_closed"] = True
        if "B" in o.flags:
            return self.wait("等待缚丝结束",5)
        if self.last == "右檐回跳" and not o.grounded:
            return self.wall()
        if (o.grounded and self.floor and not o.near["prompt"] and not self.nearby(10)
                and o.hp <= self.player["maxHealth"]-3 and o.silk >= 9 and self.floor.margin(self.x)>.7):
            return self.step("安全补血","1420:b 840:-",2)
        require(o.hp >= 4, "生命过低，无法继续")
        if on_top:
            return self.summit()
        require(not self.actors or self.y < 50, "战斗中离开崖顶")
        return self.ascend()


def plan(s, memory):
    """One island-only decision. No ship control, including when the scene changes."""
    try:
        return Route(s,memory).next()
    except nav.Unsafe as exc:
        return "STOP " + str(exc)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError, ZeroDivisionError):
        return "STOP 孵育崖观测不完整"


def through(s, memory):
    """Optional handoff from an existing ship.plan escape, never starts the engine route."""
    if __package__:
        from . import ship
    else:
        import ship
    try:
        scene = s["state"]["scene"]
        if memory.get("treasure_link") == ROOM:
            return plan(s,memory)
        source = memory.get("ship",{})
        require(scene in (ship.CUT,ROOM) and source.get("escape") is True
                and source.get("goal") == "island", "缺少已开始的船内逃生路线")
        result = ship.plan(s,memory)
        if result != "DONE":
            return result
        require(scene == ROOM and source.get("arrived_from") in (ship.CUT,ship.S3),
                "未确认从无畏号下方登陆")
        memory["treasure_link"] = ROOM
        return plan(s,memory)
    except (AttributeError, KeyError, TypeError, ValueError):
        return "STOP 无法核实船内交接"
