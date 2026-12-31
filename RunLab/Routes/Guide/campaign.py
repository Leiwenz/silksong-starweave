"""五钟新档的离线单步决策。无会话、控制器、存档、时钟或输入设备依赖。

plan(snapshot, memory) 每次只产出一段 Pad 输入文本，或 STOP 原因 / DONE。
唯一允许变化的参数是调用方独占的 memory。每次执行后须提供新快照。
"""
from __future__ import annotations

import math
import re

if __package__:
    from . import guide as g
else:
    import guide as g


EXTRA = (
    "enteredTutorialFirstTime", "completedTutorial", "encounteredMossMother",
    "greatBoneGateOpened", "bone01shortcutPlat", "bone03_openedTrapdoor",
    "encounteredBellBeast", "mosstown01_shortcut", "Bone_East_04b_ExplodeWall",
    "openedDocksBackEntrance", "openedSongGateDocks", "encounteredLace1",
    "encounteredSongGolem", "boneEast07_openedMidRoof", "openedTallGeyser",
    "openedGeyserShaft", "encounteredSplinterQueen", "encounteredLastJudge",
    "encounteredCogworkDancers", "encounteredTrobbio", "encounteredLaceTower",
    "encounteredSilk",
)
READ = "read=" + ",".join(g.FIELDS + EXTRA)
# status 生成的 status.json 保存当时的 remaining。采集词必须以它收尾。
OBSERVE = "room near map bag switches scan " + READ + " status"
MIN_HP = 3
SKILLS = {"dash": "hasDash", "double": "hasDoubleJump", "wall": "hasWalljump"}
SHRINES = {15: ("spear", "丝之矛", (86.94, 52.55)), 30: ("hasDash", "疾风步", (100.03, 13.55)),
           82: ("hasWalljump", "蛛攀术", (40.59, 79.55)), 143: ("hasHarpoonDash", "飞针索", (26.35, 13.57))}
# 这里存进场的站脚点，敌人坐标从本轮 foes 中取。部分敌人在场外或地下预加载。
ARENAS = {6: (63, 17.55), 17: (75, 3.55), 33: (88, 7.55), 46: (82, 2.55),
          54: (23, 30.55), 62: (21, 11.55), 66: (63, 4.55), 79: (88, 8.55),
          86: (52, 8.55), 107: (23, 24.55), 124: (49, 4.58), 128: (45, 9.55),
          136: (55, 14.55), 174: (42, 4.55), 180: (55, 100.55)}
TOP = {10: (47, 40.55), 12: (30.5, 27.26), 14: (30, 25.55), 27: (210, 37.98)}
# 用已知一侧的地面做最后一次起跳/跨越，避免把门背后的地面识别成接近点。
SIDES = {18: (29.6, 4.55), 28: (46.3, 45.55), 30: (4.55, 7.55), 34: (29.6, 4.55),
         58: (11.3, 4.55), 107: (54.4, 24.55), 109: (61.75, 64.28)}
BOT = {15: (17.65, 33.55), 22: (15.25, 4.55)}
WAIT_SCENES = {"Cinematic_Ending_A", "End_Credits", "End_Credits_Scroll", "Memory_Silk_Heart_BellBeast"}
RESUME = re.compile(r"/NewPauseMenuScreen/Container/Controls/(ContinueButton|OptionsButton)\s*$")
UNSAFE_UI = re.compile(r"(?:SaveSlot|DeleteSave|ProfileSelect|QuitGame|InventoryScreen|OptionsScreen|MainMenu|TitleMenu|ShopMenu|MenuScreen|SettingsMenu|\bMAIN_MENU\b)", re.I)


def navigate(*args, **kwargs):
    """延迟导入，便于在无 Pilot 的公开副本做纯数据回放。"""
    from navigator import navigate as run
    return run(*args, **kwargs)


class Stop(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def number(value):
    return f"{value:.3f}".rstrip("0").rstrip(".")


def count(m, key, limit, reason):
    m[key] = m.get(key, 0) + 1
    require(m[key] <= limit, reason)
    return m[key]


def bounded_wait(m, scene, limit, why, ms=480):
    if m.get("waiting") != scene:
        m.update(waiting=scene, waits=0)
    count(m, "waits", limit, why)
    return f"here={scene} {ms}:-"


def _prepare(s, m):
    require(isinstance(m, dict) and isinstance(s, dict), "快照和决策记忆必须为字典")
    state = s.get("state") or {}
    require(isinstance(state, dict), "缺少控制器状态")
    scene = state.get("scene")
    require(isinstance(scene, str) and re.fullmatch(r"[A-Za-z0-9_]+", scene), "没有有效的当前房间")
    require(state.get("connected") is not False, "控制器已断开")
    require(not (state.get("remaining") or state.get("current")), "上一段动作未结束")
    if scene == "End_Game_Completion":
        m.update(phase="原生结算", scene=scene)
        return "DONE"
    if scene in WAIT_SCENES:
        trace = str(state.get("state") or "")
        require("/pause" not in trace and not UNSAFE_UI.search(trace), "剧情场景正处于暂停或菜单")
        m["phase"] = "等待剧情或片尾自然结束"
        return bounded_wait(m, scene, 420, "剧情或片尾超时", 1800)
    require(scene in g.VISITS, "当前场景不在五钟主线，不操作菜单或其他场景")
    for key in ("room", "progress", "bag", "near", "map", "switches"):
        require(isinstance(s.get(key, {}), dict), f"{key} 格式无效")
    room, near = s.get("room", {}), s.get("near", {})
    require(room.get("scene") == scene, "state 与 room 房间不一致，请重新观测")
    for key, field in (("near", "scene"), ("map", "room"), ("switches", "scene")):
        require(s.get(key, {}).get(field, scene) == scene, f"{key} 属于其他房间，请重新观测")
    text = str(state.get("state") or room.get("state") or "")
    paused = "/pause" in text or "PAUSED" in text
    resume = paused and state.get("autoPaused") is True and RESUME.search(text)
    require(not paused or resume, "手动暂停或未知暂停菜单")
    require(not UNSAFE_UI.search(text) or resume, "当前界面不是关卡，禁止操作菜单")
    flags = str(state.get("flags", ""))
    require("H" not in flags and not re.search(r"\b(?:dead|hazard)\b", text)
            and not {"dead", "hazardDeath", "hazardRespawning"}.intersection(room.get("enabledStates") or ()),
            "角色死亡或正在危险复位")
    if re.search(r"\b(?:trans|ENTERING_LEVEL|EXITING_LEVEL|LOADING)\b", text) or "transitioning" in (room.get("enabledStates") or ()):
        m["phase"] = "等待换房"
        return bounded_wait(m, scene, 30, "转场未结束")
    require(re.match(re.escape(scene) + r"\s+PLAYING(?:/pause)?(?:\s|$)", text), "当前不在可操作关卡")
    require("S" not in flags and " swim" not in text, "进入水域，陆地路线暂停")
    pos = g.xy(state.get("xy"))
    require(pos and all(abs(v) < 10000 for v in pos), "缺少有效的角色坐标")
    for old in (g.xy(near.get("here")), g.xy(room.get("state"))):
        require(not old or math.dist(pos, old) <= 2, "房间或附近快照已过期")
    observed = g.Snapshot(dict(room, state=text, xy=pos), s.get("progress"), s.get("bag"))
    require(not observed.issues, "请同步重读快照 " + "，".join(observed.issues))
    require(observed.get("blackThreadWorld") is not True, "已进入第三幕，超出五钟首通范围")
    require(observed.hp is not None and observed.hp >= MIN_HP, "生命低于三格或未知，钢魂停手")
    require(not observed.dead, "角色已死亡")
    for k in EXTRA:
        value = s.get("progress", {}).get(k)
        if type(value) is bool:
            observed.values[k] = value
    if observed.get("spear") is None and observed.get("hasSilkSpecial") is True:
        # 仅限这条新档固定顺序，背包显式 false 优先。
        observed.values["spear"] = True
    m.pop("waiting", None)
    return Campaign(s, m, observed)


class Campaign:
    def __init__(self, s, m, snap):
        self.s, self.m, self.hero = s, m, snap
        self.get = snap.get
        self.scene, self.x, self.y = snap.scene, *snap.position
        self.near = s.get("near", {})
        self.prompt = self.near.get("prompt") is True
        self.flags = str(s["state"].get("flags", ""))
        self.ground = "G" in self.flags if "flags" in s["state"] else "onGround" in snap.flags
        self.skills = [name for name, field in SKILLS.items() if self.get(field) is True]
        self.fsm = (str(s.get("fsms") or "") + "\n" + "\n".join(self.near.get("active") or [])).splitlines()
        self.maprows = (s.get("map") or {}).get("rows") or []
        self.floors = g.ROOMS[self.scene]["floors"]
        self.n = self.locate()
        if m.get("scene") != self.scene or m.get("step") != self.n:
            m.update(previous=m.get("scene"), scene=self.scene, step=self.n, nav={}, visit={})
        self.v = m.setdefault("visit", {})
        count(self.v, "rounds", 480, "本房决策轮次已达上限")
        sig = [round(self.x*2), round(self.y*2), snap.hp, snap.silk, self.prompt, self.flags,
               [[a["name"], a["hp"]] for a in snap.foes(radius=22)[:6]], snap.spines,
               [k for k, v in snap.values.items() if v is True]]
        if self.v.get("sig") != sig:
            self.v.update(sig=sig, repeats=0)
        count(self.v, "repeats", 24, "位置、状态和目标持续无变化，停止重复输入")

    def locate(self):
        cursor = self.m.get("step")
        require(cursor is None or type(cursor) is int and 0 <= cursor <= g.COUNT, "路线编号不合法")
        old = self.m.get("scene")
        # 同房重读不让跳跃、收集或电梯移动误判为第二次经过。
        if old == self.scene and cursor in g.VISITS[self.scene]:
            n = cursor
        elif old and cursor and cursor < g.COUNT and g.ROUTE[cursor+1]["scene"] == self.scene:
            n = cursor + 1
        else:
            n, _, _ = g.identify(self.hero, cursor, previous=old)
        require(n is not None, "同房多条路线，请提供近期 m['step']")
        if n == 43 and self.get("hasBrolly") is not True and (self.hero.spines or 0) < 25:
            n = 41
        n, _ = g.skip(n, self.hero)
        if n == 88:  # 磨针师是可选支线，不在自动线内操作强化菜单。
            n = 90
        return n

    def command(self, phase, keys, ground=None):
        self.m["phase"] = phase
        self.m["nav"] = {}
        guard = self.ground if ground is None else ground
        require(not guard or self.ground, "此动作必须站稳后才能执行")
        box = (self.x-.55, self.x+.55, self.y-.65, self.y+.65, self.hero.hp, int(guard))
        return f"here={self.scene} check={','.join(map(number, box))} {keys}"

    def wait(self, reason, ms=360):
        return self.command(reason, f"{ms}:-", False)

    def go(self, phase, point, tolerance=.8):
        """返回导航命令或空串。只有实测站稳且在容差内才允许紧随的互动。"""
        self.m.update(phase=phase, target=list(point))
        if self.ground and math.dist(self.hero.position, point) <= tolerance:
            return ""
        identity = [self.n, *point, tolerance]
        if self.v.get("goal") != identity:
            self.m["nav"] = {}
            self.v["goal"] = identity
        value = navigate(self.s, self.m.setdefault("nav", {}), *point, skills=self.skills,
                         tolerance=tolerance, min_hp=MIN_HP)
        require(isinstance(value, str) and value.strip(), "导航返回为空")
        if value == "DONE":
            return self.wait("导航宣告到达，等待站稳复核", 160)
        if value.startswith("STOP "):
            raise Stop(f"第 {self.n} 步 {phase}，{value[5:]}")
        if not value.startswith("here="):
            value = self.command(phase, value)
        require(value.startswith(f"here={self.scene} check="), "导航返回的房间或守卫不正确")
        return value

    def once(self, tag, limit=4):
        return count(self.v, "try_"+tag, limit, f"第 {self.n} 步{tag}未得到确认，请核对现场")

    def marker(self, pattern, around, radius=5):
        """只匹配当前位置附近指定的实体。关卡全局可同名的对象很多。"""
        for line in self.fsm:
            where = g.xy(line)
            if where and math.dist(where, around) <= radius and re.search(pattern, line, re.I):
                return line
        return ""

    def solid(self, pattern, around, radius=3):
        for row in self.maprows:
            if row.get("trigger") or not re.search(pattern, str(row.get("name")), re.I):
                continue
            b = row.get("bounds")
            if isinstance(b, list) and len(b) == 4:
                x, y = around
                if b[0]-radius <= x <= b[2]+radius and b[1]-radius <= y <= b[3]+radius:
                    return True
        return False

    def reach(self, phase, points):
        """有顺序的站脚点只在观测证实到达后推进。"""
        index = self.v.get(phase, 0)
        for i in range(index, len(points)):
            cmd = self.go(phase, points[i], 1.18)
            if cmd:
                return cmd
            self.v[phase] = i + 1
        return ""

    def strike(self, label, point, keys="52:r 110:ra 260:-"):
        cmd = self.go("靠近"+label, point, .65)
        if cmd:
            return cmd
        self.once(label, 4)
        return self.command(label, keys, True)

    def interact(self, label, point, mode="talk"):
        cmd = self.go("靠近"+label, point, .92)
        if cmd:
            return cmd
        if not self.prompt:
            # 丝心、丝技、织者像有独立提示，部分不走 InteractManager。
            special = self.marker(r"weaver|shrine|silk heart|ability|bind|inspect|interact|prompt", point, 3.5)
            if mode not in ("bind", "heart", "song", "finish") or not special:
                self.once("等待"+label+"提示", 5)
                return self.wait("等待"+label+"提示")
        k = self.once(label, 5)
        self.v["contact"] = label
        if mode in ("bind", "heart"):
            keys = "1250:b 220:-" if k % 2 else "150:u:lock 350:-"
        elif mode == "song":
            require(self.get("hasNeedolin") is True, "尚未取得织忆弦针")
            keys = "2900:n 200:-"
        elif mode == "finish":
            keys = "1650:b 320:-"
        else:
            keys = "140:u:lock 360:-"
        return self.command(label, keys, True)

    def side_switch(self, label, point, aim, keys, block=None):
        """非任务开关。首击后按开关状态/碰撞体决定是否补击，不写完成标记。"""
        seen = self.marker(r"lever|chain plat|breakable|explode[_ ]wall|vine platform", aim, 2.4)
        if seen and re.search(r"\|\s*(?:activated|on|open(?:ed)?|done|broken|deactivated|inactive)\s*$", seen, re.I):
            return ""
        if self.v.get("try_"+label):
            if not block or not self.solid(*block):
                return ""
        return self.strike(label, point, keys)

    def early(self):
        """按行号处理首钟至火流的特殊地形。普通路段让 navigator 自行择路。"""
        n = self.n
        if n == 6 and self.get("defeatedMossMother") is not True and self.y < 16 and self.x > 89:
            return self.reach("爬上教堂", [(110, 10.58), (100.5, 15.55), (93.3, 17.55)])
        if n == 8 and self.get("greatBoneGateOpened") is not True:
            if not self.v.get("绕过骨门"):
                # 容许中途续跑，不从高层闸口折返。
                if self.x > 84:
                    return ""
                path = [(27, 8.55), (36.5, 15.55), (39, 19.55), (28, 22.55),
                        (14.5, 26.55), (9, 30.55), (18, 33.53), (44, 37.55),
                        (58, 37.07), (62.3, 30.42), (64, 23.55), (77, 25.55)]
                if self.y > 13:
                    self.v["绕过骨门"] = min(range(len(path)), key=lambda i: math.dist(self.hero.position, path[i]))
            else:
                path = self.v["bonePath"]
            self.v["bonePath"] = path
            cmd = self.reach("绕过骨门", path)
            if cmd:
                return cmd
            if self.x < 85 and self.solid("Crumble Gate", (83.5, 26), 1):
                if self.hero.foes(radius=15):
                    return self.command("清理骨门试炼", "800:!:hit")
                return self.strike("骨门试炼挡板", (81, 25.55), "70:r 440:*r:hit")
        if n == 10 and self.x < 87 and self.y < 27 and not self.v.get("上过链台"):
            cmd = self.reach("链台东侧", [(62, 12.55), (76, 15.55), (87.5, 25.57)])
            if cmd:
                return cmd
        if n == 10 and self.y >= 23:
            self.v["上过链台"] = True
            if self.x > 68 and self.solid(r"Collider Idle|Chain Plat", (66.8, 27), 1):
                return self.side_switch("砍断吊链", (72.4, 31.55), (66.8, 29.6), "75:l 350:*l:hit")
        if n == 12 and self.x > 139 and self.y < 19 and self.get("bone01shortcutPlat") is not True:
            return self.side_switch("放下骨洞悬台", (159.3, 5.55), (157.73, 4.98), "65:l 140:la 320:-")
        if n == 12 and self.x < 32 and self.y >= 19 and self.solid("Bone Gate", (25, 23), 1):
            if self.x < 25:
                return self.side_switch("骨洞上层杆", (21.8, 22.55), (20.42, 25.66), "100:j 135:ua 480:-:land")
        if n == 15 and self.y < 39 and self.x < 41 and self.solid("Vine Platform", (40, 39.3), 1):
            if self.marker(r"vine platform|cut vine", (40, 39), 3):
                return self.side_switch("砍落藤台", (40, 33.55), (40, 39), "175:j 140:ua 560:-:land")
        if n == 26 and self.y < 64 and self.get("hasDash") is not True:
            if self.x > 32 and self.y < 29 and self.marker("lever", (42, 24.8), 2):
                cmd = self.side_switch("深坞下层杆", (40.4, 24.55), (42.02, 24.81), "55:r 110:ra 370:-")
                if cmd:
                    return cmd
            return self.side_switch("深坞高层悬台", (6.94, 55.57), (5.41, 55.8), "55:l 110:la 380:-")
        if n == 27 and self.solid("explode_wall", (210, 41.5), 1):
            return self.side_switch("破开上方爆石", TOP[27], (210, 41.5), "100:j 140:ua 620:-:land",
                                    ("explode_wall", (210, 41.5), 1))
        if n == 28 and self.get("Bone_East_04b_ExplodeWall") is not True:
            if self.solid("explode_wall", (43, 46), 1) or self.get("Bone_East_04b_ExplodeWall") is False:
                return self.side_switch("破开西侧爆石", (46.75, 45.55), (43, 46), "45:l 160:la 320:-",
                                        ("explode_wall", (43, 46), 1))
        if n == 30 and self.get("hasDash") is True and self.x > 3.8:
            return self.side_switch("疾风步回程杆", (6.54, 7.55), (6.54, 13.16), "210:j 155:ua 620:-:land",
                                    (r"Collider|Gate", (3.3, 8.88), .4))
        if n == 33 and self.x < 77 and self.get("defeatedLace1") is not True:
            return self.side_switch("蕾丝前闸杆", (72.91, 7.55), (72.91, 17.07), "315:j 150:ua 650:-:land",
                                    (r"Collider|Gate", (77.3, 8.88), .4))
        return ""

    def fight(self):
        n = self.n
        key, title, pattern, _ = g.BATTLES[n]
        targets = [f for f in self.hero.foes(pattern, 25) if f["xy"][1] >= 0]
        if n == 17 and self.get("encounteredBellBeast") is not True and not self.v.get("seal"):
            # 未破封印时可能提前加载地下碰撞体。
            targets = [f for f in targets if f["xy"][1] >= 2 and f["distance"] < 15]
        if targets:
            self.v["fighting"] = True
            return self.command("战斗 "+title, "850:!:hit")
        if self.get(key) is True:
            return ""
        if n == 66 and self.get("CaravanTroupeLocation") in (1, "Greymoor"):
            return ""
        if n == 174 and self.get("HasMelodyConductor") is True:
            return ""
        if n == 17 and not self.v.get("fighting") and self.get("encounteredBellBeast") is not True:
            require(self.get("spear") is True, "钟兽封印需要先在第 15 步绑定丝之矛")
            cmd = self.go("靠近钟兽封印", ARENAS[n])
            if cmd:
                return cmd
            require((self.hero.silk or 0) >= 4, "破封印的丝不足，尚未确认可安全补丝")
            self.once("钟兽封印", 3)
            self.v["seal"] = True
            return self.command("朝钟兽封印使用丝之矛", "70:r 115:rf 700:-:hit", True)
        if n == 136 and self.x > 102 and self.y > 20 and not self.v.get("fighting"):
            cmd = self.side_switch("舞台入口杆", (102.6, 29.55), (104, 22.31), "65:r 110:ra 360:-")
            if cmd:
                return cmd
        if self.v.get("fighting"):
            if self.hero.foes(radius=10):
                return self.command("战斗 "+title, "680:!:hit")
            self.once("等待"+title+"下一阶段", 35)
            return self.wait("等待"+title+"下一阶段或击败标志", 560)
        cmd = self.go("进入"+title+"场地", ARENAS[n], 1.35)
        if cmd:
            return cmd
        if n in (86, 136, 180) and self.prompt:
            return self.interact("触发"+title, ARENAS[n])
        if self.hero.foes(radius=12):
            return self.command("战斗 "+title, "720:!:hit")
        self.once("等待"+title+"进场", 12)
        return self.wait("等待"+title+"进场", 480)

    def dialogue(self):
        # 仅推进已由本次关卡互动打开的台词。选择框、交易、背包都不作确认。
        if not self.v.get("contact"):
            return ""
        state = [line for line in self.fsm if re.search(r"dialogue|conversation|text ?box|talk", line, re.I)]
        if any(re.search(r"\|(?:choose|choice|yes ?no|payment|buy|select|shop)", line, re.I) for line in state):
            raise Stop("对话出现选择或交易，需要核对文本")
        if any(re.search(r"\|(?:wait (?:for )?(?:input|press|continue)|more|next page|wait next|continue)\s*$", line, re.I)
               for line in state):
            self.v["dialogue"] = True
            self.once("剧情台词", 36)
            return self.command("继续当前关卡台词", "85:j 310:-", False)
        return ""

    def objectives(self):
        n = self.n
        if n in SHRINES:
            key, label, point = SHRINES[n]
            if self.get(key) is not True:
                return self.interact("绑定"+label, point, "bind")
        if n == 17 and self.get("silkRegenMax") == 0:
            return self.interact("收取第一颗丝心", (86.12, 3.55), "heart")
        if n == 40 and self.get("hasBrolly") is not True:
            if not self.v.get("dialogue") and (self.hero.spines or 0) == 0:
                return self.interact("接取刺芯任务", (27.63, 7.55))
        if n == 42 and self.get("hasBrolly") is not True and (self.hero.spines or 0) < 25:
            cmd = self.farm()
            if cmd:
                return cmd
        if n == 44 and self.get("hasBrolly") is not True:
            return self.interact("交付刺芯领取漂浮斗篷", (27.63, 7.55))
        if n == 54 and self.get("hitCrowCourtSwitch") is not True:
            return self.strike("释放鸦巢气球", (28.48, 62.55), "105:j 130:ua 580:-:land")
        if n == 86 and self.get("hasNeedolin") is not True:
            return self.interact("学会织忆弦针", (53.57, 8.55))
        if n in g.BELL or n == 121:
            key, label = g.BELL.get(n, ("bellShrineEnclave", "圣歌盟地"))
            if self.get(key) is not True:
                point = (51.12, 8.55) if n == 86 else (26.92, 4.55) if n == 121 else (18.86, 4.55)
                return self.strike("敲响"+label+"钟", point)
        if n == 143 and self.hero.foes("Understore Heavy|Understore Poker", 15):
            return self.command("清理熔炉连战", "800:!:hit")
        if n == 149 and self.get("cylinder") is not True:
            # 必须看到背包、交付标记或明确的领取完成状态。
            done = self.marker(r"Librarian Melody Cylinder.*\|(?:collected|finished|taken|done)$", (14.18, 3.87), 4)
            if not done:
                return self.interact("领取管理员圣筒", (14.18, 3.55))
        if n in g.SONGS and self.get(g.SONGS[n][0]) is not True:
            return self.song()
        if n == 179:
            for key, label in g.SONGS.values():
                require(self.get(key) is True, "升降机缺少"+label+"旋律")
            require(self.get("hasNeedolin") is True, "升降机需要织忆弦针")
            if self.get("UnlockedMelodyLift") is not True:
                return self.interact("演奏三重旋律", (39.95, 4.58), "song")
            return self.interact("乘坐剧情升降机", (39.95, 4.58))
        if n == 184:
            return self.finish()
        return ""

    def farm(self):
        if not self.v.get("farming"):
            cmd = self.go("到刺浮虫下方", (62.7, 17.55), 1.6)
            if cmd:
                return cmd
            self.v.update(farming=True, previousSpines=self.hero.spines or 0)
        if self.hero.foes("Spine Floater", 22):
            current = self.hero.spines or 0
            if self.v.get("previousSpines") != current:
                self.v.update(previousSpines=current, farmTurns=0)
            count(self.v, "farmTurns", 20, "未观察到刺芯增加，请确认任务和物品名")
            return self.command("击落刺浮虫的刺", "580:!hold:hit")
        if not self.v.get("exitFarm"):
            count(self.m, "farmTrips", 12, "收集刺芯的往返次数过多")
            self.v["exitFarm"] = True
        return ""

    def song(self):
        if self.n == 160:
            # HitSequence 并不提供四柱旋转量。只有可读的完成状态才能直接演奏。
            solved = [line for line in self.fsm if re.search(r"architect|puzzle|pillar", line, re.I)
                      and re.search(r"\|(?:solved|complete|completed|melody ready)$", line, re.I)]
            if not solved:
                raise Stop("第 160 步建筑师拼柱缺少四柱当前位置，不能按初始次数盲敲")
            where = g.xy(solved[0])
            require(where, "未读到建筑师旋律互动位置")
            return self.interact("学习建筑师旋律", where, "song")
        point = (29.49, 6.55) if self.n == 151 else (12.17, 6.12)
        actor = "Cardinius|Librarian" if self.n == 151 else "Last Conductor"
        for line in self.fsm:
            if re.search(actor, line, re.I) and re.search(r"talk|npc|conversation", line, re.I):
                pos = g.xy(line)
                if pos:
                    point = self.nearest(pos)
                    break
        sing = self.marker("needolin|melody ready|play song|play music", point, 6)
        if self.n == 151 and self.get("GivenLibrarianRelic") is not True:
            return self.interact("交付管理员圣筒", point)
        return self.interact("学习"+g.SONGS[self.n][1]+"旋律", point, "song" if sing else "talk")

    def finish(self):
        require(self.hero.crest and self.hero.crest.casefold() != "cursed", "诅咒纹章或当前纹章未知，停止选择结局")
        if self.hero.foes("Silk Boss", 25):
            self.v["mother"] = True
            return self.command("战斗 苍白之母", "820:!:hit")
        if self.v.get("mother") and self.prompt:
            return self.interact("选择缚丝结局", (self.x, self.y), "finish")
        point = (42.15, 133.55)
        if self.v.get("mother"):
            cmd = self.go("等待苍白之母终结提示", point, 1.1)
            return cmd or self.wait("等待缚丝提示")
        return self.interact("挑战苍白之母", point)

    def nearest(self, point, test=None):
        """以站立坐标而非地砖顶面选择靠近点。"""
        x, y = point
        options = [(max(l, min(x, r)), h) for l, r, h in self.floors if not test or test(l, r, h)]
        require(options, "没有可核实的接近平台")
        return min(options, key=lambda q: math.dist(q, point))

    def wind(self):
        if self.n not in (46, 47, 49) or self.get("hasBrolly") is not True:
            return ""
        if self.n == 49:
            if self.y < 10 and self.get("openedGeyserShaft") is not True:
                cmd = self.side_switch("风井底杆", (14, 3.58), (12.42, 2.95), "55:l 110:la 320:-")
                if cmd:
                    return cmd
            if 77 < self.y < 84 and self.get("openedTallGeyser") is not True:
                cmd = self.side_switch("风井中杆", (20.4, 81.55), (18.84, 81.01), "55:l 110:la 340:-")
                if cmd:
                    return cmd
        # 只在已观察到上升气流、垂直速度或开伞标志时保持跳键。
        wind = self.marker(r"geyser|updraught|updraft|wind column|wind current", (self.x, self.y), 6)
        vel = g.xy(self.s["state"].get("velocity")) or [0, 0]
        if not self.ground and (wind or "P" in self.flags and vel[1] > .5):
            if self.n == 46 and self.y > 39:
                return self.command("乘气流左出", "480:lj:scene")
            if self.n == 47 and self.y > 181:
                return self.command("乘气流右出", "480:rj:scene")
            if self.solid("explode_wall", (self.x, self.y+3), 1.5):
                return self.command("空中破开爆石", "140:jua 270:j:hit")
            return self.command("借上升气流开伞", "720:j:scene")
        if self.ground and wind:
            return self.command("入风井开伞", "340:j 95:- 550:j:scene")
        return ""

    def gate(self):
        gate = g.gate_for(self.hero, self.n)
        require(gate, "剧情转场尚无可核对目标")
        name, status = gate["name"], gate["status"]
        x, y = gate["xy"]
        label = "前往"+gate["to"]
        require(status not in ("mismatch", "ambiguous", "unknown"), "目标门的房间或入口未确认")
        if status in ("closed", "absent"):
            self.once("等待目标门启用", 6)
            return self.wait("等待目标门启用")
        if gate.get("door"):
            point = self.nearest((x, y+.7))
            require(math.dist(point, (x, y)) < 3, "门前站位未确认")
            cmd = self.go(label, point, .76)
            if cmd:
                return cmd
            self.once("进门", 6)
            if not self.prompt:
                return self.wait("等待进门提示")
            return self.command(label, "170:u:scene 520:-:scene", True)
        if name.startswith("top"):
            point = TOP.get(self.n) or self.nearest((x, y-4.8), lambda l, r, h: h < y-1)
            if not self.ground and abs(self.x-x) < 1.8 and y-6.8 < self.y <= y+1:
                return self.command("继续向上过门", "320:j:scene", False)
            cmd = self.go("对准上出口", point, .64)
            if cmd:
                return cmd
            self.once("上出口", 4)
            delta = x - self.x
            require(abs(delta) <= 3.4, "上出口缺少可靠起跳台")
            if y - self.y > 7.4:
                require(self.get("hasWalljump") is True and abs(delta) < 2.3, "上出口需要额外风道或动态台面")
                # 面向出口竖井的侧壁，后续依据实际攀附标志做决定。
                side = "l" if self.x < x else "r"
                return self.command("攀上出口侧壁", f"385:{side}j:wall", True)
            side = ("r" if delta > 0 else "l") if abs(delta) > .6 else ""
            keys = f"120:{side}j:scene 460:j:scene" if side else "590:j:scene"
            return self.command(label, keys, True)
        if name.startswith("bot"):
            point = BOT.get(self.n) or self.nearest((x, y+4.2), lambda l, r, h: h > y+1)
            if self.n == 22:
                # 入口下方有低矮通道，静态台面列表可能被斜顶遮去。
                if self.x < 15 and self.y > 6:
                    cmd = self.go("落到骨洞下层", point, 1)
                    if cmd:
                        return cmd
                if self.y <= 7 and self.x < 28.8:
                    self.once("骨洞低廊", 8)
                    return self.command("沿底层向右靠近落口", "520:@29,3,av:hit")
                point = (29.4, 3.55)
            if not self.ground and abs(self.x-x) <= 2.2 and y-1 <= self.y < y+10:
                return self.command(label, "500:-:scene", False)
            cmd = self.go("靠近下出口", point, .65)
            if cmd:
                return cmd
            self.once("下出口", 4)
            dx = x-self.x
            require(abs(dx) < 5, "下出口不在可确认的落点范围")
            if abs(dx) < 1.35:
                drop = any(row.get("oneway") and (b := row.get("bounds")) and len(b) == 4
                           and b[0] <= self.x <= b[2] and abs(b[3]+1.55-self.y) < 1 for row in self.maprows)
                require(drop, "下出口仍有实心台面，需确认活板门或剧情机关")
                return self.command(label, "85:d 130:dj 540:-:scene", True)
            side = "r" if dx > 0 else "l"
            ms = round(abs(dx)*96)
            return self.command(label, f"{ms}:{side}:scene 580:-:scene", True)
        require(name.startswith(("left", "right")), "未知出口方向")
        side = "r" if name.startswith("right") else "l"
        direction = 1 if side == "r" else -1
        point = SIDES.get(self.n) or gate.get("approach")
        if not point or math.dist(point, (x, y)) > 7:
            point = self.nearest((x-direction*1.6, y-.7),
                                 lambda l, r, h: l < x if side == "r" else r > x)
        if abs(self.y-y) > 5 or (x-self.x)*direction > (x-point[0])*direction+.9:
            cmd = self.go(label, point, .92)
            if cmd:
                return cmd
        else:
            # 接近点可能刚好位于门框另一边。已经超过接近点时直接穿门，不退回。
            box = gate.get("box")
            inside = box[1]-.2 <= self.y <= box[3]+.2 if box else abs(self.y-y) < 3
            if not inside and abs(self.y-point[1]) > 1.4:
                cmd = self.go(label, point, .92)
                if cmd:
                    return cmd
        self.once("穿过横向出口", 5)
        require(abs(self.x-x) < 8 and abs(self.y-y) < 6.5, "横向出口缺少近侧平台")
        jump = "j" if self.y < y-3.7 and self.ground else ""
        return self.command(label, f"{min(740, max(330, round(abs(self.x-x)*108+120)))}:{side}{jump}:scene")

    def step(self):
        n = self.n
        cmd = self.dialogue()
        if cmd:
            return cmd
        if self.hero.locked or "!" in self.flags or "B" in self.flags:
            return self.wait("等待剧情、受击或缚丝结束", 650)
        need = g.requirements(self.hero, n)
        if need:
            raise Stop(need[0]["text"])
        if n in (106, 107) and self.get("defeatedLastJudge") is not True:
            for key, label in g.BELL.values():
                require(self.get(key) is True, "五钟未齐，尚未确认"+label+"钟")
        if n <= 34:
            cmd = self.early()
            if cmd:
                return cmd
        if n in g.BATTLES:
            cmd = self.fight()
            if cmd:
                return cmd
        return self.objectives() or self.wind() or self.gate()


def plan(s, m):
    """给定调用方准备的快照和本轮记忆，只返回文本。不扫描目录或运行 Pad。"""
    try:
        actor = _prepare(s, m)
        return actor if isinstance(actor, str) else actor.step()
    except Stop as exc:
        return "STOP " + str(exc)
    except ImportError:
        return "STOP 缺少 Atlas/Pilot 的 navigator 或依赖"
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, OverflowError, ZeroDivisionError):
        return "STOP 快照或决策记忆格式无效，请重新观测"
