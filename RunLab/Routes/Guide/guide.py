"""五钟线读图与进度判断。只使用调用方传入的快照及本目录静态索引。"""
from __future__ import annotations

import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
if __package__:
    from .rules import BATTLES, BELL, FIELDS, NOTES, PHASES, REQUEST, ROOM_FIELDS, SHOPS, SKIPS, SONGS
else:
    from rules import BATTLES, BELL, FIELDS, NOTES, PHASES, REQUEST, ROOM_FIELDS, SHOPS, SKIPS, SONGS

BASE = Path(__file__).resolve().parent
DB = json.loads((BASE / "bells.json").read_text(encoding="utf-8"))
ROOMS = DB["rooms"]
ROUTE = [None] + DB["steps"]
COUNT = len(ROUTE) - 1
VISITS = defaultdict(list)
for i, row in enumerate(ROUTE[1:], 1):
    VISITS[row["scene"]].append(i)
PARENTS = {child: k for k, room in ROOMS.items() for child in room["extra"]}
NAMES = {x.casefold(): x for x in list(ROOMS) + list(PARENTS)}
NUMBER = r"[-+]?\d+(?:\.\d+)?"
COORDS = re.compile(rf"({NUMBER})\s*,\s*({NUMBER})")
READ_FIELDS = set(FIELDS) | set(ROOM_FIELDS) | {field for field, _ in BELL.values()} | {
    field for field, _ in SONGS.values()} | {"bellShrineEnclave"}
ENDING = {"Cinematic_Ending_A": "普通结局过场。继续至片尾和游戏结算。",
          "Cinematic_Ending_C": "当前进入丝与魂分支，不能当作普通结局确认。",
          "Cinematic_Ending_D": "当前进入诅咒结局，不能当作普通结局确认。",
          "Cinematic_Ending_E": "当前为第三幕结局，超出这份五钟首通线。",
          "End_Credits": "保持正常流程，等待结算。", "End_Credits_Scroll": "正常通过片尾，等结算。",
          "End_Game_Completion": "到达原生结算场景。请核对结算数字和平台回执，快照不能证明已授予成就。"}


def number(v):
    if type(v) in (int, float) and math.isfinite(v):
        return v
    return None


def xy(v):
    if isinstance(v, str):
        m = COORDS.search(v)
        if m:
            v = [float(m[1]), float(m[2])]
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(number(q) is not None for q in v):
        return [round(float(q), 3) for q in v]
    return None


def pair(p):
    return f"({p[0]:.2f}, {p[1]:.2f})" if p else "未知"


def clock(seconds):
    if seconds is None:
        return "未知"
    x = max(0, int(seconds))
    return f"{x // 3600}:{x % 3600 // 60:02d}:{x % 60:02d}"


def norm(label):
    return re.sub(r"[\s_-]+", "", str(label)).casefold()


def arr(d, name):
    if d.get(name) is None:
        return []
    if not isinstance(d[name], list) or any(not isinstance(v, dict) for v in d[name]):
        raise ValueError(f"{name} 应为对象数组")
    return d[name]


class Snapshot:
    def __init__(self, room, progress=None, bag=None, *, spines=None):
        if any(x is not None and not isinstance(x, dict) for x in (room, progress, bag)):
            raise ValueError("每份快照应为 JSON 对象")
        if not room or not isinstance(room.get("scene"), str) or not room["scene"].strip():
            raise ValueError("room.json 缺少有效 scene")
        raw = room["scene"].strip()
        self.raw = NAMES.get(raw.casefold(), raw)
        self.scene = PARENTS.get(self.raw, self.raw)
        self.warnings = []
        self.issues = []
        self.state = str(room.get("state") or "")
        self.position = xy(room.get("xy")) or xy(self.state)
        self.flags = set(room.get("enabledStates") or [])
        self.clock = number(room.get("timer"))
        self.gates = arr(room, "gates")
        self.gates_known = room.get("gates") is not None
        self.monsters = [d for d in arr(room, "foes") if d.get("live") is True
                         and (number(d.get("hp")) or 0) > 0 and isinstance(d.get("name"), str)]
        self.hp = self.silk = self.geo = None
        self.crest = ""
        info = re.search(r"\bhp(\d+)/\d+\s+silk(\d+)\s+geo(\d+)\s+(.+?)\s+(?:ok|lock)\b", self.state)
        if info:
            self.hp, self.silk, self.geo = map(int, info.groups()[:3])
            self.crest = info[4]
        elif re.search(r"\bhp(\d+)/", self.state):
            self.hp = int(re.search(r"\bhp(\d+)/", self.state)[1])
        state_head = self.state.split()
        if len(state_head) >= 2 and state_head[1].split("/")[0].isupper() and state_head[0].casefold() != raw.casefold():
            self.issues.append("room.scene 和 state 中的房间不一致")
        self.paused = "/pause" in self.state or "PAUSED" in self.state
        self.transition = bool({"hazardDeath", "transitioning"} & self.flags or
                               re.search(r"\b(trans|hazard|ENTERING_LEVEL|EXITING_LEVEL|LOADING)\b", self.state))
        self.locked = not self.paused and bool(re.search(r"\block\b", self.state))
        self.dead = self.hp == 0 or "dead" in self.flags or bool(re.search(r"\bdead\b", self.state))
        p = room.get("player") or {}
        if not isinstance(p, dict):
            raise ValueError("room.player 应为对象或 null")
        self.mode = str(p.get("mode") or "")
        self.saved_clock = number(p.get("playTime"))
        if self.clock is None:
            self.warnings.append("缺 room.timer，无法评估当前计时。存档快照时间只供参考。")
        elif self.clock < 0:
            raise ValueError("room.timer 应为非负累计秒数")
        if self.mode.casefold() in {"off", "0"}:
            self.warnings.append("当前快照是普通模式，不能据此获得钢魂通关。")
        if self.raw != self.scene:
            self.warnings.append(f"当前是附加场景 {self.raw}，按 {self.scene} 解释。战斗完重新取主房快照。")
        self.values = {}
        for key, value in (progress or {}).items():
            if key not in READ_FIELDS:
                continue
            if key in {"nailUpgrades", "silkRegenMax"}:
                if number(value) is not None:
                    self.values[key] = value
            elif key == "CaravanTroupeLocation":
                self.values[key] = value
            elif type(value) is bool:
                self.values[key] = value
        for key in ROOM_FIELDS:
            if type(p.get(key)) is bool:
                if key in self.values and self.values[key] != p[key]:
                    self.issues.append(f"{key} 在 room 与 progress 中不一致")
                self.values[key] = p[key]
        bag = bag or {}
        if self.crest and bag.get("CurrentCrestID") and self.crest != bag["CurrentCrestID"]:
            self.issues.append("当前纹章与 bag 快照不一致")
        self.crest = self.crest or str(bag.get("CurrentCrestID") or "")
        if number(bag.get("nailUpgrades")) is not None:
            if self.get("nailUpgrades") is not None and self.get("nailUpgrades") != bag["nailUpgrades"]:
                self.issues.append("磨针等级在 bag 与 progress 中不一致")
            self.values["nailUpgrades"] = bag["nailUpgrades"]
        if self.get("nailUpgrades") is not None:
            self.values["sharpened"] = self.get("nailUpgrades") >= 1
        self.items = {norm(a.get("name")): a["n"] for a in arr(bag, "items") if number(a.get("n")) is not None}
        # 未出现的名字不等于已知数量为零。CollectedCommonSpine 是布尔值。
        self.spines = self.items.get("commonspine") if spines is None else spines
        if self.spines is not None and self.spines < 0:
            raise ValueError("刺芯数不能为负")
        for t in arr(bag, "tools"):
            if norm(t.get("name")) == "silkspear" and type(t.get("owned")) is bool:
                self.values["spear"] = t["owned"]
            if norm(t.get("name")) == "cogworkflier" and type(t.get("owned")) is bool:
                self.values["cogfly"] = t["owned"]
        if (self.items.get("librarianmelodycylinder", 0) > 0 or self.get("GivenLibrarianRelic") is True
                or self.get("HasMelodyLibrarian") is True):
            self.values["cylinder"] = True

    def get(self, name):
        return self.values.get(name)

    def foes(self, pattern=None, radius=None):
        out = []
        for d in self.monsters:
            pos = xy(d.get("xy"))
            if pattern and not re.search(pattern, d["name"], re.I):
                continue
            distance = math.dist(pos, self.position) if pos is not None and self.position else None
            if radius is not None and (distance is None or distance > radius):
                continue
            out.append(dict(name=d["name"], hp=d["hp"], xy=pos,
                            distance=round(distance, 2) if distance is not None else None))
        return sorted(out, key=lambda v: v["distance"] if v["distance"] is not None else math.inf)


def entered_at(n):
    if n < 2:
        return [47.945, 6.568] if n == 1 else None
    last = ROUTE[n-1]
    return next((g.get("arrival") for g in ROOMS[last["scene"]]["gates"] if g["name"] == last["exit"]), None)


def skip(n, s):
    """只改变同房待办动作，绝不假设角色已经跨房。"""
    why = []
    while n in SKIPS:
        nxt, flag = SKIPS[n]
        if s.get(flag) is not True:
            break
        if n == 68 and s.get("hasNeedolin") is not True:
            break
        if n == 162 and not all(s.get(k) is True for k, _ in SONGS.values()):
            break
        if ROUTE[nxt]["scene"] != ROUTE[n]["scene"]:
            raise ValueError("同房跳过规则与路线版本不符")
        why.append(f"{flag} 已确认，改用同房第 {nxt} 步出口。")
        n = nxt
    return n, why


def identify(s, cursor=None, previous=None, entry=None):
    options = VISITS.get(s.scene, [])
    if not options:
        return None, [], "当前场景不在五钟主线"
    if previous or entry:
        valid = [n for n in options if n > 1 and
                 (not previous or ROUTE[n-1]["scene"].casefold() == previous.casefold()) and
                 (not entry or ROUTE[n-1]["gate"].casefold() == entry.casefold())]
        if valid:
            options = valid
        else:
            s.warnings.append("上一房或入口不在本表常规路径中。请核对是否绕行。")
    x, y = s.position if s.position else (None, None)
    wanted = None
    if s.scene == "Tut_01" and y is not None:
        # 分层明确，防止漏报两个过渡房后再次走回序章。
        if y < 20: wanted = 1
        elif 28 <= y < 55: wanted = 3
        elif y > 75: wanted = 5
    elif s.scene == "Bone_East_09":
        if s.get("hasBrolly") is True: wanted = 45
        elif s.spines is not None and s.spines >= 25: wanted = 43
        elif s.spines:
            wanted = 41
    elif s.scene == "Bone_East_Umbrella":
        if s.get("hasBrolly") is True or (s.spines or 0) >= 25: wanted = 44
    elif s.scene == "Cog_Dancers":
        if cursor in (178, 179) or all(s.get(k) is True for k, _ in SONGS.values()):
            wanted = 179
        elif s.get("HasMelodyArchitect") is True and s.get("HasMelodyLibrarian") is True:
            wanted = 162
        elif s.get("HasMelodyLibrarian") is True and s.get("HasMelodyArchitect") is False:
            if y is not None and y >= 25: wanted = 158
            elif cursor is None: wanted = 155
        elif s.get("defeatedCogworkDancers") is False: wanted = 124
    elif s.scene == "Library_04" and s.get("HasMelodyLibrarian") is True:
        wanted = 152
    elif s.scene == "Shellwood_10" and s.get("hasWalljump") is True:
        wanted = 82
    if wanted in VISITS[s.scene] and (wanted in options or s.scene == "Bone_East_09"):
        return wanted, list(VISITS[s.scene]), "房间楼层或目标进度"
    if len(options) == 1:
        return options[0], options, "入口或房间唯一"
    if cursor is not None:
        # 上一轮行号或当前行号都可。绕路回头时不强迫进度单向递增。
        closest = min(options, key=lambda v: (abs(v - cursor), v < cursor))
        if abs(closest - cursor) <= 4:
            return closest, options, "最近确认的路线编号"
    # 无指针时先核对能力，不根据同名房间的最后一次出现猜进度。
    cue = {
        "Bone_05": ("spear", 13, 17), "Mosstown_01": ("spear", 14, 16),
        "Bone_03": ("bellShrineBoneForest", 11, 19), "Dock_01": ("hasDash", 25, 31),
        "Bone_East_01": ("hasDash", 26, 32), "Bone_East_07": ("hasBrolly", 37, 47),
        "Bone_East_08": ("hasBrolly", 38, 46), "Greymoor_01": ("bellShrineGreymoor", 50, 59),
        "Greymoor_02": ("hitCrowCourtSwitch", 51, 57), "Greymoor_15": ("hitCrowCourtSwitch", 52, 56),
        "Greymoor_15b": ("hitCrowCourtSwitch", 53, 55), "Belltown_06": ("hasNeedolin", 67, 87),
        "Belltown_07": ("hasNeedolin", 69, 91), "Shellwood_01": ("hasNeedolin", 70, 92),
        "Shellwood_02": ("hasNeedolin", 72, 93), "Shellwood_16": ("hasNeedolin", 73, 94),
        "Shellwood_03": ("hasNeedolin", 74, 95), "Shellwood_13": ("hasWalljump", 78, 84),
        "Shellwood_18": ("hasWalljump", 79, 83), "Shellwood_08": ("bellShrineShellwood", 98, 100),
        "Song_20b": ("defeatedCogworkDancers", 118, 127), "Library_02": ("defeatedCogworkDancers", 119, 128),
        "Song_25": ("HasMelodyLibrarian", 123, 154), "Cog_04": ("HasMelodyLibrarian", 125, 156),
        "Library_11": ("hasHarpoonDash", 137, 146), "Library_11b": ("hasHarpoonDash", 138, 145),
        "Under_17": ("hasHarpoonDash", 139, 144), "Cog_08": ("HasMelodyArchitect", 159, 161),
        "Hang_07": ("HasMelodyConductor", 163, 178), "Hang_06": ("HasMelodyConductor", 173, 177),
        "Hang_04": ("HasMelodyConductor", 174, 176),
    }.get(s.scene)
    if cue and type(s.get(cue[0])) is bool:
        hinted = cue[2] if s.get(cue[0]) else cue[1]
        if hinted in options:
            return hinted, options, "已核对 " + cue[0]
    if s.scene == "Belltown" and s.get("hasNeedolin") is not None:
        return 68 if not s.get("hasNeedolin") else (90 if s.get("sharpened") else 88), options, "织忆弦针与磨针"
    if s.scene == "Song_Enclave":
        if s.get("HasMelodyLibrarian") is True:
            return 153, options, "管理员旋律"
        if type(s.get("bellShrineEnclave")) is bool:
            return 122 if s.get("bellShrineEnclave") else 120, options, "盟地钟状态"
    if s.position:
        ds = sorted((math.dist(s.position, entered_at(n)), n) for n in options if entered_at(n))
        if len(ds) >= 2 and ds[0][0] < 9 and ds[1][0] - ds[0][0] >= 6:
            return ds[0][1], options, "靠近唯一匹配的入口，仅为位置推测"
    return None, options, "同房多次经过，请提供 --step 近期编号或 --previous 上一房"

def gate_for(s, n):
    row = ROUTE[n]
    if row["exit"] == "variable":
        return None
    room = ROOMS[s.scene]
    gate = next(g for g in room["gates"] if g["name"] == row["exit"])
    observed = [g for g in s.gates if g.get("name") == gate["name"]]
    match = [g for g in observed if g.get("to") == gate["to"] and g.get("gate") == gate["gate"]]
    # 教堂首出和常规出口重合，只有实际门的目标可证实更换。
    if n == 6 and (not match or all(g.get("closed") is True for g in match)):
        other = next(g for g in room["gates"] if g["name"] == "door1")
        alt = [d for d in s.gates if d.get("name") == "door1" and d.get("to") == other["to"]
               and d.get("gate") == other["gate"] and d.get("closed") is False]
        if len(alt) == 1 or (not s.gates_known and s.get("churchKeeperIntro") is True):
            gate, match = other, alt
    gate = dict(gate)
    gate["status"] = "unknown"
    if s.gates_known:
        if not match:
            gate["status"] = "mismatch" if observed else "absent"
        elif len(match) > 1:
            gate["status"] = "ambiguous"
        else:
            current = match[0]
            if type(current.get("closed")) is bool:
                gate["status"] = "closed" if current["closed"] else "listed"
            p = xy(current.get("xy"))
            if p:
                if math.dist(p, gate["xy"]) > 1.25:
                    gate.pop("approach", None)
                    gate.pop("box", None)
                    s.warnings.append("门位置与静态 Atlas 差异较大，移除旧接近平台。")
                gate["xy"] = p
                gate["observed"] = True
    return gate


def objective(kind, text, pos=None, field=None, state=None):
    return dict(kind=kind, text=text, xy=xy(pos), field=field,
                status="待确认" if state is None and field else "未完成" if state is False else "现场判断")


def tasks(s, n, confirmed):
    work = []
    get = s.get
    def require(cond, kind, text, pos=None, field=None):
        if cond is not True:
            work.append(objective(kind, text, pos, field, cond))
    if n == 15 or n == 17:
        if n == 15:
            require(get("spear"), "绑定", "在织者像绑定丝之矛，核对 bag.tools 中 Silk Spear 的 owned。",
                    (86.94, 52.31), "bag.tools:Silk Spear")
        elif get("defeatedBellBeast") is not True and not s.foes("Bone Beast"):
            require(get("spear"), "能力门", "钟兽封印需丝之矛。若未取得，从左侧返回 Mosstown_01 → Mosstown_02 第 15 步。",
                    None, "bag.tools:Silk Spear")
    if n in (106, 107) and get("defeatedLastJudge") is not True and not s.foes("Last Judge"):
        for step, (key, label) in BELL.items():
            require(get(key), "五钟核对", f"确认{label}钟。缺少该钟时回第 {step} 步 {ROUTE[step]['scene']}。",
                    None, key)
    if n in BATTLES:
        key, title, pattern, advice = BATTLES[n]
        boss = s.foes(pattern)
        moved = n == 66 and (get("CaravanTroupeLocation") in (1, "Greymoor") or s.raw.endswith("_caravan"))
        if moved and not boss:
            s.warnings.append("商队已占据灰沼场地，确认前路可走后无需找荒沼翼主。")
        elif n == 174 and get("HasMelodyConductor") is True:
            pass
        elif boss or get(key) is not True:
            # boss 刷新自加载区，在未激活阶段绝不指向预制体坐标。
            if boss:
                work.append(objective("战斗", f"{title}在场。{advice}", boss[0]["xy"], key, False))
            else:
                require(get(key), "战斗", f"{title}。{advice}", None, key)
    if n == 17 and get("silkRegenMax") == 0:
        work.append(objective("收取", "胜后在钟兽房取得第一颗丝心，等记忆演出结束。", (86.12, 3.95), "silkRegenMax", False))
    if n == 30:
        require(get("hasDash"), "绑定", "先向左找织者像绑定疾风步，核对 hasDash。", (100.03, 13.27), "hasDash")
    if n == 40 and get("hasBrolly") is not True and n not in confirmed:
        work.append(objective("接单", "与裁缝交谈，确认已接 Flexile Spines 再往右。仅凭这三份快照无法确认接单。",
                              (27.63, 8.37)))
    if n in (41, 42, 43, 44) and get("hasBrolly") is not True:
        if n == 42 and ((s.spines is None and n not in confirmed) or (s.spines is not None and s.spines < 25)):
            mobs = s.foes("Spine Floater")
            count = "数量未读到，按任务界面核实" if s.spines is None else f"还差 {25-s.spines} 枚"
            work.append(objective("采集", f"引刺浮虫射刺，打落收取，目标 25 枚。{count}。此房清空再按左口切回刷新。",
                                  mobs[0]["xy"] if mobs else (62.75, 21.87), "bag.items:Common Spine"))
        elif n == 44:
            if s.spines is not None and s.spines < 25:
                work.append(objective("缺材料", f"当前 {s.spines}/25，若未交单，先返回第 41–42 步取刺。若已交，等交付动画结束再读。"))
            require(get("hasBrolly"), "交单", "交 25 枚刺芯换漂浮斗篷，确认 hasBrolly 后再回合唱团。",
                    (27.63, 8.37), "hasBrolly")
    if n == 54:
        require(get("hitCrowCourtSwitch"), "机关", "战后上到鸦巢高处，敲杆释放气球。", (28.48, 65.84), "hitCrowCourtSwitch")
    if n == 82:
        require(get("hasWalljump"), "绑定", "在上层织者像绑定蛛攀术，再往右返程。",
                (40.59, 79.24), "hasWalljump")
    if n == 86:
        require(get("hasNeedolin"), "互动", "黑寡妇战后完成织忆弦针剧情，确认 hasNeedolin。",
                (53.57, 8.7), "hasNeedolin")
    if n in BELL or n == 121:
        key, label = BELL[n] if n in BELL else ("bellShrineEnclave", "圣歌盟地")
        pos = (52.75, 8.88) if n == 86 else (28.49, 5.03) if n == 121 else (20.49, 5.07)
        extra = "这是圣堡内的钟，不占五钟名额。" if n == 121 else ""
        require(get(key), "敲钟", f"确认{label}的钟杆已启动。{extra}", pos, key)
    if n == 89 and n not in confirmed:
        require(get("sharpened"), "可选强化", "与磨针师交谈，取得免费第一次磨针。首通也可直接离开。",
                (25.81, 8.36), "nailUpgrades")
    if n == 143:
        require(get("hasHarpoonDash"), "绑定", "先到左下织者像拿飞针索。原生能力确认后再进右上连战。",
                (26.35, 13.23), "hasHarpoonDash")
        if get("hasHarpoonDash") is True and s.foes("Understore Heavy|Understore Poker", 15):
            work.append(objective("战斗", "清掉熔炉上层封门战，等上方通风口实际开启。"))
    if n == 149 and n not in confirmed:
        require(get("cylinder"), "收取", "取 Sacred Cylinder。它可能不在 bag.items 中，请核对拾取提示，不能用普通咏唱音筒替代。",
                (14.18, 3.87), "Librarian Melody Cylinder")
    if n == 151:
        require(get("HasMelodyLibrarian"), "交付与演奏",
                "找管理员交圣筒并学旋律。若他移动，另查 (47.54,27.62) 和 (72.73,33.15)。缺圣筒回第 149 步。",
                (29.49, 11.73), "HasMelodyLibrarian")
    if n == 160:
        require(get("HasMelodyArchitect"), "拼柱与演奏",
                "机关初始位置时，从上到下每排自左向右敲 1333、2003、0111、1102 次。动过则看白线对齐，四柱落定后演奏。",
                (17.70, 68.99), "HasMelodyArchitect")
    if n == 175:
        require(get("HasMelodyConductor"), "互动与演奏", "在指挥家处学旋律，确认后才回头。",
                (12.17, 8.10), "HasMelodyConductor")
    if n == 179:
        for step, (key, label) in SONGS.items():
            require(get(key), "三曲核对", f"检查{label}旋律。若尚未得到，先做第 {step} 步 {ROUTE[step]['scene']}。", None, key)
        require(get("hasNeedolin"), "能力门", "在雕像前需要原生织忆弦针。", None, "hasNeedolin")
        if not work:
            line = ("升降机已解锁，从雕像处搭乘。" if get("UnlockedMelodyLift") else
                    "向雕像演奏三重旋律，确认升降机解锁后乘坐。")
            work.append(objective("剧情升降机", line + "下一场景 Song_Tower_01，按剧情转场，勿找普通出口。", (39.97, 5.18)))
    if n == 184:
        if s.crest.casefold() == "cursed":
            work.append(objective("结局风险", "当前是诅咒纹章。若目标为织者女王，先完成解除诅咒流程。"))
        bosses = s.foes("Silk Boss")
        if bosses:
            work.append(objective("战斗", "苍白之母在场，先专注躲避攻击。", bosses[0]["xy"]))
        extra = "已持有捕魂机关，勿在终结提示时选择弹琴。" if get("soulSnareReady") else ""
        work.append(objective("结局", "先开低处右侧回程捷径。战胜苍白之母并在最终提示时选缚丝 Bind。"
                              + extra + "正常继续至 End_Game_Completion。", (42.15, 134.19)))
    return work


def requirements(s, n):
    """仅对本段确实用到的能力报告缺失。不把可选升级或猜到的捷径当作硬门。"""
    rules = []
    if n in (31, 32, 35, 36, 37, 38, 47, 49, 70, 74, 78, 109, 111, 143, 169, 170, 171, 183):
        rules.append(("hasDash", "疾风步", 30))
    if n in (45, 46, 47, 48, 49, 55, 60, 64, 70, 74, 76, 78, 81, 101, 109, 111, 139, 172):
        rules.append(("hasBrolly", "漂浮斗篷", 44))
    if n in (83, 84, 85, 95, 96, 97, 101, 102, 103, 104, 105, 109, 110, 111, 114, 117, 118,
             125, 128, 134, 137, 141, 143, 148, 150, 152, 157, 159, 166, 169, 170, 171, 181, 183, 184):
        rules.append(("hasWalljump", "蛛攀术", 82))
    if n in (87, 106, 107, 151, 160, 175):
        rules.append(("hasNeedolin", "织忆弦针", 86))
    if n in (144, 150, 152, 155, 156, 157, 158, 159, 160, 166, 168, 169, 170, 171, 172):
        rules.append(("hasHarpoonDash", "飞针索", 143))
    return [objective("能力门", f"此段按常规走法需要{label}，核对第 {step} 步 {ROUTE[step]['scene']}。", None, k, s.get(k))
            for k, label, step in rules if s.get(k) is not True]

def layer(s, target):
    result = dict(position=s.position, target=target, support=None, direction=None)
    if not s.position or not target:
        return result
    x, y = s.position
    dx, dy = target[0]-x, target[1]-y
    updown = "上" if dy > 2.5 else "下" if dy < -2.5 else ""
    across = "右" if dx > .65 else "左" if dx < -.65 else ""
    result.update(delta=[round(dx, 2), round(dy, 2)], direction=across + updown or "附近")
    floor = [p for p in ROOMS.get(s.scene, {}).get("floors", [])
             if p[0]-.2 <= x <= p[1]+.2 and abs(p[2]-y) < .65]
    if floor and ("onGround" in s.flags or re.search(r"\bg[<>]", s.state)):
        result["support"] = min(floor, key=lambda p: abs(p[2]-y))
    return result


def when(s, cursor, previous=None, entry=None, confirmed=()):
    result = dict(scene=s.scene, step=None, status=None, gate=None, todo=[], hints=[], warnings=s.warnings,
                  position=s.position, timer=s.clock, storedTime=s.saved_clock, mode=s.mode, hp=s.hp, silk=s.silk,
                  geo=s.geo, paused=s.paused, crest=s.crest, fields=[])
    if s.clock is not None:
        result["remainingSeconds"] = round(18000 - s.clock, 3)
        if s.clock > 18000:
            s.warnings.append("本次运行计时已超过五小时。钢魂正常通关仍可继续。")
        elif s.clock > 17100:
            s.warnings.append("五小时内只剩不足 15 分钟，先完成原生结算。")
    if s.raw in ENDING:
        result.update(status="结算" if s.raw == "End_Game_Completion" else "过场", action=ENDING[s.raw])
        return result
    if s.dead:
        result.update(status="停止", action="角色已死亡或生命为零。不要沿旧快照继续推算。")
        return result
    if s.transition:
        result.update(status="转场", action="角色处于转场或危险恢复中，等落地后重新读房。")
        return result
    if s.issues:
        result.update(status="重读", action="、".join(s.issues) + "。重新提供同一时刻的三份快照。")
        return result
    if s.get("blackThreadWorld") is True:
        result.update(status="超出路线", action="已进入第三幕。请改用第三幕攻略，不沿首通表回走。")
        return result
    n, candidates, method = identify(s, cursor, previous, entry)
    result.update(match=method, candidates=candidates)
    if n is None:
        if candidates:
            result.update(status="待定位", action=method + "。候选号 " + "、".join(map(str, candidates)),
                          options=[{"step": j, "exit": ROUTE[j]["exit"], "target": ROUTE[j]["to"]} for j in candidates])
        else:
            links = [{"to": g.get("to"), "gate": g.get("gate"), "exit": g.get("name"), "xy": xy(g.get("xy")),
                      "steps": list(VISITS[g["to"]])}
                     for g in s.gates if g.get("closed") is False and g.get("to") in VISITS and g.get("name")]
            if cursor is not None:
                links.sort(key=lambda g: min(abs(j-cursor) for j in g["steps"]))
            result.update(status="偏离路线", options=links[:4],
                          action="无匹配的主线房。只列当前快照可见且未标关闭的相邻主房。请人工确认回程。" if links else
                          "当前不在主线房，可能是支线、记忆或过场。保持原编号，回主线后重新读房。")
        return result
    if cursor and abs(n - cursor) > 4:
        s.warnings.append(f"与上次编号 {cursor} 相差较大，请确认是否绕行或漏读。")
    n, skipnotes = skip(n, s)
    result["hints"].extend(skipnotes)
    row = ROUTE[n]
    end, phase, budget = next(x for x in PHASES if n <= x[0])
    result.update(step=n, section=row["section"], phase=phase, throughStep=end, phaseBudget=budget,
                  plannedNext=n+1 if n<COUNT else None, nextRoom=row["to"], routeText=row["text"])
    if s.clock is not None and s.clock > budget:
        s.warnings.append(f"已超过第 {end} 步建议时刻 {clock(budget)}，优先放弃可选绕路。")
    if n in SHOPS:
        result["hints"].append(SHOPS[n])
    if n == 172 and s.get("cogfly") is True:
        result["hints"][-1] = "已取得 Cogfly，略过左侧制作间。"
    if n in NOTES and n not in (40, 89):
        result["hints"].append(NOTES[n][1])
    if n == 15 and s.get("spear") is None and s.get("hasSilkSpecial") is True:
        result["hints"].append("hasSilkSpecial 只表示已获丝技，具体技能仍需读取 bag。")
    if n in (40, 41, 42, 43, 44) and s.spines is None and s.get("CollectedCommonSpine") is True:
        result["hints"].append("已发现收过刺芯的标记，无法得出剩余数量。按界面填 --spines。")
    if n == 122 and s.get("collectedWardKey") is True:
        result["hints"] = ["白钥匙已取得，走左上高路。"]
    if n == 134 and s.get("libraryRoofShortcut") is not True:
        result["hints"].append("未确认顶层斜梯捷径，交付旋律后在第 152 步再检查。")
    if n == 126 and s.get("opened_cog_06_door") is False:
        result["hints"].append("opened_cog_06_door 仍为假，优先从机枢侧启动右门机关。")
    if n == 116 and s.get("song_27_opened") is True:
        result["hints"].append("通道捷径已有开启记录，不必特意绕回。")
    if n in (106, 107) and s.get("SeenLastJudgeGateOpen") is True:
        result["hints"].append("有大门已开过的记录，请确认目前实际通道。")
    if s.raw in PARENTS:
        result.update(status="附加场景", action="等待战斗、对话或演出结束，返回主房后重新定位。")
        return result
    if s.locked:
        result.update(status="等待", action="当前输入被剧情或动作锁定。若有对话先读完提示，再取新快照。")
        return result
    if s.hp is not None and s.hp <= 2:
        result.update(status="低血", action="钢魂低血。先确认安全位置与可用丝量，脱险后再回血。暂停时先看清周围。")
        return result
    gate = gate_for(s, n)
    result["gate"] = gate
    required = requirements(s, n)
    todo = tasks(s, n, confirmed)
    if n == 122 and s.get("collectedWardKey") is True:
        row = dict(row, text="白钥匙已取得，向左上方的门行进。")
    if n == 43 and s.spines is None and 42 not in confirmed:
        todo.append(objective("材料核对", "先核实是否有 25 枚刺芯。已满回裁缝屋，未满按第 41 步往右再采。",
                              None,"bag.items:Common Spine"))
    if todo and todo[0]["kind"] == "战斗" and todo[0]["xy"]:
        todo[1:1] = required
    else:
        todo = required + todo
    if n == 43 and s.spines is not None and s.spines < 25 and s.get("hasBrolly") is not True:
        todo.insert(0, objective("缺材料", f"仅 {s.spines}/25，先用第 41 步往右侧刺浮虫房补齐。"))
    result["todo"] = todo
    result["fields"] = list(dict.fromkeys(x["field"] for x in todo if x["field"] and x["status"] == "待确认"))
    if n in (40, 41, 42, 43, 44):
        result["spines"] = s.spines
    if n in (106, 107):
        result["bells"] = {v: s.get(k) for k, v in BELL.values()}
    if n in (151, 155, 160, 162, 175, 179):
        result["melodies"] = {v: s.get(k) for k, v in SONGS.values()}
    near = s.foes(radius=8)
    if near:
        result["threats"] = near[:3]
        s.warnings.append("八单位内有活跃敌人，先观察攻击与安全落点。")
    if gate and gate["status"] in ("closed", "absent", "mismatch", "ambiguous"):
        reason = {"closed": "目标门明确标记关闭", "absent": "目标门未在快照列出", "mismatch": "同名门目标或入口已改变",
                  "ambiguous": "同一门出现多个分支"}[gate["status"]]
        s.warnings.append(reason + "。先确认战斗、拉杆和剧情，勿直接撞门。")
    elif gate and gate["status"] == "unknown":
        s.warnings.append("门状态未知，所列门坐标来自静态数据。")
    if todo:
        first = todo[0]
        result.update(status=first["kind"], action=first["text"], focus=first["xy"])
    elif gate and gate["status"] in ("closed", "absent", "mismatch", "ambiguous"):
        result.update(status="核门", action="暂缓出房，检查当前的封门和机关。" + NOTES.get(n, ("", row["text"]))[1])
    elif gate:
        advice = row["text"]
        if n in BATTLES or n in BELL or n in (15, 40, 42, 44, 82, 89, 121, 149, 151, 160, 175):
            advice = "本段关键流程已核对或现场确认，" + ("按互动提示进门。" if gate["door"] else "观察前路后走指定出口。")
        if n in NOTES and n not in (40, 89, 122):
            advice = NOTES[n][1]
            if advice in result["hints"]:
                result["hints"].remove(advice)
        result.update(status="交互门" if gate["door"] else NOTES.get(n, ("赶路",))[0],
                      action=advice, focus=gate.get("approach", gate["xy"]))
    else:
        result.update(status="剧情", action=row["text"])
    result["layer"] = layer(s, result.get("focus"))
    result["categories"] = list(dict.fromkeys(
        [x["kind"] for x in todo] + ([NOTES[n][0]] if n in NOTES else []) +
        (["可选商店或支路"] if n in SHOPS else []) +
        (["指令互动门"] if gate and gate["door"] else ["房间出口"] if gate else ["剧情切换"])))
    if gate:
        result["otherGates"] = [dict(name=g["name"], xy=g["xy"], to=g["to"])
                                for g in ROOMS[s.scene]["gates"]
                                if g["name"] != gate["name"] and g["to"] == gate["to"] and g["xy"] != gate["xy"]]
    return result


def plan(room, progress=None, bag=None, *, step=None, through=None, previous=None, entry=None, confirmed=(), spines=None):
    if step is not None and through is not None:
        raise ValueError("--step 与 --through 不能同时给出")
    for v in [step, through, *confirmed]:
        if v is not None and (type(v) is not int or not 0 <= v <= COUNT):
            raise ValueError(f"路线编号必须是 0 到 {COUNT} 的整数")
    if spines is not None and (type(spines) is not int or spines < 0):
        raise ValueError("刺芯数必须是非负整数")
    cursor = min(COUNT, through+1) if through is not None else max(1, step) if step is not None else None
    return when(Snapshot(room, progress, bag, spines=spines), cursor, previous, entry, confirmed)


def route_info(n):
    if not 1 <= n <= COUNT:
        raise ValueError("静态行号范围为 1 到 184")
    scene = ROUTE[n]["scene"]
    data = plan({"scene": scene}, step=n)
    data["static"] = True
    data["warnings"] = ["离线路线预览，不代表已经取得能力或通过房间。"]
    return data

def platform_hints(result, room, progress, count):
    """显式请求才调用仓库中的 Atlas，永不刷新游戏资源。"""
    if not count or result.get("todo") or result.get("threats") or result.get("status") in {"核门", "偏离路线", "待定位"}:
        return
    gate, pos = result.get("gate"), result.get("position")
    if not gate or not pos or gate.get("door") or not gate.get("approach"):
        result["warnings"].append("没有可靠的门前静态支撑或人物位置，省略平台推算。")
        return
    atlas = BASE.parent.parent / "Atlas"
    module = atlas / "platforms.py"
    if not module.is_file():
        result["warnings"].append("当前离线包未附 Atlas/platforms.py，保留门和地标指引。")
        return
    scene = result["scene"]
    if not (atlas / "rooms.json").is_file() or not (atlas / "terrain" / (scene + ".json")).is_file():
        result["warnings"].append(f"缺少 {scene} 的 Atlas 房间或地形数据，跳过跳台推算，保留路线、门前参考与入口坐标。")
        return
    if not result.get("layer", {}).get("support"):
        result["warnings"].append("尚未核对站稳的平台，省略起跳推算。")
        return
    native = dict(progress or {})
    native.update(room.get("player") or {})
    skills = [tag for key, tag in (("hasDash", "dash"), ("hasDoubleJump", "double"), ("hasWalljump", "wall"))
              if native.get(key) is True]
    try:
        sys.path.insert(0, str(atlas))
        try:
            import platforms as pf
        finally:
            sys.path.pop(0)
        if Path(pf.__file__).resolve() != module.resolve():
            raise ValueError("不是同目录离线 Atlas 模块")
        _, terrain = pf.load_room(scene, refresh=False, normal_world=True)
        route = pf.solve(terrain, tuple(pos), tuple(gate["approach"]), skills, silk=0)
        result["platforms"] = {"status": route["status"], "skills": skills, "steps": route["steps"][:count],
                               "total": len(route["steps"]), "notes": route.get("notes", []),
                               "precision": (atlas / "clearance" / (scene + ".json")).is_file()}
    except (ValueError, OSError, ImportError, KeyError, TypeError, AttributeError, IndexError):
        result["warnings"].append("离线 Atlas 未能确认这段平台，改用门前坐标。")


def render(r):
    parts = [r["scene"]]
    if r.get("step"):
        parts += [f"{r['step']}/{COUNT} {r['phase']}"]
    if r.get("position"):
        parts += ["当前位置 " + pair(r["position"])]
    if r.get("hp") is not None:
        parts.append(f"生命 {r['hp']}")
    if r.get("paused"):
        parts.append("暂停中")
    lines = [" ｜ ".join(parts)]
    if r.get("static"):
        lines.append("路线　" + r["routeText"])
    lines.append(f"【{r['status']}】{r['action']}")
    if r.get("focus"):
        p = r["layer"]
        what = "敌人位置，勿当落脚点 " if r["status"] == "战斗" else "当前参考 "
        if r.get("gate") and not r.get("todo") and r["gate"].get("approach"):
            what = "门前静态站台 "
        lines.append(what + pair(r["focus"]) + (f"　相对{p['direction']}" if p['direction'] else ""))
    if r.get("todo"):
        for t in r["todo"][1:]:
            lines.append("随后 " + t["text"] + (" " + pair(t["xy"]) if t["xy"] else ""))
    g = r.get("gate")
    if g:
        state = {"listed": "已列出，仍须目视确认通道", "unknown": "静态参考", "closed": "关闭", "absent": "未列出",
                 "mismatch": "目标有变", "ambiguous": "分支未定"}[g["status"]]
        prefix = "完成后出口" if r.get("todo") or r["status"] == "核门" else "出口"
        lines.append(f"{prefix} {g['name']} {pair(g['xy'])} → {g['to']}.{g['gate']} {pair(g.get('arrival'))}　{state}")
        others = r.get("otherGates", [])
        if others:
            lines.append("同目标另有 " + "、".join(f"{a['name']} {pair(a['xy'])}" for a in others) + "，注意所在楼层。")
    elif r.get("nextRoom"):
        lines.append("剧情去向 " + r["nextRoom"])
    for v in r.get("options", []):
        if "step" in v:
            lines.append(f"第 {v['step']} 步　{v['exit']} → {v['target']}")
        else:
            lines.append(f"可核对 {v['exit']} {pair(v['xy'])} → {v['to']}　候选 {v['steps']}")
    if r.get("layer", {}).get("support"):
        left, right, h = r["layer"]["support"]
        lines.append(f"当前静态台面 x {left:g}～{right:g}，站立 y {h:g}。")
    if "platforms" in r:
        p = r["platforms"]
        label = {"candidate": "几何候选", "partial": "仅部分连通", "unresolved": "支撑未定位"}.get(p["status"], "待核对")
        lines.append(f"跳台参考　{label}。按真实碰撞与操作状态复核。")
        for i, step in enumerate(p["steps"], 1):
            lines.append(f"{i}. {pair(step['takeoff'])} → {pair(step['land'])}　{step['keys']}")
        lines.extend("模型提示　" + t for t in p["notes"])
    if r.get("timer") is not None:
        remaining = r["remainingSeconds"]
        time_line = f"已用 {clock(r['timer'])}　" + (f"剩余 {clock(remaining)}" if remaining >= 0 else f"超时 {clock(math.ceil(-remaining))}")
        if r.get("phaseBudget"):
            time_line += f"　建议第 {r['throughStep']} 步前后达到 {clock(r['phaseBudget'])}"
        lines.append(time_line)
    if r.get("fields"):
        lines.append("待核对 " + "、".join(r["fields"]))
    lines.extend("提示　"+v for v in r.get("hints", []))
    lines.extend("注意　"+v for v in r.get("warnings", []))
    return "\n".join(lines)


def load_input(filename, label):
    if not filename:
        return None
    try:
        text = sys.stdin.buffer.read() if filename == "-" else Path(filename).read_bytes()
        value = json.loads(text.decode("utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError(f"{label} 无法读取，请提供完整的 UTF-8 JSON 对象") from None
    if not isinstance(value, dict):
        raise ValueError(f"{label} 应为单个 JSON 对象")
    return value


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="五钟首通离线跟线。只读取指定快照，不发送输入，不改档。")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--room", help="room.json 的离线副本")
    src.add_argument("--bundle", help="含 room、progress、bag 的单一 JSON，- 表示从标准输入读")
    src.add_argument("--show", type=int, metavar="N", help="只查看静态第 N 步")
    src.add_argument("--fields", action="store_true", help="打印建议的一次性只读查询")
    parser.add_argument("--progress", help="progress.json 的离线副本")
    parser.add_argument("--bag", help="bag.json 的离线副本")
    cur = parser.add_mutually_exclusive_group()
    cur.add_argument("--step", type=int, help="上一轮返回或当前正在处理的累计编号")
    cur.add_argument("--through", type=int, help="最后已完成并离开的编号，0 表示开局")
    parser.add_argument("--previous", help="实际上一房间 ID")
    parser.add_argument("--entry", help="当前房间的实际入口名")
    parser.add_argument("--spines", type=int, help="手动核对的刺芯数，未提供则从 bag 查找")
    parser.add_argument("--confirmed", type=int, nargs="+", default=[], choices=(40, 42, 89, 149),
                        help="现场已确认接单、取满刺芯、略过可选磨针或拾取圣筒")
    parser.add_argument("--hops", type=int, default=0, metavar="N", help="结合本地 Atlas 估算前 N 个跳台动作，1 到 8")
    parser.add_argument("--json", action="store_true", help="输出结构化 JSON")
    args = parser.parse_args(argv)
    try:
        if args.fields:
            print(json.dumps({"request": REQUEST, "filters": FIELDS}, ensure_ascii=False) if args.json else REQUEST)
            return 0
        if args.hops < 0 or args.hops > 8:
            raise ValueError("--hops 应为 0 到 8")
        if not args.room and (args.progress or args.bag):
            raise ValueError("--progress 与 --bag 只配合 --room 使用")
        if args.show is not None:
            result = route_info(args.show)
        else:
            if args.bundle:
                data = load_input(args.bundle, "快照包")
                room, progress, bag = data.get("room"), data.get("progress"), data.get("bag")
                if args.step is None and args.through is None:
                    args.step, args.through = data.get("step"), data.get("through")
                args.previous = args.previous or data.get("previous")
                args.entry = args.entry or data.get("entry")
            else:
                if [args.room, args.progress, args.bag].count("-") > 1:
                    raise ValueError("标准输入只能读一次，多份快照请使用 --bundle -")
                room = load_input(args.room, "room")
                progress = load_input(args.progress, "progress")
                bag = load_input(args.bag, "bag")
            result = plan(room, progress, bag, step=args.step, through=args.through, previous=args.previous,
                          entry=args.entry, spines=args.spines, confirmed=set(args.confirmed))
            platform_hints(result, room, progress, args.hops)
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
              if args.json else render(result))
        return 0
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else "快照字段类型无效，请重新导出。"
        print(json.dumps({"status": "输入错误", "action": message}, ensure_ascii=False) if args.json else "输入错误　" + message)
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
