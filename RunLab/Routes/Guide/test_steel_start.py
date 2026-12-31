"""钢魂开局的纯离线回放。没有运行器、客户端或按键设备依赖。"""
import copy
import csv
import json
import math
from pathlib import Path
import sys
import unittest
from collections import Counter, defaultdict
from unittest.mock import patch

import steel_start as ss
from test_campaign import frame, pose, foe, unlock

g = ss.g
ROUTES = Path(__file__).resolve().parents[1]
ATLAS = ROUTES.parent / "Atlas"
START = {1: (48, 4.55), 2: (149, 11.55), 3: (1, 32.55), 4: (59, 35.55),
         5: (79, 88.55), 6: (121, 3.55), 7: (57, 7.55), 8: (1, 7.55),
         9: (131, 7.55), 10: (1, 7.55), 11: (39, 3.55), 12: (232, 18.55),
         13: (26, 3.55), 14: (139, 5.55), 15: (18, 33.55), 16: (30, 25.55),
         17: (1, 3.55), 18: (9, 4.55), 19: (7, 92.55)}


def snapshot(n, xy=None, i=1, **kw):
    s = frame(n, xy or START[n], **kw)
    s["state"]["frame"] = i
    s["room"].update(movement="native", timer=10 + i * .1)
    s["map"]["rows"] = [dict(name="mock_floor", layer="Terrain", bounds=[-1, -1, 100, 0])]
    s["progress"].update(silkRegenMax=int(n >= 18), encounteredBellBeast=False)
    s["bag"]["tools"][0]["equipped"] = n > 15
    return s


def rows(name):
    with (ROUTES / name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def model_map(scene):
    """把本地 Atlas 的离线矩形适配为 Pad 碰撞输入。还原已计入的伤害裕量，避免重复扩大。"""
    sys.path.insert(0, str(ATLAS / "Pilot"))
    try:
        from field import Field, HAZARD_PAD
    finally:
        sys.path.pop(0)
    field = Field.atlas(scene, True)
    items = []
    for x, y, u, v, kind, name in field.objects:
        pad = HAZARD_PAD if kind == "hazard" else 0
        items.append(dict(name=name, layer="Transition Gates" if kind == "gate" else "Terrain",
                          bounds=[x+pad, y+pad, u-pad, v-pad], hazard=kind == "hazard",
                          trigger=kind == "gate", oneway=kind == "oneway",
                          surface=(x, u) in field.tops.get(round(v, 3), ())))
    check = Field.snapshot(dict(room=scene, rows=items))
    assert [p.span() for p in field.platforms] == [p.span() for p in check.platforms]
    return items


class OpeningTests(unittest.TestCase):
    def packet(self, s, m):
        cmd = ss.plan(s, m)
        self.assertTrue(cmd.startswith("here=" + s["state"]["scene"] + " check="), (cmd, m))
        elapsed = 0
        for tok in cmd.split()[1:]:
            if tok.startswith("check="):
                box = list(map(float, tok[6:].split(",")))
                self.assertEqual(len(box), 6)
                self.assertGreaterEqual(box[4], 3)
                continue
            self.assertRegex(tok, r"^[1-9]\d*:(?:-|[lrudjabf]+|[*!][lr]*|~-?[\d.]+)(?::[a-z<>.\d-]+)?$")
            elapsed += int(tok.split(":")[0])
        self.assertTrue(0 < elapsed <= 6000)
        json.dumps(m, allow_nan=False)
        return cmd

    def test_contract_and_first_act(self):
        self.assertEqual(ss.OBSERVE.split()[-1], "status")
        self.assertEqual(ss.OBSERVE.count("read="), 1)
        actions = list(ss.act_one())
        self.assertEqual(len(actions), 108)
        self.assertEqual(len({r["scene"] for r in actions}), 76)
        self.assertEqual([r["exit"] for r in actions if r["scene"] == "Tut_01"],
                         ["left3", "right2", "left1"])
        self.assertEqual(actions[-1]["to"], "Song_19_entrance")
        self.assertEqual([n for n in g.BELL], [18, 34, 58, 86, 99])
        for r in actions:
            self.assertTrue(r["action"])
            self.assertTrue(any(x["name"] == r["entry"] for x in g.ROOMS[r["to"]]["gates"]))

    @unittest.skipUnless((ROUTES / "gates.tsv").exists(), "无独立门表")
    def test_actual_gate_pairs(self):
        pairs = Counter((r["scene"], r["exit"], r["target"], r["entry"]) for r in rows("gates.tsv"))
        for r in ss.act_one():
            self.assertEqual(pairs[r["scene"], r["exit"], r["to"], r["entry"]], 1, r)

    @unittest.skipUnless(all((ROUTES / p).exists() for p in ("completion.tsv", "fleas.tsv", "soul-snare.tsv")),
                         "未分发完整完成度表")
    def test_completion_and_shared_rooms(self):
        def points(items):
            counts = defaultdict(int)
            for row in items:
                counts[row["category"], int(row["unitsPerPoint"])] += 1
            return sum(count // denominator for (_, denominator), count in counts.items())
        all_items = rows("completion.tsv")
        mixed = [r for r in all_items if r["routeMix"] == "1"]
        base = [r for r in all_items if r["game"] != "DLC"]
        for plan, prior in ((mixed, 94), (base, 93)):
            self.assertEqual(points(r for r in plan if r["game"] != "Act3"), prior)
            self.assertEqual(points(plan), 100)
        self.assertEqual(points(all_items), 107)
        self.assertEqual([r["name"] for r in mixed if r["game"] == "DLC"], ["Trextant", "Salt Satchel"])
        self.assertEqual([int(r["id"]) for r in rows("fleas.tsv") if r["scene"] in g.VISITS],
                         [3, 7, 8, 9, 10, 17, 19])
        quests = rows("soul-snare.tsv")
        self.assertEqual(sum(int(r["required"]) for r in quests), 10)
        self.assertEqual(sum(float(r["points"]) for r in quests if int(r["suggested17"])), 17)

    def test_reject_stale_unsafe_or_non_steel(self):
        cases = [None, {}, snapshot(1, hp=2), snapshot(1, flags="S"), snapshot(1, flags="H"),
                 snapshot(1, (3, 32.55)), snapshot(2), snapshot(1, hp=3, silk=8)]
        for group, key, value in (("state", "current", "20:r"), ("state", "remaining", 1),
                                  ("state", "connected", False), ("state", "xy", [math.nan, 0]),
                                  ("state", "paused", True), ("near", "here", "0,0"),
                                  ("near", "scene", "Other"), ("near", "status", "Tut_01 PAUSED/pause"),
                                  ("map", "room", "Other"), ("map", "rows", []),
                                  ("room", "movement", "unknown"), ("room", "timer", -1),
                                  ("progress", "blackThreadWorld", True), ("room", "enabledStates", ["inAcid"]),
                                  ("bag", "CurrentCrestID", "Other")):
            s = snapshot(1)
            s[group][key] = value
            cases.append(s)
        for mode in ("Off", None, "0", "Dead", "1", True):
            s = snapshot(1)
            s["room"]["player"]["mode"] = mode
            cases.append(s)
        s = snapshot(1)
        s["room"]["player"]["hasDash"] = True
        cases.append(s)
        with patch.object(ss, "navigate") as nav:
            for case in cases:
                self.assertTrue(ss.plan(case, {}).startswith("STOP "), str(case)[:60])
            nav.assert_not_called()

    def test_pause_freshness_and_timer(self):
        s = snapshot(1, (.7, 11.55))
        q = s["state"]
        q["state"] = q["state"].replace("PLAYING", "PAUSED/pause") + " _UIManager" + ss.SAFE_PAUSE
        self.assertTrue(ss.plan(s, {}).startswith("STOP "))
        q["autoPaused"] = True
        m = {}
        original = copy.deepcopy(s)
        self.assertIn(":l:scene", self.packet(s, m))
        self.assertEqual(s, original)
        self.assertAlmostEqual(m["fiveHourBudget"], 17989.9)
        self.assertIn("新帧", ss.plan(s, m))
        q["frame"] += 1
        s["room"]["timer"] = 1
        self.assertIn("计时", ss.plan(s, m))
        for focus in ("OptionsButton", "QuitButton", "ClearSaveButton"):
            q["state"] = original["state"]["state"].replace("ContinueButton", focus)
            self.assertTrue(ss.plan(s, {}).startswith("STOP "))

    def test_heal_only_clear_floor(self):
        s = snapshot(1, hp=3, silk=9)
        self.assertIn("1400:b", self.packet(s, {}))
        s["near"]["prompt"] = True
        self.assertTrue(ss.plan(s, {}).startswith("STOP "))
        s["near"].update(prompt=False, samples=[dict(risk=1)])
        self.assertTrue(ss.plan(s, {}).startswith("STOP "))

    def test_gate_confirmation_and_wrong_return(self):
        s = snapshot(1, (.6, 11.55))
        door = next(r for r in s["room"]["gates"] if r["name"] == "left3")
        for attr, v in (("xy", "25,14"), ("xy", ""), ("to", "Tut_01b"), ("gate", "right1")):
            old = door[attr]
            door[attr] = v
            self.assertTrue(ss.plan(s, {}).startswith("STOP "))
            door[attr] = old
        door["closed"] = True
        m = {}
        self.assertNotIn(":scene", self.packet(s, m))
        self.assertTrue(ss.plan(snapshot(2, i=2), m).startswith("STOP "))
        door["closed"] = False
        m = {}
        self.assertIn(":scene", self.packet(s, m))
        self.assertEqual(m["step"], 1)
        self.assertTrue(ss.plan(snapshot(4, i=2), m).startswith("STOP "))
        self.assertTrue(ss.plan(snapshot(2, (10, 11.55), i=2), m).startswith("STOP "))

    def test_upper_path_resume_and_early_mechanisms(self):
        for n, pos, token in ((2, (149.3, 32.55), ":r:scene"), (4, (59, 88.55), ":l:scene")):
            self.assertIn(token, self.packet(snapshot(n, pos), {"step": n}))
        s = snapshot(8, (87.58, 7.55))
        s["progress"]["greatBoneGateOpened"] = False
        self.assertIn(":ua", self.packet(s, {"goal": 19, "step": 8}))
        s = snapshot(10, (72.4, 31.55))
        s["map"]["rows"].append(dict(name="Collider Idle", bounds=[65.196, 24.228, 68.272, 28.661]))
        self.assertIn(":a ", self.packet(s, {"goal": 19, "step": 10}))
        s = snapshot(12, (159.3, 5.55))
        s["map"]["rows"].append(dict(name="Chain Plat", bounds=[150.25, 16.02, 153.75, 21.41]))
        # 上层杆已开仍须独立判断下层悬台。反之，下层已落就不能重复砍。
        m = {"goal": 19, "step": 12}
        s["progress"]["bone01shortcutPlat"] = True
        self.assertIn(":la", self.packet(s, m))
        s["map"]["rows"].pop()
        s["progress"]["bone01shortcutPlat"] = False
        s["state"]["frame"] += 1
        with patch.object(ss, "navigate", return_value="STOP 暂无落脚点"):
            self.assertIn("暂无落脚点", ss.plan(s, m))
        s = snapshot(15, (40, 33.55))
        s["map"]["rows"].append(dict(name="Vine Platform", bounds=[38.024, 38.501, 41.918, 39.875]))
        self.assertIn(":ua", self.packet(s, {"goal": 19, "step": 15}))
        s = snapshot(18, (29.6, 4.55))
        unlock(s, ss.FIRST_BELL)
        s["map"]["rows"].append(dict(name="bellshrine_gate_curved", bounds=[30, 3, 32, 9]))
        self.assertIn(":-", self.packet(s, {"goal": 19, "step": 18}))

    def test_all_bell_extension_exits_in_isolation(self):
        # 每个测试按门前站稳且剧情确已完成来构造，不能据此推断中间旅程。
        exits = {7: (314.7, 7.55), 8: (129.7, 7.55), 9: (197.7, 7.55),
                 10: (47, 40.55), 11: (.5, 76.55), 12: (30.5, 27.26),
                 13: (.5, 3.55), 14: (30, 25.55), 15: (17.65, 33.55),
                 16: (139.7, 5.55), 17: (198.7, 6.55), 18: (29.6, 4.55)}
        for n, where in exits.items():
            with self.subTest(n=n):
                s = snapshot(n, where)
                s["progress"]["greatBoneGateOpened"] = True
                if n == 15:
                    unlock(s, "spear")
                    s["bag"]["tools"][0]["equipped"] = True
                if n == 17:
                    unlock(s, "defeatedBellBeast")
                    s["progress"]["silkRegenMax"] = 1
                if n == 18:
                    unlock(s, ss.FIRST_BELL)
                m = {"step": n, "goal": 19}
                self.assertIn(":scene", self.packet(s, m))
                self.assertEqual(m["exitTo"], g.ROUTE[n+1]["scene"])
                self.assertEqual(m["step"], n)
                after = snapshot(n+1, i=2)
                self.assertEqual(ss._locate(ss._view(after, m), m)[0], n+1)
                for door in s["room"]["gates"]:
                    door["closed"] = True
                self.assertNotIn(":scene", self.packet(s, {"step": n, "goal": 19}))

    def test_no_unbounded_wait_and_no_imagined_gate(self):
        s, m = snapshot(6, (63, 17.55)), {"step": 6}
        for tick in range(1, 27):
            s["state"]["frame"] = tick
            cmd = ss.plan(s, m)
            self.assertNotIn(":scene", cmd)
            if cmd.startswith("STOP "):
                break
        self.assertTrue(cmd.startswith("STOP "), cmd)
        self.assertEqual(m["step"], 6)
        ruled = snapshot(15, (17.65, 33.55))
        unlock(ruled, "spear")
        self.assertIn("装配", ss.plan(ruled, {"step": 15, "goal": 19}))

    def test_church_gates_boss_and_door_prompt(self):
        s = snapshot(6, (72, 17.55))
        s["map"]["rows"] = [dict(name="Battle Gate Mossbone", bounds=[68.8, 14.66, 70.42, 31.3])]
        self.assertIn(":-", self.packet(s, {"step": 6}))
        m = {"step": 6}
        s = snapshot(6, (63, 17.55))
        s["room"]["foes"] = [foe("Mossbone Mother", "55,19")]
        self.assertIn(":!:hit", self.packet(s, m))
        s["room"]["foes"] = []
        s["state"]["frame"] = 2
        self.assertIn(":-", self.packet(s, m))
        unlock(s, "defeatedMossMother")
        s["state"]["frame"] = 3
        s["map"]["rows"] = [dict(name="Battle Gate Mossbone (1)", bounds=[43.66, 14.66, 45.23, 31.3])]
        self.assertIn(":-", self.packet(s, m))
        s["map"]["rows"] = snapshot(6)["map"]["rows"]
        pose(s, (28.02, 17.55))
        s["state"]["frame"] = 4
        self.assertNotIn(":u:scene", self.packet(s, m))
        s["near"]["prompt"] = True
        s["state"]["frame"] = 5
        self.assertIn(":u:scene", self.packet(s, m))
        self.assertEqual(m["step"], 6)
        self.assertEqual(ss.plan(snapshot(7, i=6), m), "DONE")
        self.assertEqual(m["step"], 7)
        self.assertFalse(m["allTransfersSeen"])

    def test_spear_seal_heart_bell_and_upper_exit(self):
        for owned, equipped in ((False, False), (False, True), (True, False), (True, None)):
            s = snapshot(17, (75, 3.55))
            s["bag"]["tools"][0].update(owned=owned, equipped=equipped)
            self.assertIn("丝之矛", ss.plan(s, {"step": 17, "goal": 19}))
        m = {"step": 17, "goal": 19}
        s = snapshot(17, (75, 3.55), silk=3)
        self.assertIn("丝不足", ss.plan(s, m))
        s = snapshot(17, (75, 3.55), i=2, silk=4)
        s["room"]["foes"] = [foe("Bone Beast", (80, -10))]
        self.assertIn(":rf", self.packet(s, m))
        s["state"]["frame"] += 1
        self.assertNotIn(":rf", self.packet(s, m))
        s["state"]["frame"] += 1
        s["room"]["foes"] = [foe("Bone Beast", (80, 3))]
        self.assertIn(":!:hit", self.packet(s, m))
        s = snapshot(17, (86.12, 3.55), i=5)
        unlock(s, "defeatedBellBeast")
        s["near"]["prompt"] = True
        self.assertIn(":b", self.packet(s, m))
        s["progress"].pop("silkRegenMax")
        s["state"]["frame"] += 1
        self.assertIn("丝心", ss.plan(s, m))
        s["progress"]["silkRegenMax"] = 1
        s["state"]["frame"] += 1
        pose(s, (198.6, 6.55))
        self.assertIn(":r:scene", self.packet(s, m))
        s = snapshot(18, (18.86, 4.55), i=8)
        self.assertIn(":ra", self.packet(s, m))
        unlock(s, ss.FIRST_BELL)
        pose(s, (29.6, 4.55))
        s["state"]["frame"] += 1
        self.assertIn(":r:scene", self.packet(s, m))
        self.assertTrue(ss.plan(snapshot(19, (1, 76.55), i=10), m).startswith("STOP "))
        self.assertEqual(ss.plan(snapshot(19, i=11), m), "DONE")


    @unittest.skipUnless((ATLAS / "terrain" / "Tut_01.json").exists()
                         and (ATLAS / "clearance" / "Tut_02.json").exists(), "无本地 Atlas 地形")
    def test_atlas_to_town_with_projected_landings(self):
        """真实导航、静态平台、理想落点。只模拟敌人、战斗与开关状态，不运行游戏。"""
        m, tick, crossed = {}, 0, []
        for n in range(1, 7):
            pos = START[n]
            geometry = model_map(g.ROUTE[n]["scene"])
            won = False
            for _ in range(80):
                tick += 1
                s = snapshot(n, pos, tick)
                s["map"]["rows"] = geometry
                if n == 6:
                    # 以东闸初开、西闸胜后打开为模型输入，两道闸都在静态首幕图中。
                    s["map"]["rows"] = [r for r in geometry if r["name"] != "Battle Gate Mossbone"
                                        and not (won and r["name"] == "Battle Gate Mossbone (1)")]
                    if won:
                        unlock(s, "defeatedMossMother")
                        s["near"]["prompt"] = abs(pos[0] - 28.02) < 1
                    elif 45 < pos[0] < 68:
                        s["room"]["foes"] = [foe("Mossbone Mother", "55,21")]
                cmd = self.packet(s, m)
                self.assertEqual(m["step"], n)
                if ":scene" in cmd:
                    if n == 6:
                        self.assertTrue(won and s["near"]["prompt"])
                    crossed.append(n)
                    break
                if ":!:hit" in cmd:
                    self.assertEqual(n, 6)
                    won = True
                else:
                    decision = m["nav"]["pilot_nav"]["pending"]
                    self.assertIn(decision["phase"], ("walk", "align", "jump", "drop", "mantle"))
                    pos = decision["end"]
            else:
                self.fail(("未能出门", n, pos))
        self.assertEqual(crossed, list(range(1, 7)))
        self.assertEqual(ss.plan(snapshot(7, i=tick+1), m), "DONE")
        self.assertTrue(m["allTransfersSeen"])


if __name__ == "__main__":
    unittest.main()
