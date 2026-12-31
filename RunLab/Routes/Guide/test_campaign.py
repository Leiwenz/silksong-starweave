"""五钟决策的纯内存回放。只使用人工观测和随模块分发的路线索引。"""
import copy
import json
import math
import re
import unittest
from unittest.mock import patch

import campaign as c
import guide as g
from test_guide import fake


def pose(s, xy, hp=5, flags="G", silk=10, status="ok"):
    sc = s["room"]["scene"]
    here = ",".join(map(str, xy))
    facing = "g>" if "G" in flags else "air>"
    text = f"{sc} PLAYING {here} hp{hp}/5 silk{silk} geo1 Hunter {status} {facing}"
    s["state"].update(scene=sc, xy=here, flags=flags, state=text, velocity="0,0")
    s["room"].update(state=text, enabledStates=["onGround"] if "G" in flags else [])
    s["near"].update(here=here, status=text)
    return s


def frame(n, xy=None, **options):
    s = fake(n)
    scene = s["room"]["scene"]
    s.update(state=dict(connected=True, current="", remaining=0, autoPaused=False),
             near=dict(scene=scene, active=[], prompt=False, samples=[]),
             map=dict(room=scene, rows=[]), switches=dict(scene=scene, rows=[], hits=[]),
             fsms="", shapes="")
    return pose(s, xy or g.entered_at(n) or (12, 10), **options)


def foe(name, xy, hp=20):
    return dict(name=name, hp=hp, live=True, xy=xy)


def unlock(s, key):
    if key == "spear":
        s["bag"]["tools"][0]["owned"] = True
    else:
        s["progress"][key] = True
        if key in g.ROOM_FIELDS:
            s["room"]["player"][key] = True


class Replay(unittest.TestCase):
    def check_packet(self, command, scene):
        self.assertTrue(command.startswith("here="+scene+" check="), command)
        guard = list(map(float, command.split()[1][6:].split(",")))
        self.assertEqual(len(guard), 6)
        self.assertGreaterEqual(guard[4], 3)
        self.assertIn(guard[5], (0, 1))
        self.assertNotIn("menu", command)
        for term in command.split()[2:]:
            self.assertRegex(term, r"^[1-9]\d*:[^: ]+(:[^: ]+)?$")
            self.assertLessEqual(int(term.split(":")[0]), 6000)
            self.assertNotRegex(term.split(":")[1], r"[piQMTJzx]")

    def test_observe_last_and_read_fields(self):
        self.assertEqual(c.OBSERVE.split()[-1], "status")
        self.assertIn(c.READ, c.OBSERVE.split())
        self.assertTrue(c.READ.startswith("read="))
        self.assertTrue(set(g.FIELDS).issubset(c.READ[5:].split(",")))
        self.assertNotIn("menu", c.OBSERVE.split())

    @patch.object(c, "navigate", return_value="215:r")
    def test_first_observation_every_step(self, navigate):
        for n in range(1, 185):
            with self.subTest(n=n):
                s = frame(n)
                original = copy.deepcopy(s)
                m = {"step": n}
                command = c.plan(s, m)
                self.assertEqual(m["step"], 90 if n == 88 else n)
                self.assertEqual(s, original)
                json.dumps(m, allow_nan=False)
                if n == 160:
                    self.assertIn("四柱", command)
                else:
                    self.check_packet(command, s["state"]["scene"])
        self.assertTrue(navigate.called)

    @patch.object(c, "navigate", return_value="215:r")
    def test_chain_from_tutorial_to_second_bell(self, navigate):
        """导航替身将下一帧放在指示位置。门、动作、击败和物品由下面的模拟器分别确认。"""
        m, crossed = {}, []
        for n in range(1, 36):
            s = frame(n)
            s["near"]["prompt"] = True
            s["progress"].update(silkRegenMax=0 if n <= 17 else 1)
            if n == 28:
                s["progress"]["Bone_East_04b_ExplodeWall"] = False
            if n == 22:
                # 模拟骨洞底层通道出口，另测入口下落。
                pose(s, (29.4, 3.55))
            for turn in range(36):
                navigate.reset_mock()
                command = c.plan(s, m)
                self.check_packet(command, s["state"]["scene"])
                self.assertEqual(m["step"], n)
                m = json.loads(json.dumps(m, allow_nan=False))
                if navigate.called:
                    args, opts = navigate.call_args
                    self.assertEqual(opts["min_hp"], 3)
                    self.assertEqual(set(opts["skills"]), {"dash"} if s["room"]["player"]["hasDash"] else set())
                    pose(s, args[2:4])
                    continue
                phase = m["phase"]
                if ":scene" in command:
                    self.assertEqual(phase, "前往"+g.ROUTE[n]["to"])
                    if n in g.BELL:
                        self.assertTrue(s["progress"][g.BELL[n][0]])
                    if n in (6, 17, 33):
                        self.assertTrue(s["progress"][g.BATTLES[n][0]])
                    if n == 15:
                        self.assertTrue(s["bag"]["tools"][0]["owned"])
                    if n == 30:
                        self.assertTrue(s["room"]["player"]["hasDash"])
                    crossed.append(n)
                    break
                if phase.startswith("等待") and n in (6, 33) or phase.startswith("朝钟兽封印"):
                    s["room"]["foes"] = [foe({6:"Mossbone Mother", 17:"Bone Beast", 33:"Lace Boss1"}[n], c.ARENAS[n])]
                elif phase.startswith("战斗"):
                    s["room"]["foes"] = []
                    unlock(s, g.BATTLES[n][0])
                elif phase.startswith("绑定"):
                    unlock(s, c.SHRINES[n][0])
                elif phase.startswith("敲响"):
                    unlock(s, g.BELL[n][0])
                elif phase.startswith("收取第一颗丝心"):
                    s["progress"]["silkRegenMax"] = 1
                elif phase.startswith("破开西侧爆石"):
                    s["progress"]["Bone_East_04b_ExplodeWall"] = True
                elif phase not in ("疾风步回程杆", "蕾丝前闸杆", "深坞高层悬台", "放下骨洞悬台"):
                    self.fail((n, turn, command, m))
            else:
                self.fail((n, m))
        self.assertEqual(crossed, list(range(1, 36)))

    @patch.object(c, "navigate", return_value="240:l")
    def test_tutorial_repeat_and_gate_feedback(self, navigate):
        s = frame(1, (48, 4.55))
        m = {}
        self.assertIn("240:l", c.plan(s, m))
        self.assertEqual(m["step"], 1)
        self.assertEqual(navigate.call_args.kwargs["skills"], [])
        pose(s, m["target"])
        for _ in range(2):
            self.assertIn(":l:scene", c.plan(s, m))
            self.assertEqual(m["step"], 1)
        self.assertIn("240:l", c.plan(frame(2), m))
        self.assertEqual(m["step"], 2)
        self.assertIn("240:l", c.plan(frame(3), m))
        self.assertEqual(m["step"], 3)
        pose_at_5 = frame(5, (23, 90))
        self.assertIn("240:l", c.plan(pose_at_5, {}))
        self.assertEqual(navigate.call_args.args[2:], (6.285, 97.553))

    @patch.object(c, "navigate", return_value="240:l")
    def test_navigator_feedback_and_native_skills(self, nav):
        s = frame(32)
        self.assertIn("240:l", c.plan(s, {"step":32}))
        self.assertEqual(nav.call_args.kwargs["skills"], ["dash"])
        nav.return_value = "DONE"
        self.assertIn(":-", c.plan(frame(1), {}))
        nav.return_value = "STOP 路径阻塞"
        self.assertIn("路径阻塞", c.plan(frame(1), {}))
        nav.return_value = "here=Other check=0,1,0,1,3,1 200:r"
        self.assertTrue(c.plan(frame(1), {}).startswith("STOP "))
        for n, key in ((31,"hasDash"), (47,"hasBrolly"), (83,"hasWalljump"), (168,"hasHarpoonDash")):
            s = frame(n)
            s["room"]["player"][key] = s["progress"][key] = False
            self.assertIn("需要", c.plan(s, {"step":n}))

    def test_gate_interaction_and_stuck(self):
        s = frame(6, (28.02, 17.55))
        unlock(s, "defeatedMossMother")
        m = {"step":6}
        self.assertIn(":-", c.plan(s, m))
        s["near"]["prompt"] = True
        cmd = c.plan(s, m)
        self.assertIn(":u:scene", cmd)
        self.assertEqual(m["step"], 6)
        first = next(a for a in s["room"]["gates"] if a["name"] == "door1 firstExit")
        first["closed"] = True
        self.assertIn(":u:scene", c.plan(s, m))
        for a in s["room"]["gates"]:
            a["closed"] = True
        for _ in range(7):
            value = c.plan(s, m)
        self.assertTrue(value.startswith("STOP "), value)

    def test_boss_seal_heart_and_bell(self):
        s = frame(17, c.ARENAS[17])
        s["progress"]["silkRegenMax"] = 0
        s["room"]["foes"] = [foe("Bone Beast", (85, -15))]
        m = {"step":17}
        self.assertIn(":rf", c.plan(s, m))
        s["room"]["foes"] = [foe("Bone Beast", (82, 4))]
        self.assertIn(":!:hit", c.plan(s, m))
        s["room"]["foes"] = []
        unlock(s, "defeatedBellBeast")
        pose(s, (86.12,3.55))
        s["near"]["prompt"] = True
        self.assertIn(":b", c.plan(s, m))
        m = {"step":18}
        s = frame(18, (18.86,4.55))
        self.assertIn(":ra", c.plan(s, m))
        self.assertIn(":ra", c.plan(s, m))
        unlock(s, "bellShrineBoneForest")
        pose(s, (29.6,4.55))
        self.assertIn(":r:scene", c.plan(s, m))

    def test_abilities_never_guessed(self):
        s = frame(17, c.ARENAS[17])
        s["bag"]["tools"][0]["owned"] = False
        s["progress"]["hasSilkSpecial"] = True
        self.assertIn("丝之矛", c.plan(s, {"step":17}))
        s = frame(17, c.ARENAS[17], silk=0)
        self.assertIn("丝不足", c.plan(s, {"step":17}))
        s = frame(106)
        s["progress"]["bellShrineWilds"] = False
        self.assertIn("五钟未齐", c.plan(s, {"step":106}))
        s = frame(179)
        s["progress"]["HasMelodyLibrarian"] = False
        self.assertIn("管理员", c.plan(s, {"step":179}))

    def test_switch_and_obstacle_responses(self):
        s = frame(27, c.TOP[27])
        s["map"]["rows"] = [dict(name="explode_wall_norck", bounds=[208,40.6,213,42.8])]
        m = {"step":27}
        self.assertIn(":ua", c.plan(s,m))
        self.assertIn(":ua", c.plan(s,m))
        s["map"]["rows"] = []
        self.assertIn(":j:scene", c.plan(s,m))
        s = frame(28, (46.75, 45.55))
        s["progress"]["Bone_East_04b_ExplodeWall"] = False
        self.assertIn(":la", c.plan(s, {"step":28}))
        s = frame(30, (100.03, 13.55))
        s["near"]["prompt"] = True
        self.assertIn(":b", c.plan(s, {"step":30}))
        unlock(s, "hasDash")
        pose(s, (6.54, 7.55))
        self.assertIn(":ua", c.plan(s, {"step":30}))

    @patch.object(c, "navigate", return_value="214:r")
    def test_farm_and_lift(self, nav):
        s = frame(42, (62.7,17.55))
        s["room"]["foes"] = [foe("Spine Floater", (64,21))]
        m = {"step":42}
        self.assertIn("!hold", c.plan(s,m))
        s["bag"]["items"] = [{"name":"Common Spine", "n":25}]
        self.assertIn("214:r", c.plan(s,m))
        self.assertEqual(m["phase"], "前往Bone_East_09")
        s = frame(179, (39.95,4.58))
        s["near"]["prompt"] = True
        m = {"step":179}
        self.assertIn(":n", c.plan(s,m))
        unlock(s, "UnlockedMelodyLift")
        self.assertIn(":u:", c.plan(s,m))

    def test_completion_and_final_bind(self):
        s = frame(184, (42.15, 133.55))
        s["room"]["foes"] = [foe("Silk Boss", (44,139))]
        m = {"step":184}
        self.assertIn(":!:hit", c.plan(s,m))
        s["room"]["foes"] = []
        s["near"]["prompt"] = True
        s["progress"]["soulSnareReady"] = True
        command = c.plan(s,m)
        self.assertIn(":b", command)
        self.assertNotIn(":n", command)
        for scene in ("Cinematic_Ending_A","End_Credits","End_Credits_Scroll"):
            self.assertIn(":-", c.plan({"state":{"scene":scene}},m))
        self.assertTrue(c.plan({"state":{"scene":"Cinematic_Ending_C"}},m).startswith("STOP "))
        self.assertEqual(c.plan({"state":{"scene":"End_Game_Completion"}},m),"DONE")

    @patch.object(c, "navigate", return_value="150:r")
    def test_unsafe_and_mixed_frames(self, nav):
        for s in (None, {}, frame(1,hp=2), frame(1,hp=0), frame(1,flags="H"),
                  frame(1,flags="S"), {"state":{"scene":"Menu_Title"}}):
            self.assertTrue(c.plan(s, {}).startswith("STOP "))
        for key, fields in (("state",{"remaining":1}),("state",{"current":"240:j"}),
                            ("state",{"connected":False}),("room",{"scene":"Other"}),
                            ("state",{"xy":[1,math.nan]}),("near",{"here":"999,0"}),
                            ("map",{"room":"Other"}),("near",{"scene":"Other"}),
                            ("switches",{"scene":"Other"}),("progress",{"blackThreadWorld":True})):
            s = frame(1)
            s[key].update(fields)
            self.assertTrue(c.plan(s, {}).startswith("STOP "), fields)
        s = frame(1)
        s["state"]["state"] = s["state"]["state"].replace("PLAYING", "PLAYING/pause") + " /NewPauseMenuScreen/Container/Controls/ContinueButton"
        self.assertTrue(c.plan(s, {}).startswith("STOP "))
        s["state"]["autoPaused"] = True
        self.assertIn("150:r", c.plan(s, {}))
        s["state"]["state"] = s["state"]["state"].replace("ContinueButton", "QuitButton")
        self.assertTrue(c.plan(s, {}).startswith("STOP "))
        self.assertEqual(nav.call_count, 1)


if __name__ == "__main__":
    unittest.main()
