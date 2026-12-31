"""Synthetic snapshots and optional offline scene exports. No controller imports."""

from copy import deepcopy
import csv
import itertools
import json
import math
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from Auto import fort_return as f


FRAMES = itertools.count(1)
PROOF = LAB / "proof" / "live"
TERRAIN = LAB / "Atlas" / "terrain"


def terrain_available(*scenes):
    return all((TERRAIN/(scene+".json")).is_file() for scene in scenes)


GATES = {
    f.F8: ("bot1", f.F13, "top1"), f.F13: ("right1", f.F10, "left1"),
    f.F10: ("left2", f.F5, "right1"), f.F5: ("left1", f.F6, "right2"),
    f.F12: ("left1", f.F6, "right1"), f.F6: ("bot1", f.F1, "top1"),
    f.F1: ("bot_sub", f.SUB, "top1"), f.SUB: ("top1", f.F1, "bot_sub"),
}


def box(*bounds, name="platform", risk=False):
    return dict(layer="Attack" if risk else "Terrain", name=name, trigger=risk,
                bounds=list(bounds), hazard=risk, paths=None, oneway=False)


def snap(scene, x, y, *, flags="G", hp=10, lock=False, rows=None, prompt=False, fsms="", **p):
    xy = f"{x},{y}"
    raw = (f"{scene} PLAYING {xy} hp{hp}/10 silk11 geo400 Hunter_v3 "
           + ("lock" if lock else "ok") + (" g>" if "G" in flags else " air>"))
    state = dict(scene=scene, state=raw, xy=xy, velocity="0,0", connected=True, flags=flags,
                 current="", remaining=0, key="", autoPaused=False, id="offline", frame=next(FRAMES))
    player = dict(mode="Off", hasDash=True, hasDoubleJump=True, hasWalljump=True, hasHarpoonDash=True)
    progress = dict(HeroCorpseMoneyPool=0, completedMemory_seafarer=True, bayFort08_battleCompleted=True,
                    Bay_Fort_06_shortcut_progress=1., UnlockedBaySubmersible=True, hasSuperJump=True,
                    DiscoveredLocation_DeepCave=False, DiscoveredLocation_Armada=False,
                    defeatedBayTownAssault=False, respawnScene=f.F12, respawnMarkerName="RestBench (1)")
    progress.update(p)
    name, target, entry = GATES[scene]
    gate = dict(name=name, to=target, gate=entry, closed=scene == f.F1, door=False, xy="329.1,7.13")
    if rows is None:
        rows = [box(0, 0, 3, 1)]
    return dict(state=state, room=dict(scene=scene, player=player, foes=[], gates=[gate]),
                near=dict(scene=scene, here=xy, prompt=prompt, samples=[], active=[]),
                map=dict(room=scene, rows=rows), fsms=fsms, shapes="", bag=dict(items=[]), progress=progress)


def sample_fort(*, ring=False, upper=False):
    rows = [box(319, 18.75, 338, 20.01), box(362.88, 150.86, 387.67, 152.04),
            box(337, 14, 377.56, 18.24, name="Spike Collider", risk=True)]
    if ring:
        s = snap(f.F6, 347.47, 113.32, rows=rows, flags="F", lock=True,
                 fsms=("347.47,113.32 Hero_Hornet(Clone)|Harpoon Dash|Ring Grabbing\n"
                       "347.47,113.32 Rigging/Harpoon Ring Bay|Control|Grab Idle"))
        s["shapes"] = "Interactive Object* 346.48,112.19 348.52,114.22 Rigging/Harpoon Ring Bay"
        return s
    if upper:
        return snap(f.F6, 364.54, 153.59, rows=rows)
    return snap(f.F6, 325.05, 21.57, rows=rows)


def crossing(x, y, *, attached=None, silk=11):
    rows = [box(29, 10, 69.86, 11.02), box(97.95, 18.55, 106.59, 19.97),
            box(125, 10, 135, 13), box(62, 2, 124, 9, name="Spike Collider", risk=True),
            box(64,39.47,73,44)]
    s = snap(f.F13, x, y, lock=attached is not None, flags="F" if attached else "G", rows=rows)
    s["state"]["state"] = s["state"]["state"].replace("Hunter_v3", "Seafarer").replace("silk11", f"silk{silk}")
    s["bag"]["CurrentCrestID"] = "Seafarer"
    s["room"]["movement"] = "native"
    s["near"]["up"] = 26.88
    lines, shapes = [], []
    for index, (u,v) in f.RINGS_13.items():
        name = "Harpoon Ring Bay (" + str(index) + ")"
        ai = "Grab Idle" if index == attached else "Idle"
        lines.append(f"{u},{v} {name}|Control|{ai}")
        shapes.append(f"Interactive Object* {u-1:.2f},{v-1:.2f} {u+1:.2f},{v+1:.2f} {name}")
    if attached:
        lines.append(f"{x},{y} Hero_Hornet(Clone)|Harpoon Dash|Ring Grabbing")
    s.update(fsms="\n".join(lines), shapes="\n".join(shapes))
    return s


class ReturnTest(unittest.TestCase):
    def see(self, s, expected, memory=None):
        old = deepcopy(s)
        result = f.plan(s, memory if memory is not None else {})
        self.assertEqual(s, old)
        if expected == "DONE":
            self.assertEqual(result, "DONE")
        elif expected == "STOP":
            self.assertTrue(result.startswith("STOP "), result)
        else:
            self.assertTrue(result.startswith("here=" + s["state"]["scene"] + " "), result)
            self.assertIn(expected, result)
            total = 0
            for w in result.split()[1:]:
                if w == "trace" or w.startswith("check="):
                    continue
                self.assertRegex(w, r"^\d+:(?:-|[lrudjacbszf]+|![a-z]*|\*[lrudjac]*|[~%][\d.,c]+)"
                                    r"(?::[\w=<>.]+)?$")
                ms = int(w.split(":")[0])
                self.assertTrue(0 < ms < 6500, result)
                total += ms
            self.assertTrue(0 < total < 8000, result)
        return result

    def test_west_corridor_rechecks_the_battle_gate(self):
        s = snap(f.F8, 57, 4.57, rows=[box(27, 0, 72, 3), box(40.87, 2.96, 42.13, 7.99)])
        self.see(s, "STOP")
        s["map"]["rows"].pop()
        self.see(s, "~")
        for key in ("completedMemory_seafarer", "bayFort08_battleCompleted"):
            s["progress"][key] = False
            self.see(s, "STOP")
            s["progress"][key] = True
        s = snap(f.F8, 28.8, 4.57, rows=[box(27, 0, 72, 3)])
        self.see(s, "in=Bay_Fort_13")
        s["room"]["gates"][0]["to"] = f.F12
        self.see(s, "STOP")

    def test_planks_and_lever_need_actual_clearance(self):
        s = snap(f.F13, 129.53, 14.55, rows=[box(125, 11, 135, 13),
                                             box(131.61, 13.15, 135.11, 20.31, name="Hero Solid")])
        self.see(s, "92:ra")
        s["map"]["rows"][1]["name"] = "Irrelevant"
        self.see(s, "STOP")
        s["map"]["rows"].pop()
        self.see(s, "in=Bay_Fort_10")
        rows = [box(55.68, 138.74, 98.98, 140.01), box(45.93, 90.89, 78.41, 92.03),
                box(56.01, 130.92, 64.88, 138.83), box(51.11, 138.91, 55.7, 140.01)]
        s = snap(f.F10, 59.56, 141.57, rows=rows)
        self.see(s, ":la")
        rows.pop()
        self.see(s, "y<129")
        rows.append(box(54, 108, 57, 115, name="Spike Collider", risk=True))
        self.see(s, "STOP")

    def test_west_gates_require_the_correct_destination(self):
        for scene, height, floor, target in ((f.F10, 93.57, 92, f.F5), (f.F5, 5.57, 4, f.F6),
                                             (f.F12, 4.57, 3, f.F6)):
            s = snap(scene, 2.62, height, rows=[box(0, floor-1, 20, floor)])
            self.see(s, "in="+target)
            s["room"]["gates"][0]["closed"] = True
            self.see(s, "STOP")

    def test_live_hook_and_cannon_identity(self):
        s = sample_fort(ring=True)
        self.see(s, "450:lj")
        s["fsms"] = s["fsms"].replace("Grab Idle", "Idle")
        self.see(s, "STOP")
        s = snap(f.F6, 377.17, 103.57, fsms="375.15,102.33 Pirate_Cannon_Mounted (2)|cannon_control|Idle")
        self.see(s, "~375.15")
        s["fsms"] = s["fsms"].replace("Idle", "Fire")
        self.see(s, "STOP")

    def test_trajectories_reject_obstructions_and_missing_spike_survey(self):
        for args in (dict(ring=True), dict(upper=True)):
            s = sample_fort(**args)
            self.see(s, "x<325.05")
            s["map"]["rows"].append(box(320, 48, 355, 50, name="unexpected obstacle"))
            self.see(s, "STOP")
            s["map"]["rows"] = s["map"]["rows"][:2]
            self.see(s, "STOP")

    def test_non_hunter_does_not_depend_on_extended_dash(self):
        s = sample_fort(upper=True)
        s["state"]["state"] = s["state"]["state"].replace("Hunter_v3", "Seafarer")
        s["state"]["xy"] = s["near"]["here"] = "363.98,153.59"
        result = self.see(s, "360:lj 60:l 400:lj")
        self.assertNotIn(":lc", result)

    def test_two_distinct_rings_and_intermediate_ledge(self):
        m = {}
        self.see(crossing(68.53,12.59), "%37.55", m)
        self.see(crossing(86.53,29.58,attached=1), "430:rj 70:r 410:rj", m)
        s = crossing(102.39,21.54, silk=9)
        s["room"]["foes"] = [dict(name="Bay Pirate Hook Fly Variant", live=True, hp=50, xy="115.68,25.21")]
        self.see(s, "142:f", m)
        self.see(crossing(105.26,21.54,silk=3), "363:rj 260:rs", m)
        self.see(crossing(116.17,26.85,attached=2), "435:rj 55:r 365:rj", m)
        s = crossing(129.72,14.57)
        s["map"]["rows"].append(box(131.61,13.15,135.11,20.31,name="Hero Solid"))
        self.see(s, "1430:*", m)
        self.see(crossing(127.92,14.57), "in=Bay_Fort_10", m)

    def test_shortcut_does_not_generalize_to_unknown_crest_or_threats(self):
        for field, value in [("hasDoubleJump",False), ("hasHarpoonDash",False), ("hasDash",False)]:
            s = crossing(68.53,12.59)
            s["room"]["player"][field] = value
            self.see(s, "STOP")
        self.see(crossing(68.53,12.59,silk=2), "STOP")
        s = crossing(68.53,12.59)
        s["state"]["state"] = s["state"]["state"].replace("Seafarer","Hunter_v3")
        self.see(s, "STOP")
        s = crossing(105.26,21.54)
        s["map"]["rows"].append(box(115.2,24.26,116.22,26.27,name="Bay Pirate Hook Fly Variant",risk=True))
        self.see(s, "STOP")
        s = crossing(86.53,29.58,attached=1)
        s["fsms"] = s["fsms"].replace("Grab Idle","Idle")
        self.see(s, "STOP")
        s = crossing(116.17,26.85,attached=2)
        s["shapes"] = ""
        self.see(s, "STOP")
        s = crossing(83,12.1)
        s["state"]["flags"] = "F"
        self.see(s, "STOP")

    def test_one_time_crane_and_direct_sub_hatch(self):
        m = {}
        s = sample_fort()
        s["progress"]["Bay_Fort_06_shortcut_progress"] = 0
        self.see(s, "80:la", m)
        self.see(s, "STOP", m)
        s["state"]["frame"] = next(FRAMES)
        s["progress"]["Bay_Fort_06_shortcut_progress"] = .36
        self.see(s, "1310:-", m)
        s["state"]["frame"] = next(FRAMES)
        s["progress"]["Bay_Fort_06_shortcut_progress"] = 1
        self.see(s, "x<317.8", m)
        self.see(snap(f.F1, 305.34, 5.47, flags="SF"), "x>315.9", m)
        s = snap(f.F1, 316.02, 5.21, hp=3, flags="SF")
        self.see(s, "411:rj 65:r 402:rj 960:~329.05", m)
        s["room"]["gates"][0]["to"] = "Bay_Fort_Sub"
        self.see(s, "STOP")
        self.see(snap(f.F1, 325.45, 10.33), "~329.05", m)
        self.see(snap(f.SUB, 22, 15.3, flags="F"), "1100:-:control", m)
        self.see(snap(f.SUB, 22, 8.43), "DONE", m)

    def test_migo_round_trip_and_vertical_shaft(self):
        s = snap(f.F12, 49.78, 54.57, prompt=True, fsms="51.73,54.80 Bay Smeebug|Dialogue|Meet Ready")
        m = {"goal": "migo_sub"}
        self.see(s, "STOP", m)
        s["progress"]["defeatedBayTownAssault"] = True
        s["state"]["frame"] = next(FRAMES)
        self.see(s, ":u", m)
        rows = [box(20.37, 52.05, 59, 53), box(0, 0, 33, 3)]
        s = snap(f.F12, 21.12, 54.57, rows=rows, defeatedBayTownAssault=True,
                 DiscoveredLocation_DeepCave=True)
        self.see(s, "~18.74", m)
        rows.append(box(18, 14, 21, 16, name="Spike Collider", risk=True))
        s["state"]["frame"] = next(FRAMES)
        self.see(s, "STOP", m)
        self.see(s, "DONE", {"goal": "migo"})
        self.see(snap(f.SUB, 22, 8.43), "STOP", m)

    def test_block_unsafe_or_stale_inputs(self):
        for record, field, value in [
            ("state", "autoPaused", True), ("state", "key", "u"), ("state", "remaining", 1),
            ("state", "connected", False), ("state", "flags", "GH"), ("state", "xy", "nan,0"),
            ("room", "player", dict(mode="On")), ("near", "here", "99,99"),
            ("near", "scene", f.F8), ("map", "rows", []), ("progress", "HeroCorpseMoneyPool", 20)]:
            with self.subTest(field=field):
                s = sample_fort()
                s[record][field] = value
                self.see(s, "STOP")
        for word in ("OptionsButton", "ClearSave", "QuitGame", "Delete", "Inventory"):
            s = sample_fort()
            s["state"]["state"] += " /Controls/"+word
            self.see(s, "STOP")
        s = sample_fort()
        s["state"]["state"] = s["state"]["state"].replace("PLAYING", "PAUSED/pause")
        s["state"]["state"] += " /NewPauseMenuScreen/Container/Controls/ContinueButton"
        self.see(s, "STOP")


def read(path):
    return json.loads(path.read_bytes())


@unittest.skipUnless((LAB/"Atlas"/"rooms.json").is_file(), "requires the offline Atlas export")
class GeometryEvidence(unittest.TestCase):
    def test_reciprocal_transitions(self):
        atlas = read(LAB/"Atlas"/"rooms.json")
        for room, (name, target, entry) in GATES.items():
            gate, = [g for g in atlas[room]["gates"] if g["name"] == name]
            if room == f.SUB:
                # The ship's destination is assigned from the actual docking location.
                self.assertEqual((gate["target"], gate["entry"]), ("", "bot_sub"))
                continue
            self.assertEqual((gate["target"], gate["entry"]), (target, entry))
            if room == f.F1:
                continue
            paired, = [g for g in atlas[target]["gates"] if g["name"] == entry]
            self.assertEqual((paired["target"], paired["entry"]), (room, name))

    @unittest.skipUnless(terrain_available(f.F13, f.F10, f.F5, f.F6, f.F12),
                         "requires the local fort terrain exports")
    def test_static_walks_cover_the_target_platforms(self):
        # The raw Atlas only contains a marker for the spike bed in room 13.
        # Use that export only for the descent, never to validate the crossing.
        paths = [(f.F13, (25, 40.55), (38.55, 12.57)),
                 (f.F10, (9, 161.57), (59.56, 141.57)),
                 (f.F10, (56.43, 93.57), (2.62, 93.57)),
                 (f.F5, (137.5, 5.57), (2.62, 5.57)),
                 (f.F6, (397.5, 103.57), (377.17, 103.57)),
                 (f.F12, (63.5, 82.57), (21.12, 54.57))]
        for scene, start, end in paths:
            with self.subTest(room=scene, start=start):
                world = f.nav.Field.atlas(scene)
                route = f.nav.plan(world, start, end, ("double", "wall"), limit=85)
                self.assertEqual(route["status"], "candidate")
                self.assertAlmostEqual(route["segments"][-1]["end"][1], end[1], delta=.1)

    @unittest.skipUnless(terrain_available(f.F10), "requires local Bay_Fort_10 terrain")
    def test_conditional_opening_is_required_for_ten(self):
        room = f.nav.Field.atlas(f.F10)
        with self.assertRaises(f.nav.Unsafe):
            f.check_shaft(room)
        # Temporary in-memory comparison. The real planner never removes a collider.
        hypothesized = f.nav.Field(f.F10)
        excluded = 0
        for x, y, a, b, k, label in room.objects:
            if (x, y, a, b) == (51.114, 138.91, 55.704, 140.009):
                excluded += 1
                continue
            hypothesized.add((x, y, a, b), k, True, label)
        self.assertEqual(excluded, 1)
        f.check_shaft(hypothesized.finish())


@unittest.skipUnless((PROOF/"fort06-map.json").is_file(), "requires offline fort observations")
class RecordedEvidence(unittest.TestCase):
    def test_swept_long_falls_vs_saved_polygons(self):
        world = f.nav.Field.snapshot(read(PROOF/"fort06-map.json"))
        f.check_flight(world, (347.47, 113.32), ring=True)
        f.check_flight(world, (364.54, 153.59), ring=False, dash=True)
        f.check_flight(world, (363.98, 153.59), ring=False)
        self.assertTrue(any(obj[4] == "hazard" for obj in world.window(361, 14, 362, 24)))
        route = f.nav.plan(world, (397.5, 159.57), (364.54, 153.59), ("double", "dash"))
        self.assertEqual(route["status"], "candidate")

    @unittest.skipUnless((PROOF/"fort12-map.json").is_file(), "requires hall map")
    def test_inner_hall_clear_column(self):
        s = snap(f.F12, 21.12, 54.57, rows=read(PROOF/"fort12-map.json")["rows"])
        result = f.plan(s, {})
        self.assertIn("~18.74", result)
        w = f.nav.Field.snapshot(s["map"])
        self.assertEqual(w.roof(w.snap(18.74, 4.57), 18.74), 62)

    @unittest.skipUnless(all((PROOF/name).is_file() for name in
                             ("fort01-board.csv", "fort01-short-map.json", "fort01-short-room.json",
                              "fort06-rest-room.json")), "requires boat trace and matching snapshots")
    def test_board_observed_endpoints(self):
        rows = list(csv.DictReader((PROOF/"fort01-board.csv").read_text(encoding="utf-8-sig").splitlines()))
        start, end = rows[0], rows[-1]
        s = snap(f.F1, float(start["x"]), float(start["y"]), flags=start["flags"], hp=int(start["hp"]))
        s["map"] = read(PROOF/"fort01-short-map.json")
        s["room"] = read(PROOF/"fort01-short-room.json")
        self.assertIn("411:rj 65:r 402:rj", f.plan(s, {}))
        self.assertAlmostEqual(float(end["x"]), 22, delta=.4)
        arrived = read(PROOF/"fort06-rest-room.json")
        self.assertEqual(arrived["scene"], f.SUB)
        f.gate(arrived, "top1", f.F1, "bot_sub")


@unittest.skipUnless(all((PROOF/x).is_file() for x in ("fort13-map.json", "fort13-room.json",
                                                        "fort13-descend.csv", "fort13-bottom.csv")),
                     "requires the offline east passage observations")
class EastPassage(unittest.TestCase):
    def test_real_spike_bed_supersedes_raw_marker(self):
        world = f.nav.Field.snapshot(read(PROOF/"fort13-map.json"))
        self.assertTrue(any(k == "hazard" for *_, k, _ in world.window(82, 4, 84, 9)))
        self.assertIsNone(world.snap(83.03, 5.56, .1, .2))
        self.assertIsNotNone(world.snap(101, 21.52))
        self.assertIsNotNone(world.snap(129.53, 14.56))
        route = f.nav.plan(world, (38.55,12.59), (129.53,14.56), ("double","wall"), limit=85)
        self.assertEqual(route["status"], "partial")
        self.assertLess(max(step["end"][0] for step in route["segments"]), 70)

    def test_actual_descent_and_low_health_encounter(self):
        d = read(PROOF/"fort13-room.json")
        self.assertEqual(d["scene"], f.F13)
        memory = {}
        for x, y, target in ((25,40.57,33.27),(33.27,26.91,29.47),(29.47,18.59,38.55)):
            s = snap(f.F13,x,y,hp=2)
            s["room"], s["map"] = d, read(PROOF/"fort13-map.json")
            self.assertIn("~"+str(target), f.plan(s, memory))
        for name, pos in (("fort13-descend", (29.47, 18.59)), ("fort13-bottom", (38.55, 12.59))):
            last = list(csv.DictReader((PROOF/(name+".csv")).read_text(encoding="utf-8-sig").splitlines()))[-1]
            self.assertIn("G", last["flags"])
            for axis, v in zip(("x", "y"), pos):
                self.assertAlmostEqual(float(last[axis]), v, delta=.1)
        s = snap(f.F13, 48, 12.59, hp=2)
        s["room"], s["map"] = d, read(PROOF/"fort13-map.json")
        self.assertIn("先处理附近的敌人", f.plan(s, {}))


@unittest.skipUnless(all((PROOF/x).is_file() for x in (
    "fort13-map.json", "fort13-shapes.txt", "fort13-fsms.txt", "fort13-flyshot-room.json",
    "fort13-spire.csv", "fort13-bridge.csv", "fort13-flyshot.csv", "fort13-lastrung.csv",
    "fort13-plank.csv", "fort10.csv", "fort10-room.json", "fort10-map.json", "fort10-rise.csv",
    "fort10-drop.csv", "fort10-lever.csv", "fort10-fsms.txt", "fort10-lever-map.json",
    "fort10-lever-fsms.txt")), "requires local two-ring and lever observations")
class RecordedCrossing(unittest.TestCase):
    def trace(self, tag):
        rows = list(csv.DictReader((PROOF/(tag+".csv")).read_text(encoding="utf-8-sig").splitlines()))
        self.assertTrue(all("H" not in row["flags"] and int(row["hp"]) > 0 for row in rows))
        return rows

    def test_recorded_air_legs(self):
        world = f.nav.Field.snapshot(read(PROOF/"fort13-map.json"))
        for stage in ("spire", "bridge", "lastrung", "plank"):
            rows = self.trace("fort13-"+stage)
            path = [(float(row["x"]), float(row["y"])-f.nav.FOOT) for row in rows]
            self.assertFalse(f.nav.hits(path, [o for o in world.objects if "Spike" in o[5]]))
            for x,y in f.AIR_13[stage]:
                self.assertLess(min(math.dist((x, y-f.nav.FOOT), p) for p in path), .8, stage)
        for tag, n in (("spire",1),("lastrung",2)):
            rows = self.trace("fort13-"+tag)
            self.assertTrue(all("F" in r["flags"] and abs(float(r["vx"])) < .8 and
                                math.dist((float(r["x"]),float(r["y"])),f.RINGS_13[n]) < .5
                                for r in rows[-6:]))
        self.assertTrue(any(abs(float(r["x"])-102.39) < .25 and "G" in r["flags"]
                            for r in self.trace("fort13-bridge")))
        landed = self.trace("fort13-plank")[-1]
        self.assertAlmostEqual(float(landed["x"]), 127.92, delta=.12)
        self.assertAlmostEqual(float(self.trace("fort10")[-1]["y"]), 161.57, delta=.1)

    def test_entry_map_blocks_last_ring_until_flyer_clears(self):
        data = read(PROOF/"fort13-map.json")
        world = f.nav.Field.snapshot(data)
        s = dict(fsms=(PROOF/"fort13-fsms.txt").read_text(encoding="utf-8-sig"),
                 shapes=(PROOF/"fort13-shapes.txt").read_text(encoding="utf-8-sig"))
        for n in (1,2):
            f.ring_13(s,n,attached=False)
        f.check_air_13(world, "spire")
        f.check_air_13(world, "bridge")
        with self.assertRaises(f.nav.Unsafe):
            f.check_air_13(world, "lastrung")
        # The original visit's map includes the flyer. Only simulate its absence
        # here after checking that the separate later room observation lacks it.
        name = "Bay Pirate Hook Fly Variant"
        self.assertFalse(any(e["name"] == name for e in read(PROOF/"fort13-flyshot-room.json")["foes"]))
        cleared = f.nav.Field.snapshot(dict(room=f.F13,rows=[r for r in data["rows"] if r["name"] != name]))
        f.check_air_13(cleared, "lastrung")
        f.check_air_13(cleared, "plank")

    def test_ten_upper_approach_uses_observed_stair_and_lever(self):
        data = read(PROOF/"fort10-map.json")
        world = f.nav.Field.snapshot(data)
        for tag in ("fort10-rise", "fort10-drop", "fort10-lever"):
            path = [(float(r["x"]),float(r["y"])-f.nav.FOOT) for r in self.trace(tag)]
            self.assertFalse(f.nav.hits(path, world.objects), tag)
        for x,y,key in ((2.14,161.57,"~28.7"),(28.70,152.57,"418:rj"),(40.34,152.57,"*r:x>53.7"),
                        (76.63,141.58,"~59.56"),
                        (59.64,141.58, "530:*")):
            s = snap(f.F10,x,y,rows=data["rows"])
            s["room"] = read(PROOF/"fort10-room.json")
            s["state"]["state"] = s["state"]["state"].replace("Hunter_v3","Seafarer").replace(" g>"," g<")
            s["fsms"] = (PROOF/"fort10-fsms.txt").read_text(encoding="utf-8-sig")
            self.assertIn(key, f.plan(s, {}))
        self.assertIn("song_trap_door|Control|Deactivate Collider",
                      (PROOF/"fort10-lever-fsms.txt").read_text(encoding="utf-8-sig"))
        self.assertAlmostEqual(float(self.trace("fort10-lever")[-1]["x"]),60.24,delta=.05)


if __name__ == "__main__":
    unittest.main()
    unittest.main()
