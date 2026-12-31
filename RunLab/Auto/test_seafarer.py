"""Synthetic observations only. Do not import a game or controller client here."""

from copy import deepcopy
import csv
import json
from pathlib import Path
import unittest

if __package__:
    from . import seafarer as sf
else:
    import seafarer as sf


def snapshot(scene, x, y, *, up=18, left=-1, prompt=False, lock=False,
             rested=True, ground=True, fsms="", keys=1, foes=(), **progress):
    xy = f"{x},{y}"
    status = (f"{scene} PLAYING {xy} hp10/10 silk11 geo400 Hunter_v3 " +
              ("lock" if lock else "ok") + (" g>" if ground else " air>"))
    q = dict(scene=scene, state=status, xy=xy, flags="G" if ground else "",
             current="", remaining=0, key="", connected=True, autoPaused=False)
    p = dict(respawnScene=sf.HALL if rested else "Bay_Submersible",
             respawnMarkerName="RestBench (1)" if rested else "RestBench",
             hasSuperJump=True, HeroCorpseMoneyPool=0, UnlockedBaySubmersible=True,
             defeatedBayTownAssault=False, collectedPirateLodestone=False,
             completedMemory_seafarer=False, bayFort08_battleCompleted=False,
             DiscoveredLocation_DeepCave=False, DiscoveredLocation_Armada=False,
             DiscoveredLocation_Mansion=False)
    p.update(progress)
    name, target, entry = {sf.HALL: ("right1", sf.SHRINE, "left1"),
                           sf.SHRINE: ("top1", sf.TOWER, "bot1"),
                           sf.TOWER: ("bot1", sf.SHRINE, "top1")}[scene]
    gates = [dict(name=name, to=target, gate=entry, closed=False, door=False)]
    return dict(state=q, room=dict(scene=scene, gates=gates, foes=list(foes),
                                   player=dict(hasDoubleJump=True, hasWalljump=True, mode="Off")),
                near=dict(scene=scene, here=xy, prompt=prompt, up=up, left=left),
                map=dict(room=scene, rows=[]), progress=p, fsms=fsms,
                shapes="", bag=dict(items=[dict(name="Simple Key", n=keys)] if keys else []))


def locked_gate(**kwargs):
    s = snapshot(sf.SHRINE, 10.31, 48.57, left=1.23, prompt=True, **kwargs)
    s["shapes"] = "Terrain 6.31,46.69 9.08,53.44 bay_simple_key_gate/terrain collider"
    return s


class Seafarer(unittest.TestCase):
    def act(self, m, s, contains):
        old = deepcopy(s)
        result = sf.plan(s, m)
        self.assertEqual(old, s)
        if contains == "DONE":
            self.assertEqual(result, "DONE")
        elif contains == "STOP":
            self.assertTrue(result.startswith("STOP "), result)
        else:
            self.assertTrue(result.startswith("here=" + s["state"]["scene"] + " "), result)
            self.assertIn(contains, result)
            total = 0
            for word in result.split()[1:]:
                if word in ("trace", "normal") or word.startswith("check="):
                    continue
                self.assertRegex(word, r"^\d+:(?:-|[lrudjabzf]+|!|\*[lru]?|[~%][\d.]+)(?::[\w.=<>]+)?$")
                ms = int(word.split(":")[0])
                self.assertTrue(0 < ms <= 45000)
                total += ms
            self.assertTrue(0 < total <= 7500)
        return result

    def test_bench_marker_and_vertical_approach(self):
        m = {"goal": "bench"}
        self.act(m, snapshot(sf.HALL, 2.5, 4.57, rested=False), "~41.03")
        self.act(m, snapshot(sf.HALL, 41, 3.57, rested=False, prompt=True), "98:u")
        s = snapshot(sf.HALL, 41, 3.9, ground=False, lock=True)
        s["progress"]["respawnMarkerName"] = "RestBench"
        self.act(m, s, "560:-")
        s["progress"]["respawnMarkerName"] = "RestBench (1)"
        self.act(m, s, "DONE")
        m = {"goal": "both"}
        self.act(m, snapshot(sf.HALL, 41, 3.57), "~33.37")
        self.act(m, snapshot(sf.HALL, 33.27, 3.57), "178:lj 2080:~18.74")
        self.act(m, snapshot(sf.HALL, 18.74, 4.57, up=57.4), "%55")
        self.act(m, snapshot(sf.HALL, 22, 54.57), "~47.82")
        self.act(m, snapshot(sf.HALL, 47.81, 54.57, up=19.43), "407:j 54:- 247:j 245:lj 310:l:wall")
        wall = snapshot(sf.HALL, 46.27, 62.91, ground=False)
        wall["state"]["flags"] = "WCF"
        self.act(m, wall, "385:lj 65:l 385:lj 1260:~35.32")
        self.act(m, snapshot(sf.HALL, 43.1, 69.57), "~35.32")
        self.act(m, snapshot(sf.HALL, 35.21, 69.57), "~47.06")
        self.act(m, snapshot(sf.HALL, 41.2, 76.57), "~47.06")
        self.act(m, snapshot(sf.HALL, 47.26, 76.57), "388:j 54:- 185:j 245:rj 650:r")
        self.act(m, snapshot(sf.HALL, 53.4, 82.57), "r:scene")

    def test_close_roof_or_missing_native_skill_blocks_rise(self):
        for up, skill in ((13.8, True), (-1, True), (57, False)):
            self.act({}, snapshot(sf.HALL, 18.74, 4.57, up=up, hasSuperJump=skill), "STOP")
        s = snapshot(sf.HALL, 18.74, 4.57, up=57)
        s["state"]["state"] = s["state"]["state"].replace("silk11", "silk0")
        self.act({}, s, "STOP")

    def test_reject_intersecting_damage_or_unverified_gate(self):
        s = snapshot(sf.HALL, 18.74, 4.57, up=57)
        s["map"]["rows"].append(dict(hazard=True, bounds=[18.95, 16, 20, 22]))
        self.act({}, s, "STOP")
        s["map"]["rows"][0]["bounds"] = [12.12, 16, 17.15, 18.46]
        self.act({}, s, "%55")
        s = snapshot(sf.SHRINE, 4, 48.57)
        s["room"]["gates"][0]["closed"] = True
        self.act({"goal": "door"}, s, "STOP")
        s["room"]["gates"][0].update(closed=False, to="Bay_Fort_13")
        self.act({"goal": "door"}, s, "STOP")

    def test_board_requires_matching_collider_then_fresh_clearance(self):
        m = {"goal": "door"}
        s = snapshot(sf.SHRINE, 14.66, 32.57, up=7.04)
        self.act(m, s, "STOP")
        s["map"]["rows"].append(dict(name="Hero Solid", trigger=False,
                                     bounds=[12.02, 39.61, 19.18, 43.11]))
        self.act(m, s, "jua")
        s["map"]["rows"].clear()
        self.act(m, s, "STOP")
        s["near"]["up"] = 20.84
        self.act(m, s, "%49.1")

    def test_door_does_not_require_memory_assault_or_lodestone(self):
        m = {"goal": "door"}
        s = locked_gate(rested=False)
        for field in (sf.MANSION, sf.MEMORY, sf.BATTLE, "defeatedBayTownAssault",
                      "collectedPirateLodestone", "UnlockedBaySubmersible"):
            del s["progress"][field]
        self.act(m, s, "82:u")
        self.act(m, locked_gate(lock=True), "70:z")
        self.act(m, locked_gate(keys=0), "560:-")
        self.act(m, snapshot(sf.SHRINE, 10.31, 48.57, left=8.3, keys=0), "~3.93")
        self.act(m, snapshot(sf.SHRINE, 4, 48.57, keys=0), "j:scene")
        self.act(m, snapshot(sf.TOWER, 35.5, 4.4, ground=False), "~31.58")
        self.act(m, snapshot(sf.TOWER, 31.58, 4.9, ground=False), "560:-")
        self.act(m, snapshot(sf.TOWER, 31.58, 3.57), "DONE")

    def test_wrong_key_missing_shapes_or_missing_prompt(self):
        m = {"goal": "door"}
        s = locked_gate(keys=0, collectedFortCellKey=True)
        s["bag"]["items"].append(dict(name="Bay Island Lab Key", n=1))
        self.act(m, s, "STOP")
        s = locked_gate()
        s["near"]["prompt"] = False
        self.act(m, s, "560:-")
        s["near"]["prompt"] = True
        s["shapes"] = ""
        self.act(m, s, "560:-")

    def test_telescope_confirmations_must_be_owned(self):
        m = {"goal": "mansion"}
        self.act(m, snapshot(sf.TOWER, 31.58, 3.57, up=41.4), "%41.56")
        self.act(m, snapshot(sf.TOWER, 39.1, 41.29), "~40.55")
        def scope(stage, **kw):
            return snapshot(sf.TOWER, 40.55, 41.29, prompt=True,
                            fsms="telescope|Telescope Control|" + stage, **kw)
        self.act({"goal": "mansion"}, scope("Cancelable", lock=True), "560:-")
        self.act(m, scope("Idle"), "70:u")
        self.act(m, scope("Cancelable", lock=True), "70:z")
        self.act(m, scope("Discover Location", lock=True), "70:z")
        self.act(m, scope("Idle", DiscoveredLocation_Mansion=True), "DONE")

    def test_combined_run_returns_to_shrine_and_honors_both_flags(self):
        m = {}
        def spot(scene, x, y, **kw):
            return snapshot(scene, x, y, DiscoveredLocation_Mansion=True, **kw)
        self.act(m, spot(sf.TOWER, 40.55, 41.29), "~31.58")
        self.act(m, spot(sf.TOWER, 31.58, 3.57), "r:x>35.45")
        self.act(m, spot(sf.SHRINE, 3.93, 48.57), "~15.24")
        for x, y, keys in [(14.6, 32.57, "~15.24"), (15.24, 32.57, "~22.83"),
                           (22.83, 34.57, "~30.58"), (30.58, 36.57, "~37.75"),
                           (37.7, 38.57, "~57.05")]:
            self.act(m, spot(sf.SHRINE, x, y), keys)
        self.act(m, spot(sf.SHRINE, 57, 38.57, prompt=True,
                         fsms="Crest Get Shrine|Control|Idle"), "96:u")
        self.act(m, spot(sf.SHRINE, 57, 38.57, lock=True,
                         fsms="Crest Get Shrine|Control|Bind"), "3300:b")
        self.act(m, spot(sf.SHRINE, 57.05, 4.57, lock=True), "70:z")
        s = spot(sf.SHRINE, 57.1, 4.57, completedMemory_seafarer=True)
        self.act(m, s, "560:-")
        s["room"]["foes"].append(dict(name="Bay Pirate Hulk", live=True, xy="64.33,7", hp=170))
        ai = "64.33,7.00 Battle Scene/Wave 3/Bay Pirate Hulk|Control|"
        s["fsms"] = ai + "Jump In Setup"
        self.act(m, s, "560:-")
        s["fsms"] = ai + "Stomp"
        self.act(m, s, "420:*r")
        s["room"]["foes"].clear()
        s["progress"][sf.BATTLE] = True
        self.act(m, s, "DONE")
        s["progress"][sf.MEMORY] = False
        self.act(m, s, "STOP")

    def test_ignore_future_actors_when_aiming(self):
        actors = [dict(name="Bay Pirate Hulk", live=True, xy="64.33,7", hp=170),
                  dict(name="Bay Pirate Cannon", live=True, xy="67.84,9.97", hp=60),
                  dict(name="Bay Pirate Hookshot (1)", live=True, xy="59.55,4.61", hp=28)]
        states = ("64.33,7.00 Battle Scene/Wave 3/Bay Pirate Hulk|Control|Jump In Setup\n"
                  "67.84,9.97 Battle Scene/Wave 2/Bay Pirate Cannon|Control|Fly In Ready\n"
                  "59.55,4.61 Battle Scene/Wave 1/Bay Pirate Hookshot (1)|Control|Scuttle")
        active = sf.active_raiders(states, actors)
        self.assertEqual([row[0] for row in active], ["1"])
        s = snapshot(sf.SHRINE, 65.9, 4.57, foes=actors, fsms=states, completedMemory_seafarer=True)
        s["state"]["state"] = s["state"]["state"].replace("Hunter_v3", "Seafarer")
        self.act({"goal": "crest"}, s, "70:l 56:- 120:f")
        actors[-1]["xy"] = "33,12"
        self.assertEqual(sf.active_raiders(states, actors), [])

    def test_migo_stages_and_missing_lodestone(self):
        m = {"goal": "migo"}
        s = snapshot(sf.HALL, 49.78, 54.57, prompt=True, fsms="Bay Smeebug (Working)|Dialogue|Meet Ready")
        self.act(m, s, "STOP")
        s["progress"].update(completedMemory_seafarer=True, defeatedBayTownAssault=True)
        self.act(m, s, "70:u")
        s["progress"]["DiscoveredLocation_DeepCave"] = True
        self.act(m, s, "DONE")

    def test_first_meeting_does_not_claim_the_quest(self):
        m = {"goal": "both"}
        fsm = "51.73,54.80 Bay Smeebug Scene/Alive/Bay Smeebug|Dialogue|Meet Ready"
        self.act(m, snapshot(sf.HALL, 22.87, 54.57, fsms=fsm, smeebug_met=False), "~44.12")
        self.act(m, snapshot(sf.HALL, 44.04, 54.57, fsms=fsm, prompt=True, smeebug_met=False), "82:u")
        self.act(m, snapshot(sf.HALL, 44.04, 54.57, fsms=fsm, lock=True, smeebug_met=False), "70:z")
        self.act(m, snapshot(sf.HALL, 44.67, 54.57, fsms=fsm, smeebug_met=True), "~47.82")

    def test_armada_after_delivery(self):
        s = snapshot(sf.HALL, 49.78, 54.57, prompt=True, fsms="Bay Smeebug|Dialogue|Talk Ready",
                     completedMemory_seafarer=True, defeatedBayTownAssault=True,
                     DiscoveredLocation_DeepCave=True)
        m = {"goal": "armada"}
        self.act(m, s, "STOP")
        s["bag"]["items"].append(dict(name="Bay Wayfinder Stone", n=1))
        self.act({"goal": "armada"}, s, "70:u")
        s["bag"]["items"].clear()
        s["progress"]["collectedPirateLodestone"] = True
        self.act(m, s, "70:u")
        s["progress"]["DiscoveredLocation_Armada"] = True
        self.act(m, s, "DONE")

    def test_manual_pause_and_stale_or_unsafe_observations(self):
        for path, field, value in [
            ("state", "state", "Bay_Fort_08 PAUSED/pause hp10/10 silk11 ok g>"),
            ("state", "xy", "nan,48.57"), ("state", "remaining", 1),
            ("state", "current", "115:a"), ("state", "connected", False), ("state", "key", "u"),
            ("state", "flags", "GH"), ("near", "here", "3,6"), ("near", "scene", sf.HALL),
            ("map", "room", sf.TOWER), ("progress", "HeroCorpseMoneyPool", 1),
            ("room", "player", dict(mode="On", hasDoubleJump=True))]:
            with self.subTest(path=path, field=field):
                s = locked_gate()
                s[path][field] = value
                self.act({"goal": "door"}, s, "STOP")
        for term in ("OptionsButton", "ClearSaveButton", "Inventory", "Remap"):
            s = locked_gate()
            s["state"]["state"] += " /Controls/" + term
            self.act({"goal": "door"}, s, "STOP")

    def test_menu_confirmation_cannot_start_on_unknown_interaction(self):
        self.act({"goal": "door"}, locked_gate(lock=True), "560:-")
        self.act({"goal": "crest"}, snapshot(sf.SHRINE, 57.05, 38.57, lock=True,
                                             fsms="Crest Get Shrine|Control|Bind"), "560:-")
        s = locked_gate()
        s["state"]["state"] = s["state"]["state"].replace("PLAYING", "PAUSED/pause")
        s["state"]["state"] += " /NewPauseMenuScreen/Container/Controls/ContinueButton"
        self.act({"goal": "door"}, s, "STOP")

    def test_repeated_inputs_are_limited(self):
        m = {"goal": "door"}
        s = locked_gate()
        self.act(m, s, "82:u")
        self.act(m, s, "STOP")
        for _ in range(4):
            self.act(m, locked_gate(keys=0), "560:-")
        self.act(m, locked_gate(keys=0), "STOP")
        m, s = {}, snapshot(sf.HALL, 18.74, 4.57, up=57.43)
        self.act(m, s, "%55")
        self.act(m, s, "%55")
        self.act(m, s, "STOP")


PROOF = Path(__file__).resolve().parents[1] / "proof" / "live"


def trace(name):
    return list(csv.DictReader((PROOF/(name+".csv")).read_text(encoding="utf-8-sig").splitlines()))


def recorded(name):
    return json.loads((PROOF/(name+".json")).read_bytes())


def evidence(*names):
    return unittest.skipUnless(all((PROOF/name).is_file() for name in names), "requires offline fort observations")


class RecordedChecks(unittest.TestCase):
    @evidence("fort12-rise.csv", "fort12-upper.csv", "fort12-wall1.csv", "fort12-wall2.csv",
              "fort08-room.json", "fort08.csv")
    def test_wall_jump_succeeded_where_second_charge_did_not(self):
        rise = trace("fort12-rise")
        self.assertTrue(any("V" in r["flags"] for r in rise))
        self.assertAlmostEqual(float(rise[-1]["y"]), 54.57, delta=.1)
        self.assertFalse(any("V" in r["flags"] for r in trace("fort12-upper")))
        first = trace("fort12-wall1")[-1]
        self.assertIn("W", first["flags"])
        self.assertAlmostEqual(float(first["x"]), 46.27, delta=.1)
        follow = trace("fort12-wall2")
        s = snapshot(sf.HALL, float(follow[0]["x"]), float(follow[0]["y"]), ground=False)
        s["state"]["flags"] = follow[0]["flags"]
        self.assertIn("385:lj 65:l 385:lj", sf.plan(s, {}))
        self.assertAlmostEqual(float(follow[-1]["y"]), 69.57, delta=.08)
        self.assertEqual(recorded("fort08-room")["scene"], sf.SHRINE)
        self.assertAlmostEqual(float(trace("fort08")[-1]["y"]), 32.57, delta=.08)

    @evidence("fort08-progress.json", "fort08-shrine-progress.json", "fort12-rest-bag.json",
              "fort08-keyprompt.csv", "fort08-keyconfirm.csv", "fort08-keyused.csv",
              "fort08-map.json", "fort08-reenter-map.json", "fort15-room.json", "fort15-scope.csv")
    def test_key_gate_and_telescope_before_memory(self):
        before = recorded("fort08-progress")
        after = recorded("fort08-shrine-progress")
        self.assertFalse(before[sf.MANSION])
        self.assertTrue(after[sf.MANSION])
        for flag in (sf.MEMORY, sf.BATTLE, "defeatedBayTownAssault", "smeebugRequestedLodestone"):
            self.assertFalse(after[flag])
        self.assertTrue(after["smeebug_met"])
        self.assertFalse(after["DiscoveredLocation_DeepCave"])
        self.assertIn("Simple Key", [it["name"] for it in recorded("fort12-rest-bag")["items"]])
        for name, key in (("fort08-keyprompt", "u"), ("fort08-keyconfirm", "z"), ("fort08-keyused", "z")):
            self.assertEqual(trace(name)[0]["key"], key)
        for name, closed in (("fort08-map", True), ("fort08-reenter-map", False)):
            rows = recorded(name)["rows"]
            self.assertEqual(any(row["name"] == "Hero Solid" for row in rows), closed)
            self.assertEqual(any(abs(row["bounds"][0] - 6.308) < .02 and
                                 abs(row["bounds"][1] - 46.688) < .02 for row in rows), closed)
        self.assertEqual(recorded("fort15-room")["scene"], sf.TOWER)
        self.assertAlmostEqual(float(trace("fort15-scope")[-1]["y"]), 41.29, delta=.1)

    @evidence("fort08-wave1a-room.json", "fort08-wave1a-fsms.txt", "fort08-wave1f-room.json",
              "fort08-wave1f-fsms.txt", "fort08-trial1-progress.json")
    def test_only_current_wave_is_targeted(self):
        for trial, wave in (("wave1a", "1"), ("wave1f", "2")):
            name = "fort08-"+trial
            room = recorded(name+"-room")
            states = (PROOF/(name+"-fsms.txt")).read_text(encoding="utf-8-sig")
            active = sf.active_raiders(states, room["foes"])
            self.assertEqual([a[0] for a in active], [wave, wave])
            self.assertGreater(len(room["foes"]), len(active))
        p = recorded("fort08-trial1-progress")
        self.assertTrue(p[sf.MEMORY])
        self.assertFalse(p[sf.BATTLE])


if __name__ == "__main__":
    unittest.main()
