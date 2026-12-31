"""One bounded angling decision for already-decoded SilkPad snapshots.

plan(s, m) returns command text, DONE or STOP plus a reason. No game, filesystem,
controller or network APIs are called. Only the JSON-compatible memory m changes.
"""
from __future__ import annotations

from dataclasses import dataclass
import inspect
import math
import re

OBSERVE = "room near map bag fish waters scan read=LinecasterToolState,hasLavaLure,HasLocketLure"

# The master list is ordered. Keep this constant local so replay never needs assets.
_ROSTER = """Reelbug Spindle|纺鳍
Reelbug Sea Slug|黏液虫
Reelbug Prawn Baby|斯奎布幼虫
Reelbug Flit|飞鳞
Reelbug Sea Crab|海洋克里格
Reelbug Urchin|盐海胆
Reelbug Cucumber|丘贡
Reelbug Hermit Basic|壳隐士
Reelbug Hermit Pod|荚隐士
Reelbug Hermit Point|锥隐士
Reelbug Red Crab|绯红格伦迪斯
Reelbug Blue Prawn|生质异化的斯奎布幼虫
Reelbug Blue Tock|水啄虫
Reelbug Deep Jelly|生质埃拉
Reelbug Seahorse|索莎
Reelbug Worm|莉德拉
Reelbug Kelp Jelly|劳玛
Reelbug Jelly|海凝胶
Reelbug Blue Jelly|生质异化的凝胶
Reelbug Deep Worm|生质虫
Reelbug Grand Jelly|巨型海凝胶
Reelbug Deep Fly|贵妇纱虫
Reelbug Moss|苔蒲虫
Reelbug Dragonfly|潘德拉幼虫
Reelbug Bone Worm Tiny|恰斯克
Reelbug Bone Basic|髓丘虫
Reelbug Bone Worm|博恩
Reelbug Rock|熔甲虫
Reelbug Rock Glow|宝甲虫
Reelbug Tar Slug|熔岩蛞蝓幼虫
Reelbug Bone Urchin|斯库克林
Reelbug Sail|萨罗尼亚
Reelbug Redleaf|灰叶虫
Reelbug Greyrag|破布虫
Reelbug Chunky|斯奎霸
Reelbug Wispcroak|乌格利
Reelbug Pondskater|滑水者幼虫
Reelbug Stick Insect|水生碎裂者
Reelbug Kite|曼达拉
Reelbug Servitor|仆从利斯
Reelbug Gold Spindle|镀金纺鳍
Reelbug Angel|天使鳍
Reelbug Cauldron Bug|斯梅格
Reelbug Shardswimmer|碎甲鳍
Reelbug Coralnut|硬壳海胆
Reelbug Iceshard|奥卡拉卡拉
Reelbug Iceflake|涅米奈特
Reelbug Grand Iceflake|巨型涅米奈特
Reelbug Scuttler|疾走虫
Reelbug Mucklip|泥唇虫
Reelbug Mosquito Larva|沼栖飞蚋幼虫
Reelbug Swamp Worm|莫格
Reelbug Muckbaby|沼蛆幼虫
Reelbug Goldsack|金囊虫
Reelbug Mosquito Spit Larva|酸涎飞蚋幼虫
Reelbug Gourd|戈拉格
Reelbug Redwing|白翼虫
Reelbug White Flit|芙蕾
Reelbug Long Kite|芙露虫
Reelbug Cloverleaf|绿叶虫""".splitlines()
_NAMES = {}
for _index, _pair in enumerate(_ROSTER, 1):
    _name, _zh = _pair.split("|")
    for _key in (_name, _zh, _name.removeprefix("Reelbug "), str(_index), f"{_index:02}"):
        _NAMES[_key.casefold()] = _name
_BLUE = frozenset(_NAMES[str(i)] for i in (12, 13, 14, 19, 20))
_LAVA = frozenset(_NAMES[str(i)] for i in (26, 27, 28, 29, 30, 31, 43, 44))
_ROOM = re.compile(r"[A-Za-z0-9_.-]{1,96}")
_POINT = r"(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)"
_POS = re.compile("^" + _POINT + " ")
_SHAPE = re.compile(r"^.*?\s" + _POINT + r"\s+" + _POINT + r"\s+(.+)$")
_SIGNAL = re.compile(r"^(?:p[0-9a-f]+\s+)?([a-z][a-z-]+)\s+(?:([^,\r\n]+?)\s+)?" + _POINT + r"(?:\s|$)")
_PICKUP = frozenset(("pickup-left", "pickup-right", "pickup-near", "pickup-lost",
                     "pickup-event", "pickup-check", "pickup-unavailable", "landed-check"))
_MISSES = frozenset(("depleted", "cast-ended", "line-ended", "pull-failed", "bad-landing",
                     "timeout", "wait-expired"))
_BOSS_POOL = "Bay Kelp Deep Boss"
_BOSS_ROOM = "Bay_Cave_10"
_DANGER = re.compile(r"\b(?:dead|hazard|trans|swim)\b")
_BITE = re.compile(r"\|Tool Attacks\|(?:Caster (?:Hook|Attack|Fishing|Nibble)|Wait For Lure Landed)\s*$", re.M)
_RANGES = (("mid", 14.5, 16.0), ("short", 9.0, 12.0), ("long", 19.0, 17.5))
_MIN_PAD = 1.553
_LIMITS = {"max_casts": 24, "max_stale": 9, "max_steps": 100, "min_hp": 3, "reserve_silk": 0}


class _Stop(Exception):
    pass


def _number(raw):
    n = float(raw)
    if not math.isfinite(n) or abs(n) >= 100000:
        raise _Stop("坐标或数值无效")
    return n


def _point(value):
    a, b = value.split(",") if isinstance(value, str) else value
    return _number(a), _number(b)


def _names(values):
    if isinstance(values, (str, int)):
        values = [values]
    out = set()
    for v in values or ():
        key = str(v).strip().casefold()
        item = _NAMES.get(key)
        if not item:
            raise _Stop("无法识别目标物种 " + str(v)[:60])
        out.add(item)
    return out


@dataclass(frozen=True)
class _Actor:
    room: str
    x: float
    y: float
    side: int
    hp: int
    silk: int
    ready: bool
    near: dict
    waters: tuple


def _actor(s, opt):
    st = s["state"]
    label = str(st.get("state", ""))
    room = st["scene"]
    if not _ROOM.fullmatch(room):
        raise _Stop("房间名无效")
    if st.get("remaining", 0) or st.get("current"):
        raise _Stop("上一段按键尚未结束")
    if st.get("connected") is not True:
        raise _Stop("控制器已断开")
    for key, tag in (("map", "room"), ("room", "scene"), ("near", "scene"), ("waters", "scene")):
        other = (s.get(key) or {}).get(tag)
        if other and other != room:
            raise _Stop("房间与快照不一致，请重新观察")
    paused = st.get("autoPaused", False) is True
    if "PAUSED" in label or "/pause" in label:
        if not paused or not re.search(r"/NewPauseMenuScreen/Container/Controls/(?:Continue|Options)Button$", label):
            raise _Stop("手动暂停中或暂停菜单位置不符")
    elif " PLAYING " not in label or room.startswith(("Menu_", "Pre_Menu", "End_Game")):
        raise _Stop("当前不在可操作的游戏场景")
    if not label.startswith(room + " ") or re.search(r"/(?:SaveProfile|ClearSave|Delete|OptionsScreen|OptionsMenu|Remap|Quit|ExitTo)",label):
        raise _Stop("角色状态与房间不符或已进入菜单")
    x, y = _point(st["xy"])
    near = s.get("near") or {}
    if (not near.get("here") or not isinstance(near.get("samples"),list)
            or type(near.get("prompt")) is not bool):
        raise _Stop("近场状态不完整，请刷新 near")
    if math.dist((x, y), _point(near["here"])) > 1.0:
        raise _Stop("近场位置与当前坐标不一致")
    hp = re.search(r"\bhp(\d+)", label)
    silk = re.search(r"\bsilk(\d+)", label)
    health = int(hp[1]) if hp else int(st.get("hp", 0))
    thread = int(silk[1]) if silk else int(st.get("silk", -1))
    if health < opt["min_hp"]:
        raise _Stop("生命不足，不继续钓鱼")
    flags = st.get("flags", "")
    if _DANGER.search(label) or any(f in flags for f in "SH!"):
        raise _Stop("落水、受击或正在转场")
    facing = re.search(r"\b(?:g|air)([<>])", label)
    side = (1 if facing[1] == ">" else -1) if facing else (
        1 if st.get("facingRight") is True else -1 if st.get("facingRight") is False else 0)
    grounded = "G" in flags or bool(re.search(r"\bg[<>]", label)) or st.get("onGround") is True
    if not grounded:
        raise _Stop("角色不在稳定地面上")
    vx,vy = _point(st.get("velocity") or "0,0")
    ready = ((paused or " ok " in label) and not any(f in flags for f in "AJDBVR")
             and abs(vx) < .8 and abs(vy) < .8)
    return _Actor(room, x, y, side, health, thread, ready, near, tuple((s.get("waters") or {}).get("pools") or ()))


def _inventory(s):
    doc = s.get("fish") or {}
    rows = doc.get("fish") if isinstance(doc, dict) else doc
    if not isinstance(rows, list) or not rows:
        raise _Stop("缺少水生虫明细，请刷新 fish")
    counts = {}
    given = set()
    for row in rows:
        k, n = row["name"], row["bag"]
        if (not isinstance(k, str) or not k or k in counts or type(n) is not int or n < 0
                or type(row.get("given")) is not bool):
            raise _Stop("水生虫明细存在重复或无效记录")
        counts[k] = n
        if row["given"]:
            given.add(k)
    known = given | {k for k,n in counts.items() if n}
    if isinstance(doc, dict) and "count" in doc and int(doc["count"]) != len(known):
        raise _Stop("鱼网与图鉴计数不一致，请刷新 fish")
    return counts, known, given


def _at_risk(a, x):
    """Reject a short ground segment crossed by a live damaging collider."""
    low, high = sorted((a.x, x))
    for obj in a.near.get("samples") or ():
        if not obj.get("risk"):
            continue
        ox, oy = _point(obj["xy"])
        w, h = _point(obj.get("size") or "0,0")
        vx, vy = _point(obj.get("vel") or "0,0")
        pad = 2.6 if obj.get("hp", 0) > 0 or vx or vy else 1.0
        if (max(ox, ox + vx * .45) + w / 2 + pad >= low and
                min(ox, ox + vx * .45) - w / 2 - pad <= high and
                max(oy, oy + vy * .45) + h / 2 + pad >= a.y - _MIN_PAD and
                min(oy, oy + vy * .45) - h / 2 - pad <= a.y + .53):
            return True
    return False


def _world(s):
    # Atlas/Pilot/field.py operates in memory for Field.snapshot.
    data = s.get("map") or {}
    if not data.get("rows"):
        return None
    try:
        from field import Field
    except ImportError:
        return None
    return Field.snapshot(data)


def _can_step(a, x, world):
    """Small horizontal correction only. No leaps, dashes or blind shore approach."""
    if not a.ready or _at_risk(a, x) or abs(x - a.x) > 2.0:
        return False
    side = 1 if x > a.x else -1
    wall = a.near.get("right" if side > 0 else "left", -1)
    if 0 <= _number(wall) <= abs(x - a.x) + .45:
        return False
    for water in a.waters:
        left, right, level = (_number(water[k]) for k in ("Left", "Right", "Y"))
        # Never chase a pickup through a newly intersected water surface.
        if (left < max(x,a.x)+.25 and right > min(x,a.x)-.25 and
                a.y-_MIN_PAD + (-.18 if water.get("Lava") else .20) < level < a.y+.65):
            return False
    floor = a.near.get("floor") or []
    if len(floor) == 33 and .85 <= _number(floor[16]) <= 2.4:
        for i in range(1, math.floor(abs(x-a.x) + .25) + 1):
            if abs(_number(floor[16 + side*i]) - _number(floor[16])) > .30:
                return False
    if world is not None:
        p = world.snap(a.x, a.y, max_dx=.12, max_dy=.25)
        if p and p.margin(x) >= .08:
            return True
        if p or any(obj[4] in ("hazard", "gate") for obj in world.window(
                min(x, a.x)-.3, a.y-1.53, max(x, a.x)+.3, a.y+.53)):
            return False
    if len(floor) != 33:
        return False
    center = _number(floor[16])
    return .85 <= center <= 2.4 and all(
        abs(_number(floor[16+side*i])-center) <= .30
        for i in range(1, math.ceil(abs(x-a.x)) + 1))


def _step(a, direction, distance, world):
    # Native run speed is about 8.25 world units/s. Leave space for frame latency.
    actual = min(1.30, max(.28, distance))
    if not _can_step(a, a.x + direction*(actual+.37), world):
        return None
    key = "r" if direction > 0 else "l"
    return f"{max(35, round(1000*actual/8.25))}:{key}:danger 115:-"


def _bounds(a, opt):
    return (f"here={a.room} check={a.x-.40:.2f},{a.x+.40:.2f},"
            f"{a.y-.38:.2f},{a.y+.38:.2f},{opt['min_hp']},1 ")


def _pool_id(row):
    return f"{row.get('Group','')}@{float(row['Left']):.1f},{float(row['Right']):.1f},{float(row['Y']):.1f}"


def _pools(s, m, counts, known, target):
    """Use actual fish records and water groups, not the result of any random draw."""
    waters = s["waters"]
    prog = {k.casefold():v for k,v in (s.get("progress") or {}).items()}
    query = int(waters.get("lure", -1))
    lure = prog.get("linecastertoolstate")
    if lure is None:
        if prog.get("haslavalure") is False and prog.get("haslocketlure") is False:
            lure = 0
        else:
            raise _Stop("需要当前装备的鱼饵 LinecasterToolState")
    if type(lure) is not int or lure not in (0, 1, 2) or query not in (-1, lure):
        raise _Stop("水域筛选与已装备鱼饵不一致，请刷新完整 waters")
    if not isinstance(waters.get("pools"), list):
        raise _Stop("缺少实时水域列表")
    if not waters["pools"]:
        raise _Stop("未发现可用水域，请换房间或刷新完整 waters")
    room = s["state"]["scene"]
    if any(p.get("Scene") != room for p in waters["pools"]):
        raise _Stop("鱼池来自不同房间，请重新观察")
    boss = [p for p in waters["pools"] if p.get("Group") == _BOSS_POOL]
    if m.get("boss") == "plasmidia":
        if room != _BOSS_ROOM or lure != 2 or prog.get("haslocketlure") is False:
            raise _Stop("钓生质迪娅需要在进 Bay_Cave_10 前装备蓝血饵")
        if len(boss) != 1 or len(waters["pools"]) != 1 or boss[0].get("Fallback") or boss[0].get("Lava"):
            raise _Stop("无法确认唯一激活的生质迪娅首领水池")
        raw = boss[0]
        left, right, y = (_number(raw[k]) for k in ("Left","Right","Y"))
        if left >= right:
            raise _Stop("首领水域左右边界无效")
        # The boss is excluded from the collection. Its named pool is the signal.
        return [(_pool_id(raw), left, right, y, set())]
    if boss:
        raise _Stop("首领水池已激活，需换普通饵重进或处理首领战")
    unlocked = {0}
    if prog.get("haslavalure") or lure == 1:
        unlocked.add(1)
    if prog.get("haslocketlure") or lure == 2:
        unlocked.add(2)
    pools, local, need_bait, locked = [], set(), set(), set()
    fallback = False
    ignored = set()
    for raw in waters["pools"]:
        if raw.get("Fallback"):
            fallback = True
            continue
        left, right, y = map(_number, (raw["Left"], raw["Right"], raw["Y"]))
        if right <= left:
            raise _Stop("水域左右边界无效")
        if not isinstance(raw.get("Species"), list):
            raise _Stop("鱼群候选缺失，请刷新 waters")
        candidates = set(raw["Species"])
        if candidates - counts.keys():
            raise _Stop("鱼群物种与 fish 明细不一致")
        species = candidates - known
        if "Needed" in raw and set(raw["Needed"]) != species:
            raise _Stop("鱼群缺种与 fish 明细不一致，请重新观察")
        if target:
            species &= target
        local.update(species)
        available = set()
        for item in species:
            required = 1 if raw.get("Lava") or item in _LAVA else (2 if item in _BLUE else 0)
            if required not in unlocked:
                locked.add(required)
                ignored.add(item)
            elif required == lure or (lure == 2 and required == 0):
                available.add(item)
            else:
                need_bait.add(required)
        if available:
            pools.append((_pool_id(raw), left, right, y, available))
    m["angler"]["skipped_locked"] = sorted(ignored)
    if not pools and (need_bait or (locked and (target or not m.get("ignore_locked", True)))):
        bait = {0:"普通饵", 1:"熔岩饵", 2:"蓝血饵"}
        names = "、".join(bait[i] for i in sorted(need_bait or locked))
        raise _Stop(("请在长椅换用" if need_bait else "需要先获得") + names)
    if not pools and not local:
        if fallback:
            raise _Stop("水域使用默认鱼群，当前快照不能确认是否收齐")
        if query != -1:
            raise _Stop("当前列表已按饵过滤，请用完整 waters 核对余种")
        if target - known:
            raise _Stop("剩余指定物种不在本房间，请更换钓点")
    return pools


def _arc(x, y, side, water, vx, vy, world):
    # Constant-gravity approximation only. Actual collection is checked on the next
    # snapshot. Reject casts through mapped walls, solid shelves or transitions.
    height = y - water
    if height < .55 or height > 12.5:
        return None
    t = (vy + math.sqrt(vy * vy + 120 * height)) / 60
    origin = x + side * .90
    landing = origin + side * vx * t
    if world:
        # Check each slab over the whole time interval spent crossing it. A narrow
        # pillar can otherwise fall between two samples on a long throw.
        pad = .13
        peak = vy/60
        def altitude(u):
            return y + vy*u - 30*u*u
        for l,b,r,h,kind,_ in world.window(min(x, landing)-pad, water-pad,
                                           max(x, landing)+pad, altitude(peak)+pad):
            if kind not in ("solid", "gate", "hazard"):
                continue
            start,end = sorted(((l-pad-origin)/(side*vx), (r+pad-origin)/(side*vx)))
            if start <= 0 and end >= -.90/vx and b-pad <= y <= h+pad:
                return None
            start,end = max(0., start), min(t, end)
            if start > end:
                continue
            lo = min(altitude(start),altitude(end))
            hi = altitude(max(start,min(peak,end)))
            if lo <= h+pad and hi >= b-pad:
                return None
    return landing


def _crosses_other_water(a, x, y, side, water, vx, vy):
    for other in a.waters:
        surface = _number(other["Y"])
        if surface <= water+.1:
            continue
        crossing = _arc(x,y,side,surface,vx,vy,None)
        if crossing is not None and _number(other["Left"])-.13 <= crossing <= _number(other["Right"])+.13:
            return True
    return False


def _casts(a, pools, world, run, x, y):
    choices = []
    for pid, left, right, water, items in pools:
        if pid in run["depleted"]:
            continue
        for side in (1, -1):
            for order, (dist, vx, vy) in enumerate(_RANGES):
                splash = _arc(x, y, side, water, vx, vy, world)
                if splash is None or not left + .22 < splash < right - .22:
                    continue
                if _crosses_other_water(a,x,y,side,water,vx,vy):
                    continue
                key = f"{pid}/{round(x/3)}/{round(y/2)}/{side}/{dist}"
                cost = 13 * run["used"].get(key, 0) + 18 * run["failed"].get(key, 0)
                cost += order + (0 if a.side == side else 2.6) - min(3, len(items))*3
                choices.append((cost, pid, key, side, dist, round(splash, 2)))
    return sorted(choices)


def _bank(a, pools, world, run):
    if not world:
        return None
    best = None
    for p in world.platforms:
        left, right = max(p.left+.45, a.x-25), min(p.right-.45, a.x+25)
        if left >= right or abs(p.y-a.y) > 7:
            continue
        xs = {left, right, (left+right)/2}
        for _, lo, hi, _, _ in pools:
            xs.update(x for x in (lo-8, hi+8) if left < x < right)
        for x in sorted(xs):
            distance = math.hypot(x-a.x, p.y-a.y)
            bank = f"{round(x/2)},{round(p.y)}"
            if distance < 1.1 or bank in run["banks"] or abs(p.y-a.y) < .3 and _at_risk(a, x):
                continue
            choices = _casts(a, pools, world, run, x, p.y)
            if choices:
                cost = choices[0][0] + distance * .5 + 2 * abs(p.y-a.y)
                option = (cost, round(x, 2), round(p.y, 2), bank)
                if best is None or option < best:
                    best = option
    return best


def _navigate(s, m, a, world, run, opt):
    x, y, bank = run["bank"]
    if math.hypot(x - a.x, y - a.y) <= .65:
        run["banks"].append(bank)
        run.pop("bank")
        run["here_stale"] = 0
        m["nav"] = {}
        return None
    if run.get("nav_steps", 0) >= 15:
        raise _Stop("本房间换岸步数已达上限")
    run["nav_steps"] = run.get("nav_steps", 0) + 1
    # Very short turns on a continuous platform need no path search.
    if abs(y-a.y) <= .23 and .65 < abs(x-a.x) <= 1.85:
        step = _step(a, 1 if x > a.x else -1, abs(x-a.x)*.74, world)
        if step:
            return _bounds(a, opt) + step
    try:
        from navigator import navigate
    except ImportError:
        raise _Stop("当前位置无法安全投线，需接入相邻岸边导航") from None
    # Older Pilot implementations accept only the two common options.
    params = inspect.signature(navigate).parameters
    extra = {}
    if "combat" in params:
        extra["combat"] = False
    if "silk_reserve" in params:
        extra["silk_reserve"] = opt["reserve_silk"] + 1
    command = navigate(s, m.setdefault("nav", {}), x, y, tolerance=.65, min_hp=opt["min_hp"], **extra)
    if command == "DONE":
        # Never propagate navigator DONE as completion of the fishing objective.
        raise _Stop("导航返回已到达，但当前位置还没有进入岸边容差")
    if not isinstance(command, str) or not command.strip():
        raise _Stop("岸边导航未返回有效指令")
    if command.startswith("STOP"):
        raise _Stop("换岸导航未完成 " + command[4:].strip())
    return command


def _drop_positions(s, a):
    """Locate active landing objects from surveyed FSMs and trigger shapes."""
    seen = []
    lines = list(a.near.get("active") or ())
    lines.extend((s.get("fsms") or "").splitlines())
    for line in lines:
        if "Reelbug Enemy" not in line or "|Control|" not in line:
            continue
        state = line.rsplit("|", 1)[-1].strip()
        if re.search(r"Picked Up|Recycle|Splash|Death|Dead|Init|Fail|Reeling|Memory", state):
            continue
        match = _POS.match(line)
        if match:
            seen.append((_number(match[1]), _number(match[2])))
    for line in (s.get("shapes") or "").splitlines():
        if "Reelbug Pickup" not in line:
            continue
        match = _SHAPE.match(line)
        if match:
            l, b, r, t = map(_number, match.groups()[:4])
            seen.append(((l+r)/2, (b+t)/2))
    return [(x,y) for x,y in seen if abs(x-a.x) <= 6 and abs(y-a.y) < 3]


def _pickup(s, a, run, world, opt):
    d = run["pending"]
    d["tries"] = d.get("tries", 0) + 1
    if d["tries"] > 8:
        raise _Stop("拾取仍未核实，请复查本次落点")
    if "drop" not in d:
        # A delayed inventory update has no position. Never adopt another catch.
        return "240:-" if d["tries"] <= 3 else None
    target = d["drop"]
    seen = _drop_positions(s, a)
    if seen:
        tx, ty = min(seen, key=lambda p: math.dist(p, target))
        if any(math.dist(p,(tx,ty)) > 1.25 for p in seen) or math.dist(target, (tx,ty)) > 2.0:
            raise _Stop("无法将岸上对象与本竿钓物对应")
        d["drop"] = [tx, ty]
    else:
        tx, ty = target
    dx, dy = tx-a.x, ty-a.y
    if not a.ready:
        return "220:-"
    if seen and a.near.get("prompt") and abs(dx) <= 1.8 and abs(dy) <= 2.15:
        # A general nearby prompt alone can belong to a bench, boat or another NPC.
        located = False
        for line in (s.get("shapes") or "").splitlines():
            shape = _SHAPE.match(line)
            if not shape:
                continue
            l,b,r,t = map(_number,shape.groups()[:4])
            if not (l-.3 < a.x < r+.3 and b-.6 < a.y < t+1.6):
                continue
            if "Reelbug Pickup" in line:
                located = True
            elif re.fullmatch(r"Hero Detector\* [-\d.,]+ [-\d.,]+ Hazard Respawn Trigger v2(?: \(\d+\))?", line):
                # A passive respawn marker covers the upper kelp bank. It
                # neither presents a prompt nor receives an interaction key.
                continue
            elif "Reelbug" not in line and (line.startswith("Hero Detector* ") or
                    re.search(r"(?i)bench|boatbug shop|npc|interact|inspect region", line)):
                raise _Stop("钓物附近有其他交互，无法确认拾取提示")
        if not located:
            if d["tries"] < 3:
                return "240:-"
            raise _Stop("缺少与本竿相符的拾取区域，未按交互键")
        if d.get("picks",0) >= 2:
            raise _Stop("拾取两次后网中数量仍未变化")
        d["picks"] = d.get("picks", 0) + 1
        return _bounds(a, opt) + "100:- 65:u 520:-"
    if not seen and (d.get("picks") or d.get("moved")):
        if d["tries"] <= 3:
            return "240:-"
        return None
    if .40 < abs(dx) <= 5 and abs(dy) <= 2.1:
        step = _step(a, 1 if dx > 0 else -1, abs(dx)-.25, world)
        if not step:
            raise _Stop("钓物方向有落差、积水或危险，停止追赶")
        if not seen:
            return "240:-" if d["tries"] <= 3 else None
        d["moved"] = True
        return _bounds(a, opt) + step
    if not seen and d["tries"] >= 3:
        return None
    return "230:-"


def _report(last):
    # e.g. <id> pickup-left Reelbug Blue Jelly -2.30,0.16 Bay_01 PLAYING ...
    match = _SIGNAL.match(last.strip())
    if match:
        reason, name, dx, dy = match.groups()
        return reason, (name or "").strip(), _number(dx), _number(dy)
    return "", "", 0, 0


def _net_change(d, counts, given):
    """Only a single matching net increment can confirm the terminal catch signal."""
    if set(d["roster"]) != counts.keys() or given != set(d["given"]):
        raise _Stop("本竿前后鱼网明细或交付记录发生变化，需重新核对")
    changes = {k:n-d["counts"].get(k,0) for k,n in counts.items() if n != d["counts"].get(k,0)}
    if not changes:
        return None
    if (len(changes) != 1 or 1 not in changes.values() or d["result"] not in _PICKUP
            or (d["item"] and d["item"] not in changes)):
        raise _Stop("鱼网增量与本竿回执不一致，未计入收获")
    return next(iter(changes))


def _settle(s, a, counts, given, run, world, opt):
    d = run["pending"]
    if "result" not in d:
        reason, name, dx, dy = _report(str(s.get("last") or ""))
        d["result"] = reason
        d["item"] = name
        run["report"] = {"result":reason,"item":name,"dx":dx,"dy":dy}
        if reason in ("pickup-left","pickup-right","pickup-near"):
            d["drop"] = [a.x+dx, a.y+dy]
        if reason and reason not in _PICKUP and reason not in _MISSES:
            raise _Stop("本次投线未正常开始或已中断 " + reason)
        if reason == "depleted" and d["pool"] not in run["depleted"]:
            run["depleted"].append(d["pool"])
    reason = d["result"]
    item = _net_change(d, counts, given)
    if item is not None:
        run["report"]["confirmed"] = item
        if item not in d["counts"] and item not in given:
            if item not in run["new"]:
                run["new"].append(item)
            run["stale"] = run["here_stale"] = 0
            run["outcome"] = "new"
        else:
            run["duplicates"] += 1
            run["outcome"] = "duplicate"
            run["stale"] += 1
            run["here_stale"] += 1
        run.pop("pending")
        return None
    if reason in _PICKUP:
        command = _pickup(s, a, run, world, opt)
        if command:
            return command
    elif _BITE.search(s.get("fsms") or ""):
        if d.get("watch"):
            raise _Stop("当前投线未结束，已尝试接管一次")
        d["watch"] = True
        d.pop("result", None)
        return "43000:?watch,f"
    elif not reason and not d.get("checked"):
        d["checked"] = True
        return "250:-"
    elif not reason:
        raise _Stop("未收到对应投线结果，且鱼网未变化")
    run["outcome"] = reason or "unconfirmed"
    run["stale"] += 1
    run["here_stale"] += 1
    run["failed"][d["key"]] = run["failed"].get(d["key"], 0) + 1
    run.pop("pending")
    return None


def _fresh(room):
    return {"room":room, "casts":0, "steps":0, "duplicates":0, "stale":0, "here_stale":0,
            "new":[], "banks":[], "depleted":[], "failed":{}, "used":{}}


def _snapshot(run, counts, given, key, pool):
    run["pending"] = {"counts":{k:n for k,n in counts.items() if n}, "given":sorted(given), "roster":sorted(counts),
                      "key":key, "pool":pool}


def _plan(s, m):
    opt = {k:int(m.get(k,v)) for k,v in _LIMITS.items()}
    if not (1 <= opt["min_hp"] <= 99 and 0 <= opt["reserve_silk"] <= 99 and
            1 <= opt["max_casts"] <= 120 and 1 <= opt["max_stale"] <= 40 and
            1 <= opt["max_steps"] <= 500):
        raise _Stop("参数超出允许范围")
    if m.get("boss") not in (None, "plasmidia") or any(
            type(m[k]) is not bool for k in ("single_cast", "trace", "ignore_locked") if k in m):
        raise _Stop("单竿或首领参数无效")
    boss = m.get("boss") == "plasmidia"
    single = boss or m.get("single_cast", False)
    target = _names(m.get("targets",m.get("target")))
    if boss and target:
        raise _Stop("首领不是收集物种，请勿同时指定 targets")
    last = str(s.get("last") or "")
    previous = m.get("angler",{})
    if previous.get("pending") and not previous.get("stop") and _report(last)[0]=="boss-hooked":
        # A cutscene, airborne state or enemy can already be present after the pull.
        previous["outcome"] = "boss-hooked"
        raise _Stop("已拉起生质迪娅，转入首领战")
    a = _actor(s, opt)
    if re.search(r"(?:^|\s)(?:manual menu|safety|input timeout|wrong room|route stopped|error)(?:\s|$)", last):
        raise _Stop("控制器已中断，需重新核对现场")
    counts, known, given = _inventory(s)
    run = m.setdefault("angler", _fresh(a.room))
    if run["room"] != a.room:
        if "pending" in run:
            raise _Stop("投线期间发生换房，无法核对上一次收获")
        run = m["angler"] = _fresh(a.room)
        m["nav"] = {}
    if run.get("stop"):
        raise _Stop(run["stop"])
    if target - counts.keys():
        raise _Stop("指定物种不在当前 fish 明细里")
    world = _world(s)
    if single and not world:
        raise _Stop("单竿模式需要当前房间的完整地形")
    if world and any(r[4] == "hazard" for r in world.window(a.x-.35, a.y-1.5, a.x+.35, a.y+.53)):
        raise _Stop("角色所在区域有静态危险")
    if _at_risk(a, a.x):
        raise _Stop("角色附近存在伤害判定")
    if "pending" in run:
        cmd = _settle(s, a, counts, given, run, world, opt)
        if cmd:
            if run["steps"] >= opt["max_steps"]:
                raise _Stop("本房间操作步数达到上限")
            run["steps"] += 1
            return cmd
    if target and target <= known:
        return "DONE"
    if single and (run["casts"] or run.get("joined")):
        if not boss and not target and run.get("outcome") == "new":
            return "DONE"
        raise _Stop("单竿结束，未确认目标达成 " + run.get("outcome","unknown"))
    if run["steps"] >= opt["max_steps"]:
        raise _Stop("本房间操作步数达到上限")
    run["steps"] += 1
    available = _pools(s,m,counts,known,target)
    if not available:
        return "DONE"
    if sum(counts.values()) >= 99:
        raise _Stop("鱼网已满，请先回盐沫庄园交付")
    if run["casts"] >= opt["max_casts"]:
        raise _Stop("本房间抛竿次数达到上限")
    if run["stale"] >= opt["max_stale"]:
        raise _Stop("连续多竿没有新增物种，请换水域或检查鱼饵")
    if _BITE.search(s.get("fsms") or ""):
        if run.get("joined"):
            raise _Stop("仍有未完成的投线")
        run["joined"] = True
        _snapshot(run, counts, given, "existing", "")
        run["pending"]["watch"] = True
        return ("trace " if m.get("trace") else "") + "43000:?watch,f"
    if a.silk < 1 + opt["reserve_silk"]:
        raise _Stop("灵丝不足或未读到丝量，保留现有资源")
    if not a.ready:
        run["locks"] = run.get("locks", 0) + 1
        if run["locks"] > 4:
            raise _Stop("角色尚未恢复控制")
        return "220:-"
    run["locks"] = 0
    slot = s["waters"].get("slot")
    tool = next((t for t in (s.get("bag") or {}).get("tools",[]) if t.get("name")=="Linecaster"), None)
    if not tool or tool.get("owned") is not True or tool.get("equipped") is not True:
        raise _Stop("请在长椅装备投线器")
    if slot not in ("f","uf","df"):
        if slot is None and run.get("slotwait",0) < 2:
            run["slotwait"] = run.get("slotwait",0)+1
            return "220:-"
        raise _Stop("没有确认可用的投线器槽位")
    run["slotwait"] = 0
    if not a.side:
        raise _Stop("无法确认人物朝向")
    if single and "bank" in run:
        raise _Stop("单竿模式不能接续换岸导航")
    if "bank" in run:
        cmd = _navigate(s,m,a,world,run,opt)
        if cmd:
            return cmd

    choices = _casts(a,available,world,run,a.x,a.y)
    cannot_press = slot != "f" and a.near.get("prompt")
    if cannot_press:
        raise _Stop("附近存在交互提示，方向槽投线可能误触")
    if single:
        choices = [choice for choice in choices if choice[3] == a.side]
        if not choices:
            raise _Stop("单竿模式当前朝向无安全落点，请核对岸边和朝向")
    current = None
    for choice in choices:
        side = choice[3]
        if a.side == side or _step(a,side,.30,world):
            current = choice
            break
    if current is None or (run["here_stale"] >= 3 and run["used"].get(current[2], 0)):
        option = _bank(a,available,world,run) if len(run["banks"]) < 3 else None
        if option:
            _, x, y, bank = option
            run["bank"] = [x, y, bank]
            m["nav"] = {}
            cmd = _navigate(s,m,a,world,run,opt)
            if cmd:
                return cmd
        if current is None:
            if all(p[0] in run["depleted"] for p in available):
                raise _Stop("可用鱼群已经枯竭，请换房间")
            raise _Stop("没有安全投线角度或相邻岸边，请换钓点")

    _, pool, key, side, distance, landing = current
    if side != a.side:
        run["turns"] = run.get("turns",0)+1
        if run["turns"] > 3:
            raise _Stop("无法稳定转向投线")
        return _bounds(a,opt) + _step(a,side,.30,world)
    run["turns"] = 0
    run["casts"] += 1
    run["used"][key] = run["used"].get(key,0)+1
    run["aim"] = {"pool":pool,"side":side,"range":distance,"landing_x":landing}
    _snapshot(run, counts, given, key, pool)
    return _bounds(a,opt) + ("trace " if m.get("trace") else "") + "43000:?auto," + distance


def plan(s, m) -> str:
    """Plan one controller segment. Re-observe after each segment, including a turn.

    m may include targets (IDs, display names or exact item names), ignore_locked,
    min_hp, reserve_silk, max_casts, max_stale and max_steps. single_cast keeps the
    current bank and facing. boss="plasmidia" requires the active special pool.
    trace requests the host's normal input trace for the cast. Use fresh m per run.
    """
    try:
        return _plan(s, m)
    except _Stop as exc:
        reason = str(exc)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        reason = "快照或计划参数不完整，请重新采集"
    if isinstance(m, dict) and isinstance(m.get("angler"),dict):
        m["angler"]["stop"] = reason
    return "STOP " + reason
