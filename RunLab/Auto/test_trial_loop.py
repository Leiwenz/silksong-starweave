"""Isolated Trial loop regressions using small, sanitized encounter fixtures.

No run(), controller import, session or recording files. All observations are
in-memory reconstructions. The room/FSM positions and actions come from the
named Fort 08 encounters. Timestamps, counters and menu state are test data.
"""
from __future__ import annotations

from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
import json
import math
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import Mock, call, patch

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))

from Auto import sea_trial
from Auto.guard import StopInput


def _isolated_loop():
    # Even importing the production controller is outside this test's boundary.
    # Load the real policy adapter privately, never replacing Auto.trial_loop.
    unavailable = ModuleType("controller")
    spec = spec_from_file_location("_offline_trial_loop", LAB / "Auto" / "trial_loop.py")
    module = module_from_spec(spec)
    with patch.dict(sys.modules, {"controller": unavailable}):
        spec.loader.exec_module(module)
    if module.pad is not unavailable:
        raise AssertionError("Trial module did not bind to the isolated dependency")
    return module


loop = _isolated_loop()
ROOM = "Bay_Fort_08"
STAMP = 1200000000
REPLY = "test-42 observed"
CONTINUE = "_UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"
HOOK = "Bay Pirate Hookshot"
TWIN = HOOK + " (1)"
GUN = "Bay Pirate Cannon"
HULK = "Bay Pirate Hulk"
DORMANT = (3, HULK, "Jump In Setup", "64.33,7.00", 170)
SECOND = (2, TWIN, "Jump In Setup", "46.38,4.65", 85)
INACTIVE_GUN = (2, GUN, "Fly In Ready", "67.84,9.97", 60)
CORPSE = "50.15,7.81 Hornet Cocoon Corpse(Clone)|Break|Init"

# Reduced from fort08-wave1a, fort08-airshot, fort08-hulk1 and fort08-rec2.
# The first two waves have actors with exactly the same name. Keep even
# dormant actors in room.foes, as in the original room observations.
WAVE1 = (SECOND, INACTIVE_GUN, (1, HOOK, "Slash", "55.21,4.61", 66),
         (1, TWIN, "Slash End", "52.13,4.61", 66), DORMANT)
WAVE2 = ((2, GUN, "Shoot Antic", "70.41,6.92", 6),
         (2, TWIN, "Downslash Antic", "59.73,9.09", 85), DORMANT)
WAVE3 = ((3, HULK, "Run To Stomp", "60.01,6.90", 170),)


def fixture(actors=WAVE1, *, position="48.58,4.57", hp=5, silk=2, frame=42, local=False,
            paused=False, auto=False, selection=CONTINUE, crest="Seafarer", corpse=False):
    """Project the same encounters into full and 21-unit scans."""
    mode = "PAUSED/pause" if paused else "PLAYING"
    view = f"{ROOM} {mode} {position} hp{hp}/10 silk{silk} geo0 {crest} "
    view += ("lock" if paused else "ok") + " g> " + selection
    status = dict(state=view, scene=ROOM, connected=True, current="", key="", remaining=0,
                  flags="G", autoPaused=auto, id="test-42", frame=frame, xy=position,
                  velocity="0.00,0.00", time="00:00:01.000")
    room = dict(scene=ROOM, state=view, enabledStates=["onGround"], timer=12.5,
                movement="native", player=dict(mode="Off", hasDoubleJump=True, hasDash=True,
                                              hasHarpoonDash=True), foes=[])
    active, global_lines = [], []
    for wave, name, action, xy, health in actors:
        room["foes"].append(dict(name=name, xy=xy, hp=health, live=True))
        global_lines.append(f"{xy} Battle Scene/Wave {wave}/{name}|Control|{action}")
        if math.dist(sea_trial.xy(position), sea_trial.xy(xy)) <= 21:
            active.append(f"{xy} {name}|Control|{action}")
    if corpse:
        global_lines.append(CORPSE)
        if math.dist(sea_trial.xy(position), (50.15, 7.81)) <= 21:
            active.append(CORPSE)
    return dict(state=status, room=room, fsms="" if local else "\n".join(global_lines),
                near=dict(scene=ROOM, status=view, here=position, active=active, samples=[]),
                progress=dict(completedMemory_seafarer=True, bayFort08_battleCompleted=False,
                              HeroCorpseMoneyPool=1 if corpse else 0, HeroCorpseScene=ROOM if corpse else ""))


def fake_snapshot_source(s):
    # Intentionally no request, play, session_epoch or other external methods.
    src = Mock(spec_set=["data", "read"])

    def get(key, *, since_ns):
        if since_ns != STAMP or key not in ("status", "room", "near", "progress"):
            raise AssertionError("Unexpected observation or stale sensor stamp")
        return deepcopy(s["state" if key == "status" else key])

    def read(name, *, since_ns):
        if since_ns != STAMP or name != "fsms.txt":
            raise AssertionError("Unexpected text read")
        return s["fsms"]

    src.data.side_effect = get
    src.read.side_effect = read
    return src


class ValidateTests(unittest.TestCase):
    def test_guards_are_idempotent_even_on_multiple_keys(self):
        keys = ["245:rj", "140:rf", "175:-", "210:*l", "100:da"]
        expected = " ".join(f"{loop.GUARD} {key}" for key in keys)
        mixed = f"here={ROOM} {loop.GUARD} {keys[0]} {loop.GUARD} " + " ".join(keys[1:])
        self.assertEqual(loop.validate(mixed), expected)
        self.assertEqual(loop.validate(expected), expected)
        self.assertEqual(expected.count(loop.GUARD), len(keys))

    def test_only_allowed_stop_conditions_survive(self):
        for stop in ("hit", "land", "air", "wall", "x>52", "x<55.25", "y<4.6", "y>10"):
            word = "270:rj:" + stop
            with self.subTest(stop=stop):
                self.assertEqual(loop.validate(word), loop.GUARD + " " + word)

    def test_duration_and_count_limits(self):
        for valid in ("1750:b 1650:-", " ".join(["100:a"]*14)):
            self.assertEqual(loop.validate(valid).count(loop.GUARD), len(valid.split()))
        for invalid in ("", f"here={ROOM}", loop.GUARD, "0:j", "010:f", "-5:r", "1751:b",
                        "1750:b 1651:-", " ".join(["100:j"]*15)):
            with self.subTest(invalid=invalid), self.assertRaises(StopInput):
                loop.validate(invalid)

    def test_rejects_menus_wrong_scene_and_guard_substitution(self):
        for bad in ("here=Bay_Fort_06", "check=41.7,72,3.4,23,0,0", "menu", "65:p", "115:z",
                    "110:x", "safe", "trace", "snap", "read=anything", "200:!hold",
                    "160:~44", "400:%9", "125:l:scene", "500:-:in=Bay_Fort_12",
                    "0.1:f", "100:j:hit:air", "130:ja,evil", "DONE", "STOP"):
            with self.subTest(bad=bad), self.assertRaises(StopInput):
                loop.validate("100:a " + bad + " 100:-")


class SnapshotTests(unittest.TestCase):
    def test_full_reuses_stamp_and_never_modifies_source(self):
        s = fixture()
        src = fake_snapshot_source(s)
        with patch.object(loop, "pad", src):
            out = loop.snapshot(REPLY, STAMP)
        self.assertEqual(out, s)
        self.assertEqual(src.data.call_args_list, [call(k, since_ns=STAMP)
                        for k in ("status", "room", "near", "progress")])
        src.read.assert_called_once_with("fsms.txt", since_ns=STAMP)
        out["room"]["foes"].clear()
        self.assertTrue(s["room"]["foes"])

    def test_quick_scan_never_reuses_global_text(self):
        s = fixture(WAVE2, position="69.66,4.57")
        src = fake_snapshot_source(s)
        src.read.side_effect = AssertionError("local mode read global scan")
        with patch.object(loop, "pad", src):
            out = loop.snapshot(REPLY, STAMP, local=True)
        self.assertEqual(out["fsms"], "")
        self.assertEqual(out["near"]["active"], s["near"]["active"])
        src.read.assert_not_called()
        self.assertIn("scan", loop.INFO.split())
        self.assertNotIn("scan", loop.QUICK.split())
        for request in (loop.INFO, loop.QUICK):
            self.assertEqual(request.split()[-1], "status")
            self.assertIn("read=HeroCorpse,bayFort08_battleCompleted,Seafarer", request.split())

    def test_stale_ack_short_circuits_all_other_sensors(self):
        for field, value in (("scene", "Bay_Fort_12"), ("id", "test-420")):
            s = fixture()
            s["state"][field] = value
            src = fake_snapshot_source(s)
            with self.subTest(field=field), patch.object(loop, "pad", src), self.assertRaises(StopInput):
                loop.snapshot(REPLY, STAMP)
            src.data.assert_called_once_with("status", since_ns=STAMP)
            src.read.assert_not_called()

    def test_mismatched_room_or_near_and_stale_read(self):
        for key in ("room", "near"):
            s = fixture()
            s[key]["scene"] = "Bay_Fort_12"
            src = fake_snapshot_source(s)
            with self.subTest(key=key), patch.object(loop, "pad", src), self.assertRaises(StopInput):
                loop.snapshot(REPLY, STAMP)
            src.read.assert_not_called()
        src = fake_snapshot_source(fixture())
        src.data.side_effect = TimeoutError("stale fixture")
        with patch.object(loop, "pad", src), self.assertRaises(TimeoutError):
            loop.snapshot(REPLY, STAMP, local=True)
        src.read.assert_not_called()


class LocalAndSummaryTests(unittest.TestCase):
    def test_full_and_quick_wave_reconstruction(self):
        for actors, position, expected in ((WAVE1, "48.58,4.57", 1),
                                           (WAVE2, "69.66,4.57", 2),
                                           (WAVE3, "44.46,4.57", 3)):
            with self.subTest(wave=expected):
                full = fixture(actors, position=position)
                local = fixture(actors, position=position, local=True)
                a = sea_trial.recognize(full)
                b = sea_trial.recognize(local)
                self.assertEqual(a, b)
                self.assertEqual({e.wave for e in b[0]}, {expected})
                self.assertEqual(loop.summary(full), loop.summary(local))

    def test_local_duplicate_name_with_remote_setup_marker(self):
        s = fixture((SECOND, (1, TWIN, "Scuttle", "64.61,5.85", 28), DORMANT),
                    position="71.16,4.57", local=True)
        self.assertNotIn("46.38,4.65", "\n".join(s["near"]["active"]))
        enemies, _ = sea_trial.recognize(s)
        self.assertEqual([(e.wave, e.hp) for e in enemies], [(1, 28)])
        s["room"]["foes"][0]["live"] = False
        self.assertEqual(sea_trial.recognize(s)[0][0].wave, 2)

    def test_scan_visibility_is_not_death_or_completion(self):
        s = fixture(((2, GUN, "Fly Aggro", "44.93,10.03", 6), DORMANT),
                    position="69.66,4.57", local=True)
        self.assertEqual(sea_trial.recognize(s), ([], None))
        report = loop.summary(s)
        self.assertEqual(report["foes"], [])
        self.assertFalse(report["done"])
        self.assertNotEqual(loop.decide(s, {}), "DONE")
        self.assertTrue(s["room"]["foes"][0]["live"])

    def test_distant_cocoon_needs_full_scan(self):
        # The arena reaches x71.16. The recorded cocoon at x50.15, y7.81 can
        # lie just outside the 21-unit local scan while the pool is positive.
        s = fixture(WAVE2, position="71.16,4.57", hp=8, silk=2, corpse=True)
        src = fake_snapshot_source(s)
        with patch.object(loop, "pad", src):
            quick = loop.snapshot(REPLY, STAMP, local=True)
            full = loop.snapshot(REPLY, STAMP, local=False)
        self.assertIsNone(loop.summary(quick)["cocoon"])
        self.assertGreater(loop.summary(quick)["pool"], 0)
        self.assertTrue(loop.decide(quick, {}).startswith("STOP"))
        self.assertEqual(loop.summary(full)["cocoon"], (50.15, 7.81))
        self.assertIn(loop.GUARD, loop.validate(loop.decide(full, {})))

    def test_waiting_entries_only_do_not_activate_future_waves(self):
        for local in (True, False):
            s = fixture((SECOND, INACTIVE_GUN, DORMANT), position="57.10,4.57", local=local)
            self.assertEqual(sea_trial.recognize(s), ([], None))
            self.assertFalse(loop.summary(s)["done"])
            self.assertIn(loop.GUARD, loop.validate(loop.decide(s, {})))

    def test_full_text_wins_and_invalid_range_cannot_create_target(self):
        s = fixture(WAVE3, position="44.46,4.57")
        s["near"]["active"] = [CORPSE, "50.00,4.57 Bay Pirate Hookshot|Control|Slash"]
        self.assertEqual(sea_trial.recognize(s)[1], None)
        s["fsms"] = ""
        s["near"]["active"] = [
            "57.90,6.90 Bay Pirate Hulk|Control|Run To Stomp",
            "60.01,6.90 Bay Pirate Hulk|Climb Step|Check",
            "60.01,6.90 Bay Pirate Hulk|harpoon_evade|Idle",
            "60.01,6.90 Bay Pirate Other|Control|Run To Stomp",
        ]
        self.assertEqual(sea_trial.recognize(s), ([], None))
        s["near"]["active"].append("60.05,6.90 Bay Pirate Hulk|Control|Run To Stomp")
        self.assertEqual(sea_trial.recognize(s)[0][0].hp, 170)
        s["room"]["foes"][0]["hp"] = 0
        self.assertEqual(sea_trial.recognize(s), ([], None))

    def test_summary_projects_combat_fields_and_omits_ui_and_noise(self):
        s = fixture(WAVE3, position="44.46,4.57", hp=2, silk=3, local=True, corpse=True)
        s["near"]["samples"] = [
            dict(name="test shot", risk=2, layer=22, xy="48,5", vel="-20,0", private="omit"),
            dict(name="ignored", risk=1, layer=2),
            dict(name="zero", risk=0, layer=11),
        ]
        before = deepcopy(s)
        result = loop.summary(s)
        self.assertEqual(s, before)
        self.assertEqual(result["foes"], [(3, HULK, "Run To Stomp", 60.01, 6.90, 170)])
        self.assertEqual(result["cocoon"], (50.15, 7.81))
        self.assertEqual(result["pool"], 1)
        self.assertEqual(result["hazards"], [("test shot", "48,5", "-20,0")])
        self.assertEqual((result["time"], result["frame"], result["xy"], result["v"], result["flags"],
                          result["timer"]), ("00:00:01.000", 42, "44.46,4.57", "0.00,0.00", "G", 12.5))
        self.assertNotIn("_UIManager", result["hero"])
        self.assertNotIn("omit", json.dumps(result))
        self.assertNotIn("fsms", result)


class DecideTests(unittest.TestCase):
    def test_real_policy_from_mocked_snapshot_through_validation(self):
        for local in (False, True):
            s = fixture(WAVE3, position="44.46,4.57", hp=2, silk=3)
            src = fake_snapshot_source(s)
            with self.subTest(local=local), patch.object(loop, "pad", src):
                captured = loop.snapshot(REPLY, STAMP, local=local)
                before = deepcopy(captured)
                memory = {}
                reference = sea_trial.plan(deepcopy(captured), {})
                action = loop.decide(captured, memory)
                self.assertEqual(captured, before)
                self.assertEqual(memory["sea_trial"]["wave"], 3)
                self.assertEqual(action, reference)
                self.assertIn(loop.GUARD, loop.validate(action))
                self.assertTrue(memory["sea_trial"]["reason"])
                self.assertTrue(loop.decide(captured, memory).startswith("STOP"))

    def test_no_decision_on_unsafe_status(self):
        for change in (dict(connected=False), dict(current="125:a"), dict(key="f"),
                       dict(remaining=1), dict(frame=-1), dict(id=None), dict(xy="nan,5")):
            s = fixture()
            s["state"].update(change)
            with self.subTest(change=change), self.assertRaises(StopInput):
                loop.decide(s, {})
        for s in (fixture(hp=0), fixture(paused=True),
                  fixture(paused=True, auto=True, selection=CONTINUE.replace("ContinueButton", "OptionsButton"))):
            with self.assertRaises(StopInput):
                loop.decide(s, {})

    def test_character_mode_and_memory_guard_before_planner(self):
        s1, s2, s3, s4 = fixture(crest="Hunter_v3"), fixture(), fixture(), fixture()
        s2["room"]["player"]["mode"] = "SteelSoul"
        s3["progress"]["completedMemory_seafarer"] = False
        del s4["progress"]["completedMemory_seafarer"]
        with patch.object(loop.ai, "plan", side_effect=AssertionError("guard was bypassed")):
            for s in (s1, s2, s3, s4):
                self.assertTrue(loop.decide(s, {}).startswith("STOP"))

    def test_memories_are_distinct_and_cocoon_has_priority(self):
        s = fixture(local=True, position="49.76,4.57", hp=8, silk=2, corpse=True)
        s["progress"]["bayFort08_battleCompleted"] = True
        self.assertEqual(loop.summary(s)["cocoon"], (50.15, 7.81))
        result = loop.validate(loop.decide(s, {}))
        self.assertIn("jua", result)
        self.assertEqual(result.count(loop.GUARD), 2)
        s["near"]["active"].remove(CORPSE)
        self.assertTrue(loop.decide(s, {}).startswith("STOP"))
        s["progress"].update(HeroCorpseMoneyPool=0, HeroCorpseScene="")
        self.assertEqual(loop.decide(s, {}), "DONE")
        s["progress"]["bayFort08_battleCompleted"] = False
        self.assertFalse(loop.summary(s)["done"])
        self.assertNotEqual(loop.decide(s, {}), "DONE")

    def test_automatic_pause_can_resume_only_at_continue(self):
        s = fixture(WAVE3, position="44.46,4.57", hp=2, silk=3, paused=True, auto=True)
        self.assertIn("check=", loop.validate(loop.decide(s, {})))
        s["room"]["enabledStates"].append("dead")
        self.assertTrue(loop.decide(s, {}).startswith("STOP"))


if __name__ == "__main__":
    unittest.main()
