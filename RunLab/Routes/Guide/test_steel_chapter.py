"""第一幕离线回放。控制流测试的模拟前提和不替换几何求解的测试分开。"""
import copy
from contextlib import nullcontext
import json
import math
from pathlib import Path
import unittest
from unittest.mock import patch

import steel_chapter as ch
from test_campaign import frame, pose, foe, unlock

d, ss, g, c = ch.d, ch.ss, ch.g, ch.c
ATLAS = Path(__file__).resolve().parents[2] / "Atlas"
HAS_MAPS = (ATLAS / "terrain" / "Bone_05.json").exists() and (ATLAS / "clearance" / "Tut_02.json").exists()


def snap(n, point=None, tick=1, ready=False):
    if point is None:
        point = d.endpoint(n, True) if n <= d.LAST else (2, 8.55)
    s = frame(n, point)
    s["state"]["frame"] = tick
    s["room"].update(movement="native", timer=tick*.75)
    s["map"]["rows"] = [dict(name="mock_floor", layer="Terrain", bounds=[-1, -10, 100, -9])]
    s["progress"].update(silkRegenMax=int(n > 17 or ready and n == 17), encounteredBellBeast=False,
                         openedTallGeyser=False, SeenLastJudgeGateOpen=False)
    for number, keys in d.FLAGS.items():
        for key in keys:
            set_flag(s, key, n > number or n == number and ready)
    return s


def set_flag(s, key, value):
    if key == "spear":
        s["bag"]["tools"][0].update(owned=value, equipped=value)
    elif key == "sharpened":
        s["bag"]["nailUpgrades"] = s["progress"]["nailUpgrades"] = int(value)
    else:
        s["progress"][key] = value
        if key in g.ROOM_FIELDS:
            s["room"]["player"][key] = value


def fresh(s):
    s["state"]["frame"] += 1
    s["room"]["timer"] += .75


def mock_nav(s, memory, x, y, **kw):
    # 仅替代“到下一个目标”这一步，绝不自动设置任务、战斗、门、装备或房间。
    return f"here={s['state']['scene']} check=-20,500,-30,340,3,1 100:-"


def marker(s, name):
    x, y = d.SWITCH[name][1]
    s["near"]["active"].append(f"{x},{y} Lever|Gate|Opened")


def pad_rectangles(world):
    from steel_chapter_replay import pad_rectangles as convert
    return convert(world)


class ChapterTests(unittest.TestCase):
    def packet(self, s, memory):
        before = copy.deepcopy(s)
        result = ch.plan(s, memory)
        self.assertEqual(s, before)
        self.assertTrue(result.startswith("here=" + s["state"]["scene"] + " check="),
                        (result, memory.get("phase"), memory.get("target")))
        elapsed = 0
        for token in result.split()[1:]:
            if token.startswith("check="):
                values = list(map(float, token[6:].split(",")))
                self.assertEqual(len(values), 6)
                self.assertTrue(all(map(math.isfinite, values)))
                self.assertGreaterEqual(values[4], 3)
                continue
            self.assertRegex(token, r"^[1-9]\d*:(?:-|[lrudjabfc]+|![a-z]*|\*[lr]*|[~@][-.,\drcalv]+)(?::[\w<>.-]+)?$")
            elapsed += int(token.split(":")[0])
        self.assertTrue(0 < elapsed <= 6000)
        json.dumps(memory, allow_nan=False)
        return result

    def test_index_and_reports(self):
        self.assertEqual(108, len(list(ch.report())))
        self.assertEqual(108, len(ch.REVIEW))
        self.assertEqual(ch.OBSERVE.split()[-1], "status")
        self.assertEqual(ch.OBSERVE.count("read="), 1)
        self.assertTrue(set(c.EXTRA).issubset(c.READ[5:].split(",")))
        for n in range(1, 109):
            row, evidence = g.ROUTE[n], ch.REVIEW[n]
            self.assertEqual(g.ROUTE[n+1]["scene"], row["to"])
            self.assertEqual(evidence["exit"], row["exit"])
            self.assertEqual(evidence["scene"], row["scene"])
            self.assertEqual(len(evidence["legs"]), len(d.targets(n))-1)
            for idx, leg in enumerate(evidence["legs"], 1):
                self.assertEqual(idx in evidence["blocked"], leg["status"] not in ("candidate", "extra"))
                self.assertFalse(set(leg["skills"]) - {"wall", "dash"})
                if "dash" in leg["skills"]:
                    self.assertTrue(n > 30 or n == 30 and idx > 1)
                if "wall" in leg["skills"]:
                    self.assertTrue(n > 82 or n == 82 and idx > 1)
        self.assertTrue(ch.REVIEW[6]["blocked"], "序列化教堂封门应当保持阻断")

    def test_replay_manifest_matches_geometric_coverage(self):
        record = json.loads(Path(__file__).with_name("steel_chapter_replay.json").read_text(encoding="utf-8"))
        expected = {(n, i) for n, visit in ch.REVIEW.items()
                    for i, part in enumerate(visit["legs"], 1) if part["status"] in ("candidate", "extra")}
        cases = record["cases"]
        self.assertEqual(len(expected), len(cases))
        self.assertEqual(expected, {(r["step"], r["leg"]) for r in cases})
        stats = record["summary"]
        self.assertEqual(stats["linked"], len(expected))
        self.assertEqual(stats["reached"], sum(r["status"] == "reached" for r in cases))
        self.assertEqual(stats["stopped"], sum(r["status"] == "stop" for r in cases))
        self.assertEqual(stats["segments"], sum(r["segments"] for r in cases))
        self.assertTrue(all(r["status"] == "reached" or r.get("reason") for r in cases))
        self.assertEqual(record["wallSample"]["step"], 105)
        self.assertEqual(record["wallSample"]["leg"], 6)

    def test_every_required_field_before_finish(self):
        for number, names in d.FLAGS.items():
            for field in names:
                with self.subTest(n=number, field=field):
                    s = snap(109)
                    set_flag(s, field, False)
                    result = ch.plan(s, {"step": 109})
                    self.assertTrue(result.startswith("STOP "), result)
        s = snap(109)
        s["progress"].pop("silkRegenMax")
        self.assertIn("丝心", ch.plan(s, {"step": 109}))
        m = {"step": 109}
        self.assertEqual(ch.plan(snap(109), m), "DONE")
        self.assertFalse(m["allTransfersSeen"])

    def test_five_bells_cannot_substitute_enclave(self):
        for n in (106, 107):
            for field, _ in g.BELL.values():
                s = snap(n)
                s["progress"].update({field: False, "bellShrineEnclave": True})
                self.assertIn(field, ch.plan(s, {"step": n}))

    def test_menu_clocks_and_unexpected_rooms(self):
        for key, value in (("current", "80:j"), ("remaining", 2), ("key", "j"), ("paused", True), ("flags", "H"),
                           ("connected", False), ("flags", "S"), ("flags", "2"), ("flags", "V")):
            s = snap(63)
            s["state"][key] = value
            self.assertTrue(ch.plan(s, {"step": 63}).startswith("STOP "))
        s = snap(64)
        s["state"]["state"] += " /OptionsMenu"
        self.assertTrue(ch.plan(s, {"step": 64}).startswith("STOP "))
        s = snap(63)
        s["room"]["player"]["mode"] = "Off"
        self.assertTrue(ch.plan(s, {"step": 63}).startswith("STOP "))
        s = snap(63)
        s["room"]["player"]["hasDoubleJump"] = True
        self.assertTrue(ch.plan(s, {"step": 63}).startswith("STOP "))
        s = snap(109)
        s["room"]["timer"] = 18001
        m = {"step": 109}
        self.assertEqual(ch.plan(s, m), "DONE")
        self.assertEqual(m["fiveHourBudget"], -1)
        self.assertIn("新帧", ch.plan(s, m))
        self.assertTrue(ch.plan(snap(66), dict(step=64, scene="Greymoor_06", nextStep=66,
                                               exitTo="Greymoor_08")).startswith("STOP "))
        self.assertTrue(ch.plan(snap(19), dict(step=1)).startswith("STOP "))

    def test_activation_is_observed_not_inferred(self):
        s = snap(26, d.SWITCH["dockLow"][0])
        s["map"]["rows"].append(dict(name="Barrel Plat Lift", bounds=[31, 14, 35, 21]))
        m = {"step": 26}
        self.assertIn(":ra", self.packet(s, m))
        self.assertFalse(m["visit"]["switches"]["dockLow"].get("confirmed"))
        fresh(s)
        self.assertIn(":ra", self.packet(s, m))
        fresh(s)
        s["map"]["rows"].pop()
        marker(s, "dockHigh")
        with patch.object(ss, "navigate", side_effect=mock_nav):
            self.packet(s, m)
        self.assertTrue(m["visit"]["switches"]["dockLow"]["confirmed"])
        self.assertEqual(m["target"], list(d.VIA[26][2]))
        s = snap(30, c.SHRINES[30][2])
        s["near"]["prompt"] = True
        self.assertIn(":b", self.packet(s, {"step": 30}))
        s = snap(33, (72.91, 7.55))
        s["map"]["rows"].append(dict(name="Collider", bounds=[76.8, 5, 77.8, 12]))
        self.assertIn(":ua", self.packet(s, {"step": 33}))

    def test_tailor_dialogue_farming_and_turnin(self):
        s = snap(40, (27.63, 7.55))
        s["near"]["prompt"] = True
        m = {"step": 40}
        self.assertIn(":u:lock", self.packet(s, m))
        fresh(s)
        s["near"]["active"] = ["27.63,8.37 Seamstress|Dialogue|Choice"]
        self.assertIn("选项", ch.plan(s, m))
        fresh(s)
        s["near"]["active"] = []
        self.assertNotIn(":scene", self.packet(s, m))
        self.assertFalse(m.get("tailorAccepted"))
        s["near"]["active"] = ["27.63,8.37 Seamstress|Quest|Accepted"]
        pose(s, (11.3, 7.55))
        fresh(s)
        self.assertIn(":scene", self.packet(s, m))
        self.assertTrue(m["tailorAccepted"])
        for n in (43, 44):
            s = snap(n)
            s["bag"]["items"] = [dict(name="Common Spine", n=24)]
            s["progress"]["CollectedCommonSpine"] = True
            self.assertIn("25", ch.plan(s, {"step": n}))
        s = snap(42, (62.7, 17.55))
        s["bag"]["items"] = [dict(name="Common Spine", n=24)]
        s["room"]["foes"] = [foe("Spine Floater", (64, 22))]
        m = {"step": 42, "tailorAccepted": True}
        self.assertIn("!hold", self.packet(s, m))
        fresh(s)
        s["room"]["foes"] = []
        pose(s, (.5, 27.55))
        self.assertIn(":scene", self.packet(s, m))
        self.assertEqual(m["nextStep"], 41)
        # 返回入口是 42 的目标门，不是首次从裁缝屋回来的门。
        s = snap(41, (99.2, 27.55), 4)
        self.assertEqual(self.packet(s, m).split()[0], "here=Bone_East_09")
        self.assertEqual(m["nextStep"], 42)
        s = snap(42, (.5, 27.55), 5)
        s["bag"]["items"] = [dict(name="Common Spine", n=25)]
        self.assertIn(":scene", self.packet(s, m))
        self.assertEqual(m["nextStep"], 43)
        s = snap(44, (27.63, 7.55))
        s["near"]["prompt"] = True
        self.assertIn(":u:lock", self.packet(s, {"step": 44}))
        s = snap(45)
        set_flag(s, "hasBrolly", False)
        self.assertIn("hasBrolly", ch.plan(s, {"step": 45}))

    def test_wind_requires_cloak_airflow_and_current_exit(self):
        for n, point in ((46, (2, 42.55)), (49, (19, 275.55))):
            s = snap(n, point, ready=True)
            s["progress"]["openedTallGeyser"] = True
            pose(s, point, flags="P")
            s["state"]["velocity"] = "0,5"
            self.assertIn(":scene", self.packet(s, {"step": n}))
            for gate in s["room"]["gates"]:
                gate["closed"] = True
            self.assertTrue(ch.plan(s, {"step": n}).startswith("STOP "))
            set_flag(s, "hasBrolly", False)
            self.assertTrue(ch.plan(s, {"step": n}).startswith("STOP "))
        s = snap(47, (22, 128))
        pose(s, (22, 128), flags="P")
        s["state"]["velocity"] = "0,8"
        s["map"]["rows"].append(dict(name="explode_wall (6)", bounds=[16.996, 128.8, 31.7, 131]))
        self.assertIn("jua", self.packet(s, {"step": 47}))
        s = snap(49, (19, 120), ready=True)
        pose(s, (19, 120), flags="P")
        s["state"]["velocity"] = "0,5"
        self.assertIn("中杆", ch.plan(s, {"step": 49}))

    def test_water_is_limited_to_confirmed_corridor(self):
        s = snap(53, (122, 5))
        pose(s, (122, 5), flags="S")
        self.assertTrue(ch.plan(s, {"step": 53}).startswith("STOP "))
        s["room"]["enabledStates"] = ["swimming"]
        s["near"]["right"] = 10
        self.assertIn(":r:hit", self.packet(s, {"step": 53}))
        s["near"]["samples"] = [dict(risk=1, xy=[123, 5])]
        self.assertTrue(ch.plan(s, {"step": 53}).startswith("STOP "))
        s["near"]["samples"] = []
        s["room"]["enabledStates"].append("inAcid")
        self.assertTrue(ch.plan(s, {"step": 53}).startswith("STOP "))
        s["room"]["enabledStates"] = ["swimming"]
        self.assertTrue(ch.plan(s, {"step": 55}).startswith("STOP "))

    def test_lower_pools_use_current_visit_and_verified_shore(self):
        s = snap(96, (144, 6))
        pose(s, (144, 6), flags="S")
        s["room"]["enabledStates"] = ["swimming"]
        s["near"]["left"] = 8
        m = {"step": 96}
        self.assertIn(":l:hit", self.packet(s, m))
        for _ in range(3):
            fresh(s)
            result = ch.plan(s, m)
        self.assertIn("未推进", result)
        s = snap(53, (187, 6))
        pose(s, (187, 6), flags="S")
        s["room"]["enabledStates"] = ["swimming"]
        s["near"].update(left=1, up=8)
        self.assertIn("岸台", ch.plan(s, {"step": 53}))
        s["map"]["rows"].append(dict(name="ledge", layer="Terrain", bounds=[167, 9, 186, 10]))
        self.assertIn(":lj", self.packet(s, {"step": 53}))
        s["near"]["up"] = 2
        self.assertIn("净空", ch.plan(s, {"step": 53}))
        s = snap(72, (50, 9))
        pose(s, (50, 9), flags="S")
        s["room"]["enabledStates"] = ["swimming"]
        self.assertIn("电梯", ch.plan(s, {"step": 72}))

    def test_physical_exit_lane_is_independent_of_closed_flag(self):
        s = snap(18, (29.6, 4.55), ready=True)
        m = {"step": 18}
        s["map"]["rows"].append(dict(name="Collider", layer="Terrain", bounds=[30.223, 2.746, 32.395, 9.061]))
        self.assertIn("blocked", ch.plan(s, m))
        self.assertNotIn("exitTo", m)
        fresh(s)
        s["map"]["rows"].pop()
        self.assertIn(":r:scene", self.packet(s, m))
        # 垂直出口与坑底也要检查，不得只检查左右口。
        s = snap(96, d.EXIT[96])
        s["map"]["rows"].append(dict(name="roof", layer="Terrain", bounds=[37, 24, 44, 25]))
        self.assertIn("blocked", ch.plan(s, {"step": 96}))
        s = snap(85, d.EXIT[85])
        s["map"]["rows"].append(dict(name="hatch", layer="Terrain", bounds=[15, .8, 25, 2]))
        self.assertIn("blocked", ch.plan(s, {"step": 85}))

    def test_shell_wave_guards_and_caravan_exception(self):
        s = snap(71, (25, 3.55))
        m = {"step": 71}
        s["room"]["foes"] = [foe("Stick Insect Charger", (26, 4))]
        s["map"]["rows"].append(dict(name="Battle Gate Shellwood", bounds=[10, 2, 11.6, 7.7]))
        self.assertIn(":!:hit", self.packet(s, m))
        fresh(s)
        s["room"]["foes"] = []
        self.assertIn(":-", self.packet(s, m))
        fresh(s)
        s["map"]["rows"].pop()
        pose(s, (.5, 28.55))
        self.assertIn(":scene", self.packet(s, m))
        s = snap(66, (6.29, 4.55))
        s["progress"]["CaravanTroupeLocation"] = "Greymoor"
        self.assertIn(":scene", self.packet(s, {"step": 66}))
        s["progress"]["CaravanTroupeLocation"] = True
        self.assertTrue(ch.plan(s, {"step": 66}).startswith("STOP "))

    def test_widow_and_pinsmith_do_not_skip(self):
        s = snap(86, (53.57, 8.55))
        s["near"]["prompt"] = True
        unlock(s, "spinnerDefeated")
        self.assertIn(":u:lock", self.packet(s, {"step": 86}))
        unlock(s, "hasNeedolin")
        pose(s, (51.12, 8.55))
        self.assertIn(":ra", self.packet(s, {"step": 86}))
        s = snap(88, d.EXIT[88])
        s["near"]["prompt"] = True
        self.assertIn(":u:scene", self.packet(s, {"step": 88}))
        s = snap(89, (25.81, 7.55))
        s["near"]["prompt"] = True
        self.assertIn(":u:lock", self.packet(s, {"step": 89}))
        s = snap(90)
        set_flag(s, "sharpened", False)
        self.assertIn("sharpened", ch.plan(s, {"step": 90}))

    def test_judge_and_bridge_need_separate_evidence(self):
        m = {"step": 107}
        s = snap(107, (54.4, 24.55), ready=True)
        self.assertIn(":-", self.packet(s, m))
        fresh(s)
        s["room"]["timer"] += 3
        self.assertNotIn(":scene", self.packet(s, m))
        fresh(s)
        s["progress"]["SeenLastJudgeGateOpen"] = True
        s["map"]["rows"].append(dict(name="Gate Threads", bounds=[54.7, 18, 56.9, 36]))
        self.assertNotIn(":scene", self.packet(s, m))
        fresh(s)
        s["map"]["rows"].pop()
        self.assertIn(":scene", self.packet(s, m))
        s = snap(108, (110.6, 9.41))
        m = {"step": 108}
        s["map"]["rows"].extend([dict(name="Plate", bounds=[108.85, 5.4, 112.45, 7.85]),
                                 dict(name="collider", bounds=[115.07, 5.7, 117.48, 14.9])])
        self.assertNotIn(":scene", self.packet(s, m))
        fresh(s)
        self.assertNotIn(":scene", self.packet(s, m))
        fresh(s)
        s["map"]["rows"].pop()
        pose(s, (114.2, 8.55))
        self.assertIn(":scene", self.packet(s, m))

    @unittest.skipUnless(HAS_MAPS, "未分发 Atlas 派生几何")
    def test_every_claimed_arc_against_local_atlas(self):
        import steel_chapter_atlas as review
        result = review.verify(list(ch.REVIEW.values()))
        self.assertEqual(result["visits"], 108)
        self.assertEqual(result["linked"] + result["pending"], sum(len(r["legs"]) for r in ch.REVIEW.values()))
        self.assertGreaterEqual(result["extra"], 2)
        self.assertGreater(result["pending"], 0)

    @unittest.skipUnless(HAS_MAPS, "未分发 Atlas 派生几何")
    def test_projection_preserves_exact_standing_intervals(self):
        from steel_chapter_links import Field
        rooms = {r["scene"] for r in ch.REVIEW.values()}
        self.assertEqual(len(rooms), 76)
        for scene in sorted(rooms):
            with self.subTest(scene=scene):
                world = Field.atlas(scene, True)
                rows = pad_rectangles(world)
                if scene == "Coral_32":
                    # 包围盒顶面有遮挡作用，不应替代实际平台。
                    self.assertFalse(Field.snapshot(dict(room=scene, rows=rows)).stance(13.635, 8.908))

    @unittest.skipUnless(HAS_MAPS, "未分发 Atlas 派生几何")
    def test_upper_steps_wall_sample_checks_actual_permissions_and_landing(self):
        import steel_chapter_replay as replay
        import steel_chapter_links as links
        result = replay.wall_sample()
        self.assertEqual(result["status"], "reached")
        self.assertEqual(result["segments"], 1)
        leg = ch.REVIEW[105]["legs"][5]
        world = links.Field.atlas("Coral_03", True)
        s = replay.frame(world, replay.pad_rectangles(world), leg["a"], leg["skills"], 1)
        self.assertIsNone(links.wall_transfer(s, world.name, leg["b"], ["dash"]))
        move = links.wall_transfer(s, world.name, leg["b"], ["dash", "wall"])
        self.assertIn(":wall", move["keys"])
        self.assertGreaterEqual(move["trials"], 9)
        s["room"]["player"]["hasWalljump"] = False
        self.assertIsNone(links.wall_transfer(s, world.name, leg["b"], ["dash", "wall"]))

    @unittest.skipUnless(HAS_MAPS, "未分发 Atlas 派生几何")
    def test_tight_jumps_recomputed_on_map(self):
        from steel_chapter_links import Field, reconsider
        for n, point, token in ((17, (59.335, 4.553), "100:j"), (64, (20.32, 88.553), "200:lj")):
            with self.subTest(n=n):
                s = snap(n, point)
                s["map"]["rows"] = pad_rectangles(Field.atlas(g.ROUTE[n]["scene"], True))
                cmd = self.packet(s, {"step": n})
                self.assertIn(token, cmd)
                leg = next(r for r in ch.REVIEW[n]["legs"] if r.get("jumps"))
                s["near"]["samples"] = [dict(hp=5, risk=1, xy=point, layer="Enemies", name="Bug")]
                self.assertIsNone(reconsider(s, leg["jumps"], leg["b"], leg["skills"]))
                s["near"]["samples"] = []
                s["map"]["rows"].append(dict(name="Spikes", layer="Hazard", bounds=[
                    point[0]-1, point[1]+1, point[0]+1, point[1]+3], hazard=True))
                self.assertIsNone(reconsider(s, leg["jumps"], leg["b"], leg["skills"]))

    @unittest.skipUnless(HAS_MAPS, "未分发 Atlas 派生几何")
    def test_named_barriers_before_and_after_observed_opening(self):
        """独立反事实输入。只在测试的副本移去指定活动闸门，保守报告保留全部原始障碍。"""
        from steel_chapter_links import Field, baseline
        cases = [(6, 5, (69.98, 18.42), {"Battle Gate Mossbone"}),
                 (6, 6, (44.1, 18.42), {"Battle Gate Mossbone (1)"}),
                 (33, 2, (77.28, 9), {"Battle Gate Left", "Battle Gate Left DEMO", "Collider"}),
                 (33, 3, (110.4, 9), {"Battle Gate"}),
                 (59, 1, (125.51, 18), {"Collider"}),
                 (71, 1, (27, 17), {"Battle Gate Shellwood (2)"})]
        for n, part, (x, y), names in cases:
            with self.subTest(n=n, part=part):
                room = ch.REVIEW[n]
                self.assertIn(part, room["blocked"])
                leg = room["legs"][part-1]
                data = pad_rectangles(Field.atlas(room["scene"], True))
                def blocked(r):
                    l, b, u, v = r["bounds"]
                    return r["name"] in names and l <= x <= u and b <= y <= v
                self.assertEqual({r["name"] for r in data if blocked(r)}, names)
                original = Field.snapshot(dict(room=room["scene"], rows=data))
                changed = Field.snapshot(dict(room=room["scene"], rows=[r for r in data if not blocked(r)]))
                self.assertNotEqual(baseline(original, leg["a"], leg["b"], leg["skills"])["status"], "candidate")
                self.assertEqual(baseline(changed, leg["a"], leg["b"], leg["skills"])["status"], "candidate")

    @unittest.skipUnless((ATLAS / "Pilot" / "field.py").exists(), "缺少 Pilot")
    def test_glide_only_after_observed_motion_and_clear_sweep(self):
        s = snap(60, (61, 8.55))
        pose(s, (61, 8.55), flags="P")
        s["state"]["velocity"] = "-8,-2"
        s["map"]["rows"] = [dict(name="left", layer="Terrain", bounds=[0, 0, 57, 4])]
        self.assertIn(":lj:land", self.packet(s, {"step": 60}))
        s["state"]["velocity"] = "8,-2"
        self.assertTrue(ch.plan(s, {"step": 60}).startswith("STOP "))
        s["state"]["velocity"] = "-8,-2"
        s["map"]["rows"].append(dict(name="Spikes", layer="Hazard", bounds=[58, 4, 59, 10], hazard=True))
        self.assertTrue(ch.plan(s, {"step": 60}).startswith("STOP "))

    def test_wrong_switch_never_unlocks_crane(self):
        s = snap(57, d.SWITCH["crane"][0])
        s["near"]["active"] = ["78.545,63.252 Greymoor Stand Lever - Bridge|Control|Opened"]
        m = {"step": 57}
        self.assertIn(":-", self.packet(s, m))
        self.assertFalse(m["visit"]["switches"]["crane"].get("confirmed"))
        fresh(s)
        s["near"]["active"].append("69.72,38.17 Greymoor Stand Lever - Crane|Control|Opened")
        with patch.object(ss, "navigate", side_effect=mock_nav):
            self.packet(s, m)
        self.assertTrue(m["visit"]["switches"]["crane"]["confirmed"])

    def test_unacknowledged_boarding_or_pressing_is_insufficient(self):
        for n, point, bounds, label in ((72, (49.7, 91.14), [48.57, 88.87, 50.84, 89.58], "壳木林顶层电梯"),
                                        (77, (39.8, 91.55), [38.75, 89.95, 41.03, 90.66], "壳木林返程电梯"),
                                        (87, (24.5, 71.98), [23.61, 69.87, 25.38, 70.42], "钟心镇电梯"),
                                        (108, (110.6, 9.41), [108.85, 5.4, 112.45, 7.85], "大桥压力板")):
            s, m = snap(n, point), {"step": n}
            s["map"]["rows"].append(dict(name="Hornet_pressure_plate_small", bounds=bounds))
            for _ in range(2):
                self.assertIn(":-", self.packet(s, m))
                fresh(s)
            self.assertFalse(m["visit"].get(label))


    def start_visit(self, n):
        s = snap(n)
        s["near"]["prompt"] = True
        # 只为本轮单独测试过的部分机关提供明确的“已打开”示例。
        for name in {26: ("dockLow", "dockHigh"), 28: ("rockWest",), 30: ("dashGate",),
                     33: ("laceGate",), 56: ("crowHigh",), 57: ("crane",), 59: ("greyBridge",), 65: ("tower",),
                     72: ("shellLower",), 102: ("stairs",), 105: ("upper",)}.get(n, ()):
            marker(s, name)
        if n == 42:
            s["bag"]["items"] = [dict(name="Common Spine", n=25)]
        if n == 47:
            s["near"]["active"].append("38,39 Geyser|Control|Active")
        if n == 49:
            s["progress"]["openedTallGeyser"] = True
        if n == 71:
            s["near"]["active"].append("23,7 Battle Scene|Combat|Cleared")
        if n in (72, 87):
            x, y = (49.7, 91.14) if n == 72 else (24.5, 71.98)
            s["near"]["active"].append(f"{x},{y} pressure_plate|Control|Down")
            s["map"]["rows"].append(dict(name="Hornet_cage_rect_lift" if n == 72 else "Mines Lift",
                                         bounds=[45.4, 88, 47.6, 89] if n == 72 else [26.1, 68, 29.9, 70]))
        if n == 77:
            s["near"]["active"].append("39.8,91.55 pressure_plate|Control|Down")
        if n == 105 and HAS_MAPS:
            from steel_chapter_links import Field
            s["near"]["prompt"] = False
            s["map"]["rows"] = pad_rectangles(Field.atlas("Coral_03", True))
        if n == 107:
            s["progress"]["SeenLastJudgeGateOpen"] = True
        if n == 108:
            s["near"]["active"].append("110.6,9.41 Plate|Control|Down")
        return s

    def simulate_event(self, n, s, phase, cmd):
        if (n in g.BATTLES and not s["progress"].get(g.BATTLES[n][0])
                and (phase.startswith(("等待", "触发")) or ":rf" in cmd)):
            s["room"]["foes"] = [foe(g.BATTLES[n][2].split("|")[0], c.ARENAS[n])]
        elif n in g.BATTLES and ":!:" in cmd:
            s["room"]["foes"] = []
            unlock(s, g.BATTLES[n][0])
            if n == 46:
                pose(s, (2, 42.55), flags="P")
                s["state"]["velocity"] = "0,5"
        elif n == 8 and "骨门" in phase:
            unlock(s, "greatBoneGateOpened")
        elif n in c.SHRINES and phase.startswith("绑定"):
            set_flag(s, c.SHRINES[n][0], True)
        elif n == 17 and "丝心" in phase:
            s["progress"]["silkRegenMax"] = 1
        elif n in g.BELL and phase.startswith("敲响"):
            unlock(s, g.BELL[n][0])
        elif n == 19:
            unlock(s, "bone03_openedTrapdoor")
        elif n == 22:
            pose(s, (29.4, 3.55))
        elif n == 40:
            s["near"]["active"] = ["27.63,8.37 Seamstress|Quest|Accepted"]
        elif n == 44:
            unlock(s, "hasBrolly")
        elif n == 47:
            pose(s, (35, 183.55))
        elif n == 49:
            unlock(s, "openedGeyserShaft")
            pose(s, (19, 275.55), flags="P")
            s["state"]["velocity"] = "0,4"
        elif n == 54:
            unlock(s, "hitCrowCourtSwitch")
        elif n in (72, 87):
            pose(s, (46.5, 9.55) if n == 72 else (28, 5.13))
        elif n == 86:
            unlock(s, "hasNeedolin")
        elif n == 89:
            set_flag(s, "sharpened", True)
        elif n == 105 and phase == "复核现场后空冲接蹬墙":
            self.assertIn(":wall", cmd)
            pose(s, (34.789, 195.066))
        elif n != 107:
            self.fail((n, phase, cmd))

    def test_each_exit_separately_and_full_sequence_with_simulated_events(self):
        """用理想位置替身和明确成功事件仅验证决策顺序。每个出口另做关门和错目标反例。"""
        m, tick = {}, 0
        # 本地直接使用实际碰撞图计算这段蹬墙。只有未携带地形的测试包使用和普通导航相同的替身。
        fallback = nullcontext() if HAS_MAPS else patch("steel_chapter_links.wall_transfer", return_value={
            "keys": "here=Coral_03 check=26,27,184,185,4,1 260:r:wall", "end": [34.789, 195.066]})
        with patch.object(ss, "navigate", side_effect=mock_nav) as nav, fallback:
            for n in range(1, 109):
                s = self.start_visit(n)
                for turn in range(65):
                    tick += 1
                    s["state"]["frame"] = tick
                    s["room"]["timer"] = tick*.75
                    nav.reset_mock()
                    before = copy.deepcopy(m)
                    cmd = self.packet(s, m)
                    self.assertEqual(m["step"], n)
                    m = json.loads(json.dumps(m, allow_nan=False))
                    if ":scene" in cmd:
                        self.assertEqual(m["nextStep"], n+1)
                        self.assertEqual(m["exitTo"], g.ROUTE[n+1]["scene"])
                        for change in ({"closed": True}, {"to": "UnexpectedRoom"}, {"door": not d.door(n)["door"]}):
                            closed = copy.deepcopy(s)
                            for gate in closed["room"]["gates"]:
                                gate.update(change)
                            blocked = ch.plan(closed, copy.deepcopy(before))
                            self.assertNotIn(":scene", blocked, (n, blocked))
                            self.assertNotEqual(blocked, "DONE")
                        break
                    if nav.called:
                        self.assertNotIn("double", nav.call_args.kwargs["skills"])
                        self.assertNotIn("soar", nav.call_args.kwargs["skills"])
                        pose(s, nav.call_args.args[2:4])
                    else:
                        self.simulate_event(n, s, m["phase"], cmd)
                else:
                    self.fail((n, turn, m.get("phase")))
        self.assertEqual(m["crossed"], list(range(1, 108)))
        self.assertEqual(ch.plan(snap(109, tick=tick+1), m), "DONE")
        self.assertEqual(m["step"], 109)
        self.assertTrue(m["allTransfersSeen"])
        self.assertEqual(m["crossed"], list(range(1, 109)))


if __name__ == "__main__":
    unittest.main()
