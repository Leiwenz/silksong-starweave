"""Offline checks for the route to a bench and the evidence required to equip a crest."""

from copy import deepcopy
import csv
import json
from pathlib import Path
import sys
import unittest


LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from Auto import hunter_bench as hb
from Auto.test_fort_return import snap, box, crossing

f = hb.fr
PROOF = LAB / "proof" / "live"
PAUSE_FOCUS = "_UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"


def observation(scene, x, y, *, crest="Seafarer", seated=False, inv="Closed", **kw):
    s = snap(f.F12 if scene == f.F14 else scene, x, y, **kw)
    q = s["state"]
    q.update(scene=scene)
    if seated:
        q.update(flags="F")
    suffix = ("lock air>" if seated else "ok g>") + " " + PAUSE_FOCUS
    raw = f"{scene} PLAYING {x},{y} hp10/10 silk11 geo400 {crest} {suffix}"
    q["state"] = raw
    s["room"].update(scene=scene, state=raw)
    s["near"].update(scene=scene, status=raw)
    s["map"].update(room=scene)
    s["bag"].update(CurrentCrestID=crest)
    s["progress"].update(atBench=seated)
    if seated:
        s["progress"]["respawnScene"] = scene
        s["fsms"] += "\n41.03,2.89 RestBench (1)|Bench Control|Resting"
    s["fsms"] += f"\n-4.05,7.37 Camera/In-game/Inventory|Inventory Control|{inv}"
    return s


def focused(item="Hunter_v3"):
    s = observation(f.F12, 41.03, 3.87, seated=True, inv="Open")
    s["receipt_id"] = s["state"]["id"]
    s["view"] = dict(id=s["receipt_id"], frame=s["state"]["frame"], stable=True, page="crests",
                     selected=item, intent="equip")
    return s


def choose(s, m=None):
    old = deepcopy(s)
    result = hb.plan(s, m if m is not None else {})
    if s != old:
        raise AssertionError("The planner changed its input")
    return result


class Selection(unittest.TestCase):
    def test_selection_and_equipped_are_different(self):
        s = focused()
        result = hb.bench_view(s)
        self.assertEqual(result["equipped"], "Seafarer")
        self.assertEqual(result["selected"], "Hunter_v3")
        self.assertTrue(choose(s).startswith("STOP"))
        m = {"goal": "hunter"}
        self.assertIn("72:z", choose(s, m))
        self.assertTrue(choose(s, m).startswith("STOP"))
        after = observation(f.F12, 41.03, 3.87, seated=True, crest="Hunter_v3")
        self.assertEqual(choose(after, m), "DONE")

    def test_no_guesses_from_stale_paths_or_mismatched_observations(self):
        for rec, field, value in (("state", "key", "z"), ("state", "autoPaused", True),
                                  ("state", "connected", False), ("view", "page", "tools"),
                                  ("view", "frame", -1), ("view", "id", "old"), ("view", "stable", False),
                                  ("view", "selected", "Hunter"), ("view", "intent", "inspect"),
                                  ("near", "status", "stale"), ("bag", "CurrentCrestID", "Hunter_v3"),
                                  ("progress", "atBench", False), ("progress", "respawnScene", f.F14)):
            with self.subTest(rec=rec, field=field):
                s = focused()
                s[rec][field] = value
                self.assertTrue(choose(s, {"goal":"hunter"}).startswith("STOP"))
        s = focused()
        del s["view"]
        self.assertIsNone(hb.bench_view(s)["selected"])
        self.assertTrue(choose(s, {"goal":"hunter"}).startswith("STOP"))
        s = focused()
        s["state"]["state"] = s["state"]["state"].replace("PLAYING", "PAUSED/pause")
        self.assertTrue(choose(s, {"goal":"hunter"}).startswith("STOP"))

    def test_seated_requires_live_resting_fsm(self):
        s = observation(f.F14, 33.98, 5.85, seated=True)
        self.assertEqual(choose(s), "DONE")
        self.assertTrue(choose(s, {"goal":"hunter"}).startswith("STOP"))
        s["fsms"] = s["fsms"].replace("Resting", "Idle")
        self.assertNotEqual(choose(s), "DONE")
        s = observation(f.F14, 33.98, 5.57, prompt=True)
        self.assertIn("80:u 2770:-", choose(s))


class Route(unittest.TestCase):
    def test_bench_route_checks_ring_before_waiting_for_ground(self):
        s = crossing(86.53,29.58,attached=1)
        self.assertIn("430:rj 70:r 410:rj", choose(s))
        s["state"]["velocity"] = "0,-22.3"
        self.assertTrue(choose(s).startswith("STOP"))
        s = crossing(116.17,26.85,attached=2)
        self.assertIn("435:rj 55:r 365:rj", choose(s))
        s["fsms"] = ""
        self.assertTrue(choose(s).startswith("STOP"))

    def test_shrine_cannot_rise_into_battle_roof(self):
        rows = [box(27,0,72,3), box(50.59,24.09,63.11,30.38), box(54.79,29.46,61.30,30.36,name="Solid")]
        s = observation(f.F8, 57.15, 4.57, rows=rows)
        self.assertTrue(choose(s, {"via":"12"}).startswith("STOP"))
        self.assertNotIn("%", choose(s))
        rows.pop(1)
        s["near"]["up"] = 24.89
        self.assertTrue(choose(s, {"via":"12"}).startswith("STOP"))
        s["fsms"] += "\n58.41,30.17 Active After Crest Get/One Way Wall|break_floor|Idle"
        m = {"via":"12"}
        self.assertTrue(choose(s, m).startswith("STOP"))
        s["state"]["frame"] += 1
        self.assertTrue(choose(s, m).startswith("STOP"))
        rows.pop()
        rows.append(box(33, 35, 55, 37))
        s["state"]["frame"] += 1
        s["near"]["up"] = 42.43
        self.assertIn("%39", choose(s, m))

    def test_side_room_uses_left_four_and_can_leave_by_right_one(self):
        s = observation(f.F10, 2.6, 137.56)
        self.assertTrue(choose(s).startswith("STOP"))
        s["room"]["gates"].append(dict(name="left4", to=f.F14, gate="right1", closed=False, door=False))
        self.assertIn("in=Bay_Fort_14", choose(s))
        s = observation(f.F14, 49, 5.56, crest="Hunter_v3")
        s["room"]["gates"] = [dict(name="right1", to=f.F10, gate="left4", closed=False, door=False)]
        self.assertIn("in=Bay_Fort_10", f.plan(s, {}))

    def test_14_drop_rechecks_shelf(self):
        s = observation(f.F10, 20.32, 137.57, rows=[box(0,135,21,136), box(25,119,42,120)])
        self.assertIn("~25.48", f.plan(s, {}))
        s["map"]["rows"].append(box(24, 120, 26, 125, name="Spike", risk=True))
        self.assertTrue(f.plan(s, {}).startswith("STOP"))


@unittest.skipUnless(all((LAB/"Atlas"/p).is_file() for p in
                         ("rooms.json", "terrain/Bay_Fort_10.json", "terrain/Bay_Fort_14.json")),
                     "requires offline Atlas data for rooms 10 and 14")
class SideGeometry(unittest.TestCase):
    def test_closed_gate_and_open_throat(self):
        base = f.nav.Field.atlas(f.F10)
        with self.assertRaises(f.nav.Unsafe):
            hb.check_throat(base)
        w = f.nav.Field(f.F10)
        for a,b,c,d,k,n in base.objects:
            if (a,b,c,d) != (51.114,138.91,55.704,140.009):
                w.add((a,b,c,d),k,True,n)
        w.finish()
        hb.check_throat(w)
        for x in (25.32, 25.5, 25.68):
            hb.check_rise(w,x)
        for x in (24.7, 25.97):
            with self.assertRaises(f.nav.Unsafe):
                hb.check_rise(w,x)
        route = f.nav.plan(w, (40.3,121.56), (2.62,93.57), ("double", "wall"))
        self.assertEqual(route["status"], "candidate")
        room = f.nav.Field.atlas(f.F14)
        for start,end in ((49,33.98), (33.98,49)):
            walk = f.nav.plan(room, (start,5.56), (end,5.56))
            self.assertEqual(walk["status"], "candidate")


@unittest.skipUnless(all((PROOF/x).is_file() for x in
                         ("fort12-rest-fsms.txt","fort12-rest-room.json","fort12-rest-bag.json",
                          "fort12-rest-progress.json","fort08-intrial-map.json")), "requires local evidence")
class OfflineEvidence(unittest.TestCase):
    def test_equipped_not_highlighted(self):
        s = observation(f.F12, 41.03, 3.87, seated=True, crest="Hunter_v3")
        for key in ("room", "bag", "progress"):
            s[key] = json.loads((PROOF/("fort12-rest-"+key+".json")).read_bytes())
        s["fsms"] = (PROOF/"fort12-rest-fsms.txt").read_text(encoding="utf-8-sig")
        s["state"]["state"] = s["near"]["status"] = s["room"]["state"]
        self.assertEqual(hb.bench_view(s), dict(equipped="Hunter_v3", selected=None,
                                                 inventory="Closed", page="seated"))

    def test_trial_has_a_separate_roof(self):
        w = f.nav.Field.snapshot(json.loads((PROOF/"fort08-intrial-map.json").read_bytes()))
        layers = [(b, n) for _,b,_,_,k,n in w.window(57.04,12,57.06,40) if k=="solid"]
        self.assertAlmostEqual(min(b for b,n in layers), 19.1, delta=.08)
        self.assertIn((29.4573, "Solid"), layers)


@unittest.skipUnless(all((PROOF/("fort08-"+stage+"-"+name)).is_file()
                         for stage in ("victory", "after")
                         for name in ("room.json", "near.json", "progress.json", "map.json", "fsms.txt"))
                     and (PROOF/"fort08-reopen.csv").is_file(), "requires post-battle snapshots")
class CompletedArena(unittest.TestCase):
    def post(self, stage):
        prefix = "fort08-"+stage+"-"
        s = observation(f.F8, 53.16, 4.57)
        for key in ("room","near","map","progress"):
            s[key] = json.loads((PROOF/(prefix+key+".json")).read_bytes())
        s["fsms"] = (PROOF/(prefix+"fsms.txt")).read_text(encoding="utf-8-sig")
        s["state"]["state"] = s["room"]["state"]
        return s

    def test_last_kill_before_gate_opens(self):
        prior = self.post("victory")
        self.assertFalse(prior["room"]["foes"])
        self.assertFalse(prior["progress"]["bayFort08_battleCompleted"])
        self.assertIn("|BG Control|Double Close", prior["fsms"])
        self.assertIn("560:-", f.seafarer.plan(prior, {}))
        self.assertTrue(choose(prior).startswith("STOP"))
        after = self.post("after")
        self.assertTrue(after["progress"]["bayFort08_battleCompleted"])
        self.assertIn("|BG Control|Finish Open", after["fsms"])
        self.assertEqual(f.seafarer.plan(after, {}), "DONE")
        self.assertTrue(choose(after, {"via":"12"}).startswith("STOP"))
        west = choose(after)
        self.assertTrue(west.startswith("here=Bay_Fort_08 "), west)
        self.assertIn("~28.8", west)
        self.assertNotIn("%", west)
        after["room"]["foes"] = [dict(name="Bay Pirate Hulk", live=True, hp=170, xy="54,6")]
        self.assertTrue(choose(after).startswith("STOP"))

    def test_soar_cannot_reach_floor(self):
        after = self.post("after")
        world = f.nav.Field.snapshot(after["map"])
        roof = min(b for _, b, _, _, k, _ in world.window(57.04,12,57.06,40) if k=="solid")
        self.assertAlmostEqual(roof, 19.1, delta=.1)
        rows = list(csv.DictReader((PROOF/"fort08-reopen.csv").read_text(encoding="utf-8-sig").splitlines()))
        self.assertTrue(any("V" in r["flags"] for r in rows))
        self.assertAlmostEqual(max(float(r["y"]) for r in rows),17.16,delta=.1)
        self.assertAlmostEqual(float(rows[-1]["y"]),4.57,delta=.1)


@unittest.skipUnless(all((PROOF/x).is_file() for x in (
    "fort10-map.json","fort10-lever-map.json","fort10-lever-fsms.txt","fort10-claw.csv",
    "fort10-launch.csv","fort14-seat.csv","fort14-seat-room.json","fort14-seat-progress.json",
    "fort14-seat-fsms.txt","fort14-seat-bag.json","fort14-map.json")), "requires local 10 to 14 observations")
class LeverToBench(unittest.TestCase):
    def load(self, tag):
        return json.loads((PROOF/(tag+".json")).read_bytes())

    def trajectory(self, tag):
        return list(csv.DictReader((PROOF/(tag+".csv")).read_text(encoding="utf-8-sig").splitlines()))

    def lever(self, x, y):
        s = observation(f.F10, x, y, rows=self.load("fort10-lever-map")["rows"])
        s["room"]["movement"] = "native"
        s["fsms"] = (PROOF/"fort10-lever-fsms.txt").read_text(encoding="utf-8-sig")
        s["near"]["up"] = 19.59
        return s

    def test_recenter_before_descent_and_validate_measured_slope(self):
        s = self.lever(60.24,141.58)
        keys = choose(s)
        self.assertIn("~59.56 145:- check=59.25,59.9,141.27,141.88,4,1 1800:l:y<123.65", keys)
        self.assertIn("435:ls", keys)
        s["map"] = self.load("fort10-map")
        self.assertNotIn("435:ls", choose(s))
        self.assertIn("~25.5", choose(self.lever(36.54,121.57)))
        s = self.lever(25.63,121.57)
        self.assertIn("%139.1 635:l 385:ls", choose(s))
        s["map"]["rows"].append(box(25.1,131,26,132))
        self.assertTrue(choose(s).startswith("STOP"))
        s = self.lever(25.63,121.57)
        for row in s["map"]["rows"]:
            if row["name"] == "Roof Collider_Basic (20)":
                row["name"] = "unrecognized slope"
        self.assertTrue(choose(s).startswith("STOP"))

    def test_clawline_and_rise_recorded_contacts(self):
        w = f.nav.Field.snapshot(self.load("fort10-lever-map"))
        claw = self.trajectory("fort10-claw")
        claw0 = next(r for r in claw if r["key"]=="ls")
        self.assertAlmostEqual(float(claw0["y"]),123.56,delta=.08)
        self.assertAlmostEqual(float(claw[-1]["x"]),36.54,delta=.06)
        active = next(r for r in claw if int(r["ms"])>160 and r["key"] == "l")
        self.assertAlmostEqual(float(active["x"]),59.56,delta=.12)
        path = [(float(r["x"]),float(r["y"])-f.nav.FOOT) for r in claw]
        self.assertFalse(f.nav.hits(path,w.objects))
        rise = self.trajectory("fort10-launch")
        self.assertAlmostEqual(float(next(r for r in rise if r["key"]=="ds")["x"]),25.63,delta=.06)
        self.assertAlmostEqual(float(rise[-1]["x"]),13.62,delta=.08)
        self.assertAlmostEqual(float(rise[-1]["y"]),137.57,delta=.08)
        path = [(float(r["x"]),float(r["y"])-f.nav.FOOT) for r in rise]
        # Native rise intentionally hits this sloping roof. No unrelated
        # contacts are exempted, including the spike bed under the ledge.
        contacts = {obj[5] for obj in w.objects if f.nav.hits(path,[obj])}
        self.assertEqual(contacts, {"Roof Collider_Basic (20)"})

    def test_actual_resting_is_not_a_crest_change(self):
        rows = self.trajectory("fort14-seat")
        self.assertAlmostEqual(float(rows[0]["x"]),48.69,delta=.08)
        self.assertAlmostEqual(float(rows[-1]["x"]),33.98,delta=.08)
        self.assertAlmostEqual(float(rows[-1]["y"]),5.99,delta=.08)
        s = observation(f.F14,48.69,5.57,rows=self.load("fort14-map")["rows"])
        self.assertIn("~34.0 180:-", choose(s))
        s = observation(f.F14,33.98,5.99,seated=True)
        for key in ("room", "progress", "bag"):
            s[key] = self.load("fort14-seat-"+key)
        s["state"]["state"] = s["near"]["status"] = s["room"]["state"]
        s["fsms"] = (PROOF/"fort14-seat-fsms.txt").read_text(encoding="utf-8-sig")
        self.assertTrue(s["progress"]["atBench"])
        self.assertEqual(choose(s), "DONE")
        self.assertEqual(hb.bench_view(s)["equipped"], "Seafarer")
        self.assertTrue(choose(s, {"goal":"hunter"}).startswith("STOP"))


if __name__ == "__main__":
    unittest.main()
