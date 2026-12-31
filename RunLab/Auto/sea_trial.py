"""Stateless I/O boundary: only inspect supplied snapshots, never send buttons."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re

ROOM = "Bay_Fort_08"
OBSERVE = "room scan near read=HeroCorpse,bayFort08_battleCompleted"
IDLE = ("Jump In Setup", "Fly In Ready", "Dormant", "Death", "Dead", "Inactive")
CONTROL = re.compile(r"^([-\d.]+),([-\d.]+) Battle Scene/Wave ([123])/(Bay Pirate [^/|]+)\|Control\|([^|]+)$")
LOCAL_CONTROL = re.compile(r"^([-\d.]+),([-\d.]+) (Bay Pirate (?:Hulk|Cannon|Hookshot(?: \(1\))?))\|Control\|([^|]+)$")
COCOON = re.compile(r"^([-\d.]+),([-\d.]+) Hornet Cocoon Corpse(?:\(Clone\))?\|Break\|Init$")
CONTINUE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
LEFT, RIGHT = 42.45, 71.16


def xy(v):
    x, y = map(float, v.split(",") if isinstance(v, str) else v)
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError()
    return x, y


def side(dx):
    return "r" if dx > 0 else "l"


def opposite(d):
    return "l" if d == "r" else "r"


@dataclass(frozen=True)
class Enemy:
    wave: int
    name: str
    action: str
    x: float
    y: float
    hp: int


def recognize(s):
    """The same Hookshot name appears in waves 1 and 2. Match by name and position."""
    enemies, cocoon = [], None
    live = [(f["name"], *xy(f["xy"]), f["hp"]) for f in s["room"]["foes"]
            if f["live"] is True and f["hp"] > 0]
    lines = s["fsms"].splitlines()
    local = not lines
    if local:
        lines = s["near"].get("active",[])
    for line in lines:
        m = CONTROL.fullmatch(line.strip())
        loc = LOCAL_CONTROL.fullmatch(line.strip()) if local else None
        if not m and not loc:
            corpse = COCOON.fullmatch(line.strip())
            if corpse:
                cocoon = xy(corpse.groups())
            continue
        if m:
            a, b, wave, name, action = m.groups()
        else:
            a, b, name, action = loc.groups()
            if name.endswith("Hulk"):
                wave=3
            elif name.endswith("Cannon"):
                wave=2
            else:
                wave=1 if any(f[0]=="Bay Pirate Hookshot" or
                        f[0].startswith("Bay Pirate Hookshot") and f[1:3]==(46.38,4.65) for f in live) else 2
        if action in IDLE:
            continue
        x, y = xy((a, b))
        best = min(((math.hypot(u-x, v-y), hp) for label, u, v, hp in live if label == name),
                   default=(math.inf, 0))
        if best[0] <= 1.8:
            enemies.append(Enemy(int(wave), name, action, x, y, int(best[1])))
    # The local 21-unit scan may omit distant foes. Never count an omitted enemy as dead.
    if enemies and not local:
        first = min(e.wave for e in enemies)
        enemies = [e for e in enemies if e.wave == first]
    return enemies, cocoon


class Fight:
    def __init__(self, s, memo):
        self.s, self.m = s, memo
        q, room = s["state"], s["room"]
        self.x, self.y = xy(q["xy"])
        self.vx, self.vy = xy(q["velocity"])
        self.raw = q["state"]
        self.hp, self.silk = map(int, re.search(r"\bhp(\d+)/\d+ silk(\d+)\b", self.raw).groups())
        self.flags = q["flags"]
        self.floor = "G" in self.flags
        self.player = room["player"]
        self.time = float(room["timer"])
        self.foes, self.cocoon = recognize(s)
        self.foes.sort(key=lambda e: math.hypot(e.x-self.x, e.y-self.y))
        self.inward = "r" if self.x < 56.8 else "l"
        self.auto = q.get("autoPaused") is True and "PAUSED/pause" in self.raw
        self.facing = "r" if re.search(r"(?:g|air)>", self.raw) else "l"

    def offer(self, reason, keys):
        self.m["reason"] = reason
        self.m["wave"] = self.foes[0].wave if self.foes else 0
        # Check again before a follow-up attack if death occurred during the approach.
        guarded = " ".join("check=41.7,72,3.4,23,1,0 " + key for key in keys.split())
        return f"here={ROOM} {guarded}"

    def wait(self, reason):
        return self.offer(reason, "100:-")

    def space(self, direction):
        return RIGHT-self.x if direction == "r" else self.x-LEFT

    def jump(self, d, reason):
        self.m["jump"] = self.time
        self.m["cross"] = d
        return self.offer(reason, f"340:{d}j")

    def dodge(self, enemy_x, reason, overhead=False):
        toward = side(enemy_x - self.x)
        away = opposite(toward)
        if overhead and self.floor:
            d = away if self.space(away) >= 4 else self.inward
            return self.offer(reason, f"230:{d}")
        if self.floor:
            d = self.inward if self.space(away) < 5.5 else away
            return self.jump(d, reason)
        return self.air(toward, reason)

    def air(self, toward, reason):
        d = self.m.get("cross", self.inward)
        if not d:
            d = toward if self.space(toward) >= 6 else self.inward
        if self.space(d) < 2.5:
            d = self.inward
        if self.vy > 4 and self.time-self.m.get("jump", -10) < .35:
            return self.offer(reason, f"100:{d}")
        if (self.player.get("hasDoubleJump") is True and not self.m.get("double") and
                self.time-self.m.get("jump", -10) >= .35 and self.y < 11.3):
            self.m["double"] = True
            if self.m.get("vertical", -1) > self.time:
                return self.offer("踏击落地前再直跳", "330:j")
            return self.offer(reason, f"355:{d}j")
        if (self.player.get("hasDash") is True and self.y >= 8 and self.space(d) > 8.5
                and not self.m.get("dash") and (self.vy < 5 or self.y > 11.3)):
            self.m["dash"] = True
            return self.offer(reason, f"320:{d}c")
        return self.offer(reason, f"145:{d}")

    def recover(self):
        progress = self.s["progress"]
        if progress.get("HeroCorpseScene") not in (None, "", ROOM):
            return "STOP 丝茧位于其他房间"
        if not self.cocoon:
            return "STOP 有待取回的丝茧但未定位"
        cx, cy = self.cocoon
        dx, dy = cx-self.x, cy-self.y
        if not 42 <= cx <= 71.6 or not 3 < cy < 16:
            return "STOP 丝茧位置超出已知区域"
        d = side(dx)
        if abs(dx) >= 9 and self.floor and self.player.get("hasDash") is True:
            return self.offer("接近丝茧", f"340:{d}c")
        if self.floor and 3.7 <= abs(dx) <= 5.7 and 2 <= dy <= 4.2:
            return self.offer("横跳取回丝茧", f"205:{d}j 105:{d}ja 160:{d}")
        if abs(dx) > 2.0:
            ms = min(290, max(100, int((abs(dx)-.9)*1000/8.25)))
            return self.offer("对齐丝茧", f"{ms}:{d}")
        if dy > 2.25 and self.floor:
            steer = d if abs(dx) > .8 else ""
            return self.offer("起跳上挑丝茧", f"155:{steer}j 135:jua")
        return self.offer("挥针取回丝茧", "135:ua" if dy > .55 else "135:a")

    def projectile(self):
        for item in self.s["near"].get("samples", []):
            if not item.get("risk") or not item.get("xy"):
                continue
            if str(item.get("layer")) not in ("12", "22", "Projectiles", "Enemy Attack") and not any(
                    token in item.get("name", "").lower() for token in ("cannonball", "bullet", "projectile")):
                continue
            x, y = xy(item["xy"])
            vx, vy = xy(item.get("vel") or (0, 0))
            w, h = xy(item.get("size") or (1, 1))
            for dt in (0., .09, .18, .27):
                if (abs(x-self.x + (vx-self.vx)*dt) <= w*.5+1.15 and
                        abs(y-self.y+.5 + (vy-self.vy)*dt) <= h*.5+1.3):
                    return self.dodge(x, "避开弹道", vy < -6 and y > self.y+2)
        return None

    def fire(self, d, lift=False, pair=False):
        self.m["next_shot"] = self.time + (1.06 if pair else .98 if lift else .73)
        self.m["casting"] = self.time + (.70 if lift else .46)
        if lift:
            return self.offer("跳射炮兵", f"245:{d}j 140:{d}f")
        keys = "135:f" if d == self.facing else f"100:{d} 135:f"
        return self.offer("双目标飞针" if pair else "同向飞针", keys)

    def hulk(self, e):
        dx, dy = e.x-self.x, e.y-self.y
        d, gap, a = side(dx), abs(dx), e.action.lower()
        if not self.floor:
            if a == "idle" and gap > 8.5:
                return self.wait("落在巨汉攻击范围外")
            if abs(dx) < 2.4 and dy < -3.85 and self.vy < 3 and "A" not in self.flags:
                return self.offer("巨汉上方下劈", "135:da")
            return self.air(d, "空中越过巨汉")
        if a in ("jump in", "land", "roar") and gap >= 12:
            if self.can_shoot and gap < 19 and dy < 6.2:
                return self.fire(d)
            if self.facing != d:
                return self.offer("转向入场巨汉", f"100:{d}")
            return self.wait("等待巨汉落地或吼叫结束")
        if a == "stomp antic" and dy > 3:
            # hulkescape2 -> hulkhop: leave the landing lane, then go straight up.
            away = opposite(d)
            self.m.update(jump=self.time, vertical=self.time+.78, cross=away)
            keys = f"180:{away}j 195:j" if self.space(away) > 2 else "375:j"
            return self.offer("跃砸前向外起跳", keys)
        if "stab" in a and gap < 10:
            away = opposite(d)
            return self.jump(away if self.space(away) > 3.8 else "", "突刺前向外起跳")
        if any(word in a for word in ("leap", "in air", "jump")) and (dy > 3.2 or "antic" in a):
            # Move out of the projected landing lane. Do not jump into a rising body.
            return self.dodge(e.x, "横移避开跃砸", True)
        if ("run to stomp" in a or "charge" in a or ("stomp" in a and "end" not in a) or gap < 5.8):
            if gap > 17.5 and self.can_shoot and dy < 3:
                return self.fire(d)
            if "run to stomp" in a and gap < 14.2:
                self.m.update(jump=self.time, cross=d)
                return self.offer("踏击近身先直跳", "350:j")
            return self.jump(d if self.space(d) > 7 else self.inward, "踏击前跨越")
        if self.can_shoot and gap < 19:
            return self.fire(d)
        if self.time < self.m.get("casting", -1):
            return self.wait("等待巨汉飞针出手")
        if gap < 10:
            return self.jump(d, "准备下劈")
        return self.offer("保持巨汉间距", f"165:{d}")

    @property
    def can_shoot(self):
        return (self.silk >= 4 and self.time >= self.m.get("next_shot", -1)
                and "A" not in self.flags and " atk" not in self.raw and "D" not in self.flags)

    def fight(self):
        danger = self.projectile()
        if danger:
            return danger
        if not self.foes:
            count = self.m.get("quiet", 0)+1
            self.m["quiet"] = count
            if count > 24:
                return "STOP 未确认敌人或试炼结束"
            queued = [f["name"] for f in self.s["room"]["foes"] if f["live"] and f["hp"] > 0]
            if (self.floor and queued == ["Bay Pirate Hulk"]
                    and "Wave 3/Bay Pirate Hulk|Control|Jump In Setup" in self.s["fsms"]):
                if self.x > 49.5 or self.x < 47.35:
                    dx = 48.35-self.x
                    ms = max(100, min(270, int(1000*abs(dx)/8.25)))
                    return self.offer("巨汉进场前留出距离", f"{ms}:{side(dx)}")
                if self.facing == "l" and self.x < 48.55:
                    return self.offer("面向巨汉入场位置", "100:r")
            return self.wait("等待下一波")
        self.m["quiet"] = 0
        if self.foes[0].wave == 3:
            return self.hulk(self.foes[0])
        hooks = [e for e in self.foes if "Hookshot" in e.name]
        cannon = next((e for e in self.foes if "Cannon" in e.name), None)
        for enemy in hooks:
            dx, dy = enemy.x-self.x, enemy.y-self.y
            act = enemy.action
            if abs(dx) < 6.4 and ("Downslash" in act or act in ("Slash Jump Antic", "In Air")) and dy > 1.3:
                return self.dodge(enemy.x, "躲避下劈", True)
            if abs(dx) < 7.1 and (act.startswith(("Downslash", "WildSlash")) or
                                 act in ("Slash Antic", "Slash", "Slash Jump Antic")):
                return self.dodge(enemy.x, "躲避横斩")
        if not self.floor and self.m.get("cross"):
            if any(abs(e.x-self.x) < 2.6 and self.y-e.y > 2.4 for e in hooks) and self.vy < 2:
                return self.offer("空中下劈", "130:da")
            if ((self.y < 11.3 and not self.m.get("double")) or
                    (self.y >= 11.3 and not self.m.get("dash"))):
                return self.air(self.m["cross"], "再跳避斩")
        targets = [e for e in hooks if 3.2 < abs(e.x-self.x) < 18 and abs(e.y-self.y) <= 1.65]
        lift = (cannon and self.floor and cannon.hp > 19 and 2.3 <= cannon.y-self.y <= 6.8
                and 3 <= abs(cannon.x-self.x) < 13)
        if self.time < self.m.get("casting", -1):
            return self.wait("等待飞针出手")
        if self.can_shoot:
            if targets:
                d = side(targets[0].x-self.x)
                pair = (self.floor and len(targets) >= 2
                        and all(side(t.x-self.x) == d for t in targets))
                return self.fire(d, pair=pair)
            if lift:
                return self.fire(side(cannon.x-self.x), True)
        elif (targets or lift) and self.silk >= 4:
            return self.wait("等待挥针收招")
        enemy = self.foes[0]
        dx, dy = enemy.x-self.x, enemy.y-self.y
        d = side(dx)
        if cannon and not hooks and self.player.get("hasHarpoonDash") is True and 1 <= self.silk < 4:
            if not self.floor and abs(dy) <= 1.55 and 5.4 <= abs(dx) <= 10.4 and self.time >= self.m.get("pull", -1):
                self.m["pull"] = self.time + .78
                return self.offer("同高勾近炮兵", f"235:{d}s")
            if self.floor and 7.5 < abs(dx) < 13.5 and 2.3 < dy < 6.4:
                return self.offer("跳至炮兵高度", f"245:{d}j")
        if abs(dx) < 2.6 and dy > 1.25:
            return self.offer("近身上挑", "135:ua" if dy < 3.1 or not self.floor else "150:j 135:jua")
        if abs(dx) < 3.65 and dy < -2.25 and not self.floor:
            return self.offer("近身下劈", "135:da")
        if "Cannon" in enemy.name and self.floor and dy >= 2.1 and abs(dx) < 7.3:
            return self.offer("跳击炮兵", f"230:{d}j 135:{d}ja")
        if abs(dx) < 4:
            return self.offer("近身挥针", "135:a" if d == self.facing else f"135:{d}a")
        if self.floor and abs(dx) < 7 and "Hookshot" in enemy.name:
            return self.jump(d, "靠近钩索兵")
        return self.offer("走近敌人", f"175:{d}")


def plan(s, memory):
    """First check death/menus, then corpse, then wave-specific evidence. No I/O."""
    try:
        q, r, near = s["state"], s["room"], s["near"]
        raw, enabled = q["state"], set(r["enabledStates"])
        if (q["scene"] != ROOM or r["scene"] != ROOM or near["scene"] != ROOM or
                not raw.startswith(ROOM+" ") or " Seafarer " not in raw or
                r.get("movement") != "native" or r["player"]["mode"] != "Off"):
            return "STOP 非远航者试炼"
        if (q.get("connected") is not True or q.get("current") or q.get("key") or q.get("remaining") or
                re.search(r"manual menu|safety |disconnect|input timeout|wrong room|route stopped", s.get("last", ""), re.I)):
            return "STOP 断开、忙碌或上一段已中止"
        if (enabled & {"dead", "hazardDeath", "hazardRespawning", "transitioning", "swimming", "inAcid"}
                or q.get("hp", 1) <= 0 or r["player"].get("health", 1) <= 0
                or set(q["flags"]) & set("HS")
                or re.search(r"\b(?:hp0/|dead|hazard|trans|swim|LOADING|EXITING_LEVEL|ENTERING_LEVEL)",
                             raw+" "+r["state"]+" "+near.get("status", ""))):
            return "STOP 死亡、复位或转场"
        auto = q.get("autoPaused") is True and " PAUSED/pause " in raw and raw.rstrip().endswith(CONTINUE)
        if (not auto and (" PLAYING " not in raw or "/pause" in raw or q.get("paused"))) or re.search(
                "Options|Remap|SaveProfile|ClearSave|Delete|Quit|Inventory", raw):
            return "STOP 手动暂停或菜单"
        m = memory.setdefault("sea_trial", {})
        if type(q["frame"]) is not int or q["frame"] <= m.get("frame", -1):
            return "STOP 观测帧未更新"
        actor = Fight(s, m)
        if (actor.hp < 1 or not math.isfinite(actor.time) or
                not LEFT-.7 <= actor.x <= RIGHT+.7 or not 3.4 <= actor.y <= 23 or
                math.dist((actor.x, actor.y), xy(near["here"])) > 2.75):
            return "STOP 状态或位置过期"
        m.update(frame=q["frame"], hp=actor.hp, silk=actor.silk)
        if actor.floor:
            m.update(double=False, dash=False, cross="", vertical=-1)
        elif "2" in actor.flags or "doubleJumping" in enabled:
            m["double"] = True
        if "D" in actor.flags or "dashing" in enabled:
            m["dash"] = True
        outstanding = s["progress"]["HeroCorpseMoneyPool"]
        if actor.cocoon or outstanding > 0:
            if not auto and (" lock " in raw or "!" in actor.flags):
                return actor.wait("回控后取回丝茧")
            return actor.recover()
        if s["progress"]["bayFort08_battleCompleted"] is True:
            return "DONE"
        if "!" in actor.flags or "B" in actor.flags or (" lock " in raw and not auto):
            return actor.wait("等待回控")
        return actor.fight()
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OverflowError):
        return "STOP 试炼观测不完整"
