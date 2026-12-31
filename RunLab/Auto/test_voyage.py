"""Offline fixtures, chart rejection tests and optional historical trace checks."""
import copy
import csv
import json
from pathlib import Path
import re
import unittest

if __package__:
    from . import voyage as v
else:
    import voyage as v

LAB = Path(__file__).resolve().parents[1]
ARCHIVE = LAB / "proof" / "live"
ATLAS = LAB / "Atlas"
FORT, REEF = v.TARGETS["PirateCove"], v.TARGETS["Long"]


def snapshot(frame=1, origin=FORT, *, cabin=True, pos=None, hp=10, flags="G",
             lock=False, selected="", variant=0):
    hx, hy = origin.hatches[variant]
    scene = v.SUB if cabin else origin.scene
    x, y = pos or ((22, 8.43) if cabin else (hx + 3.71, hy + 3.54))
    xy = f"{x:.2f},{y:.2f}"
    gate = (dict(name="top1", gate="bot_sub", to=origin.scene, xy="22.00,13.50", closed=False, door=False)
            if cabin else dict(name="bot_sub", gate="top1", to=v.SUB, xy=f"{hx},{hy}", closed=True, door=False))
    state = f"{scene} PLAYING {xy} hp{hp}/10 silk8 geo111 Hunter_v3 "
    state += ("lock " if lock else "ok ") + ("g>" if "G" in flags else "air>")
    if "S" in flags:
        state += " swim"
    state += " " + selected
    player = dict(mode="Off", respawnScene=v.SUB, hasDoubleJump=True)
    p = dict(UnlockedBaySubmersible=True, HeroCorpseMoneyPool=0, BaySubEnteredFromScene=origin.scene,
             BaySubmersibleLocation=origin.observed_id or 20, BaySubmersibleDidFirstTravel=True,
             respawnScene=v.SUB, respawnMarkerName="RestBench", destroyedBayGalleonEngine=False)
    for port in v.PORTS:
        if port.flag:
            p["DiscoveredLocation_" + port.flag] = True
    return {
        "state": dict(frame=frame, scene=scene, xy=xy, state=state, autoPaused=False, velocity="0,0",
                      connected=True, key="", current="", remaining=0, flags=flags),
        "room": dict(scene=scene, state=state, movement="native", player=player, gates=[gate], foes=[]),
        "near": dict(scene=scene, status=state, here=xy, samples=[], prompt=True),
        "map": dict(room=scene, rows=[] if cabin else [
            dict(name="Open Range", layer="Hero Detector", trigger=True,
                 bounds=[hx - 4, hy + 2.5, hx + 2.7, hy + 10.6])]),
        "progress": p, "last": "",
    }


def seated(frame=1):
    return snapshot(frame, pos=(23.94, 8.73), flags="F", lock=True)


def helm(frame=1, port=FORT):
    return snapshot(frame, port, pos=(27.12, 8.43))


def chart(frame, name):
    # This is deliberately synthetic. No chart Selected() string was archived.
    return snapshot(frame, pos=(27.12, 8.43), lock=True,
                    selected="_UIManager/Canvas/BaySubTravel/List/" + name)


class Decisions(unittest.TestCase):
    def stopped(self, s, memory):
        result = v.plan(s, memory)
        self.assertTrue(result.startswith("STOP "), result)
        return result

    def action(self, s, memory, text):
        old = copy.deepcopy(s)
        answer = v.plan(s, memory)
        self.assertEqual(s, old)
        self.assertIn(text, answer)
        self.assertTrue(answer.startswith("here=" + s["state"]["scene"] + " normal trace check="), answer)
        ms = 0
        for word in answer.split()[4:]:
            step = re.fullmatch(r"(\d+):(-|[lrudjz]+|~\d+(?:\.\d+)?)(?::[\w=<>.]+)?", word)
            self.assertIsNotNone(step, answer)
            self.assertTrue(0 < int(step[1]) <= 8000)
            ms += int(step[1])
        self.assertTrue(0 < ms < 13000, ms)
        return answer

    def test_all_hatches(self):
        for port in v.PORTS:
            for variant in range(len(port.hatches)):
                with self.subTest(port=port.key, variant=variant):
                    data = snapshot(cabin=False, origin=port, variant=variant)
                    cmd = self.action(data, {"goal": "aboard"}, "~")
                    self.assertNotIn(":d", cmd)
                    self.assertNotIn(":z", cmd)
                    self.assertEqual(v.plan(data, {"goal": "exit", "target": port.key}), "DONE")
                    self.action(snapshot(origin=port), {"goal": "exit", "target": port.scene},
                                "in=" + port.scene)
        self.action(snapshot(cabin=False, origin=v.RAFT), {"goal": "aboard"}, "~315.42")
        self.stopped(helm(), {"target": "Bay_Raft"})

    def test_dynamic_basement_and_hatch_guards(self):
        s = snapshot(cabin=False, origin=v.TARGETS[v.LAB], pos=(40.47, 10.76))
        s["room"]["gates"][0]["xy"] = "39.21,7.20"
        s["map"]["rows"][0]["bounds"] = [35, 9.5, 42, 18]
        self.action(s, {"goal": "aboard"}, "~39.21")
        s["map"]["rows"] = []
        self.stopped(s, {"goal": "aboard"})
        for change in ({"xy": "300,2"}, {"gate": "bot2"}, {"to": "Bay_01"}, {"door": True}):
            s = snapshot(cabin=False)
            s["room"]["gates"][0].update(change)
            self.stopped(s, {"goal": "aboard"})
        s = snapshot(cabin=False)
        s["room"]["gates"] *= 2
        self.stopped(s, {"goal": "aboard"})

    def test_board_rest_and_helm(self):
        opts = {"goal": "sail", "target": "Mansion"}
        swim = snapshot(cabin=False, pos=(316.02, 5.21), hp=3, flags="SF", lock=True)
        self.action(swim, opts, "411:rj 65:r 402:rj 960:~329.05")
        self.action(snapshot(2, hp=3), opts, "~24.1")
        self.action(snapshot(3, hp=3, pos=(24, 8.43)), opts, "92:u")
        self.action(seated(4), opts, "362:r")
        self.action(helm(5), opts, "65:u")
        self.assertEqual(v.plan(snapshot(), {"goal": "aboard"}), "DONE")
        self.assertEqual(v.plan(seated(), {"goal": "rest"}), "DONE")
        self.assertEqual(v.plan(helm(), {"goal": "helm"}), "DONE")
        self.stopped(snapshot(cabin=False, pos=(231, 5), flags="SF", origin=REEF), {"goal": "rest"})

    def test_spurious_bench_or_prompt(self):
        s = seated()
        s["progress"]["respawnMarkerName"] = "RestBench_Boat"
        self.stopped(s, {"goal": "rest"})
        s = seated()
        s["state"]["velocity"] = "0,-9"
        self.stopped(s, {"goal": "rest"})
        s = snapshot(pos=(24, 8.43))
        s["near"]["prompt"] = False
        self.stopped(s, {"goal": "rest"})
        s = helm()
        s["near"]["prompt"] = False
        self.action(s, {"target": "Bay"}, "~27.79")
        s = snapshot(pos=(27.79, 8.43))
        s["near"]["prompt"] = False
        self.stopped(s, {"target": "Bay"})

    def test_seated_hatch_exit_and_wrong_port(self):
        opts = {"target": FORT.scene, "goal": "exit"}
        self.action(seated(), opts, "385:l")
        self.action(snapshot(2), opts, "443:j")
        self.assertEqual(v.plan(snapshot(3, cabin=False), opts), "DONE")
        self.stopped(snapshot(), {"target": REEF.key, "goal": "exit"})
        s = snapshot(cabin=False)
        s["progress"]["BaySubmersibleLocation"] = 5
        self.stopped(s, {"target": FORT.key, "goal": "exit"})
        self.stopped(snapshot(origin=REEF, cabin=False), {"target": FORT.key, "goal": "exit"})
        s = snapshot()
        s["room"]["player"]["hasDoubleJump"] = False
        self.stopped(s, {"target": FORT.key, "goal": "exit"})

    def test_ambiguous_chart_requires_screenshot(self):
        for view in ("", "Button7", "ContinueButton", "孵育崖", "加莫加", "Mansion(Clone)", "Fort"):
            with self.subTest(view=view):
                opts = {"target": "Mansion"}
                self.action(helm(), opts, "65:u")
                s = chart(2, view)
                s["fsms"] = "27.79,7.84 Machine|Control|Mansion"
                self.assertIn("截图", self.stopped(s, opts))
                self.stopped(chart(3, "Mansion"), opts)
        opts = {"target": "Mansion"}
        self.action(helm(), opts, "65:u")
        s = chart(2, "Mansion")
        s["near"]["status"] = chart(2, "Bay")["near"]["status"]
        self.assertIsNone(v.selection(s))
        self.assertIn("截图", self.stopped(s, opts))
        self.stopped(chart(3, "Mansion"), {"target": "Mansion"})

    def test_full_named_chart_rechecks_before_one_submit(self):
        opts = {"target": REEF.scene}
        self.action(helm(), opts, "65:u")
        self.action(chart(2, "劫掠者堡垒"), opts, "65:d")
        self.action(chart(3, "尖滩礁"), opts, "320:-")
        cmd = self.action(chart(4, "Long"), opts, "65:z")
        self.assertEqual(cmd.count(":z"), 1)
        self.assertEqual(v.plan(snapshot(5, REEF, cabin=False), opts), "DONE")

    def test_stale_chart_or_repeat_never_submits(self):
        for frame, name in [(2, "Long"), (3, "Clam")]:
            opts = {"target": "Long"}
            self.action(helm(), opts, "65:u")
            self.action(chart(2, "Long"), opts, "320:-")
            self.stopped(chart(frame, name), opts)
        opts = {"target": "Long"}
        self.action(helm(), opts, "65:u")
        self.action(chart(2, "Clam"), opts, "65:d")
        self.stopped(chart(3, "Clam"), opts)
        opts = {"target": "Long"}
        self.action(helm(), opts, "65:u")
        self.action(chart(2, "Long"), opts, "320:-")
        self.action(chart(3, "Long"), opts, "65:z")
        self.stopped(chart(4, "Long"), opts)

    def test_wrong_arrival_or_unconfirmed_trip(self):
        for actual in (FORT, REEF):
            opts = {"target": "Long"}
            self.action(helm(), opts, "65:u")
            self.action(chart(2, "Long"), opts, "320:-")
            self.action(chart(3, "Long"), opts, "65:z")
            data = snapshot(4, actual, cabin=False)
            data["progress"]["BaySubmersibleDidFirstTravel"] = False
            self.stopped(data, opts)

    def test_discovery_and_story(self):
        self.stopped(helm(), {"target": "BlueIslandBasement"})
        self.stopped(helm(), {"target": "TreasureIsland"})
        s = helm()
        s["progress"]["destroyedBayGalleonEngine"] = True
        self.stopped(s, {"target": "Armada"})
        self.action(s, {"target": "TreasureIsland"}, "65:u")
        s["progress"]["DiscoveredLocation_Mansion"] = False
        self.stopped(s, {"target": "Mansion"})
        self.stopped(helm(), {"target": "Bay; menu 65:z"})

    def test_preflight_and_pause(self):
        for field, val in (
                ("state", {"connected": False}), ("state", {"key": "l"}),
                ("state", {"remaining": 1}), ("state", {"current": "65:r"}),
                ("state", {"flags": "GH"}), ("state", {"xy": "NaN,2"}),
                ("progress", {"HeroCorpseMoneyPool": 3}),
                ("progress", {"UnlockedBaySubmersible": False}),
                ("progress", {"BaySubEnteredFromScene": "Bay_01"}),
                ("room", {"movement": ""}), ("near", {"here": "2,0"}),
                ("map", {"room": "Bay_01"}), ("room", {"gates": []}),
                ("room", {"foes": [dict(hp=2, live=True, xy="22,9")]}),
                ("near", {"samples": [dict(risk=1, xy="22,10")]})):
            s = snapshot()
            s[field].update(val)
            self.stopped(s, {"goal": "helm"})
        s = snapshot()
        s["room"]["player"]["mode"] = "SteelSoul"
        self.stopped(s, {"goal": "helm"})
        s = snapshot()
        q = s["state"]
        q["state"] = q["state"].replace("PLAYING", "PAUSED/pause") + "/NewPauseMenuScreen/Container/Controls/ContinueButton"
        self.stopped(s, {"goal": "helm"})
        q["autoPaused"] = True
        self.action(s, {"goal": "helm"}, "~27.12")
        q["state"] = q["state"].replace("ContinueButton", "OptionsButton")
        self.stopped(s, {"goal": "helm"})
        for issue in ("manual menu", "safety", "route stopped", "timeout", "wrong room", "disconnect"):
            s = snapshot()
            s["last"] = issue
            self.stopped(s, {"goal": "helm"})

    def test_no_untrusted_trace_input_and_limited_retries(self):
        for ms in (0, 3000.0, "3000:- 65:z", True, 9000):
            self.stopped(snapshot(cabin=False), {"goal": "rest", "calibration": [
                {"segment": "board", "wait_ms": ms}]})
        opts = {"goal": "rest", "calibration": [{"segment": "board", "wait_ms": 3600}]}
        self.action(snapshot(cabin=False), opts, "3600:-:in=Bay_Submersible")
        self.stopped(snapshot(2, cabin=False), opts)
        with self.assertRaises(ValueError):
            v.calibrate("board", [])
        with self.assertRaises(ValueError):
            v.calibrate("sail", [])


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def record(name):
    return json.loads((ARCHIVE / name).read_text(encoding="utf-8-sig"))


@unittest.skipUnless((ATLAS / "travel.csv").is_file() and (ATLAS / "gates.csv").is_file(),
                     "local Atlas not exported")
class AtlasChecks(unittest.TestCase):
    def test_all_station_variants_and_fixed_deck_offsets(self):
        docks = [row for row in read_csv(ATLAS / "travel.csv") if row["system"] == "sub"]
        rows = read_csv(ATLAS / "gates.csv")
        self.assertEqual(len(v.PORTS), 13)
        self.assertEqual(len(docks), 14)
        self.assertEqual({(r["label"], r["room"]) for r in docks},
                         {(p.key, p.scene) for p in v.PORTS})
        for port in v.PORTS:
            gates = [g for g in rows if g["room"] == port.scene and g["target"] == v.SUB
                     and g["entry"] == "top1" and g["name"] == "bot_sub"]
            self.assertEqual({(float(g["x"]), float(g["y"])) for g in gates}, set(port.hatches))
            for g in gates:
                arrival, = (d for d in docks if d["room"] == port.scene and d["parent"] == g["parent"])
                self.assertAlmostEqual(float(arrival["x"]) - float(g["x"]), 3.71, places=3)
                self.assertAlmostEqual(float(arrival["y"]) - float(g["y"]), 3.54, places=3)
        self.assertNotIn(v.RAFT.scene, v.BY_SCENE)
        self.assertTrue(any(g["room"] == v.RAFT.scene and g["target"] == v.SUB for g in rows))


@unittest.skipUnless(all((ARCHIVE / name).is_file() for name in (
    "fort01-board.csv", "fort06-rest.csv", "fort01-exit.csv", "fort06-rest-room.json",
    "fort01-short-map.json", "fort01-short-room.json", "fort01-exit-room.json",
    "sub-map.json", "sub-travel.json", "sub-arrived.json", "handoff-fort02.json",
    "fort01-plain-local.txt")), "archived calibration files not exported")
class ArchivedChecks(unittest.TestCase):
    def test_timing_measurements(self):
        for kind, file, elapsed in (
                ("board", "fort01-board.csv", 2191),
                ("rest", "fort06-rest.csv", 287),
                ("exit", "fort01-exit.csv", 1343)):
            rows = read_csv(ARCHIVE / file)
            result = v.calibrate(kind, rows)
            self.assertEqual(result, dict(segment=kind, elapsed_ms=elapsed, wait_ms=v.DEFAULT_WAIT[kind]))
            with self.assertRaises(ValueError):
                v.calibrate(kind, rows[:6])
            rows[2]["ms"] = rows[1]["ms"]
            with self.assertRaises(ValueError):
                v.calibrate(kind, rows)

    def test_command_provenance(self):
        # fort06-inputs-local.txt is a rolling extract. The earlier fixed
        # fort01 excerpt contains all five command fragments.
        commands = (ARCHIVE / "fort01-plain-local.txt").read_text(encoding="utf-8-sig")
        for block in ("411:rj 65:r 402:rj 960:~329.05 680:-:land 240:-",
                      "465:~24.1 290:- 92:u 1690:-", "385:l 774:~22.02 354:- 443:j 66:- 436:j",
                      "362:r 881:~27.12 214:- 65:u 144:- 1670:-", "65:d 144:- 440:-"):
            self.assertTrue(block in commands, "Missing archived segment " + block)

    def test_progress_is_not_selection(self):
        source = record("sub-map.json")
        transit = record("sub-travel.json")
        landed = record("sub-arrived.json")
        fort = record("handoff-fort02.json")
        for row in (source, landed, fort):
            self.assertEqual(v.BY_ID[row["BaySubmersibleLocation"]].scene, row["BaySubEnteredFromScene"])
        self.assertNotEqual(v.BY_ID[transit["BaySubmersibleLocation"]].scene,
                            transit["BaySubEnteredFromScene"])
        self.assertFalse(source["BaySubmersibleDidFirstTravel"])
        self.assertTrue(transit["BaySubmersibleDidFirstTravel"])
        self.assertIsNone(v.selection({"progress": source}))

    def test_replay_recorded_room_fragments(self):
        # Combine archived room and geometry with explicitly synthetic status
        # fields. A successful decision is not a new run of any input.
        river = record("fort01-short-room.json")
        saved = record("handoff-fort02.json")
        s = snapshot(cabin=False, pos=(317.66, 4.92), hp=3, flags="SF", lock=True)
        s.update(room=river, progress=saved, map=record("fort01-short-map.json"))
        s["state"].update(state=river["state"], velocity="-1.5,0.0")
        opts = {"goal": "rest"}
        self.assertIn("~329.05", v.plan(s, opts))
        s = seated(2)
        s.update(room=record("fort06-rest-room.json"), progress=saved)
        s["state"]["state"] = s["room"]["state"]
        self.assertEqual(v.plan(s, opts), "DONE")
        s = snapshot(3, cabin=False, pos=(332.81, 10.30))
        s.update(room=record("fort01-exit-room.json"), progress=saved)
        s["state"]["state"] = s["room"]["state"]
        self.assertEqual(v.plan(s, {"goal": "exit", "target": FORT.key}), "DONE")


if __name__ == "__main__":
    unittest.main()
