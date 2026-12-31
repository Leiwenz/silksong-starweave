"""Synthetic decisions and optional local Atlas checks. No controller needed."""
import copy
import csv
import itertools
import json
from pathlib import Path
import re
import unittest

if __package__:
    from . import manor as m
else:
    import manor as m

LAB = Path(__file__).resolve().parents[1]
ATLAS = LAB / "Atlas"
FRAMES = itertools.count(1)


def obstacle(left, bottom, right, top):
    return dict(layer="Terrain", trigger=False, bounds=[left, bottom, right, top])


def snap(room=m.MAIN, x=361.1, y=40.56, *, owned=False, slot="none", lure=0):
    pos = f"{x},{y}"
    view = f"{room} PLAYING {pos} hp10/10 silk15 geo211 Hunter_v3 ok g>"
    gates = [
        dict(name=name, xy=f"{gx},{gy}", to=target, gate=entry, closed=False)
        for (scene, name), (gx, gy, target, entry) in m.GATES.items() if scene == room
    ]
    return {
        "state": dict(scene=room, state=view, xy=pos, connected=True, current="", key="",
                      frame=next(FRAMES), remaining=0, flags="G", autoPaused=False),
        "near": dict(scene=room, here=pos, prompt=True, samples=[],
                     active=["361.08,42.62 Bay Mansion Attendant|Control|Idle"]),
        "room": dict(scene=room, player=dict(mode="Off", respawnScene=m.UPPER, hasDoubleJump=True),
                     gates=gates, foes=[]),
        "map": dict(room=room, rows=[obstacle(0, -2, 20, 0)]),
        "progress": dict(DiscoveredLocation_Mansion=True, UnlockedBaySubmersible=True,
                         HeroCorpseMoneyPool=0, LinecasterToolState=lure,
                         hasLavaLure=False, HasLocketLure=False, bayFort08_battleCompleted=True),
        "bag": dict(tools=[dict(name="Linecaster", owned=owned, equipped=slot in m.SLOTS)]),
        "waters": dict(scene=room, slot=slot, lure=-1),
        "last": "",
    }


class RouteTests(unittest.TestCase):
    def stopped(self, s, **opts):
        self.assertTrue(m.plan(s, opts).startswith("STOP "), (s, opts))

    def proposal(self, s, contains, opts=None):
        before = copy.deepcopy(s)
        cmd = m.plan(s, {} if opts is None else opts)
        self.assertEqual(before, s)
        words = cmd.split()
        self.assertEqual(words[0], "here=" + s["state"]["scene"], cmd)
        self.assertIn(contains, cmd)
        total = 0
        for word in words[1:]:
            if word.startswith("check="):
                self.assertRegex(word, r"^check=-?[\d.]+(?:,-?[\d.]+){3,5}$")
                continue
            step = re.fullmatch(r"(\d+):(-|[lrudja]+|~\d+(?:\.\d+)?)(?::[\w=<>.]+)?", word)
            self.assertIsNotNone(step, word)
            self.assertTrue(0 < int(step[1]) <= 7000)
            total += int(step[1])
        self.assertTrue(0 < total < 10500)
        return cmd

    def test_safe_by_default(self):
        for where, changes in (
            ("state", {"connected": False}), ("state", {"key": "j"}),
            ("state", {"remaining": 2}), ("state", {"current": "120:l"}),
            ("state", {"xy": "NaN,0"}), ("state", {"flags": "F"}),
            ("state", {"flags": "GS"}), ("state", {"flags": "G!"}),
            ("room", {"scene": m.OUT}), ("near", {"here": "10,65"}),
            ("map", {"room": m.UPPER}), ("map", {"rows": []}),
            ("progress", {"HeroCorpseMoneyPool": 1}),
            ("progress", {"DiscoveredLocation_Mansion": False}),
            ("progress", {"UnlockedBaySubmersible": False}),
            ("waters", {"scene": m.UPPER}), ("bag", {"tools": []}),
            ("room", {"foes": [dict(xy="360,41", hp=30, live=True)]}),
            ("near", {"samples": [dict(xy="360,41", risk=1)]}),
        ):
            with self.subTest(changes=changes):
                s = snap()
                s[where].update(changes)
                self.stopped(s)
        self.stopped({})
        self.stopped(snap(), goal="unlock")
        self.stopped(snap(), lure=True)
        self.stopped(snap("Menu_Title"))
        self.stopped(snap("Bay_Cave_10"))
        self.stopped(snap(m.CELLAR, 97, 45))

    def test_interruption_and_mode(self):
        for text in ("manual menu", "safety", "input timeout", "wrong room", "route stopped", "disconnect"):
            s = snap()
            s["last"] = text
            self.stopped(s)
        s = snap()
        s["room"]["player"]["mode"] = "SteelSoul"
        self.stopped(s)
        for item in ("OptionsScreen", "Inventory", "ClearSave", "Remap", "dead", "trans"):
            s = snap()
            s["state"]["state"] += " " + item
            self.stopped(s)
        s = snap()
        s["state"]["state"] = s["state"]["state"].replace("hp10", "hp3")
        self.stopped(s)

    def test_no_manual_resume(self):
        s = snap(m.HALL, 63, 82.55)
        q = s["state"]
        q["state"] = q["state"].replace("PLAYING", "PAUSED/pause") + " /NewPauseMenuScreen/Container/Controls/ContinueButton"
        self.stopped(s)
        q["autoPaused"] = True
        self.proposal(s, "~47.4")
        q["state"] = q["state"].replace("ContinueButton", "OptionsButton")
        self.stopped(s)

    def test_tower_shrine_and_hall(self):
        for room, x, y, expected in [
            (m.TOWER, 40.9, 41.28, "~31.6"),
            (m.TOWER, 31, 3.55, "~35.1:scene"),
            (m.SHRINE, 4.2, 48.55, "~14.6"), (m.SHRINE, 14.6, 32.55, "l:scene"),
            (m.HALL, 62.5, 82.55, "~47.4"), (m.HALL, 47.4, 76.55, "~35.4"),
            (m.HALL, 35.4, 69.55, "~47.65"), (m.HALL, 47.65, 54.55, "~18.65"),
            (m.HALL, 41, 3.55, "~33.7"), (m.HALL, 18.65, 4.55, "~3.5"),
            (m.HALL, 3.5, 4.55, "l:scene"), (m.RAMPART, 397.5, 159.55, "~366.6"),
            (m.DOCK, 332.8, 10.5, "~329.1"), (m.DOCK, 329.1, 10.5, ":d "),
        ]:
            with self.subTest(room=room, x=x):
                self.proposal(snap(room, x, y), expected)
        self.stopped(snap(m.RAMPART, 366.6, 153.55))
        s = snap(m.SHRINE, 4, 48.55)
        s["map"]["rows"].append(obstacle(12, 39.6, 19, 43.1))
        self.stopped(s)
        s = snap(m.SHRINE, 4, 48.55)
        s["progress"]["bayFort08_battleCompleted"] = False
        self.proposal(s, "~14.6")

    def test_gate_must_match_live_destination(self):
        for change in ({"closed": True}, {"xy": "400,65"}, {"to": m.OUT}, {"gate": "bot1"}):
            s = snap(m.DOCK, 329.1, 10.5)
            s["room"]["gates"][0].update(change)
            self.stopped(s)
        s = snap(m.TOWER, 31.6, 3.55)
        s["room"]["gates"] = []
        self.stopped(s)

    def test_navigation_never_selects_a_destination(self):
        self.assertEqual(m.plan(snap(m.SUB, 22, 8.4), {"goal": "ship"}), "DONE")
        self.proposal(snap(m.SUB, 22, 8.4), "~27.6")
        s = snap(m.SUB, 27.6, 8.4)
        opts = {}
        self.proposal(s, "70:u", opts)
        s["state"]["frame"] = next(FRAMES)
        self.stopped(s, **opts)
        s["near"]["prompt"] = False
        self.stopped(s)
        s["state"]["state"] = s["state"]["state"].replace(" ok ", " lock ")
        self.stopped(s)
        s = snap(m.SUB, 22, 8.4)
        s["room"]["gates"] = [dict(name="top1", to=m.OUT)]
        self.stopped(s)

    def test_retry_bound(self):
        s, opts = snap(m.HALL, 63, 82.55), {}
        for _ in range(3):
            self.proposal(s, "~47.4", opts)
            s["state"]["frame"] = next(FRAMES)
        self.assertIn("重试上限", m.plan(s, opts))
        self.stopped(s, attempts={"prior": 85})

    def test_outer_route(self):
        for x, y, action in [
            (308.1, 10.28, "~308.78"), (308.78, 10.2, "480:rj"),
            (316.65, 8.55, "~335.75"), (305.4, 54.57, "~310.3"),
            (310.3, 54.57, "~316.04"), (316, 56.55, "~330.34"),
            (330.3, 56.55, "~332.64"), (332.6, 57.55, "r:scene"),
            (333.5, 42.55, "r:scene"), (403.5, 57.55, "~415.6"),
            (411.3, 26.9, "~392.2"), (392.1, 26.9, "l:scene"),
        ]:
            self.proposal(snap(m.OUT, x, y), action)
        for x, y in [(335.75, 8.55), (415.6, 56.57), (408.1, 15.55)]:
            self.stopped(snap(m.OUT, x, y))
        s = snap(m.OUT, 392.1, 26.9)
        s["map"]["rows"].append(obstacle(385.5, 24.2, 391, 30.7))
        self.proposal(s, "80:la")

    def test_bench_and_door_branch(self):
        self.proposal(snap(m.UPPER, 328, 66.55), "~350.34")
        self.proposal(snap(m.UPPER, 350.34, 66.55), "~352.64")
        s = snap(m.UPPER, 358.1, 67.55)
        s["room"]["player"]["respawnScene"] = m.SUB
        self.stopped(s)
        self.assertEqual(m.plan(s, {"goal": "bench"}), "DONE")
        s["near"]["prompt"] = False
        self.stopped(s, goal="bench")
        self.proposal(snap(m.UPPER, 358.1, 67.55), "~390.2")
        self.proposal(snap(m.UPPER, 415, 66.55), "r:scene")
        s = snap(m.UPPER, 390.2, 66.55)
        door = obstacle(391, 64, 395, 65)
        s["map"]["rows"].append(door)
        self.proposal(s, "~415")
        door.update(bounds=[383, 62, 406, 65], paths=[[[383, 62], [406, 62], [406, 65], [395, 65],
                                                      [395, 63], [391, 63], [391, 65], [383, 65]]])
        self.proposal(s, "~393:scene")
        door["paths"] = None
        door["trigger"] = True
        self.proposal(s, "~393:scene")

    def test_entrance_and_dialogue(self):
        for x, y, action in [(404.5, 26.97, "~388.91"), (388.91, 26.97, "695:rj"),
                             (391.03, 34.32, "~390.66"), (390.66, 34.32, "695:lj"),
                             (387.06, 40.55, "~361.08")]:
            self.proposal(snap(m.MAIN, x, y), action)
        s = snap()
        opts = {}
        self.proposal(s, "70:u", opts)
        s["state"]["frame"] = next(FRAMES)
        self.stopped(s, **opts)
        s["near"]["active"] = ["348.50,40.96 Bay Mansion Attendant BG|Control|Idle"]
        self.stopped(s)
        s["progress"].update(MetBayMansionAttendant=True, BayMansionAttendantOfferedRodQuest=True)
        self.stopped(s)
        s["bag"]["tools"][0]["owned"] = True
        self.assertEqual(m.plan(s, {}), "DONE")
        self.stopped(snap(m.MAIN, 360.81, 21.55))

    def test_open_trapdoor_descent_does_not_turn_back(self):
        for x, y, action in [(393.2, 53.76, "~397"), (397, 40.46, "~393.31"),
                             (389.4, 46.93, "~393.31"), (393.3, 34.32, "~390.66")]:
            self.proposal(snap(m.MAIN, x, y), action)

    def test_return_to_bench(self):
        for room, x, y, action in [
            (m.MAIN, 361.1, 40.56, "~387.08"), (m.MAIN, 387.1, 40.55, "r:x>391.39"),
            (m.MAIN, 391.4, 34.32, "~393.31"), (m.MAIN, 393.31, 34.32, "695:rj"),
            (m.MAIN, 397, 40.47, "~395.18"), (m.MAIN, 395.18, 40.47, "695:lj"),
            (m.MAIN, 390.64, 46.92, "~389.1"), (m.MAIN, 389.1, 46.92, "695:rj"),
            (m.MAIN, 391.2, 53.18, "~393.18"), (m.MAIN, 393.2, 53.78, "430:j:scene"),
            (m.UPPER, 389.3, 66.55, "~365.7"), (m.UPPER, 365.7, 66.55, "~363.35"),
            (m.UPPER, 363.3, 67.55, "~358.08"), (m.SUB, 27.4, 8.4, "~23.94"),
        ]:
            self.proposal(snap(room, x, y, owned=True), action, {"goal": "ready"})
        s = snap(m.MAIN, 393.2, 53.78, owned=True)
        s["map"]["rows"].append(obstacle(390.2, 56.8, 395.8, 57.8))
        self.stopped(s, goal="ready")
        s = snap(m.UPPER, 358, 67.55, owned=True)
        self.stopped(s, goal="ready")

    def test_key_and_locket(self):
        opts = {"goal": "locket"}
        s = snap(m.UPPER, 358.1, 67.55, owned=True)
        self.stopped(s, **opts)
        for x, y, action in [(358.1, 67.55, "~362.51"), (362.51, 67.55, "365:j"),
                             (360, 76.92, "~361.49"), (361.49, 76.92, "695:rj"),
                             (364, 83.55, "~389.5"), (389.5, 83.55, "~394"),
                             (394, 83.55, "~410.44")]:
            s = snap(m.UPPER, x, y, owned=True)
            s["progress"]["BayMansionAttendantGaveKey"] = True
            self.proposal(s, action, opts)
        for x, y, rect in [(362.51, 67.55, (362, 71, 363, 77)),
                           (389.5, 83.55, (390.1, 81.7, 391.3, 87.4))]:
            s = snap(m.UPPER, x, y, owned=True)
            s["progress"]["BayMansionAttendantGaveKey"] = True
            s["map"]["rows"].append(obstacle(*rect))
            self.stopped(s, **opts)
        s = snap(m.UPPER, 410.4, 83.55, owned=True)
        s["progress"]["BayMansionAttendantGaveKey"] = True
        self.stopped(s, **opts)
        s["progress"]["HasLocketLure"] = True
        self.assertEqual(m.plan(s, opts), "DONE")


class EquipmentTests(unittest.TestCase):
    def test_known_bindings_and_lures(self):
        for slot in ("f", "uf", "df"):
            for lure in (0, 1, 2):
                s = snap(m.UPPER, 358, 67.55, owned=True, slot=slot, lure=lure)
                s["progress"].update(hasLavaLure=True, HasLocketLure=True)
                self.assertEqual(m.equipment(s, lure), slot)
                self.assertEqual(m.plan(s, {"goal": "ready", "lure": lure}), "DONE")

    def test_no_false_equipment_from_filters_or_quests(self):
        s = snap(m.UPPER, 358, 67.55, owned=True, slot="f", lure=0)
        s["waters"]["lure"] = 2
        s["progress"]["HasLocketLure"] = True
        self.assertTrue(m.equipment(s, 2).startswith("STOP "))
        self.assertEqual(m.equipment(s, 0), "f")
        for val in (0.0, False, None, -1, 3, "0"):
            s["progress"]["LinecasterToolState"] = val
            self.assertTrue(m.equipment(s, 0).startswith("STOP "))
        for val in ("none", "", "x", None):
            s["progress"]["LinecasterToolState"] = 0
            s["waters"]["slot"] = val
            self.assertTrue(m.equipment(s, 0).startswith("STOP "))
        for lure in (1, 2):
            s = snap(owned=True, slot="uf", lure=lure)
            self.assertTrue(m.equipment(s, lure).startswith("STOP "))
        s = snap(owned=True, slot="uf")
        s["bag"]["tools"][0]["equipped"] = False
        self.assertTrue(m.equipment(s).startswith("STOP "))
        s["bag"]["tools"] *= 2
        self.assertTrue(m.equipment(s).startswith("STOP "))


@unittest.skipUnless((ATLAS / "gates.csv").is_file(), "local Atlas not exported")
class LocalAtlasTests(unittest.TestCase):
    def test_all_manor_gates_and_fort_edges(self):
        with (ATLAS / "gates.csv").open(encoding="utf-8-sig", newline="") as f:
            index = {(r["room"], r["name"]): r for r in csv.DictReader(f)}
        manor = {k for k, r in index.items() if k[0].startswith("Bay_Mansion") and r["target"]}
        self.assertEqual(manor, {k for k in m.GATES if k[0].startswith("Bay_Mansion")})
        for key, (x, y, scene, entry) in m.GATES.items():
            row = index[key]
            self.assertEqual((x, y), (float(row["x"]), float(row["y"])))
            self.assertEqual((scene, entry), (row["target"], row["entry"]))
        with (ATLAS / "travel.csv").open(encoding="utf-8-sig", newline="") as f:
            self.assertIn(("sub", "Mansion", m.OUT), {(r["system"], r["label"], r["room"])
                                                       for r in csv.DictReader(f)})

    def test_scratch_and_landmarks(self):
        with (ATLAS / "points.csv").open(encoding="utf-8-sig", newline="") as f:
            points = {(r["room"], r["name"], float(r["x"]), float(r["y"])) for r in csv.DictReader(f)}
        for point in [(m.MAIN, "Bay Mansion Attendant", 361.078, 42.62),
                      (m.UPPER, "RestBench", 358.076, 67.14), (m.UPPER, "lock", 390.1, 84.61),
                      (m.SUB, "Machine", 27.79, 7.839), (m.MAIN, "Inspect Region", 360.81, 22.32)]:
            self.assertIn(point, points)

    @unittest.skipUnless((ATLAS / "terrain" / (m.UPPER + ".json")).is_file(), "local terrain not exported")
    def test_bedroom_locket(self):
        upper = json.loads((ATLAS / "terrain" / (m.UPPER + ".json")).read_text(encoding="utf-8-sig"))
        locket = {(r["x"], r["y"]) for r in upper["markers"] if r.get("item") == "Mansion Locket"}
        self.assertEqual(locket, {(410.44, 84.73)})

    @unittest.skipUnless(all((ATLAS / "terrain" / (room + ".json")).is_file()
                             for room in (m.TOWER, m.HALL, m.RAMPART, m.UPPER, m.MAIN)),
                         "local terrain not exported")
    def test_static_vertical_corridors(self):
        # Bounding boxes are conservative. A clear vertical section does not
        # establish support, hit timing or the current position of moving props.
        for room, x, low, high in [(m.TOWER, 31.6, 2.02, 41.5),
                                   (m.HALL, 18.65, 3.02, 56),
                                   (m.HALL, 47.65, 53.02, 70),
                                   (m.RAMPART, 295.81, 0, 153),
                                   (m.UPPER, 362.51, 66.02, 79),
                                   (m.MAIN, 373.2, 7.02, 31),
                                   (m.MAIN, 409.4, 2.81, 14)]:
            terrain = json.loads((ATLAS / "terrain" / (room + ".json")).read_text(encoding="utf-8-sig"))
            for l, r, y in terrain["ceilings"] + terrain["floors"]:
                self.assertFalse(l < x + .3 and x - .3 < r and low < y < high, (room, x, y))
            for obj in terrain["obstacles"]:
                l, b, r, t = obj["bounds"]
                self.assertFalse(obj["active"] and l < x + .3 and x - .3 < r and b < high and low < t,
                                 (room, x, obj))


if __name__ == "__main__":
    unittest.main()
