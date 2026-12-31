"""Offline, one guarded proposal per fresh observation for the last fleet crossing.

Unlike Auto.armada, this route ends on RestBench, not at the map. No I/O.
"""
from __future__ import annotations

import math
import re

from Atlas.Pilot import navigator as nav
if __package__:
    from . import armada, guard
else:
    import armada
    import guard

FLEET, CABIN = armada.FLEET, armada.CABIN
require = armada.require
OBSERVE = ("room near map scan read=DiscoveredLocation_Armada,BaySubmersibleLocation,"
           "BaySubEnteredFromScene,collectedPirateLodestone,completedMemory_seafarer,"
           "destroyedBayGalleonEngine,bayPirateBossFinalEncountered,upgradedSeafarerCrest,"
           "HeroCorpseMoneyPool,HeroCorpseScene,respawnScene,respawnMarkerName,respawnType,atBench")

# These are separate actions. In particular there is no blind chain across
# the two moving rings, the gun, or the wall. Coordinates refer to the hero.
FIRST = "610:-:land 718:r:y<13.18 375:rs 702:-"
PAIR = ("423:rj 65:r 435:rj 396:rc 422:r:x>644.23 351:rs 244:r 312:rda "
        "307:r 359:rc 89:r 206:l 985:-:y<11.19 364:rs 708:-")
MOUNT = "423:rj 65:r 435:rj 396:rc 50:r 435:rs 218:- 311:~701.93 380:~702.05 1550:-"
FIRE = "92:j 757:r 397:rj 405:rc 454:r:x>742.45 1080:-:land 213:-"
BOW = "870:~733.03 116:- 422:j 58:- 265:j 351:rj 103:r"
WALL = "122:r 222:j 192:rj 56:r 425:rj 396:rc 1110:~747.03 1020:-:land 156:-"
HATCH = "90:a 313:- 700:~898.21 1220:-:scene"
GUN = "Pirate_Sub_openshell_tiny(Clone)/tilt parent/platform/Pirate_Cannon_Mounted (3)"
GUN_B = "Battle Scene B/Gates/Pirate_Cannon_Mounted (3)"
RING = "Harpoon Ring Bay Rope/Hang/Harpoon Ring"
# Ropes sway and the character slides between snapshots. Keep the actual
# measured contact band for the dispatch check, never a generic air box.
FIRST_RING = (627.32,12.50,.60,.17)
LAST_RING = (674.10,10.08,.75,.19)
WALL_SITE = (733.95,29.,.09,.62)

# Cover the long straight runs in smaller intervals. Jump starts at 798.67,
# 863.9 and 886.35 are deliberately distinct from ordinary walks.
DECK = ((747.01,36.43), (758.07,32.69), (763.51,29.73), (766.48,29.73),
        (773.57,29.73), (781.,29.73), (789.74,29.73), (798.67,29.73),
        (806.,32.34), (815.,32.34), (820.94,29.73), (830.18,29.73),
        (839.,29.73), (847.,29.73), (856.,29.73), (863.9,29.73),
        (867.65,34.46), (873.96,34.46), (881.,34.46), (886.35,34.46),
        (895.60,36.25))

# Sparse measured paths for rejecting observed obstructions. They are not
# trajectories to write into the scene, or predictions of future motion.
PAIR_PATH = ((629.43,17.63), (633.63,21.25), (640.59,21.39), (644.38,21.24),
             (649.42,20.96), (655.71,20.60), (658.38,21.79), (660.81,20.90),
             (666.86,19.93), (670.05,19.93), (669.58,18.84), (669.58,11.07),
             (673.61,10.28), (674.61,10.03))


def in_box(point, x, y, dx, dy):
    return abs(point[0]-x) <= dx and abs(point[1]-y) <= dy


class Crossing:
    def __init__(self, snapshot, memory):
        q = snapshot["state"]
        guard.check_plan(q, q)  # local validation only, no live preflight here
        self.o = o = nav.observe(snapshot, None)
        self.p = p = snapshot["progress"]
        self.x, self.y = o.pos
        require(o.scene in (FLEET,CABIN) and o.room["scene"] == o.near["scene"] == o.scene
                and o.stamp and q["velocity"] and isinstance(q["flags"], str)
                and math.dist(nav.xy(o.near["here"]), o.pos) <= .65, "场景、位置或帧不一致")
        require(type(o.near["prompt"]) is bool and isinstance(o.room["foes"], list)
                and isinstance(o.near["samples"], list) and isinstance(o.room["enabledStates"], list)
                and o.geometry["rows"], "未读到本批交互、危险物、敌人和地形")
        require(o.room["movement"] == "native" and o.player["mode"] == "Off"
                and not set(o.flags) & set("!BHS") and 0 < o.hp <= o.player["maxHealth"],
                "仅支持普通模式、原生移动且角色安全")
        for text in (o.text, o.room.get("state"), o.near.get("status")):
            if text:
                require(text.startswith(o.scene+" ") and " Hunter_v3 " in text
                        and math.dist(nav.xy(text.split()[2]),o.pos) <= .65
                        and bool(re.search(r"\bg[<>]",text)) == o.grounded
                        and f" hp{o.hp}/{o.player['maxHealth']} " in text and f" silk{o.silk} " in text
                        and not re.search(r"\b(dead|hazard|trans|swim|loading)\b|Options|Remap|Inventory|Quit",
                                          text, re.I),
                        "房间、角色、生命或丝量不一致")
        require(not re.search(r"manual menu|route stopped|input timeout|safety |disconnect|wrong room|error ",
                              snapshot.get("last",""), re.I), "上段输入已中止")
        require(p["DiscoveredLocation_Armada"] is True and p["completedMemory_seafarer"] is True
                and p["collectedPirateLodestone"] is True and p["BaySubmersibleLocation"] == 11
                and p["BaySubEnteredFromScene"] == FLEET and p["destroyedBayGalleonEngine"] is False
                and p["bayPirateBossFinalEncountered"] is False and p["upgradedSeafarerCrest"] is False,
                "当前进度与实走的首次舰队路线不符")
        require(type(p["HeroCorpseMoneyPool"]) is int and p["HeroCorpseMoneyPool"] == 0
                and p["HeroCorpseScene"] == "", "有未回收丝茧或无法确认已回收")
        require(type(p["atBench"]) is bool and type(p["respawnType"]) is int and
                p["respawnScene"] == o.player["respawnScene"] == o.scene,
                "长椅或重生房间未确认")
        self.enabled = set(o.room["enabledStates"])
        require(("onGround" in self.enabled)==o.grounded and not self.enabled &
                {"recoiling","invulnerableAfterDamage","dashing","superDashing","isInAcid",
                 "hazardDeath","hazardRespawning","transitioning","attacking","wallJumping"},
                "角色受击、冲刺或正在转场")
        self.speed = math.hypot(*o.velocity)
        self.right = "facingRight" in self.enabled and bool(re.search(r"\b(?:g|air)>", o.text))
        self.gear = armada.Equipment(snapshot)
        self.threats = nav.threats(o)
        self.world = nav.scene_field(o, self.threats)
        self.rows = o.geometry["rows"]
        self.m = m = memory.setdefault("armada_live", {})
        t = o.room["timer"]
        require(type(t) in (float,int) and math.isfinite(t) and t >= m.get("timer",0)
                and q["frame"] > m.get("frame",-1), "没有新帧或计时回退")
        m.update(frame=q["frame"], timer=t)
        require(o.hp >= m.get("hp",0), "上段生命下降，重新核实船只和角色")
        self.expected = m.get("expect")
        self.target = m.get("target")

    def at(self, x,y,dx,dy):
        return in_box(self.o.pos,x,y,dx,dy)

    def observed(self, node):
        require(self.expected in (None,node) and
                (not self.target or self.at(*self.target)), "没有到达预期位置或状态，请重新观察")

    def step(self, label, keys, expect, target=None, *, limit=1, dx=.15, dy=.28, contact=None):
        """Record an expectation only. A subsequent observation has to prove it."""
        m, o = self.m, self.o
        counts = m.setdefault("counts", {})
        count = counts.get(label,0)+1
        require(count <= limit and sum(counts.values()) < 68, "本段无进展或已超出重试上限")
        require(0 < nav.length(keys.split()) <= 6000, "单段按键过长")
        x,y,dx,dy = contact or (self.x,self.y,dx,dy)
        require(self.at(x,y,dx,dy), "起点脱离实走接触范围")
        counts[label] = count
        m.update(phase=label, expect=expect, target=target, hp=o.hp)
        return f"here={o.scene} normal trace {nav.check(x,y,o.hp,o.grounded,dx,dx,dy)} {keys}"

    def stand(self):
        o = self.o
        require(o.grounded and not o.locked and o.flags == "G" and self.speed <= .8,
                "尚未落稳、回控或收针")
        return self.floor(self.x, self.y)

    def floor(self, x, y):
        surface = self.world.snap(x,y,.07,.19)
        require(surface and abs(surface.limit(x)-x) <= .07, "当前碰撞图不支持预期落点")
        return surface

    def no_threat(self, left, right, bottom, top, *, background=False):
        # The room list includes one staged pirate even before it materialises.
        # Only discount that exact listing, never a nearby sample or a hitbox.
        pilot = (576.51,10.40)
        staged = "Bay Pirate Hookshot (9)"
        skip = (background and
                [(pt,v) for pt,path,k,v in self.gear.items if k=="Control" and
                 path=="Post Battle Scene Group B/"+staged] == [(pilot,"Jump In BG Setup")] and
                [f["name"] for f in self.o.room["foes"] if f["live"] and nav.xy(f["xy"])==pilot]==[staged]
                and not any((r.get("hp") or r.get("risk")) and math.dist(nav.xy(r["xy"]),pilot)<1.5
                            for r in self.o.near["samples"])
                and not any(r.get("hazard") and r["bounds"][0]<579 and r["bounds"][2]>574
                            and r["bounds"][1]<16 and r["bounds"][3]>8 for r in self.rows))
        for t in self.threats:
            if skip and t.source=="foe" and (t.x,t.y)==pilot:
                continue
            for dt in (0.,.25,.5):
                x, y = t.x + t.vx*dt, t.y + t.vy*dt
                require(x+t.halfw < left or x-t.halfw > right or y+t.halfh < bottom or y-t.halfh > top,
                        "路线附近有敌人或投射物")
        # nav.threats intentionally truncates distant room entities at 36 units.
        for f in self.o.room["foes"]:
            if f["live"] and f["hp"] > 0:
                x,y = nav.xy(f["xy"])
                if skip and (x,y)==pilot and f["name"]==staged:
                    continue
                require(not (left <= x <= right and bottom <= y <= top), "远端落点有敌人")

    def sweep(self, points, *, hazards_only=False, extra=.015):
        path = [(x,y-nav.FOOT) for x,y in points]
        walls = [b for b in self.world.objects if not hazards_only or b[4] == "hazard"]
        require(not nav.hits(path,walls,extra), "实走路线被当前碰撞或伤害范围遮挡")

    def equipment(self):
        o = self.o
        heroes = [(pos,path,v) for pos,path,k,v in self.gear.items
                  if path.split("/")[-1] == "Hero_Hornet(Clone)" and k == "Harpoon Dash"]
        require(len(heroes) == 1 and math.dist(heroes[0][0],o.pos) < .48,
                "缺少同位置的角色飞针状态")
        rings = [(pos,v) for pos,path,k,v in self.gear.items if path == RING and k == "Control"]
        grabbed = [pos for pos,v in rings if v == "Grab Idle"]
        if grabbed:
            require(len(grabbed) == len(self.gear.grab) == 1 and math.dist(grabbed[0],o.pos) < .24
                    and sum(math.dist(p,o.pos)<.65 for p,v in rings)==1
                    and heroes[0][2] == "Ring Grabbing" and self.speed <= .6
                    and o.locked and o.flags == "F" and self.right and "onGround" not in self.enabled,
                    "未确认角色和钩环共同挂稳")
        else:
            require(heroes[0][2] == "Idle" and not self.gear.grab, "飞针或挂环状态冲突")
        return rings, bool(grabbed)

    def gun(self, state, *, second=False):
        x,y,name,dy = (460.07,18.81,GUN_B,.09) if second else (702.11,6.58,GUN,.59)
        guns = [(pt,path,v) for pt,path,k,v in self.gear.items
                if k == "cannon_control" and abs(pt[0]-x)<1.5]
        require(len(guns) == 1 and guns[0][1:] == (name,state)
                and in_box(guns[0][0],x,y,.10,dy), "未确认唯一炮位及所需状态 "+state)
        if state=="Ready":
            cx,cy = guns[0][0]
            require(self.o.flags=="" and self.o.locked and self.right and "onGround" not in self.enabled
                    and self.speed<=.5 and self.at(cx,cy+1.22,.1,.15),
                    "炮位 Ready 仍须核实入座高度、锁定和静止")
        return guns[0][0]

    def approach(self):
        """Optional lead-in from the second battle. Durations inferred from samples."""
        o = self.o
        self.gun("Idle")
        if self.at(460.07,20.04,.15,.16):
            self.observed("二炮座")
            self.gun("Ready",second=True)
            require(o.silk>=2, "第二炮后需两次飞针")
            self.no_threat(456,514,16,37)
            self.sweep(((462.86,22.63),(472.80,28.71),(482.18,29.09),(488.86,31.34),
                        (502.92,30.92),(505.26,32.12),(508.14,27.1)))
            return self.step("二炮出膛","92:j 655:r 237:rj 410:rc 137:r 381:rs "
                             "520:r:x>508.05 920:-:land 160:-","二炮后")
        self.gun("Idle",second=True)
        self.stand()
        if self.at(454.97,20.04,.26,.16):
            self.observed("二炮前")
            self.no_threat(448,469,15,28)
            self.floor(458.93,20.04)
            self.sweep((o.pos,(458.93,20.04),(458.93,23.72),(460.25,25.34)))
            return self.step("二炮入座","820:~458.93 186:- check=458.7,459.1,19.9,20.2,6,1 "
                             "212:j 156:rj 1292:-","二炮座")
        require(self.right, "第二炮后需面朝右")
        if self.at(508.14,26.06,.24,.27):
            self.observed("二炮后")
            require(o.silk>=1, "入低船需飞针")
            self.no_threat(503,535,17,35)
            self.no_threat(535,546,7,34)
            self.sweep(((518.25,25.09),(522.21,25.05),(525.69,28.87),(534.96,27.83),
                        (541.45,19.63),(541.71,11.23)))
            return self.step("二炮后落窄台","453:r 368:rc 133:r 421:rj 132:r 406:rs "
                             "710:r:x>541.39 1020:-:land 185:-","窄台")
        if self.at(541.71,11.23,.39,.17):
            self.observed("窄台")
            self.no_threat(535,552,5,18)
            self.check_shots()
            if any(f["live"] and f["hp"]>0 and f["name"]=="Bay Pirate Cannon" and
                   in_box(nav.xy(f["xy"]),553.56,8.65,.4,.4) for f in o.room["foes"]):
                return self.ranged("清低船炮手","窄台",False)
            self.no_threat(552,557,5,18)
            self.floor(549.83,8.29)
            self.sweep((o.pos,(549.83,11.23),(549.83,8.29)))
            return self.step("落低船","1410:*r:x>549.76 610:-:land 275:-","低船")
        self.observed("低船")
        require(self.at(549.83,8.29,.29,.17), "第二炮附近未识别站位")
        self.no_threat(545,581,5,22,background=True)
        self.floor(554.44,8.29)
        self.sweep((o.pos,(554.44,8.29),(558.01,13.75),(561.57,17.17),
                    (568.44,17.46),(575.2,12.67)))
        return self.step("低船上跳","890:~554.44 163:- check=554.24,554.65,8.12,8.46,6,1 "
                         "430:rj 52:r 380:rj 397:rc 780:r:x>575.13 800:* 350:-","前船")

    def crossing(self, rings, attached):
        o = self.o
        require(o.hp >= 6 and not o.near["prompt"] and
                all(o.player[k] is True for k in ("hasDash","hasDoubleJump","hasWalljump","hasHarpoonDash")),
                "跨船和攀爬至少六血，需确认原生技能且没有交互提示")
        if self.x<570 and not attached:
            return self.approach()
        if attached:
            self.gun("Idle")
            if self.at(*FIRST_RING):
                self.observed("环一")
                require(o.silk >= 2, "过两刺需两次飞针")
                # The second ring is streamed in later. Never require an
                # invented Idle at 674 in the 627 snapshot.
                self.no_threat(622,679,5,28)
                self.sweep((o.pos, *PAIR_PATH))
                return self.step("两刺间下劈再挂末环",PAIR,"环二",contact=FIRST_RING)
            self.observed("环二")
            require(self.at(*LAST_RING) and o.silk >= 1, "末环位置或入炮用丝不符")
            self.no_threat(669,708,5,25)
            self.sweep((o.pos,(675.95,15.2),(680.2,18.8),(689.38,18.94),(700.68,18.94),
                        (703.71,18.43),(701.92,15.3),(702.1,11.7)))
            return self.step("收方向落入末炮",MOUNT,"炮座",contact=LAST_RING)
        if self.at(702.11,7.8,.18,.86):
            self.observed("炮座")
            self.gun("Ready")
            self.no_threat(698,740,5,28)
            self.floor(736.88,20.42)
            # At x736.88 the hero actually slides down the side at x737.144.
            # Keep Pilot's body and skin, but no extra margin on this contact.
            self.sweep(((706.17,13.3),(712.37,18.8),(718.52,20.58),(723.59,18.44),
                        (726.75,21.89),(728.29,22.67),(735.16,22.71),(736.88,22.69),
                        (736.88,20.42)), extra=0.)
            return self.step("末炮出膛到船首",FIRE,"船首",(736.88,20.42,.23,.16))
        if self.at(*WALL_SITE):
            self.observed("贴墙")
            require(o.flags == "WCF" and not o.locked and self.right and
                    {"touchingWall","wallSliding","wallClinging"} <= self.enabled
                    and abs(o.velocity[0]) < .25 and -7.6 <= o.velocity[1] <= .45,
                    "船首未右向贴墙或已滑落")
            self.bow_clear()
            return self.step("反跳登上甲板",WALL,"甲板",(747.01,36.43,.42,.16),contact=WALL_SITE)
        self.stand()
        if self.at(735,20.42,2.05,.16):
            self.observed("船首")
            self.bow_clear()
            return self.step("退到船首起跳点贴墙",BOW,"贴墙")
        require(o.silk >= 3 and self.right, "首次挂环前需朝右并留丝")
        self.gun("Idle")
        if self.at(575.2,12.67,.24,.14):
            self.observed("前船")
            self.no_threat(569,618,7,25,background=True)
            self.floor(581.31,12.67)
            self.sweep((o.pos,(581.31,12.67),(584.78,18.13),(589.21,21.68),
                        (599.51,21.26),(610.58,21.26),(612.47,20.56),(613.65,15.)))
            return self.step("小船过渡", "1020:~581.31 265:- check=581.12,581.52,12.45,12.89,6,1 "
                             "413:rj 78:r 458:rj 52:r 433:rc 78:r 452:rs 190:r 950:-:land 125:-",
                             "刺前船")
        self.observed("刺前船")
        require(self.at(613.71,14.,.17,.34), "未识别的船位，不能盲接跨刺")
        first = [(p,v) for p,v in rings if in_box(p,627.38,12.5,.79,.3)]
        require(len(first)==1 and first[0][1]=="Idle", "首环未就位")
        self.no_threat(609,632,6,20)
        self.sweep((o.pos,(616.95,self.y),(618.71,12.24),first[0][0]))
        return self.step("离台降至首环",FIRST,"环一",dx=.11)

    def bow_clear(self):
        self.floor(733.03,20.42)
        self.floor(747.01,36.43)
        self.no_threat(727,752,17,43)
        require(any(k=="solid" and abs(x-734.21)<.09 and b<28 and abs(t-34.86)<.13
                    for x,b,r,t,k,n in self.world.window(734,28,734.5,33)),
                "未识别船首竖壁")
        # The wall itself is intentional contact. Reject hazards along both arcs.
        self.sweep(((733.03,20.42),(733.08,27.87),(733.95,29.49),(733.95,28.21),
                    (730.25,32.21),(732.2,33.54),(733.95,36.41),(735.3,37.34),
                    (741.6,37.34),(747.01,36.43)), hazards_only=True)

    def check_shots(self):
        weave = re.search(r"^star=Weave .*?\bshots=(\d+)\b",self.o.room["weave"])
        require(weave and int(weave[1])>self.m.get("before_attack",-1), "未确认远程或上轮没有射出")
        self.shots = int(weave[1])
        self.m.pop("before_attack",None)

    def ranged(self, label, expect, high):
        keys = "1100:* 355:-"
        if high:
            self.sweep((self.o.pos,(self.x,self.y+5.42)))
            keys = "350:*j 815:* 355:-"
        self.m["before_attack"] = self.shots
        return self.step(label,keys,expect,(self.x,self.y,.45,.2),limit=3)

    def deck(self):
        self.observed("甲板")
        o = self.o
        floor = self.stand()
        require(o.hp >= 4 and not o.near["prompt"], "甲板低血或有未知交互")
        if self.x >= 894.6:
            return self.hatch()
        require(self.right, "甲板远程需面朝右")
        self.check_shots()
        next_point = next(((x,y) for x,y in DECK if x > self.x+.42),None)
        require(next_point and self.x >= 746.45, "甲板位置超出实录")
        x,y = next_point
        require(x-self.x <= 11.65, "超出单段甲板距离")
        self.no_threat(self.x-5,self.x+3.8,self.y-6,self.y+7)
        ahead = [(t.x,t.y) for t in self.threats if self.x < t.x <= x+5 and abs(t.y-self.y)<9]
        if ahead:
            tx,ty = min(ahead)
            require(floor.margin(self.x)>=.35 and tx-self.x >= 4.5,
                    "敌人已近身或角色在台沿")
            return self.ranged(f"远程清敌{x:g}","甲板",ty>self.y+2)
        self.no_threat(self.x-2,x+3,min(y,self.y)-3,max(y,self.y)+6)
        self.floor(x,y)
        dist = x-self.x
        duration = int(dist*1000/8.25)+330
        keys = f"{duration}:*r:x>{x-.06:.2f} 690:-:land 275:-"
        if y > self.y+.4:
            starts = {806.:(798.67,29.73,319),867.65:(863.90,29.73,349),895.60:(886.35,34.46,371)}
            require(x in starts, "甲板高度不符")
            sx,sy,ms = starts[x]
            require(self.at(sx,sy,.42,.17), "甲板上跳起点偏移")
            self.sweep((o.pos,(sx+1.55,sy+3.38),(sx+2.65,sy+4.97),(sx+3.38,sy+5.37),
                        (min(x,sx+6.35),y),(x,y)))
            keys = f"{ms}:rj {duration-ms}:*r:x>{x-.06:.2f} 770:-:land 275:-"
        elif self.y-y > .4:
            require(x in (758.07,763.51,820.94), "未确认台阶下落位置")
            self.sweep((o.pos,(x,self.y),(x,y)))
        else:
            require(abs(y-self.y) < .19, "缺少连续甲板")
            # Adjacent deck colliders in the 867..874 run overlap slightly.
            samples = math.ceil(dist/.18)
            for i in range(1,samples):
                self.floor(self.x+dist*i/samples,y)
            self.sweep((o.pos,(x,y)))
        return self.step(f"甲板到{x:g}",keys,"甲板",(x,y,.42,.18))

    def hatch(self):
        self.no_threat(885,907,28,43)
        require(self.at(896.5,36.25,2.15,.17), "不在主舰舱口所在甲板")
        self.floor(895.60,36.25)
        self.floor(901.7,36.17)
        def here(name, x, y, layer):
            return [row for row in self.rows if row["name"] == name and row["layer"] == layer
                    and not row["trigger"] and nav.coords(row["bounds"])[0]<x<row["bounds"][2]
                    and row["bounds"][1]<y<row["bounds"][3]]
        lids = here("Platform",898.21,34.14,"Terrain")
        levers = here("Lever Top",898.21,35.55,"Interactive Object")
        if not lids:
            require(self.x < 896.24 and not list(self.world.window(897.82,33.35,898.6,34.86)),
                    "未确认舱口通道已清空")
            return self.step("已开舱口下舱","700:~898.21 1220:-:scene","首舱",(348.87,125.11,.5,.21))
        require(len(lids)==len(levers)==1, "舱盖和顶部拉杆不匹配")
        if not self.right or not 895.47 <= self.x <= 895.98:
            return self.step("面右贴近舱盖", "650:~895.25 145:- 80:r 125:-" if
                             not self.right or self.x>895.98 else "500:~895.61 145:-",
                             "甲板",(895.73,36.25,.28,.17))
        return self.step("挥针后立即下舱",HATCH,"首舱",(348.87,125.11,.5,.21),dx=.09,dy=.14)

    def cabin(self):
        o,p = self.o,self.p
        g = armada.gate(o.room,"top1",FLEET,"bot2")
        require(in_box(nav.xy(g["xy"]),348.87,130.07,.14,.15), "首舱返回门坐标不符")
        self.no_threat(340,374,113,133)
        self.floor(366.69,120.63)
        benches = [(pt,v) for pt,path,k,v in self.gear.items if path=="Base/RestBench" and k=="Bench Control"]
        if p["atBench"]:
            self.observed("坐稳")
            require(p["respawnMarkerName"]=="RestBench" and p["respawnType"]==1
                    and self.at(366.85,120.98,.17,.15) and o.locked and o.flags=="F" and self.speed<.25
                    and "onGround" not in self.enabled and o.hp == o.player["maxHealth"]
                    and (not benches or (len(benches)==1 and benches[0][1]=="Resting"
                                        and in_box(benches[0][0],366.85,119.83,.14,.15))),
                    "尚未确认首舱坐稳、回血和重生标记")
            return "DONE"
        require(p["respawnMarkerName"] == "Death Respawn Marker Entry" and p["respawnType"]==0,
                "未确认首舱入口的重生标记")
        self.stand()
        require(len(benches)==1 and in_box(benches[0][0],366.85,119.83,.14,.15),
                "未确认首舱右侧长椅")
        if self.at(348.87,125.11,.5,.21):
            self.observed("首舱")
            require(not o.near["prompt"], "入口有意外交互")
            self.floor(355.35,120.63)
            self.sweep((o.pos,(351.53,125.11),(352.9,124.35),(354.81,120.63),(355.35,120.63)))
            return self.step("右落下廊","1330:~355.35 735:-:land 185:-","下廊",(355.35,120.63,.48,.17))
        if self.at(366.75,120.63,.33,.17):
            self.observed("椅旁")
            require(o.near["prompt"] and benches[0][1] in ("Idle","In Range"),
                    "没有长椅提示或长椅正忙")
            return self.step("首舱坐椅","100:u 5350:-","坐稳")
        self.observed("下廊")
        require(354.86 <= self.x < 366.42 and abs(self.y-120.63)<.17 and not o.near["prompt"],
                "未识别的首舱下廊站位")
        self.sweep((o.pos,(366.69,120.63)))
        return self.step("右行至椅旁","1900:~366.69 230:-","椅旁",(366.69,120.63,.24,.17))

    def decide(self):
        if self.o.scene == CABIN:
            return self.cabin()
        g = armada.gate(self.o.room,"bot2",CABIN,"top1")
        require(in_box(nav.xy(g["xy"]),898.23,32.98,.12,.12) and not self.p["atBench"]
                and self.p["respawnMarkerName"]=="Death Respawn Marker Sub" and self.p["respawnType"]==0,
                "舰队舱口或泅海号重生标记不符")
        # This fixed bow is present even on the initial fleet map, unlike
        # the moving boats. Do not accept empty or severely cropped geometry.
        self.floor(736.88,20.42)
        self.floor(747.01,36.43)
        rings, attached = self.equipment()
        ready = [pt for pt,v in self.gear.cannons.values() if v=="Ready"]
        require(not ready or (len(ready)==1 and not attached and
                (self.at(702.11,7.8,.18,.86) or self.at(460.07,20.04,.15,.16))),
                "炮位与角色位置不符")
        if self.x>=746.45 and not attached:
            return self.deck()
        return self.crossing(rings, attached)


def plan(snapshot, memory):
    """Return a single suggestion, STOP or DONE. Only memory['armada_live'] changes."""
    try:
        return Crossing(snapshot, memory).decide()
    except (nav.Unsafe, guard.StopInput) as exc:
        return "STOP " + str(exc)
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,OverflowError,ZeroDivisionError):
        return "STOP 舰队状态、进度或地图不完整"
