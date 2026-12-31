"""钢魂第一幕的离线决策。只接受调用方提供的快照，不读取客户端、存档或会话。

每个动作都需下一轮观测。推进只认实际房间、门和原生状态，拒绝填补未知剧情。
直接运行打印逐房几何报告，不发送任何控制文本。
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import argparse

if __package__:
    from . import steel_chapter_data as d
else:
    import steel_chapter_data as d

g, c, ss = d.g, d.c, d.start
require = c.require
OBSERVE = c.OBSERVE
SWIMMING_ROOMS = frozenset(g.ROUTE[n]["scene"] for n in d.WATER)
PROOF_FILE = Path(__file__).with_name("steel_chapter_atlas.json")
CLEAR = r"(?:open(?:ed)?|activated|broken|released|complete(?:d)?|done|unlocked|lowered|pressed)"
CHOICE = re.compile(r"\|\s*(?:choice|choose|yes ?no|select|buy|purchase|shop|payment|cancelable)\b", re.I)


def load_review():
    """摘要只提供狭窄跳点复算提示，缺失时禁用附加短跳。"""
    if not PROOF_FILE.is_file():
        return {}
    doc = json.loads(PROOF_FILE.read_text(encoding="utf-8"))
    require(doc["schema"] == 1 and len(doc["visits"]) == d.LAST, "碰撞摘要版本或长度不符")
    rows = {}
    for n, row in enumerate(doc["visits"], 1):
        r = g.ROUTE[n]
        require(row["step"] == n and all(row[k] == r[k] for k in ("scene", "exit", "to")),
                "摘要与路线房间或出口不符")
        points = d.targets(n)
        require(len(row["legs"]) + 1 == len(points) and all(
            leg["a"] == list(a) and leg["b"] == list(b) for leg, a, b in zip(row["legs"], points, points[1:])),
            f"第 {n} 步摘要地标已变更")
        rows[n] = row
    return rows


REVIEW = load_review()


def caravan(hero):
    where = hero.get("CaravanTroupeLocation")
    return type(where) is int and where == 1 or where == "Greymoor"


def verified(hero, n):
    """检查已过的硬门条件，不接受外部传入的已完成编号顶替进度字段。"""
    for k, keys in d.FLAGS.items():
        if k > n or k == 66 and caravan(hero):
            continue
        for key in keys:
            require(hero.get(key) is True, f"第 {k} 步尚缺 {key} 的原生确认")
    if n >= 17:
        require((hero.get("silkRegenMax") or 0) >= 1, "首颗丝心未确认")


def locate(hero, m):
    old, cursor = m.get("scene"), m.get("step", 1)
    require(type(cursor) is int and 1 <= cursor <= d.LAST + 1, "第一幕编号无效")
    if cursor < 19:
        return ss._locate(hero, dict(m, goal=19))[0]
    if old:
        require(g.ROUTE[cursor]["scene"] == old, "记忆房间与编号不一致")
        if hero.scene != old:
            require(cursor <= d.LAST and m.get("exitTo") == hero.scene == g.ROUTE[cursor]["to"],
                    "未从本轮核对的出口换房")
            nxt = m["nextStep"]
            require(nxt == cursor + 1 or (cursor, nxt) == (42, 41), "路线跳号")
            entry = d.door(cursor)["arrival"]
            x, y = hero.position
            falling = g.ROUTE[cursor]["gate"].startswith("top") and abs(x-entry[0]) <= 5 and 0 <= entry[1]-y <= 35
            require(math.dist(hero.position, entry) <= 18 or falling, "不在预期的下一房入口附近")
            cursor = nxt
    require(hero.scene == g.ROUTE[cursor]["scene"], "房间不在当前步骤")
    if cursor == 19:
        require(hero.position[1] >= 85, "首次回骨洞须在钟殿上层")
    return cursor


def flag_guard(hero, n, m):
    verified(hero, n - 1)
    for step, field in ((30, "hasDash"), (44, "hasBrolly"), (82, "hasWalljump"), (86, "hasNeedolin")):
        if n < step:
            require(hero.get(field) is False, "能力与当前开局段不符 " + field)
    pending = n == 44 and m.get("scene") == hero.scene and m.get("visit", {}).get("contact") == "交付刺芯领取斗篷"
    if n in (43, 44) and not pending and hero.get("hasBrolly") is not True:
        require((hero.spines or 0) >= 25, "刺芯不足 25 枚，不能假设已交单")


class Chapter(ss.Opening):
    def guard_crossing(self, result):
        """过门前最后检查可见实体、危险区和门的方向，不能只凭 closed=false 横穿。"""
        if __package__:
            from . import steel_chapter_links as links
        else:
            import steel_chapter_links as links
        gate = g.gate_for(self.hero, self.n)
        ss.check_exit(self.hero, gate)
        if gate["door"]:
            require(self.ground and self.prompt, "交互门缺少原生提示")
            return result
        observed = links.nav.observe(self.s, self.skills)
        foes = links.nav.threats(observed)
        require(all(min(t.distance(observed.pos), t.distance(observed.pos, .3),
                        t.distance(gate["xy"], .4)) > 3 for t in foes),
                "门口正有接近的伤害源")
        field = links.nav.scene_field(observed, foes)
        state = links.passage(field, gate, self.hero.position, drop_through=":dj" in result)
        require(state == "clear", "门前实测通道未放行 "+state)
        if self.ground and gate["name"].startswith(("left", "right")):
            # 门心比平台高，角色仍在门框高度内时不必跳起撞顶。
            result = result.replace(":rj:scene", ":r:scene").replace(":lj:scene", ":l:scene")
        return result

    def go(self, phase, point, tolerance=.8):
        if (self.n == 105 and math.dist(point, d.VIA[105][5]) < .1
                and math.dist(self.hero.position, d.VIA[105][4]) < .65):
            if __package__:
                from .steel_chapter_links import wall_transfer
            else:
                from steel_chapter_links import wall_transfer
            move = wall_transfer(self.s, self.scene, point, self.skills)
            require(move, "蚀阶高层空冲接蹬墙的多组轨迹未全部通过")
            self.once("蚀阶贴墙翻台", 2)
            self.m.update(phase="复核现场后空冲接蹬墙", target=move["end"], nav={})
            return move["keys"]
        try:
            return super().go(phase, point, tolerance)
        except c.Stop as exc:
            # 只补普通寻路明确找不到的地形。受伤、敌人、失控、样本不一致等停止原因不得绕开。
            if not any(text in str(exc) for text in ("未找到安全通路", "未连通目标平台")):
                raise
            hints = [hint for leg in REVIEW.get(self.n, {}).get("legs", [])
                     if math.dist(point, leg["b"]) < 1.5 and set(leg["skills"]) <= set(self.skills)
                     for hint in leg.get("jumps", ())]
            if not hints:
                raise
            if __package__:
                from .steel_chapter_links import reconsider
            else:
                from steel_chapter_links import reconsider
            move = reconsider(self.s, hints, point, self.skills)
            if not move:
                raise
            if "align" in move:
                self.once("补跳微调", 6)
                return ss.navigate(self.s, self.v.setdefault("align", {}), *move["align"], skills=(),
                                   min_hp=4, max_retries=2, tolerance=.08, expected_scene=self.scene)
            self.once("补跳", 2)
            label = "复核现场后起跳接冲刺" if ":lc" in move["keys"] or ":rc" in move["keys"] else "复核现场后普通短跳"
            self.m.update(phase=label, target=move["end"], nav={})
            return move["keys"]

    def state_near(self, pattern, target, radius, ok=CLEAR):
        for line in self.fsm:
            pos = g.xy(line)
            if (pos and math.dist(target, pos) <= radius and re.search(pattern, line, re.I)
                    and re.search(r"\|\s*" + ok + r"\s*$", line, re.I)):
                return True
        return False

    def mechanism(self, name, title, *, optional=False):
        """按开关本身的状态或先挡后通的实测碰撞确认。不会把出招次数记成打开。"""
        point, aim, pattern, obstacle, keys = d.SWITCH[name]
        memo = self.v.setdefault("switches", {}).setdefault(name, {})
        present = self.solid(pattern, obstacle, .55)
        if memo.get("confirmed"):
            require(not present, "已确认的"+title+"重新出现阻挡")
            return ""
        if present:
            memo["blocked"] = True
        status = self.state_near(r"lever|gate|plate|plat|switch|explode_wall|grey door", aim, 2.3)
        if not present and (status or memo.get("blocked") and memo.get("attempted")):
            memo["confirmed"] = True
            return ""
        if not present and optional and not memo.get("blocked"):
            return ""
        cmd = self.go("接近"+title, point, .68)
        if cmd:
            return cmd
        if not present and not self.marker(r"lever|gate|plate|switch|plat", aim, 2.3):
            return self.wait_for("待核对"+title+"的活动机关或放行状态", 4)
        if memo.get("attempted") and not present:
            return self.wait_for("等待"+title+"状态", 6)
        self.once(title, 3)
        memo["attempted"] = True
        return self.command(title, keys, True)

    def plate(self, tag, point, lift_pattern=None):
        """接触板前后分别核对，不能跳过压力板直接把电梯目的地当已到。"""
        if self.v.get(tag):
            return ""
        bridge_gate = self.n == 108 and self.solid("Song Gate Entrance Right|^collider$", (116, 9), .5)
        if bridge_gate:
            self.v["bridgeGateSeen"] = True
        if self.state_near("pressure.plate|plate|bridge|lift", point, 2, r"(?:activated|pressed|down|complete|open)"):
            self.v[tag] = True
            return ""
        if self.n == 108 and self.v.get(tag+"接触") and self.v.get("bridgeGateSeen") and not bridge_gate:
            self.v[tag] = True
            return ""
        cmd = self.go("站上"+tag, point, .62)
        if cmd:
            return cmd
        seen = self.solid(r"pressure.plate|^plate$", (point[0], point[1]-1.55), .4)
        if not seen:
            return self.wait_for("核实"+tag+"踏板", 5)
        if not self.v.get(tag+"接触"):
            self.v[tag+"接触"] = True
            return self.wait_for("压下"+tag)
        if lift_pattern and not self.solid(lift_pattern[0], lift_pattern[1], 1.2):
            return self.wait_for("等待"+tag+"轿厢就位", 28)
        if not lift_pattern:
            return self.wait_for("等待"+tag+"确实生效", 16)
        self.v[tag] = True
        return ""

    def talk(self, label, point):
        if self.v.get("contact") == label:
            return self.wait_for("等待"+label+"的原生结果", 14)
        return self.interact(label, point)

    def tailor(self):
        n = self.n
        if n == 40:
            # 对话过程没有可靠的统一任务列表。必须有明确任务状态或实得材料。
            accepted = self.state_near(r"seamstress|brolly get|flexile spines", (27.63, 8.37), 4,
                                       r"(?:quest accepted|quest active|accepted|in progress|collect spines)")
            if accepted or (self.hero.spines or 0) > 0:
                self.m["tailorAccepted"] = True
                return ""
            return self.talk("接取刺芯任务", (27.63, 7.55))
        if n == 42:
            if (self.hero.spines or 0) >= 25:
                return ""
            # 只有同一目标的实际收集物或可见的刺浮虫才值得留在本房。
            for line in self.fsm:
                if not re.search(r"common spine|flexile spine|spine pickup", line, re.I):
                    continue
                pos = g.xy(line)
                if not pos or math.dist(pos, self.hero.position) > 12:
                    continue
                dest = self.nearest(pos)
                if math.dist(pos, dest) > 2 or self.hero.foes(radius=5):
                    continue
                self.once("捡刺芯", 10)
                cmd = self.go("捡取可见刺芯", dest, .7)
                if cmd:
                    return cmd
                return self.wait_for("等候背包计数", 6)
            return self.farm()
        if n == 44 and self.get("hasBrolly") is not True:
            return self.talk("交付刺芯领取斗篷", (27.63, 7.55))
        return ""

    def gust(self):
        """开伞只在可见风道或已经开伞上升时尝试。缺少气流观测不按高度猜。"""
        n = self.n
        require(self.get("hasBrolly") is True, "尚未领取漂浮斗篷")
        vx, vy = g.xy(self.s["state"]["velocity"]) or (0, 0)
        wind = self.state_near(r"geyser|updraft|updraught|wind column|wind current",
                               self.hero.position, 7, r"(?:active|on|blow|blowing|rise|running|up|wind)")
        active = not self.ground and "P" in self.flags and vy > .5
        if n == 49 and self.get("openedGeyserShaft") is not True:
            require(self.y < 16 and self.get("openedGeyserShaft") is False, "缺底部风井杆状态")
            return self.strike("风井底部杆", (14, 3.58), "55:l 110:la 340:-")
        if n == 49 and self.get("openedTallGeyser") is not True:
            if 77 <= self.y <= 86 and self.ground:
                cmd = self.mechanism("windMid", "风井中杆")
                if cmd:
                    return cmd
            if self.y > 86:
                require(self.v.get("switches", {}).get("windMid", {}).get("confirmed"),
                        "缺少中杆或中层挡板已打开的证据")
        if n == 47 and self.ground and self.y > 177:
            return ""
        if self.ground and wind:
            self.once("开伞起飞", 6)
            return self.command("从风道口开伞", "340:j 95:- 500:j:hit", True)
        if active or wind and not self.ground:
            if self.solid("explode_wall", (self.x, self.y+3), 1.5):
                self.once("空中破岩", 7)
                return self.command("开伞上斩破岩", "120:jua 240:j:hit", False)
            if (n == 46 and self.y > 39 and self.x < 7
                    or n == 49 and self.y > 272 and abs(self.x-19) < 2):
                return self.gate()
            if n == 47 and self.y > 180:
                return self.command("向右侧落台", "380:rj:hit", False)
            anchor = {46: 8, 47: 22, 49: 19}[n]
            side = "r" if self.x < anchor-4 else "l" if self.x > anchor+4 else ""
            return self.command("乘已确认气流", f"380:{side}j:hit", False)
        if n == 49 and 77 < self.y < 86:
            return self.wait_for("等待中层气流")
        if self.ground:
            approach = {46: (8, 21.55), 47: (19.4, 37.55), 49: (17.8, 3.58)}[n]
            if abs(approach[1]-self.y) < 25 and math.dist(approach, self.hero.position) > 1:
                return self.go("核对风道口", approach)
        return self.wait_for("未确认可用气流")

    def swim(self):
        require(self.n in d.WATER, "不在本次经过的水路")
        sign, left, right, low, high = d.WATER[self.n]
        require(left <= self.x <= right and low <= self.y <= high and self.hero.hp >= 4,
                "超出已定位水道或生命不足")
        if self.n == 72:
            require(self.v.get("landed"), "未核对电梯下行，不沿池底猜路")
            if not self.v.get("switches", {}).get("shellLower", {}).get("confirmed"):
                sign = 1
        require(not self.hero.foes(radius=6), "水道附近有活动敌人")
        for sample in self.near["samples"]:
            where = g.xy(sample.get("xy"))
            require(not sample.get("risk") or where and math.dist(where, self.hero.position) > 6,
                    "水道附近有伤害源")
        self.once("水道移动", 60)
        previous = self.v.get("swimPosition")
        same = previous and math.dist(previous, self.hero.position) < .16
        self.v["waterStall"] = self.v.get("waterStall", 0)+1 if same else 0
        self.v["swimPosition"] = list(self.hero.position)
        require(self.v["waterStall"] < 3, "水道连续未推进")
        back = self.n == 53 and self.x > 186.5 and self.y > 4
        if back:
            sign = -1
        side = "r" if sign > 0 else "l"
        ray = self.near.get("right" if sign > 0 else "left")
        require(g.number(ray) is not None, "水面侧向净空未知")
        if back or 0 <= ray <= 1.6:
            if __package__:
                from .steel_chapter_links import Field
            else:
                from steel_chapter_links import Field
            up = self.near.get("up")
            require(g.number(up) is not None and (up < 0 or up >= 5), "出水口净空不明")
            field = Field.snapshot(self.s["map"])
            shore = any(.2 < p.y-self.y < 7.5 and any(p.margin(self.x+sign*dx) >= .4
                        for dx in (1.8, 2.6, 3.4, 4, 4.8)) for p in field.platforms)
            require(shore, "未确认出水方向上的岸台")
            self.once("登岸", 4)
            return self.command("向已确认岸台起跳", f"310:{side}j 300:{side}:land", False)
        require(ray < 0 or ray > 1.6, "水道被封锁")
        return self.command("沿本房水道短游", f"240:{side}:hit", False)

    def glide(self):
        """只接续已经在空中生效的斗篷，利用本轮速度向可达平台修正一小段。"""
        if __package__:
            from . import steel_chapter_links as links
        else:
            import steel_chapter_links as links
        direction = {60: -1, 70: -1, 73: -1, 76: 1, 80: -1, 84: 1, 92: -1, 93: -1, 94: -1, 96: -1}
        require(self.n in direction and self.get("hasBrolly") is True and not self.ground,
                "当前开伞方向和目标未确认")
        sign = direction[self.n]
        vx, vy = g.xy(self.s["state"]["velocity"]) or (0, 0)
        require(.3 <= -vy <= 9 and 2 <= vx*sign <= 12, "只允许接续速度明确的前向伞降")
        obs = links.nav.observe(self.s, self.skills)
        threats = links.nav.threats(obs)
        require(all(min(t.distance(obs.pos), t.distance(obs.pos, .35)) > 6 for t in threats), "伞降路径有近敌")
        world = links.nav.scene_field(obs, threats)
        # 这是当前速度的短期外推，不是未测过的固定伞速。每轮最多推进 200 ms。
        for p in world.platforms:
            seconds = (self.y-p.y)/(-vy)
            if not .06 <= seconds <= 1.8 or p.margin(self.x+vx*seconds) < .55:
                continue
            end = self.x+vx*seconds
            if links.arcs.hits([(self.x, self.y-1.553), (end, p.z)], world.objects):
                # 整段包围盒过于保守时，按 20 ms 拆分再检查。
                count = max(1, math.ceil(seconds/.02))
                line = [(self.x+vx*seconds*j/count, self.y-1.553+vy*seconds*j/count)
                        for j in range(count+1)]
                if links.arcs.hits(line, world.objects):
                    continue
            self.once("维持斗篷", 22)
            return self.command("朝已核实的平台维持斗篷", f"{min(200, round(seconds*1000))}:{'r' if sign>0 else 'l'}j:land", False)
        raise c.Stop("当前速度和净空不足以确认伞降落台")

    def shell_fight(self):
        live = [f for f in self.hero.foes("Stick Insect", 25) if f["xy"][1] < 18]
        blocked = self.solid("Battle Gate Shellwood", (11, 5), 1) or self.solid("Battle Gate Shellwood", (28, 17), 1)
        if blocked:
            self.v["woodLock"] = True
        if live and self.y < 16:
            self.v["woodFight"] = True
            return self.command("壳木林东侧连战", "470:!:hit")
        cleared = self.state_near(r"battle scene|shellwood battle", (25, 7), 30,
                                  r"(?:battle end|battle won|cleared|completed|finished)")
        if not blocked and not live and (cleared or self.v.get("woodLock") and self.v.get("woodFight")):
            self.v["woodClear"] = True
        if self.v.get("woodClear") and not blocked and not live:
            return ""
        if not self.v.get("woodFight"):
            cmd = self.go("进入壳木林东侧连战", (25, 3.55), 1.2)
            if cmd:
                return cmd
        return self.wait_for("等壳木林东闸战斗解除", 24)


    def lift(self):
        n = self.n
        plate, car, lift = (((49.7, 91.14), (46.5, 90.55), "Hornet_cage_rect_lift")
                            if n == 72 else ((24.5, 71.98), (28, 71.53), "Mines Lift"))
        tag = "壳木林顶层电梯" if n == 72 else "钟心镇电梯"
        if self.v.get("landed"):
            return ""
        if self.v.get("boarded"):
            if self.ground and self.y < 16:
                self.v["landed"] = True
                return ""
            require(abs(self.x-car[0]) < 2.5, "脱离电梯平台")
            return self.wait_for("随电梯下降", 56)
        require(self.y > car[1]-4, "未观察到电梯启动，先复核所在楼层")
        cmd = self.plate(tag, plate, (lift, (car[0], car[1]-1.5)))
        if cmd:
            return cmd
        cmd = self.go("走上"+tag, car, .73)
        if cmd:
            return cmd
        require(self.solid(lift, (self.x, self.y-1.55), .66), "脚下并非已确认的升降台")
        self.v["boarded"] = True
        if self.prompt and self.marker("lift|elevator", car, 4):
            return self.command("启动电梯", "130:u:lock 360:-", True)
        return self.wait_for("检查电梯是否下行", 4)

    def judge(self):
        if self.get("defeatedLastJudge") is not True:
            return self.fight()
        # 不能把倒地帧、模型消失或首领击败位直接用作出门许可。
        since = self.v.setdefault("judgeDown", self.hero.clock)
        require(self.ground, "末代裁决者倒地时尚未站稳")
        flames = []
        for hit in self.near["samples"]:
            if not hit.get("risk"):
                continue
            pos = g.xy(hit.get("xy"))
            if not pos:
                raise c.Stop("终场伤害源位置不明")
            if math.dist(pos, self.hero.position) < 10:
                flames.append(pos)
        if flames:
            origin = min(flames, key=lambda p: math.dist(p, self.hero.position))
            sign = -1 if origin[0] >= self.x else 1
            target = (min(51, max(8, self.x+5*sign)), 24.55)
            require((target[0]-self.x)*sign >= 2 and not self.hero.foes(radius=5),
                    "终场余爆附近未确认安全退路")
            self.once("脱离余火", 4)
            return self.go("脱离终场余火", target)
        if self.hero.foes("Last Judge", 30) or self.hero.clock-since < 2.2:
            return self.wait_for("观察倒地余爆和地火", 20)
        if self.solid("Gate Threads|^collider$", (55.4, 27), .9):
            return self.wait_for("等待五钟大门解除")
        if not (self.get("SeenLastJudgeGateOpen") is True or
                self.state_near("Gate Bells|Gate Threads", (55.37, 28.22), 4)):
            return self.wait_for("等待末代裁决者大门开启证据")
        self.v["judgeClear"] = True
        return ""

    def checkpoint(self):
        """本房必须处理的内容。通关标志只能从原生只读观测取得。"""
        n = self.n
        if n == 19 and self.get("bone03_openedTrapdoor") is not True:
            require(self.get("bone03_openedTrapdoor") is False, "未读取骨洞上层活板门")
            return self.strike("开启骨洞上层活板门", d.VIA[n][0], "50:r 130:ra 330:-")
        if n == 26:
            return self.mechanism("dockLow", "深坞下层杆") or self.mechanism("dockHigh", "深坞高层悬台")
        if n == 27:
            return self.mechanism("rockTop", "击碎头顶爆石", optional=True)
        if n == 28 and self.get("Bone_East_04b_ExplodeWall") is not True:
            return self.mechanism("rockWest", "击碎西侧爆石")
        if n in (30, 82):
            field, title, pos = c.SHRINES[n]
            if self.get(field) is not True:
                return self.interact("绑定"+title, pos, "bind")
            if n == 30:
                return self.mechanism("dashGate", "疾风步回程门")
        if n == 33 and self.get("defeatedLace1") is not True and self.x < 77:
            cmd = self.mechanism("laceGate", "蕾丝前闸")
            if cmd:
                return cmd
        if n in (40, 42, 44):
            return self.tailor()
        if n == 53 and "S" in self.flags:
            return self.swim()
        if n == 71:
            return self.shell_fight()
        if n == 86 and self.x < 34 and self.y > 15 and self.get("spinnerDefeated") is not True:
            cmd = self.mechanism("widowEntry", "钟心镇钟庙入口杆", optional=True)
            if cmd:
                return cmd
        if n == 107:
            return self.judge()
        if n in g.BATTLES:
            key, title, pattern, _ = g.BATTLES[n]
            require(type(self.get(key)) is bool or n == 66 and caravan(self.hero),
                    "缺少"+title+"实际战斗标志")
            if not self.get(key) and not (n == 66 and caravan(self.hero)):
                return self.fight()
            if self.hero.foes(pattern, 14):
                return self.wait_for("战斗结算后仍有"+title+"目标")
        if n in (46, 47, 49):
            return self.gust()
        if n == 48 and self.y < 12:
            return self.mechanism("innChain", "歇脚处悬台", optional=True)
        if n == 54 and self.get("hitCrowCourtSwitch") is not True:
            return self.strike("开启鸦巢气球", (28.48, 62.55), "105:j 130:ua 580:-:land")
        if n in (56, 57, 59, 61, 65, 102, 105):
            names = {56: ("crowHigh", "鸦湖高路杆"), 57: ("crane", "东灰沼中层吊车杆"),
                     59: ("greyBridge", "西灰沼封板"),
                     61: ("greyDoor", "中途之家侧门"), 65: ("tower", "西塔下层回程杆"),
                     102: ("stairs", "蚀阶捷径杆"), 105: ("upper", "高层侧杆")}
            return self.mechanism(*names[n], optional=n == 61)
        if n == 72:
            return self.lift() or self.mechanism("shellLower", "壳木林横门")
        if n == 77:
            return self.plate("壳木林返程电梯", (39.8, 91.55), ("Hornet_cage_rect_lift", (37, 90)))
        if n == 86 and self.get("hasNeedolin") is not True:
            return self.talk("取得织忆弦针", (53.57, 8.55))
        if n in g.BELL:
            key, title = g.BELL[n]
            require(type(self.get(key)) is bool, "缺少"+title+"钟的状态")
            if not self.get(key):
                pos = d.VIA[n][-1]
                return self.strike("敲响"+title+"钟", pos,
                                   "52:l 110:la 260:-" if n == 58 else "52:r 110:ra 260:-")
            if n in (34, 58):
                x = 31.24 if n == 34 else 9.23
                if self.solid("bellshrine_gate_curved", (x, 5.8), .4):
                    return self.wait_for("钟杆已启用，等待门打开")
        if n == 87:
            return self.lift()
        if n == 89 and self.get("sharpened") is not True:
            require(self.get("nailUpgrades") == 0, "未读到磨针等级")
            return self.talk("领取第一次免费磨针", (25.81, 7.55))
        if n == 92 and self.solid("Terrain Collider|Shellwood_large_gates", (2, 12), .3):
            return self.wait_for("壳木林下层横门仍关闭，核对第 72 步")
        if n == 108:
            cmd = self.plate("大桥压力板", (110.6, 9.41))
            if cmd:
                return cmd
            if self.solid("Song Gate Entrance Right|^collider$", (116, 9), .5):
                return self.wait_for("等待大桥右闸实际打开", 18)
        return ""

    def gate(self):
        n = self.n
        verified(self.hero, n)
        if n <= 18:
            return super().gate()
        if n == 40:
            require(self.m.get("tailorAccepted"), "尚未证实裁缝任务已接")
        if n == 42:
            require((self.hero.spines or 0) >= 25 or self.v.get("exitFarm"), "数量不足且并未完成本轮采集")
        if n == 71:
            require(self.v.get("woodClear"), "东侧连战未解除")
        if n == 107:
            require(self.v.get("judgeClear"), "未确认裁决者终场安全")
        if n == 108:
            require(self.v.get("大桥压力板"), "未确认大桥踏板")
        if n not in (46, 49, 65, 84, 85, 89, 96, 97, 101, 108):
            return super().gate()
        gate = g.gate_for(self.hero, n)
        ss.check_exit(self.hero, gate)
        label = "前往"+gate["to"]
        point = d.EXIT[n]
        if n in (46, 49):
            require(not self.ground and "P" in self.flags and math.dist(gate["xy"], self.hero.position) <= 8,
                    "需先核对风道高度及开伞状态")
            self.once("气流过门", 4)
            return self.command(label, "560:lj:scene" if n == 46 else "450:j:scene", False)
        if n in (96, 97, 101) and not self.ground and abs(self.x-gate["xy"][0]) < 1.6:
            if 0 < gate["xy"][1]-self.y < 5 and "J" in self.flags:
                self.once("延续上跳", 3)
                return self.command(label, "310:j:scene", False)
        cmd = self.go("前往门前实测支撑", point, .55)
        if cmd:
            return cmd
        self.once("过门", 4)
        if n in (65, 85):
            require(1.5 < self.x-gate["xy"][0] <= 4, "下出口位置偏差")
            return self.command(label, "280:l:scene 620:-:scene", True)
        if n in (96, 97, 101):
            require(abs(self.x-gate["xy"][0]) < .85 and 0 < gate["xy"][1]-self.y < 6.6,
                    "上出口高度或对齐不正确")
            return self.command(label, "590:j:scene", True)
        return self.command(label, "420:l:scene" if n == 89 else "670:r:scene", True)

    def step(self):
        n = self.n
        if n <= 18:
            if n == 11 and self.y >= 10 and self.ground and not self.hero.locked and self.hero.hp > 3:
                points = d.VIA[n][1:]
                self.v.setdefault("骨洞纵井中间台", sum(self.y > p[1]+.8 for p in points))
                cmd = self.reach("骨洞纵井中间台", points)
                if cmd:
                    return cmd
            return super().step()
        if self.v.get("contact"):
            require(not any(CHOICE.search(t) for t in self.fsm
                            if re.search("talk|dialogue|conversation|seamstress|plinney|quest", t, re.I)),
                    "交互包含选项或交易，先核实原生界面")
            cmd = self.dialogue()
            if cmd:
                return cmd
        if self.hero.locked or any(f in self.flags for f in ("!", "B")):
            return self.wait_for("等候受击、剧情或缚丝结束", 32)
        if "S" in self.flags:
            return self.swim()
        if "D" in self.flags:
            return self.wait_for("等待冲刺结束", 4)
        cmd = self.recovery()
        if cmd:
            return cmd
        if "P" in self.flags and n not in (46, 47, 49):
            return self.glide()
        if n in (41, 42) and not self.m.get("tailorAccepted") and not (self.hero.spines or 0):
            require(self.get("CollectedCommonSpine") is True, "接单证据不足，需回到裁缝处核对")
        if n in (26, 27, 64) and not self.v.get("viaDone"):
            if n == 26:
                cmd = self.checkpoint()
                if cmd:
                    return cmd
            pts = {26: d.VIA[26][2:], 27: d.VIA[27], 64: d.VIA[64]}[n]
            cmd = self.reach("上层中间台面", pts)
            if cmd:
                return cmd
            self.v["viaDone"] = True
        if n in (102, 105, 106):
            if n in (102, 105):
                cmd = self.reach("蚀阶接近侧杆", d.VIA[n][:1]) or self.checkpoint()
                if cmd:
                    return cmd
            return self.reach("蚀阶分层攀升", d.VIA[n][2:] if n != 106 else d.VIA[n]) or self.gate()
        return self.checkpoint() or self.gate()


def plan(snapshot, memory):
    """仅生成一个不超过六秒的候选动作。暂停、意外换房和缺证据均安全中止。"""
    try:
        s, m = snapshot, memory
        require(isinstance(s, dict) and isinstance(m, dict), "需要快照和路线记忆")
        hero = ss._view(s, m, chapter=m.get("step", 1) >= 19, swimming_rooms=SWIMMING_ROOMS)
        n = locate(hero, m)
        flag_guard(hero, n, m)
        if m.get("scene") and hero.scene != m["scene"]:
            m.setdefault("crossed", []).append(m["step"])
        m.update(checkedStep=n, timer=hero.clock, frame=s["state"]["frame"],
                 fiveHourBudget=18000-hero.clock, actBudget=7800-hero.clock)
        m.pop("exitTo", None)
        m.pop("nextStep", None)
        if n == d.LAST+1:
            m.update(scene=hero.scene, step=n, phase="已抵达圣堡天平室",
                     allTransfersSeen=list(dict.fromkeys(m.get("crossed", []))) == list(range(1, d.LAST+1)))
            return "DONE"
        actor = Chapter(s, m, hero)
        result = actor.step()
        require(result.startswith(f"here={hero.scene} check="), "缺少房间或站位守卫")
        require(0 < sum(int(w.split(":")[0]) for w in result.split() if ":" in w) <= 6000,
                "动作超出六秒保护窗口")
        if ":scene" in result:
            require(m["phase"] == "前往"+g.ROUTE[n]["to"], "意外的过门候选")
            result = actor.guard_crossing(result)
            nxt = 41 if n == 42 and (hero.spines or 0) < 25 else n+1
            m.update(exitTo=g.ROUTE[n]["to"], nextStep=nxt)
        return result
    except c.Stop as exc:
        return "STOP " + str(exc)
    except ImportError:
        return "STOP 缺少 Atlas/Pilot 模块"
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        return "STOP 快照、地形或决策记忆格式错误"


def report():
    for n in range(1, d.LAST+1):
        row = g.ROUTE[n]
        review = REVIEW.get(n)
        detail = "无已算地形"
        if review:
            total = len(review["legs"])
            detail = f"{total-len(review['blocked'])}/{total}  {review['passage']}"
        checks = ", ".join(d.FLAGS.get(n, ()))
        action = d.OBJECTIVES.get(n, row["text"])
        yield f"{n:03} {row['scene']} → {row['exit']} → {row['to']}  {detail}  {action}  {checks}".rstrip()


def cli():
    parser = argparse.ArgumentParser(description="只列离线第一幕逐房动作、进度和几何候选")
    parser.add_argument("--step", type=int, choices=range(1, d.LAST+1), metavar="1..108")
    parser.add_argument("--blocked", action="store_true", help="只显示未连通的地形段")
    args = parser.parse_args()
    for n, line in enumerate(report(), 1):
        if args.step and n != args.step:
            continue
        row = REVIEW.get(n)
        if args.blocked and row and not row["blocked"] and row["passage"] == "clear":
            continue
        print(line)
        if not row or not (args.step or args.blocked):
            continue
        for i, leg in enumerate(row["legs"], 1):
            if args.blocked and i not in row["blocked"]:
                continue
            extra = "，末端 " + str(leg["last"]) if i in row["blocked"] else ""
            print(f"  {i}  {leg['a']} → {leg['b']}  {leg['status']}{extra}")
            for jump in leg.get("jumps", ()):
                print(f"     {jump['kind']}  {jump['start']} → {jump['end']}  起跳 {jump['ticks'] * 20} ms")
            if (n, i) == (105, 6):
                print("     另有独立的空冲接蹬墙复核。看 steel_chapter_replay.json 的 wallSample。")


if __name__ == "__main__":
    cli()
