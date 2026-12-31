"""Offline observations and movement toward a fort bench after the forced crest change."""

from __future__ import annotations

import math
import re

if __package__:
    from . import fort_return as fr
else:
    import fort_return as fr

nav, require = fr.nav, fr.require
HUNTER = "Hunter_v3"
OBSERVE = fr.OBSERVE + ",atBench,CurrentCrestID"
BENCH = {fr.F12: (41.03, 3.57), fr.F14: (33.98, 5.57)}
BAD_MENU = re.compile(r"Options|Remap|Settings|Quit|ExitTo|SaveProfile|ClearSave|Delete|/pause|MainMenu", re.I)
INVENTORY = re.compile(r"/Inventory\|Inventory Control\|([^|\r\n]+)$", re.M)
RESTING = re.compile(r"(?:^|[ /])RestBench \(1\)\|Bench Control\|Resting\s*$", re.M)


def equipped(s):
    """Check the active crest independently of the UI's highlighted item."""
    value = s["bag"]["CurrentCrestID"]
    require(isinstance(value, str) and value and re.fullmatch(r"[A-Za-z][\w ]*", value),
            "装备纹章 ID 无效")
    for raw in (s["state"]["state"], s["room"]["state"], s["near"]["status"]):
        require(re.search(r" geo\d+ "+re.escape(value)+r" (?:ok|lock) ", raw),
                "状态和背包中的现用纹章不一致")
    return value


def inventory(s):
    values = INVENTORY.findall(s["fsms"].replace("\r", ""))
    require(len(values) == 1, "没有唯一的背包状态")
    return values[0].strip()


def bench_view(s):
    """A selected crest needs its own identity; avatar and bag IDs are equipped only."""
    q, p, scene = s["state"], s["progress"], s["state"]["scene"]
    raw = q["state"]
    require(scene in BENCH and scene == s["room"]["scene"] == s["near"]["scene"],
            "需在堡垒内厅或休息室的长椅上")
    require(raw.startswith(scene+" PLAYING ") and not BAD_MENU.search(raw) and
            q["autoPaused"] is False and " lock " in raw and
            q["current"] == q["key"] == "" and q["remaining"] == 0 and q["connected"] is True
            and isinstance(q["id"], str) and q["id"] and type(q["frame"]) is int
            and q["frame"] > 0 and s["room"]["player"]["mode"] in ("Off", "None", 0, False)
            and re.search(r"\bhp[1-9]\d*/", raw) and not re.search(r"\b(dead|hazard|swim|trans)\b", raw),
            "菜单、动作或控制器状态不符")
    require(raw.strip() == s["room"]["state"].strip() == s["near"]["status"].strip()
            and q["xy"] == s["near"]["here"] and math.hypot(*nav.xy(q["velocity"])) < .22
            and math.dist(nav.xy(q["xy"]), BENCH[scene]) < 1.3
            and not set(q["flags"]) & set("WH!SVJ2DBA") and " dead" not in raw,
            "需要同一批次且已坐稳的观察")
    require(p["respawnScene"] == scene and p["respawnMarkerName"] == "RestBench (1)"
            and p.get("atBench") is not False and RESTING.search(s["fsms"]),
            "缺少当前长椅 Resting 状态或重生点")
    current = equipped(s)
    inv = inventory(s)
    result = dict(equipped=current, selected=None, inventory=inv, page="seated")
    if inv == "Closed":
        return result
    require(not re.search("opening|closing|transition|fade|loading", inv, re.I), "背包正在切页")
    result["page"] = "unknown"
    # The pause menu's ContinueButton can remain selected during play.
    # Only use a named crest from a caller-verified screenshot of this same batch.
    view = s.get("view") or {}
    if (q.get("id") and q["id"] == view.get("id") == s.get("receipt_id")
            and q.get("frame") is not None and q["frame"] == view.get("frame")
            and view.get("stable") is True and view.get("page") == "crests"):
        result["page"] = "crests"
        result["selected"] = view.get("selected")
    return result


def throat_paths(x, floor):
    """Model a falling left clawline. The timing margins are narrow."""
    for terminal in (30., 39.2, 41.):
        for delay in (0., 1/75):
            u, y, vy = x, floor+nav.FOOT, 0.
            points = [(x, floor)]
            for _ in range(56):
                vy = max(-terminal, vy-1.2)
                u -= nav.DX
                y += vy*nav.DT
                points.append((u, y-nav.FOOT))
                if y <= 123.65:
                    break
            u -= delay*nav.SPEED
            y += delay*vy
            points.append((u, y-nav.FOOT))
            for tick in range(8):
                u -= nav.DX*.975**tick
                y -= 8.75*.875**tick*nav.DT
                points.append((u, y-nav.FOOT))
            # End on the low shelf. No extra jump or position correction.
            for _ in range(7):
                u -= 70*nav.DT
                points.append((u, y-nav.FOOT))
            yield points


def check_throat(w):
    ledge = w.snap(56.4, 141.57, .1, .12)
    require(ledge and 55.86 < ledge.left < 56.15, "拉杆门右侧台沿不符")
    edges = list(w.window(34, 118, 56.33, 144))
    # Keep the feet at ledge height while walking off. The first descending
    # sample is 0.06–0.16 units past the body's trailing edge.
    for offset in (.595, .695):
        for path in throat_paths(ledge.left-offset, ledge.z):
            u, z = path[-1]
            end = w.snap(u, 121.56, .08, .1)
            require(end and end.margin(u) > .4 and z >= end.z,
                    "横洞末端没有足够的落脚范围")
            sweep = [(59.56, ledge.z)] + path + [(u, end.z)]
            require(not nav.hits(sweep, edges, .022), "洞口有阻挡或路径接触伤害物")


def check_rise(w, x):
    stand = w.snap(x, 121.56, .02, .1)
    require(stand and stand.margin(x) >= .035, "未站在竖井东沿")
    roof = w.roof(stand, x)
    if roof is None and w.name == fr.F10 and 25.32 <= x <= 25.68:
        # The captured top is a shallow sloping polygon, not a flat slab.
        # Verify the complete sweep up to this exact roof and keep its
        # lowest slice as the clearance ceiling for the left clawline.
        parts = list(w.window(x-.29, stand.z+.012, x+.29, 143.6))
        require(not any(l < x+.3 and r > x-.3 and b < 142.1 and t > stand.z
                        for l,b,r,t in w.no_soar), "起跳点不允许升腾")
        roofs = [(l,b,r) for l,b,r,_,k,n in parts
                 if k == "solid" and n == "Roof Collider_Basic (20)" and 140.65 < b < 142.2]
        require(all(any(l <= probe <= r for l,b,r in roofs) for probe in (x-.28,x,x+.28)),
                "未匹配 10 号房竖井的实测斜顶")
        roof = min(b for _,b,_ in roofs)
    require(roof and 140.55 <= roof <= 143.25, "未核实竖井上方可抓屋顶")
    high = roof - nav.HEIGHT - .075
    dest = w.snap(16.2, 137.57, .05, .15)
    require(dest and dest.margin(16.2) > 1., "出口平台未确认")
    route = [(x, stand.z), (x, high), (21.4, high-.35), (16.2, high-1.), (16.2, dest.z)]
    require(not nav.hits(route, list(w.window(14, 119, 26.5, 143.5)), .025),
            "竖直升腾或上层左向钩爪受阻")


class Approach(fr.Return):
    def inner_shaft(self, via):
        x, y = self.pos
        if 31.6 < y < 39.9:
            return self.exit_left(fr.F12, "right1", 32.57)
        require(27.05 < x < 71.8 and 4.2 < y < 5.2, "未站在战后地板或神龛层")
        if via == "14":
            return self.after_battle()
        shaft = list(self.world.window(56.8, 12, 57.7, 40))
        roof = min((b for _, b, _, _, k, _ in shaft if k == "solid"), default=99)
        if roof < 39:
            if via == "12":
                return "STOP 战斗区顶部仍有实体阻挡，走 13 经 10 到 14 的长椅"
            return self.after_battle()
        if abs(x-57.15) > .29:
            return self.go("对准神龛正下方", 57.15, 4.57, .21)
        require(self.p.get("hasSuperJump") is True and nav.scalar("silk", self.q) >= 1,
                "未核实升腾能力或可用丝")
        rise = self.near["up"]
        require(not any(k == "hazard" for _, _, _, _, k, _ in shaft), "神龛竖井有伤害物")
        top = self.world.snap(52.7, 38.56, .1, .16)
        require(40.2 < rise < 43.8 and top and top.margin(52.7) > .5
                and self.clear((57.15, 42.15), (52.7, 42.15))
                and self.clear((52.7, 42.15), (52.7, top.z)), "神龛左台或屋顶未确认")
        return self.step("升腾回神龛", "trace 4300:%39 1680:l:x<52.7 950:-:land 180:-", 2)

    def side_room(self):
        x, y = self.pos
        if y > 146:
            return self.ten_upper()
        if 55.85 < x < 99 and 141.1 < y < 142.1:
            approach = self.approach_lever()
            if approach:
                return approach
            require(" Seafarer " in self.q["state"] and self.room.get("movement") == "native",
                    "拉杆下的空中钩爪仅验证过远航者原生移动")
            require(self.room["player"]["hasHarpoonDash"] is True and nav.scalar("silk", self.q) >= 3,
                    "横洞需钩爪和后续升腾用丝")
            check_throat(self.world)
            return self.step("左钩爪穿过低横洞", "trace 650:~59.56 145:- "
                             f"check=59.25,59.9,141.27,141.88,{min(self.hp,4)},1 1800:l:y<123.65 "
                             f"check=47.5,50.4,122.8,123.9,{min(self.hp,4)},0 435:ls 920:-:land 160:-", 1)
        if 25.1 < x < 42.23 and 121.2 < y < 122.1:
            if not 25.32 <= x <= 25.68:
                require(self.clear((x, 120.02), (25.5, 120.02)), "横洞至起跳点受阻")
                return self.align_to_edge()
            require(self.p.get("hasSuperJump") is True and self.room["player"]["hasHarpoonDash"] is True
                    and nav.scalar("silk", self.q) >= 2 and 18.9 < self.near["up"] < 21.9,
                    "需确认两丝、钩爪和竖井挂顶净空")
            require(" Seafarer " in self.q["state"] and self.room.get("movement") == "native",
                    "竖井接钩爪仅验证过远航者原生移动")
            check_rise(self.world, x)
            return self.step("竖井东沿升腾接左钩爪", f"trace check=25.31,25.69,121.3,121.85,{min(self.hp,4)},1 "
                             "3800:%139.1 635:l 385:ls 950:-:land 180:-", 2)
        if 0 < x < 21.15 and 137.15 < y < 138.12:
            fr.gate(self.room, "left4", fr.F14, "right1")
            if x > 3.4:
                return self.go("长椅房左四门", 2.62, 137.56)
            return self.step("进入长椅房", "870:l:scene 2450:-:in=Bay_Fort_14 1120:-:control", 2)
        return "STOP 已偏离长椅支路，核对是否落到 93 层"

    def align_to_edge(self):
        if self.x > 26.1:
            return self.step("接近窄台", "2380:~25.5 145:-", 2)
        sign = "l" if self.x > 25.5 else "r"
        return self.step("窄台微调", f"{min(63,max(22,round(abs(self.x-25.5)*110)))}:{sign} 236:-", 2)

    def bench(self):
        x, y = BENCH[self.scene]
        if self.scene == fr.F12 and self.y > 6:
            return self.leave_hall()
        require(self.ground, "角色尚未落地")
        if (self.scene == fr.F14 and 47.9 <= self.x <= 49.7 and abs(self.y-5.57) < .23
                and not self.room["foes"] and self.clear((self.x,4.015),(34,4.015))):
            return self.step("走到 14 长椅", "trace 2410:~34.0 180:-", 2)
        if abs(self.x-x) > .6 or abs(self.y-y) > .48:
            return self.go("前往长椅", x, y, .45)
        require(self.near["prompt"] is True, "未显示休息提示")
        if self.scene == fr.F14:
            return self.step("坐 14 长椅", "80:u 2770:-", 2)
        return self.step("坐长椅", "98:u 2140:-", 2)

    def next_bench(self, via):
        if self.scene == fr.F13 and via != "12" and not self.ground and self.x >= 69.58:
            return self.over_spikes()
        if self.lock or "!" in self.q["flags"]:
            return self.step("等待控制", "780:-:control", 3, False)
        if not self.ground:
            return self.step("等待落地", "1150:-:land 186:-", 5, False)
        if self.scene in BENCH:
            return self.bench()
        if self.scene == fr.F8:
            return self.inner_shaft(via)
        if self.scene == fr.F13 and via != "12":
            return self.planks()
        if self.scene == fr.F10 and via != "12":
            return self.side_room()
        return "STOP 当前不在神龛与两张堡垒长椅之间"


def plan(s, m):
    """Plan one approach step or validate a single bench observation."""
    try:
        via, goal = m.get("via", "auto"), m.get("goal", "bench")
        require(via in ("auto", "12", "14") and goal in ("bench", "hunter"), "未识别的长椅目标")
        q = s["state"]
        data = m.setdefault("hunter_bench", {})
        require(data.get("via", via) == via and data.get("goal", goal) == goal,
                "改变目标后需使用新的长椅记忆")
        data.update(goal=goal, via=via)
        if q["scene"] in BENCH and " lock " in q["state"] and RESTING.search(s["fsms"]):
            view = bench_view(s)
            if goal == "bench" and view["page"] == "seated":
                return "DONE"
            if view["equipped"] == HUNTER:
                return "DONE" if view["page"] == "seated" else "STOP 已装备猎人三阶，等待关闭工具页复核"
            if view["page"] == "seated":
                return "STOP 已在长椅，请核对纹章选择页，当前仍装备 " + view["equipped"]
            require(view["page"] == "crests" and view["selected"] == HUNTER,
                    "没有确认光标停在猎人三阶，不发送确认")
            require(goal == "hunter" and s["view"].get("intent") == "equip"
                    and not data.get("submitted"), "未核实装备意图或上次确认尚未生效")
            data["submitted"] = q["id"]
            return "here="+q["scene"]+" 72:z 1170:-"
        travel = data.setdefault("approach", {})
        state = fr._state(s, travel, need_sub=False)
        if goal == "hunter" and equipped(s) == HUNTER:
            require(inventory(s) == "Closed", "装备已变化，等待关闭工具页")
            return "DONE"
        require(not data.get("submitted"), "先核对上次换装结果，不重复执行")
        return Approach(s, *state).next_bench(via)
    except nav.Unsafe as error:
        return "STOP " + str(error)
    except (AttributeError, KeyError, ValueError, TypeError, IndexError, OverflowError, ZeroDivisionError):
        return "STOP 长椅或纹章观测不完整"
