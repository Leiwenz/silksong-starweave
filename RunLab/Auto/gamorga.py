"""Gamorga to first voyage. Pure planner: only the caller's route memory changes."""

from math import isfinite
import re

OBSERVE = "room near scan journal bag read=BaySub,BlueWhale,respawn,hasSuperJump,HeroCorpseMoneyPool"
ISLAND = "Bay_Island"
LAB = "Bay_Island_Lab"
BASE = "Bay_Island_Basement"
ESCAPE = BASE + "_03"
SUB = "Bay_Submersible"
KEY = "Bay Island Lab Key"
ROOMS = {ISLAND, LAB, BASE, BASE + "_boss", ESCAPE, SUB}
UP = "65:u 144:-"
OK = "65:z 144:-"


def _xy(value):
    if isinstance(value, str):
        value = value.split(",")
    x, y = map(float, value)
    if not isfinite(x) or not isfinite(y):
        raise ValueError("坐标无效")
    return x, y


def _open_wheels(text):
    # The order of the machines is not the order of the cog lever names.
    return {int(n) for n in re.findall(
        r"(?:^|[ /])cog_lever_([123])\|Control\|Open Mechanism[ \t\r]*$", text, re.M)}


def _defeated(journal):
    """The journal lists only incomplete entries. An empty file proves nothing."""
    entries = journal.get("entries")
    return (isinstance(entries, list) and journal.get("all", 0) > 0 and
            journal.get("complete", 0) > 0 and
            len(entries) == journal["all"] - journal["complete"] and
            all(e.get("name") and e["name"] != "Blueblood Whale" for e in entries))


def plan(s, m):
    """Return one finite controller segment, STOP + reason, or observed DONE."""
    try:
        p = s.get("progress") or {}
        if p.get("BaySubmersibleDidFirstTravel") is True:
            if p.get("UnlockedBaySubmersible") is False:
                return "STOP 潜艇解锁和首航标记互相矛盾"
            return "DONE"
        q = s["state"]
        scene = q["scene"]
        raw = q["state"]
        if scene not in ROOMS or not raw.startswith(scene + " "):
            return "STOP 当前不在加莫加至潜艇的实录路线内"
        last = str(s.get("last", "")).lower()
        if any(word in last for word in ("manual menu", "safety ", "input timeout", "wrong room", "error ", "disconnect")):
            return "STOP 上段输入已被安全机制中止，请先检查当前画面"
        if q.get("connected") is False or q.get("current") or q.get("remaining"):
            return "STOP 控制器离线或仍有未完成输入"
        paused = "PAUSED" in raw or "/pause" in raw
        if paused and not (q.get("autoPaused") and re.search(
                r"/NewPauseMenuScreen/Container/Controls/(Continue|Options)Button\s*$", raw)):
            return "STOP 手动暂停，等待接管"
        if (not paused and " PLAYING " not in raw) or re.search(
                r"OptionsMenu|OptionsScreen|Remap|Quit|ExitTo|SaveProfile|Delete|ClearSave|MainMenu|Inventory", raw):
            return "STOP 拒绝菜单或非游玩状态"
        if p.get("BaySubmersibleDidFirstTravel") is not False:
            return "STOP 缺少明确首航标记"
        if p.get("HeroCorpseMoneyPool", 0) > 0:
            return "STOP 请先取回遗失念珠的丝茧"
        room, near = s["room"], s["near"]
        if room.get("scene") != scene or near.get("scene") != scene:
            return "STOP 房间与观测不一致"
        if " dead" in raw or " hazard" in raw or "H" in q.get("flags", ""):
            return "STOP 角色已死亡或正在危险重生"
        if room.get("player", {}).get("mode", "Off") not in ("Off", "None", 0, False):
            return "STOP 此路线不用于永久死亡模式"
        mem = m.setdefault("gamorga", {})
        if mem.get("room") != scene:
            mem["room"] = scene
            mem["pending"] = ""
        if "route stopped" in last:
            mem["pending"] = ""
            mem["misses"] = mem.get("misses", 0) + 1
            if mem["misses"] >= 3:
                return "STOP 连续三次没有落在指定区域"
        else:
            mem["misses"] = 0
        return _Route(s, mem, paused).next()
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
        return "STOP 缺少有效的状态、坐标或进度观测"


class _Route:
    def __init__(self, s, memory, paused):
        self.s, self.m = s, memory
        self.room, self.near, self.p = s["room"], s["near"], s["progress"]
        self.player = self.room["player"]
        q = s["state"]
        self.scene, raw = q["scene"], q["state"]
        self.x, self.y = _xy(q["xy"])
        if self.near.get("here"):
            x, y = _xy(self.near["here"])
            if abs(x - self.x) > 2.5 or abs(y - self.y) > 2.5:
                raise ValueError("位置过期")
        stat = re.search(r"\bhp(\d+)/(\d+) silk(\d+)\b", raw)
        self.hp, self.maxhp, self.silk = map(int, stat.groups())
        flags = q.get("flags", "")
        self.ground = "G" in flags or " g>" in raw or " g<" in raw
        self.swim = "S" in flags or " swim" in raw
        self.lock = " lock " in raw and not paused
        self.trans = " trans" in raw
        self.prompt = self.near.get("prompt") is True
        self.before = memory.get("pending", "")
        self.danger = False
        for item in self.near.get("samples", []):
            if item.get("risk", 0) > 0:
                x, y = _xy(item["xy"])
                if (x-self.x)**2 + (y-self.y)**2 < 16:
                    self.danger = True
                    break

    def step(self, tag, buttons, limit=4, pending=""):
        """A failed segment costs one attempt even when the avatar never moves."""
        tries = self.m.setdefault("tries", {})
        tries[tag] = tries.get(tag, 0) + 1
        self.m["phase"] = tag
        if tries[tag] > limit or sum(tries.values()) > 175:
            return "STOP 重试上限，当前阶段 " + tag
        self.m["pending"] = pending
        return buttons

    def check(self, left, right, bottom, top, hp=4, ground=1):
        return f"check={left},{right},{bottom},{top},{hp},{ground}"

    def align(self, tag, target, ms=1100):
        return self.step(tag, f"{ms}:~{target} 245:-", 5)

    def wait(self, tag, limit=4, pending=""):
        return self.step(tag, "520:-", limit, pending)

    def missing(self, *names):
        return any(self.player.get(n, self.p.get(n)) is False for n in names)

    def next(self):
        if self.hp <= 2:
            return "STOP 生命不超过两格，停止冒险"
        if self.trans:
            return self.wait("过场等待")
        if self.scene == SUB:
            return self.sub()
        if self.scene == ESCAPE and self.p.get("UnlockedBaySubmersible") is True:
            return self.hatch()
        if self.p.get("UnlockedBaySubmersible") is not False:
            return "STOP 当前潜艇解锁状态与路线起点不符"
        if self.scene in (BASE, BASE+"_boss") and self.y < 32:
            return self.laks()
        if self.ground and not self.lock and self.hp <= self.maxhp-3 and self.silk >= 9 and not self.danger:
            return self.step("落地缚丝", "1440:b 510:-", 5)
        if self.hp < 4:
            return "STOP 低血且没有安全缚丝窗口"
        if self.scene in (ISLAND, LAB):
            items = self.s["bag"]["items"]
            self.key = any(o.get("name") == KEY and o.get("n", 0) > 0 for o in items)
            if self.scene == LAB:
                return self.lab()
            return self.island()
        if self.scene == BASE:
            return self.basement()
        if self.scene == ESCAPE:
            return self.escape()
        return "STOP 未识别的战斗场景位置"

    def wheel(self, number, target, left, right, height):
        # Face the actual lever without continuing to walk off the platform.
        turn = "r" if self.x < target else "l"
        guard = self.check(left, right, height-1, height+1)
        return self.step(f"转轮{number}", f"{guard} 72:{turn}a 165:- 1830:* 350:-", 3)

    def island(self):
        x, y = self.x, self.y
        opened = _open_wheels(self.s.get("fsms", "") + "\n" + "\n".join(self.near.get("active", [])))
        powered = opened == {1, 2, 3}
        east = 1 in opened and 3 in opened and 2 not in opened
        if self.before == "floor" and 323 <= x <= 330 and 9 <= y <= 12:
            if self.lock:
                delay = 4200 if self.m.get("tries",{}).get("确认研究者钥匙") else 940
                return self.step("确认研究者钥匙", self.check(323,330,9,12)+" "+OK+f" {delay}:-", 2, "floor")
            if not self.key:
                self.m["floor_used"] = True
                return self.step("穿过已开地板", "580:l:x<322.61 6300:-:in=Bay_Island_Basement 1700:-:control", 2)
        if self.m.get("floor_used") and not self.key and not self.lock and 317 <= x <= 330 and 9 <= y <= 12:
            return self.step("重新对准地下入口", "1080:~322.52 4600:-:in=Bay_Island_Basement 800:-:control", 2)
        if self.before == "tower" and 320 <= x <= 326 and 130 <= y <= 134 and self.lock:
            return self.step("门前对话", self.check(320,326,130,134)+" "+OK+" 480:-", 5, "tower")
        if 198 <= x <= 209 and 5 < y < 10 and self.lock:
            if self.hp < self.maxhp or self.silk < 9:
                return self.wait("船边休息")
            return self.step("离开船边长椅", "412:r 380:-:control", 3)
        if self.lock and not self.swim:
            return self.wait("岛上等待恢复控制")
        if self.missing("hasDash", "hasDoubleJump"):
            return "STOP 实录跳跃需要冲刺及二段跳"
        if not self.key and self.missing("hasHarpoonDash","hasBrolly","hasWalljump","hasSuperJump"):
            return "STOP 高台路线所需原生移动能力未齐"
        if self.key and 319 <= x <= 330 and 130 <= y <= 134 and self.ground:
            if self.missing("hasHarpoonDash","hasBrolly") or self.silk < 1:
                return "STOP 返回船边需要原生钩爪、开伞能力和丝"
            return self.step("实验室返航台", self.check(319,330,130,134) +
                " 945:l:x<314.9 421:lj 69:l 452:lj 65:l 413:lc 68:l 458:ls 11400:lj:x<203.7 5400:-:land 740:~203.71 235:-", 2)
        if 322 <= x <= 330 and 100 <= y < 114 and not self.ground:
            if y < 105.2:
                return self.step("右壁补跳", "193:r 398:rj 120:r 389:rj 120:r 366:rj 96:r 364:rj 92:r 362:rj 85:r 351:rj 129:r", 2)
            return self.step("切入窄道", self.check(322,330,100,114,5,0) +
                " 79:r 395:lj 73:l 350:rj 116:r 350:rj 115:r 366:rj 120:r 375:rj 110:r 365:rj 497:r 1400:~335.72 318:-", 3)
        if self.swim and 386 < x <= 505:
            if x > 445:
                return self.step("外海落水回撤", "371:lj 433:lc 469:ls 484:lj 268:la 465:lj 69:l 370:lj 565:lc 410:ls 392:lj 435:l 1640:~420.37 485:-", 2)
            if x > 410:
                return self.step("水面退回西岸", "295:lj 69:l 388:lj 895:l 315:lj 65:l 418:lj 513:lc 446:ls 778:l 405:lj 92:l 387:lj 550:lc 919:~383.82 380:-", 3)
            return self.step("上岸回竖井", "337:lj 70:l 407:lj 370:lc 3970:lc:x<328.8 1170:~323.52 510:-", 4)
        if not self.ground:
            return self.step("岛上等落地", "1120:-:land 110:-", 6)
        if 197 <= x <= 392 and 5 <= y <= 16:
            return self.shore()
        if 332 <= x <= 339 and 40 <= y <= 43:
            if self.silk < 1:
                return "STOP 竖井第二跳缺少丝"
            side = ("817:r 248:rc 670:~349.93 310:-" if 1 not in opened or east
                    else "768:l 315:lc 473:*l 550:~322.0 270:-")
            return self.step("上竖井", "640:~335.28 240:- "+self.check(334.5,336,40,43,5)+" 4250:%71.37 "+side, 6)
        if 343 <= x <= 357 and 66 <= y <= 69:
            if 1 not in opened:
                if x < 348 or x > 355.5:
                    return self.align("靠近中央转轮",349.4)
                return self.wheel(1,352.68,348,355.5,67.64)
            if east:
                return self.step("上东侧平台", "850:~349.32 230:- "+self.check(348.4,350.2,66,69,5)+
                    " 305:j 147:uja 62:- 385:uja 320:r 302:rj 93:r 436:rj 1080:*r:x>363 360:-")
            return self.step("左穿中央平台", "100:lj 245:lc 323:lja 157:l 147:lja 91:l 298:lja 420:~323 240:-")
        if 317 <= x <= 340 and 65 <= y <= 68.5:
            if self.hp <= 5 or self.silk < 1 or east or 1 not in opened:
                return self.step("下井换线", "1710:~335.64 1520:-:land 162:- 400:lc 576:~322.73 1560:-:land 380:-")
            return self.step("越过地刺", "1240:~320.85 420:- "+self.check(320.1,321.5,65,68,5)+
                " 4200:%83.54 716:l 446:lj 75:l 283:lc 334:l 510:-")
        if 254 <= x <= 316 and 86 <= y <= 90:
            if 3 not in opened:
                if x > 296:
                    return self.step("去西侧转轮", "860:lc:x<298.9 400:lj 70:lua 295:lc 420:lj 150:ls 330:ls 1440:*l:x<264.2 420:-")
                if x > 265 or x < 256:
                    return self.align("靠近西侧转轮",264.1,3100)
                return self.wheel(3,260.31,256,265,87.91)
            if x < 287:
                return self.step("离开西侧转轮", "427:rj 255:rc 120:ra 380:rj 500:rs 840:rc:x>307.7 810:~308.3 360:-")
            if not powered or self.hp <= 5:
                return self.step("回到中央平台", "920:rc:x>311.9 1310:r:x>322.32 1100:~323.4 420:-")
            return self.step("攀右侧竖壁", "1500:~310.44 110:- "+self.check(309.7,311.2,86,89,6)+
                " 398:rj 440:rc 365:rj 135:ua 290:r:wall 366:rj 120:r 374:rj 111:r 357:rj 98:r 355:rj", 3)
        if 358 <= x <= 376 and 77 <= y <= 81:
            return self.step("登东侧高台", "231:j 166:uja 74:- 277:j 183:ua 620:- 1112:*r:x>368.53 417:rj 68:r 370:rj 520:rc 620:*r 380:-")
        if 382 <= x <= 397 and 84 <= y <= 87:
            if self.silk < 1 or self.hp < 6:
                return "STOP 跨海前需要丝和至少六格生命"
            return self.step("东侧高台开伞", "1540:~394.5 105:- "+self.check(393.6,395.4,84,87,6)+
                " 425:rj 72:r 455:rj 65:r 432:rc 56:r 464:rs 10200:rj:x>482.2 7500:-:land 430:-", 3)
        if 479 <= x <= 505 and 16 <= y <= 20:
            if 2 not in opened:
                if not 490 <= x <= 498:
                    return self.align("靠近东侧转轮",491.9,1500)
                return self.wheel(2,495.24,490,498,18.08)
            return self.step("离开外海小岛", "440:lj 580:*l 292:lj 165:uja 57:l 379:lja 395:lc 54:l 480:ls 6600:lj:x<398.8 1900:l:x<388 1660:-:land", 2)
        if 439 <= x <= 446 and 7 <= y <= 10:
            return self.step("海面礁石回岸", "394:lj 63:l 370:lj 446:lc 298:l 346:lj 57:l 370:lj 520:lc 478:ls 809:l 389:lj 90:l 402:lj 350:lc 810:~384.19 410:-", 2)
        if 423 <= x <= 432 and 9 <= y <= 12:
            return self.step("中间礁石回岸", "295:lj 69:l 388:lj 895:l 315:lj 65:l 418:lj 513:lc 446:ls 778:l 405:lj 92:l 387:lj 550:lc 919:~383.82 380:-", 2)
        if 328 < x <= 341 and 125 <= y < 129:
            return self.step("登塔顶", "289:j 119:lj 75:l 389:lj 1340:~323.01 548:-")
        if 319 <= x <= 328 and 130 <= y <= 134:
            if not powered:
                return "STOP 塔顶未观察到三处转轮全部 Open Mechanism"
            if not 321.5 <= x <= 324.8:
                return self.align("塔顶门前",323.01)
            return self.step("打开实验室", self.check(321.5,324.8,130,134)+" "+UP+
                " 3200:-:in=Bay_Island_Lab 1100:-:control", 3, "tower")
        return "STOP 岛上未识别的平台，需重新定位"

    def shore(self):
        x, y = self.x, self.y
        if self.hp <= 5 or (not self.key and self.silk < 4):
            if x > 293:
                return self.step("回船越过南岸", "287:lj 512:lc 166:lj 520:lc:x<296.6 350:lj 360:lc 2350:lc:x<241 390:lj 630:lc:x<220.9 420:-")
            if x > 209:
                return self.step("退回船边", "2550:lc:x<218.3 295:lj 275:lc 1520:~203.7 270:-")
            return self.step("船上补给", "840:~203.71 320:- "+self.check(202.6,204.7,5,9)+" "+UP+" 2070:-", 2)
        if x < 224:
            return self.step("登陆向东", "412:r 397:rj 571:rc 294:rj 674:rc 414:rj 66:r 393:rj 3720:rc:x>282 380:-", 3)
        if x < 273:
            return self.step("越过低台", "400:rj 60:r 324:rj 345:rc 2550:rc:x>277.55 1250:*r:x>281.7 330:-")
        target = 327.85 if self.key else 323.51
        if x < 304:
            clear = "321:lj 103:ua 234:j 172:ua 280:lua 705:-:land 279:r:x>283.84 " if x < 288 else ""
            return self.step("越过南岸", clear+f"370:rj 68:r 364:rj 1650:rc:x>323.1 1430:~{target} 350:-", 5)
        if x > 337:
            return self.step("返回竖井底", f"4210:lc:x<328.4 1420:~{target} 440:-")
        if not 9 <= y <= 12:
            return "STOP 未落在中央竖井底层"
        if self.key:
            if not 325 <= x <= 329:
                return self.align("对准地板锁",327.85,2600)
            if not self.prompt and abs(x-327.85) > .35:
                return self.align("寻找钥匙提示",327.85)
            if not self.prompt:
                return self.wait("等地板锁提示", 2)
            return self.step("使用研究者钥匙", self.check(325,329,9,12)+" "+UP+" 1200:-", 2, "floor")
        if self.danger:
            return self.step("清理竖井入口", "335:j 72:ua 265:j 88:ua 190:- 190:ua 805:-", 3)
        return self.step("下竖井起跳", "2400:~323.51 441:- "+self.check(322.85,324.15,9.9,11.3,5)+
            " 4690:%42.72 698:r 320:rc 360:r 570:-", 6)

    def lab(self):
        x, y = self.x, self.y
        if not 10 <= x <= 42 or not 4 <= y <= 25:
            return "STOP 实验室位置超出记录"
        if self.lock:
            if self.before == "key" and 29 <= x <= 33 and y < 10:
                return self.step("确认拾取", self.check(29,33,6,10)+" "+OK+" 650:-", 3, "key")
            return self.wait("实验室过场")
        if not self.ground:
            return self.step("等实验室落地", "850:-:land 160:-")
        if not self.key:
            if x < 23:
                return self.step("去研究者钥匙处", "635:rc 990:r:x>30.64 570:~30.73 266:-")
            if not 29.7 <= x <= 31.8 or not 6 <= y <= 9:
                return self.align("对准研究者钥匙",30.73,1500)
            if not self.prompt:
                return self.wait("等钥匙拾取提示", 2)
            return self.step("拾取研究者钥匙", self.check(29.7,31.8,6,9)+" "+UP+" 1650:-", 2, "key")
        if y < 11:
            return self.step("从钥匙处返回上层", "382:rj 539:~36.6 442:-:land 190:- 399:lj 60:l 370:lj 720:~27.89 450:-")
        return self.step("带钥匙离开实验室", "2300:lc:scene 4600:-:in=Bay_Island 2500:-:control 190:-", 3)

    def basement(self):
        x, y = self.x, self.y
        if 32 <= y < 94:
            return self.step("等待地板坍塌", "1950:-:y<15", 5)
        if 304 <= x <= 315 and 96 <= y <= 103 and self.lock and self.before == "mirror":
            return self.step("镜面过场", self.check(304,315,96,103,6)+" "+" ".join([OK]*3)+" 580:-", 6, "mirror")
        bench = self.p.get("respawnScene",self.player.get("respawnScene")) == BASE
        if self.lock:
            if 333 <= x <= 340 and 125 <= y <= 131 and bench and self.hp == self.maxhp:
                return self.step("离开地下长椅", "451:l 520:-:control", 2)
            return self.wait("地下过场", 5)
        if not self.ground:
            return self.step("落在下层", "1350:-:land 150:-", 5)
        if self.missing("hasDash","hasDoubleJump"):
            return "STOP 地下路线需要冲刺及二段跳"
        if 300 <= x <= 313 and 249 <= y <= 263:
            return self.step("地下入口", "533:r:x>308.59 1050:-:y<246 510:l:x<303 605:*:y<231 1550:r:x>311.65 560:-:y<221 1200:*l:x<305.8 1050:-:land 750:* 290:-")
        if 298 <= x <= 316 and 210 <= y < 249:
            return self.step("穿过地下折返", "533:l:x<302.85 190:ra 1010:-:y<228 1270:r:x>311.65 504:-:y<221 970:*l:x<305.63 1230:-:land 765:* 183:-")
        if 292 <= x <= 315 and 190 <= y < 210:
            return self.step("地下向西下落", "960:l:x<299.7 490:-:y<196.85 800:l:x<294 548:-:land 1190:lc:x<276.5 1350:*l:x<266.05 1790:-:land 380:-")
        if 258 <= x <= 320 and 140 <= y <= 160:
            return self.step("地下折回长椅层", "3650:rc:x>312.8 810:~316.25 520:-:land 1430:lc:x<295 1350:~287.81 910:-:land 214:-")
        if 278 <= x <= 328 and 116 <= y <= 133:
            return self.step("前往地下长椅", "905:r:x>294 409:rj 76:r 430:rj 610:r 600:~306.4 453:-:land 351:rj 72:r 322:rj 906:rc:x>332.1 1360:~337.05 315:-")
        if 328 < x <= 343 and 124 <= y <= 131:
            if not bench or self.hp < self.maxhp:
                if not 335.4 <= x <= 338.4:
                    return self.align("对准地下长椅",336.9)
                return self.step("地下长椅休息", self.check(335.4,338.4,124,131)+" "+UP+" 2180:-", 2)
            return self.step("前往地下镜面", "1610:lc:x<316.2 1010:~311.36 1010:-:land 1470:lc:x<289.2 874:~285.9 1010:-:land 1315:rc:x>304.2 740:~310.23 290:-")
        if 282 <= x <= 316 and 96 <= y <= 103:
            if not bench:
                return "STOP 未确认地下长椅重生点，不开启首领战"
            if self.hp < 7 or self.silk < 9:
                return "STOP 镜面前生命或丝不足，建议先回长椅"
            if not 308.5 <= x <= 311.5:
                return self.align("对准镜面",310.14,3500)
            if not self.prompt:
                return self.wait("等待镜面提示", 3)
            return self.step("调查镜面", self.check(308.5,311.5,96,103,7)+" "+UP+" 1330:-", 2, "mirror")
        return "STOP 未识别的地下落点"

    def laks(self):
        x, y = self.x, self.y
        if not 238 <= x <= 353 or not 2 <= y < 32:
            return "STOP 不在拉克斯水面战斗范围内"
        head = next((e for e in self.room["foes"] if e.get("name") == "Head"
                     and e.get("live") is True and e.get("hp",0) > 0), None)
        if head is None:
            if not (self.p.get("blueWhale_encountered") is True and _defeated(self.s["journal"])):
                # The introductory trigger can precede the visible Head. Only
                # probe inside the pool, before having observed a live target.
                unmet = any(e.get("name") == "Blueblood Whale" and e.get("have") == 0
                            for e in self.s["journal"].get("entries",[]))
                if (unmet and "lowest" not in self.m
                        and self.swim and 300 <= x <= 340 and self.hp >= 7):
                    if x < 322:
                        return self.step("出水触发拉克斯", "505:rj 109:r 476:rs 391:rj 738:r:x>330.9 480:rj 64:r 282:rja 700:-", 2)
                    return self.step("折回观察拉克斯", "392:lj 103:lja 75:l 331:lja 142:lj 320:la 315:l 360:lj 123:lja 64:l 362:lja 92:l 105:la 330:-", 2)
                return self.wait("等待头部出现或战后日志更新", 8)
            if self.hp < min(6,self.maxhp) and self.silk >= 9:
                return self.step("战后缚丝", "330:j 67:- 303:j 1460:b 1100:-", 2)
            if self.hp < 5:
                return "STOP 战斗结束但生命不足，暂停进入坍塌通道"
            if x > 282:
                return self.step("战后出水向西", "413:lj 420:lc 88:l 444:lj 496:ls 320:lj 72:l 350:lj 1460:l:x<268.4 434:-")
            return self.step("进入坍塌通道", "560:r 376:lj 67:l 392:lj 1630:lc:scene 2460:-:control 260:-", 3)
        hx, hy = _xy(head["xy"])
        hp = head["hp"]
        if hp < self.m.get("lowest", hp+1):
            self.m["lowest"], self.m["dry"] = hp, 0
        else:
            self.m["dry"] = self.m.get("dry",0)+1
        if self.m["dry"] > 8:
            return "STOP 拉克斯连战未掉血，需要调整节奏"
        if self.hp < min(7,self.maxhp) and self.silk >= 9:
            return self.step("出水缚丝", "330:j 67:- 303:j 1460:b 365:-", 6)
        if self.hp <= 3:
            return "STOP 首领战低血且丝不足"
        if self.lock and not self.swim:
            return self.wait("拉克斯演出", 5)
        side = "l" if hx < x else "r"
        if x < 301:
            side = "r"
        elif x > 340:
            side = "l"
        if abs(hx-x) > 11 and hy >= 0:
            return self.step("出水接近头部", f"348:{side}j 340:{side}c 84:{side} 351:*{side}j 106:- 426:*{side}j 86:-", 14)
        if hy < 0:
            return self.step("头部潜水时短跳", "330:j 67:- 303:j 185:-", 8)
        aim = "u" if abs(hx-x)<3.6 and hy > y+1.5 else side
        return self.step("出水连斩", f"345:*{aim}j 73:- 387:*j 88:- 364:*j 82:- 402:*j 85:-", 30)

    def escape(self):
        x, y = self.x, self.y
        if self.lock and not self.swim:
            return self.wait("坍塌通道等待恢复控制")
        if x > 126 and self.missing("hasDash", "hasDoubleJump", "hasWalljump", "hasHarpoonDash", "hasSuperJump"):
            return "STOP 坍塌通道需要原生蹬墙、钩爪和蓄力上升"
        if 240 <= x <= 301 and 7 <= y <= 16 and self.ground:
            return self.step("穿过坍塌通道入口", "2440:lc:x<248.7 405:l 294:lc 712:l 93:lj 516:lc 466:l 109:lj 470:lc 760:l:x<195.3 349:lj 72:l 396:lj 420:l 209:-", 3)
        if 205 <= x < 240 and 3 <= y < 22:
            return self.step("第一处落水上岸", "855:l 110:lj 429:lc 192:l 341:lj 77:l 389:lj 525:~196.95 540:- 271:lj 68:l 411:lj 558:l", 3)
        if 184 < x < 205 and 4 <= y < 23:
            return self.step("绕开竖井下缘", "410:rj 64:r 380:rj 903:~200.33 550:-:land 391:lj 75:l 395:lj 563:lc 1021:~177.35 506:-", 3)
        if 168 <= x <= 184 and 21 <= y <= 25 and self.ground:
            if self.hp < 6 or self.silk < 1:
                return "STOP 落石竖井前生命或丝不足，不能安全重试"
            if self.danger:
                return self.wait("等待落石通过", 3)
            # Keep the two wall transfers in one timed segment. A pause at the
            # apex can drop the hero onto the spikes before the next sample.
            return self.step("坍塌竖井过弯", "1240:~177.35 410:- "+self.check(176.95,177.84,22,23.1,6)+
                " 4510:%39.82 694:r 438:rc 307:rj 92:r 368:rj 93:r 347:rj 114:r 384:lj 62:l 382:lj 467:lc 83:l 368:lj 118:l 370:lj 106:l 360:lj 538:l 1160:~164.96 360:-", 2)
        if 149 <= x < 177 and 61 <= y <= 65 and self.ground:
            if self.hp < 5 or self.silk < 1:
                return "STOP 折返下落前生命或丝不足"
            return self.step("左钩爪右冲刺", "1820:~153.65 180:- "+self.check(152.9,154.5,61,65,5)+
                " 1270:l:x<150.85 1009:-:y<54.2 466:ls 665:-:y<43.66 474:rc 518:~150.35 985:-:land 380:-", 2)
        if 126 <= x < 161 and 20 <= y <= 27 and self.ground:
            return self.step("下行至绞盘水道", "1000:lc:x<136.2 670:~132.13 1050:-:y<12.27 501:lc 680:l 266:lj 441:lc 2280:lc:x<80.44 394:lj 651:lc 790:l 300:-", 3)
        if 67 < x <= 139 and 3 <= y <= 19:
            return self.step("水道向西", "135:r 411:lj 68:l 382:lj 1575:lc:x<69.5 568:lc 1060:~54.12 340:-", 3)
        if 42 <= x <= 67 and 8 <= y <= 13 and self.ground:
            if not 53.55 <= x <= 54.65:
                return self.align("对准绞盘",54.12,1900)
            return self.step("挥针打绞盘", self.check(53.55,54.65,9,11)+
                " 211:r 92:- 71:la 258:- 79:la 2502:-", 2)
        if not self.ground and not self.swim and 3 < y <= 70:
            return self.step("坍塌通道等落地", "830:-:land 100:-", 3)
        return "STOP 坍塌通道偏离记录，需人工恢复至已知平台"

    def hatch(self):
        x, y = self.x, self.y
        if self.lock:
            return self.wait("等待潜艇降下", 6)
        if 45 <= x <= 62 and 8 <= y <= 14 and self.ground:
            return self.step("跳往舱口", "395:l 409:lj 70:l 432:lj 900:~39.85 962:-:land 660:-", 3)
        if 36 < x < 45 and 8 <= y <= 14:
            if not self.ground:
                return self.wait("舱口落地")
            if not 38.5 <= x <= 41.2:
                return self.align("对准舱口",40.2)
            shift = "156:l 640:- " if x >= 40 else ""
            return self.step("下舱", shift+self.check(37.7,41.2,9,13)+
                " 65:d 144:- 3900:-:in=Bay_Submersible 1730:-", 2)
        return "STOP 潜艇已解锁，当前位置不在舱口路线内"

    def sub(self):
        if self.p.get("UnlockedBaySubmersible") is not True:
            return "STOP 舱内未确认解锁标记"
        x, y = self.x, self.y
        if not 18 <= x <= 34 or not 6 <= y <= 15:
            return "STOP 驾驶舱坐标异常"
        if self.before == "voyage":
            return self.wait("只读等待首航标记", 8, "voyage")
        if self.before == "panel" and self.lock and self.ground and 25.8 <= x <= 29.4:
            # One selection only. Never keep confirming if the panel did not react.
            return self.step("选择首航", self.check(25.8,29.4,7,10,3)+" "+UP+" 190:- "+OK+" 1460:-", 1, "voyage")
        if self.before == "bench" and 22.7 <= x <= 25.5 and self.lock:
            if self.hp < self.maxhp:
                return self.wait("舱内休息", 3, "bench")
            return self.step("走向驾驶台", "360:r 860:~27.05 215:-", 2)
        if self.lock or not self.ground:
            return self.wait("等待舱内恢复控制", 4)
        if self.hp < self.maxhp and x < 25.4:
            return self.step("舱内长椅", "850:~23.95 220:- "+self.check(23.1,24.9,7,10,3)+" "+UP+" 2043:-", 2, "bench")
        if not 25.8 <= x <= 29.4:
            return self.align("靠近驾驶台",27.05,1250)
        if not self.prompt:
            if abs(x-27.8) > .35:
                return self.align("寻找驾驶台提示",27.8)
            return self.wait("等待驾驶台提示", 3)
        return self.step("打开航行地图", self.check(25.8,29.4,7,10,3)+" "+UP+" 1960:-", 2, "panel")
