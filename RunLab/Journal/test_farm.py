"""Pure planner tests and optional replay of locally archived observations."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import farm as F
import test_hunts as Q
from test_tracker import initial_sample

T, H = F.T, F.H
PROOF = T.HANDOFF.parent


def reef(frame=1, *, remaining=(2, 2), foes=(), x=390):
    need = {k: v for k, v in zip(("Catcher Long", "Catcher Fly"), remaining) if v}
    s = Q.snap("Bay_Island_Test", (x, 10), frame, need, foes=foes)
    s["switches"]["rows"] = [dict(name="Chime Sequence", done=True, next=4, count=0)]
    return s


def empty(frame, n=1):
    return Q.snap(pos=(282.8, 27), frame=frame, missing={"Bone Roller": n} if n else {})


def assets(*names):
    return unittest.skipUnless(all((PROOF / name).exists() for name in names), "local captures not included")


class TestJournal(unittest.TestCase):
    def test_changes_are_counter_differences(self):
        before = Q.snap(missing={"Gull Mid": 2, "Pirate Hookshot": 31})["journal"]
        after = Q.snap(missing={"Pirate Hookshot": 30})["journal"]
        d = F.compare(before, after)
        self.assertEqual(d["total"], 3)
        self.assertEqual(d["completed"], ["Gull Mid"])
        self.assertEqual(d["review"], ["Pirate Hookshot"])
        with self.assertRaises(ValueError):
            F.compare(after, before)

    def test_same_interval_not_inferred_boss_cause(self):
        old = Q.snap(missing={"Pirate Boss": 1, "Pirate Crab": 8, "Pirate Huge": 1})["journal"]
        after = Q.snap(missing={"Pirate Crab": 3})["journal"]
        d = F.compare(old, after)
        self.assertEqual(d["total"], 7)
        self.assertEqual(d["sameInterval"], {"Pirate Crab": "Pirate Boss", "Pirate Huge": "Pirate Boss"})
        self.assertEqual(d["review"], ["Pirate Crab"])

    def test_different_gull_is_not_target(self):
        s = Q.snap("Bay_Fort_06", missing={"Gull Mid": 2}, foes=[("Bay Gull Small (1)", 200, 80, 35)])
        d = F.inspect_room(s["journal"], "Bay_Fort_06", room=s["room"])
        self.assertEqual((d["decision"], d["possible"]), ("verifySpawn", 0))
        self.assertEqual(F.inspect_room(s["journal"], "Bay_Fort_06")["decision"], "needObservation")
        with self.assertRaises(ValueError):
            F.inspect_room(s["journal"], "Bay_Fort_06", geometry=dict(room="Bay_04", rows=[]))

    @assets("fort06-164-journal.json", "handoff-fort02-journal.json", "fort06-room.json",
            "fort06-aftergulls-room.json", "fort06-map.json")
    def test_fort_before_and_after(self):
        before, after = T.load(T.HANDOFF), T.load(F.BASELINE)
        self.assertEqual(F.compare(before, after)["gain"],
                         {"Gull Mid": 2, "Pirate Hookshot": 1, "Pirate Hookfly": 1})
        need = T.deficits(after)
        direct = {k: n for k, n in need.items() if T.PARENTS.get(k) not in need}
        self.assertEqual((after["complete"], len(need), sum(need.values()), len(direct), sum(direct.values())),
                         (164, 94, 695, 85, 561))
        groups = F.coverage(after)
        self.assertEqual({k: (x["entries"], x["counts"]) for k, x in groups.items()},
                         {"ordinary": (64, 343), "special": (21, 218), "linked": (9, 134), "review": (0, 0)})
        self.assertEqual({k: v for x in groups.values() for k, v in x["remaining"].items()}, need)
        for name, j, targets in [("fort06-room", before, ["Gull Mid"]), ("fort06-aftergulls-room", after, [])]:
            room = T.load(PROOF / (name + ".json"))
            d = F.inspect_room(j, room["scene"], room=room, geometry=T.load(PROOF / "fort06-map.json"))
            self.assertEqual(d["targets"], targets)
            self.assertEqual(d["entries"]["Pirate Hookshot"]["mode"], "linked")
            self.assertTrue(all(g["name"].startswith("right") for g in d["gates"]))
            if targets:
                self.assertEqual(d["entries"]["Gull Mid"]["positions"], [[330.39, 21.59]])
                self.assertEqual(d["possible"], 1)
            else:
                self.assertEqual(d["decision"], "skip")

    @assets("fort06-164-journal.json", "reef-recovered-room.json", "fort-reached-switches.json")
    def test_historical_reef_with_later_goals(self):
        # Counterfactual replay: re-use the old visible roster with new goals.
        room = T.load(PROOF / "reef-recovered-room.json")
        d = F.inspect_room(T.load(F.BASELINE), room["scene"], room=room)
        self.assertEqual((d["targets"], d["possible"]), (["Catcher Long", "Catcher Fly"], 4))
        self.assertIn("Catcher", d["liveAlreadyFull"])
        self.assertEqual(d["gates"], [])
        self.assertEqual([d["entries"][key]["passesAtSameCount"] for key in d["targets"]], [3, 2])
        self.assertTrue(T.load(PROOF / "fort-reached-switches.json")["rows"][0]["done"])

    @assets("fort06-gull.csv", "fort06-gull2.csv", "fort06-gull3.csv", "fort06-room.json",
            "handoff-fort02-journal.json", "fort06-map.json")
    def test_dangerous_gull_trace_is_not_replayed_as_input(self):
        room = T.load(PROOF / "fort06-room.json")
        for filename in ("fort06-gull.csv", "fort06-gull2.csv", "fort06-gull3.csv"):
            with (PROOF / filename).open(encoding="utf-8-sig") as f:
                first = next(csv.DictReader(f))
            s = Q.snap(room["scene"], (float(first["x"]), float(first["y"])), hp=int(first["hp"]))
            s.update(journal=T.load(T.HANDOFF), room=room, map=T.load(PROOF / "fort06-map.json"))
            self.assertIn("血量", F.plan(s, {}))


class TestFarm(unittest.TestCase):
    def step(self, s, m, part=None):
        prior = deepcopy(s)
        text = F.plan(s, m)
        self.assertEqual(s, prior)
        self.assertEqual(m, json.loads(json.dumps(m)))
        self.assertTrue(text.startswith("here=" + s["state"]["scene"] + " check="), text)
        ms = sum(map(int, re.findall(r"\s(\d+):", text)))
        self.assertTrue(1000 <= ms <= 8000, text)
        if part:
            self.assertIn(part, text)
        return text

    def stop(self, s, m, part=None):
        text = F.plan(s, m)
        self.assertTrue(text.startswith("STOP "), text)
        if part:
            self.assertIn(part, text)

    def test_repeat_attack_until_counted(self):
        m = {}
        self.step(Q.mob(), m, ":*")
        damaged = Q.mob(2)
        damaged["room"]["foes"][0]["hp"] = 4
        self.step(damaged, m)
        self.assertEqual(m["farm"]["gained"], {})
        self.step(Q.mob(3, 1), m)
        self.assertEqual(F.plan(empty(4, 0), m), "DONE")
        self.assertEqual(m["farm"]["gained"], {"Bone Roller": 2})

    def test_delay_then_credit_and_completion(self):
        m = {}
        self.step(Q.mob(1, 1), m)
        self.step(empty(2), m, "1050:-")
        self.assertEqual(m["farm"]["lastAction"], "verify-credit")
        self.assertEqual(F.plan(empty(3, 0), m), "DONE")
        self.assertEqual(m["farm"]["confirmed"], ["Bone Roller"])

    def test_disappearance_without_journal_ends_without_reset(self):
        m = {}
        self.step(Q.mob(1, 1), m)
        self.step(empty(2), m, "1050:-")
        s = empty(3)
        s["room"]["weave"] = "swings=999 kills=999"
        self.stop(s, m, "未变化")
        self.assertEqual(m["farm"]["rounds"], 0)
        self.assertEqual(m["farm"]["skipped"], {"Bone Roller": 1})
        self.stop(Q.mob(4, 1), m, "新建")

    def test_unrelated_credit_is_not_focus_credit(self):
        m = {"target": 4}
        s = Q.mob(1, 1)
        s["journal"] = Q.snap(missing={"Bone Roller": 1, "Pirate Hookshot": 1})["journal"]
        self.step(s, m)
        self.step(empty(2), m)
        self.assertEqual(m["farm"]["lastDiff"]["gain"], {"Pirate Hookshot": 1})
        self.stop(empty(3), m, "未变化")
        self.assertEqual(m["farm"]["gained"], {})

    def test_reef_uses_live_distance_and_multiple_goals(self):
        m = {}
        s = reef(remaining=(1, 2), foes=[("Bay Fisher Long", 450, 10, 60), ("Bay Fisher Fly", 392, 10, 40)])
        self.step(s, m)
        self.assertEqual(m["farm"]["focus"], "Catcher Fly")
        self.step(reef(2, remaining=(1, 0), foes=[("Bay Fisher Long", 392, 10, 30)]), m)
        self.assertEqual(m["farm"]["focus"], "Catcher Long")
        self.assertEqual(F.plan(reef(3, remaining=(0, 0)), m), "DONE")
        self.assertEqual(m["farm"]["gained"], {"Catcher Long": 1, "Catcher Fly": 2})

    def test_reef_defers_missing_credit_and_continues_another_target(self):
        m = {"targets": ["叉隐士", "翼隐士"]}
        self.step(reef(foes=[("Bay Fisher Long", 392, 10, 60)]), m)
        self.step(reef(2), m, "1050:-")
        self.step(reef(3, foes=[("Bay Fisher Fly", 391, 10, 40)]), m)
        self.assertEqual(m["farm"]["skipped"], {"Catcher Long": 2})
        self.stop(reef(4, remaining=(2, 0)), m, "未变化")

    def door_reset(self):
        m = {}
        self.step(Q.mob(), m)
        self.step(empty(2), m, "1050:-")
        self.assertEqual(m["farm"]["lastAction"], "verify-clear")
        self.step(empty(3), m, "740:r:scene")
        return m

    def test_roundtrip_credit_requires_a_fresh_kill(self):
        m = self.door_reset()
        self.step(Q.snap("Weave_07", (1, 107), 4, {"Bone Roller": 1}), m, "740:l:scene")
        self.step(Q.mob(5, 1), m, ":*")
        self.assertEqual(m["farm"]["cycle"]["observed"], {"Bone Roller": 1})
        self.assertFalse(m["farm"]["cycle"]["credited"])
        self.assertEqual(F.plan(empty(6, 0), m), "DONE")
        self.assertTrue(m["farm"]["cycle"]["credited"])
        self.assertEqual(m["farm"]["rounds"], 1)

    def test_blank_door_falls_back_to_bench_once(self):
        m = self.door_reset()
        self.step(Q.snap("Weave_07", (1, 107), 4, {"Bone Roller": 1}), m, "740:l:scene")
        self.step(empty(5), m, "1050:-")
        self.step(empty(6), m, "740:r:scene")
        self.assertEqual(m["farm"]["cycle"]["mode"], "bench")
        s = Q.snap("Weave_07", (30.87, 107), 7, {"Bone Roller": 1})
        s["near"]["prompt"] = True
        s["fsms"] = "30.87,105.66 World/RestBench|Rest Bench|Idle"
        self.step(s, m, "65:u")
        s["state"].update(frame=8, state="Weave_07 PLAYING 30.87,107 hp9/9 silk12 Hunter lock air>", flags="")
        s["room"]["player"]["respawnScene"] = "Weave_07"
        s["progress"]["respawnMarkerName"] = "RestBench"
        self.step(s, m, "105:j")
        self.step(Q.snap("Weave_07", (1, 107), 9, {"Bone Roller": 1}), m, "740:l:scene")
        self.step(empty(10), m, "1050:-")
        self.stop(empty(11), m, "仍无有效计数")
        self.assertEqual(m["farm"]["rounds"], 2)

    def test_door_checks_return_identity(self):
        m = self.door_reset()
        self.stop(Q.snap("Weave_02", frame=4, missing={"Bone Roller": 1}), m, "转场")
        m = self.door_reset()
        self.step(empty(4), m, "1100:-:control")
        self.stop(empty(5), m, "未成功切换")
        for key, bad in (("closed", True), ("door", True), ("to", "Bad"), ("gate", "left9")):
            m = self.door_reset()
            s = Q.snap("Weave_07", (1, 107), 4, {"Bone Roller": 1})
            for gate in s["room"]["gates"]:
                if gate["to"] == "Weave_03":
                    gate[key] = bad
            self.stop(s, m)

    def bench_reset(self):
        m = {"target": "执灯者", "reset_empty": True}
        for frame, part in ((1, "1050:-"), (2, "740:r:scene")):
            self.step(Q.snap("Library_04", (66, 12), frame, {"Lightbearer": 5}), m, part)
        self.assertEqual(m["farm"]["cycle"]["mode"], "bench")
        return m

    def test_semi_persistent_uses_verified_free_bench(self):
        m = self.bench_reset()
        self.step(Q.bench(3), m, "65:u")
        self.step(Q.seated(4), m, "105:j")
        self.step(Q.snap("Library_10", (1, 4), 5, {"Lightbearer": 5}), m, "740:l:scene")
        self.step(Q.snap("Library_04", (10, 17), 6, {"Lightbearer": 5},
                         foes=[("Lightbearer", 11.4, 17, 41)]), m, ":*")

    def test_missing_prompt_paid_or_unknown_nearby_enemy(self):
        for reason in ("no prompt", "no object", "paid", "enemy"):
            s = Q.bench(3)
            if reason == "no prompt":
                s["near"]["prompt"] = False
            elif reason == "no object":
                s["fsms"] = ""
            elif reason == "paid":
                s["fsms"] += "\n100.60,4.80 Bell Toll Machine|Donate|Idle"
            else:
                s["room"]["foes"] = [dict(name="unknown", live=True, xy="101,6", hp=35)]
            self.stop(s, self.bench_reset())

    def test_incomplete_bench_evidence(self):
        for field in ("scene", "speed", "marker"):
            m = self.bench_reset()
            self.step(Q.bench(3), m)
            s = Q.seated(4)
            if field == "scene":
                s["progress"]["respawnScene"] = "Other"
            elif field == "speed":
                s["state"].pop("velocity")
            else:
                s["progress"]["respawnMarkerName"] = "Hazard Respawn"
                self.step(s, m, "1050:-")
                s["state"]["frame"] = 5
            self.stop(s, m)

    def test_island_patrol_only_over_observed_ground(self):
        m = {"target": "叉隐士"}
        self.step(reef(1, foes=[("Bay Fisher Long", 392, 10, 60)]), m)
        self.step(reef(2, remaining=(1, 2), x=420), m)
        with patch.object(H, "_navigate", return_value="2500:~390"):
            self.step(reef(3, remaining=(1, 2), x=420), m, "2500:~390")
        self.assertEqual(m["farm"]["cycle"]["mode"], "patrol")
        self.assertEqual(m["farm"]["worker"]["hunt"]["backtrack"], [390.0, 10.0])
        self.step(reef(4, remaining=(1, 2)), m, "1050:-")
        self.stop(reef(5, remaining=(1, 2)), m, "仍无有效计数")

    def test_no_automatic_empty_room_or_island_travel(self):
        self.stop(empty(1), {}, "没有值得")
        self.stop(empty(1), {"target": 4}, "没有本房有效计数")
        m = {"target": "叉隐士", "reset_empty": True}
        self.step(reef(), m)
        self.stop(reef(2), m, "没有可验证")

    def test_budget_is_global(self):
        for cfg, reason in (({"max_rounds": 0}, "刷新次数"), ({"auto_refresh": False}, "不允许")):
            self.step(Q.mob(), cfg)
            self.step(empty(2), cfg)
            self.stop(empty(3), cfg, reason)
        m = {"max_steps": 1}
        self.step(Q.mob(), m)
        self.stop(Q.mob(2, 1), m, "动作")

    def test_progress_and_observation_guard(self):
        m = {}
        self.step(Q.mob(), m)
        self.stop(Q.mob(), m, "新")
        m = {}
        self.step(Q.mob(1, 1), m)
        self.stop(Q.mob(2, 2), m, "回退")
        for extra in (dict(connected=False), dict(current="hold"), dict(remaining=1), dict(hp=4)):
            s = Q.mob()
            s["state"].update(extra)
            self.stop(s, {})
        for field in ("room", "map", "near", "switches"):
            s = Q.mob()
            s[field]["scene" if field != "map" else "room"] = "Elsewhere"
            self.stop(s, {})

    def test_playing_suffix_guard_does_not_bypass_pause_or_options(self):
        s = Q.mob()
        s["state"]["state"] += F._DORMANT
        self.step(s, {})
        s["state"]["state"] = s["state"]["state"].replace("PLAYING", "PAUSED/pause")
        self.stop(s, {}, "暂停")
        s["state"]["state"] += "/OptionsScreen"
        self.stop(s, {}, "设置")

    def test_guard_puzzle_and_people(self):
        for rows in ([], [dict(name="Chime Sequence", done=False)], [dict(name="other", done=True)]):
            s = reef(foes=[("Bay Fisher Long", 392, 10, 60)])
            s["switches"]["rows"] = rows
            self.stop(s, {})
        for key, room in (("Pirate Hookshot", "Bay_Fort_02"), ("Jelly Giant", "Bay_Cave_06"),
                          ("Maggots", "Bay_04"), ("Rosary Pilgrim", "Bonegrave"), ("Catcher", "Bay_Raft")):
            self.stop(Q.snap(room, missing={key: 1}), {"target": key})

    def test_bad_navigation_command_cannot_escape(self):
        for reply in ("1050:p", "1050:x", "9999:r", "1050:r menu", "here=Other check=1,2,3,4,3,1 1400:r"):
            with patch.object(H, "_navigate", return_value=reply):
                self.stop(Q.mob(xy=(190, 12)), {})

    def test_real_offline_navigation_on_synthetic_ground(self):
        if not (ROOT.parent / "Atlas/Pilot/navigator.py").exists():
            self.skipTest("Pilot not included")
        self.step(reef(foes=[("Bay Fisher Long", 412, 10, 54)]), {}, ":~")

    def test_gain_during_travel_does_not_validate_return(self):
        m = {}
        self.step(Q.mob(1, 3), m)
        self.step(empty(2, 2), m)
        self.step(empty(3, 2), m)
        self.step(Q.snap("Weave_07", (1, 107), 4, {"Bone Roller": 1}), m)
        self.assertFalse(m["farm"]["cycle"]["credited"])
        self.assertFalse(m["farm"]["visitGain"])
        self.step(empty(5), m)
        self.step(empty(6), m)
        self.assertEqual(m["farm"]["cycle"]["mode"], "bench")

    def test_maps_guard_missing_data_and_hazards(self):
        s = Q.mob()
        s["map"]["rows"].append(dict(layer="Hazard", hazard=True, bounds=[168, 10, 172, 12]))
        d = F.inspect_room(s["journal"], "Weave_03", room=s["room"], geometry=s["map"])
        self.assertEqual(d["entries"]["Bone Roller"]["hazardOverlap"], 1)
        self.stop(s, {}, "固定伤害")
        s = Q.mob()
        del s["near"]["prompt"]
        self.stop(s, {}, "提示")
        s = Q.mob()
        s["state"]["state"] = s["state"]["state"].replace("Weave_03", "Weave_07")
        self.stop(s, {}, "不匹配")

    def test_islands_and_bench_candidates(self):
        journal = initial_sample()
        for scene, expected in (("Bay_Island_Test", []), ("Bay_Island_Clam", []), ("Bay_Island", []),
                                ("Bay_Cave_06", ["Bay_Cave_Sub"]), ("Bay_Mansion", ["Bay_Mansion_Interior_top"])):
            d = F.inspect_room(journal, scene)
            self.assertEqual([p["room"] for p in d["benchRooms"]], expected)
            self.assertEqual(d["targets"], [])
            self.assertIsNone(d["possible"])


if __name__ == "__main__":
    unittest.main()
