"""Offline checks. No controller imports, no reads from a live session."""

import copy
import csv
from pathlib import Path
import unittest

if __package__:
    from . import fort02plan as route
else:
    import fort02plan as route


def observation(x=26.49, y=75.57, flags="G", hp=10, silk=11, scene=route.ROOM):
    xy = f"{x},{y}"
    raw = f"{scene} PLAYING {xy} hp{hp}/10 silk{silk} geo0 Hunter_v3 ok "
    raw += "g>" if "G" in flags else "air<"
    return {
        "state": {"scene": scene, "state": raw, "xy": xy, "flags": flags, "connected": True,
                  "remaining": 0, "current": "", "autoPaused": False},
        "room": {"scene": scene, "movement": "native", "foes": [],
                 "gates": [{"name": "left1", "to": route.EXIT, "closed": False}],
                 "player": {"mode": "Off", "hasDoubleJump": True, "hasWalljump": True}},
        "near": {"scene": scene, "here": xy},
        "progress": {"HeroCorpseMoneyPool": 0, "hasSuperJump": True},
    }


def foe(x, y):
    return {"xy": f"{x},{y}", "live": True, "hp": 50}


class TestFort02(unittest.TestCase):
    def test_grounded_route_and_gate(self):
        m = {}
        for (x, y), segment in [
                ((10.63, 15.57), route.LOWER), ((26.49, 75.57), route.SMALL),
                ((30.45, 83.09), route.LEFT + route.MIDDLE),
                ((31.05, 109.29), route.RIGHT + " " + route.LEDGE),
                ((38.65, 129.57), route.TOP), ((11.76, 137.57), route.CROSS)]:
            with self.subTest(segment=segment):
                s = observation(x, y)
                before = copy.deepcopy(s)
                self.assertEqual(route.plan(s, m), "normal trace " + segment)
                self.assertEqual(before, s)
        self.assertEqual(route.plan(observation(scene=route.EXIT), m), "DONE")

    def test_midair_handoff_is_limited_to_two_observed_contacts(self):
        self.assertIn(route.MIDDLE, route.plan(observation(20.92, 104.12, "WCF"), {}))
        self.assertIn(route.LEDGE, route.plan(observation(37.72, 128.1, "F"), {}))
        for x, y, flags in ((20.92, 104.12, "F"), (20.92, 102.4, "WC"),
                            (20.92, 111.8, "WC"), (31.05, 109.29, "F"),
                            (37.74, 123.25, "WCF"), (38.65, 129.57, "F!")):
            self.assertTrue(route.plan(observation(x, y, flags), {}).startswith("STOP"))

    def test_observed_enemies_and_upper_exit(self):
        s = observation(33.53, 137.57)
        s["room"]["foes"] = [foe(30.04, 140.82), foe(13.74, 137.61)]
        self.assertIn(route.FIGHT, route.plan(s, {}))
        for enemy in s["room"]["foes"]:
            enemy["live"] = False
        self.assertIn("~11.76", route.plan(s, {}))
        s["room"]["gates"][0]["closed"] = True
        self.assertTrue(route.plan(s, {}).startswith("STOP"))
        s = observation()
        s["room"]["foes"] = [foe(27.78, 75.65)]
        self.assertIn("!hold", route.plan(s, {}))

    def test_pause_requires_an_automatic_pause_on_continue(self):
        s = observation()
        q = s["state"]
        q["state"] = q["state"].replace("PLAYING", "PAUSED/pause") + (
            " _UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton")
        self.assertTrue(route.plan(s, {}).startswith("STOP"))
        q["autoPaused"] = True
        self.assertIn(route.SMALL, route.plan(s, {}))
        q["state"] = q["state"].replace("ContinueButton", "OptionsButton")
        self.assertTrue(route.plan(s, {}).startswith("STOP"))

    def test_guardrails(self):
        for group, key, value in [
                ("state", "current", "23:r"), ("state", "remaining", 2),
                ("state", "connected", False), ("state", "xy", "nan,75.57"),
                ("state", "flags", "H"), ("room", "scene", route.EXIT),
                ("room", "movement", ""), ("near", "here", "41.35,8.5"),
                ("progress", "HeroCorpseMoneyPool", 2)]:
            s = observation()
            s[group][key] = value
            self.assertTrue(route.plan(s, {}).startswith("STOP"), (group, key))
        for key, value in (("hasWalljump", False), ("hasDoubleJump", False), ("mode", "Steel")):
            s = observation()
            s["room"]["player"][key] = value
            self.assertTrue(route.plan(s, {}).startswith("STOP"))
        for s in ({}, observation(scene="Bay_Fort_03"), observation(hp=3),
                  observation(10.63, 15.57, silk=0), observation(38.65, 129.57, hp=6, silk=8)):
            self.assertTrue(route.plan(s, {}).startswith("STOP"))
        self.assertIn("1400:b", route.plan(observation(38.65, 129.57, hp=6), {}))

    def test_finite_segment_and_retry_limits(self):
        for segment in (route.LOWER, route.SMALL, route.LEFT + route.MIDDLE,
                        route.RIGHT + " " + route.LEDGE, route.TOP, route.FIGHT, route.CROSS):
            ms = 0
            for word in segment.split():
                if word.startswith("check="):
                    self.assertEqual(len(word.split(",")), 6)
                    continue
                self.assertRegex(word, r"^\d+:(?:-|[rlja]+|[~%][0-9.]+|!hold|\*l)(?::[\w<=.]+)?$")
                ms += int(word.split(":")[0])
            self.assertLess(ms, 20000)
        m = {}
        for _ in range(3):
            self.assertIn(route.SMALL, route.plan(observation(), m))
        self.assertTrue(route.plan(observation(), m).startswith("STOP"))

    def test_recorded_starts_and_endpoints_when_available(self):
        recordings = Path(__file__).resolve().parents[1] / "proof" / "live"
        # Times are samples at the transitions in the individual recordings.
        # They check whether new guard windows admit those points. A joined
        # sequence can still have different timing or movement in the game.
        results = [
            ("climb", route.LOWER, 21.01, 75.57, [-2, 4865, 8265]),
            ("small", route.SMALL, 30.45, 83.09, [-2]),
            ("left", route.LEFT + route.MIDDLE, 20.92, 104.92, [1278, 2731]),
            ("middle", route.MIDDLE, 31.05, 109.29, [0]),
            ("right", route.RIGHT + " " + route.LEDGE, 37.72, 128.10, [955, 1926]),
            ("top", route.TOP, 34.67, 137.57, [815, 2028]),
            ("fight", route.FIGHT, 11.76, 137.57, []),
        ]
        if not all((recordings / f"fort02-{r[0]}.csv").is_file() for r in results):
            self.skipTest("The seven local Fort 02 traces are unavailable")
        for name, segment, x, y, timestamps in results:
            with self.subTest(name=name):
                with (recordings / f"fort02-{name}.csv").open(encoding="utf-8-sig") as stream:
                    rows = list(csv.DictReader(stream))
                a, b = rows[0], rows[-1]
                s = observation(a["x"], a["y"], a["flags"], int(a["hp"]), int(a["silk"]))
                if name == "fight":
                    s["room"]["foes"] = [foe(30.04, 140.82)]
                self.assertIn(segment, route.plan(s, {}))
                self.assertAlmostEqual(float(b["x"]), x, places=2)
                self.assertAlmostEqual(float(b["y"]), y, places=2)
                self.assertTrue(all(row["hp"] == a["hp"] for row in rows))
                checks = [w[6:] for w in segment.split() if w.startswith("check=")]
                self.assertEqual(len(checks), len(timestamps))
                for check, ms in zip(checks, timestamps):
                    lo, hi, bot, top, hp, ground = map(float, check.split(","))
                    row = next(row for row in rows if int(row["ms"]) == ms)
                    self.assertTrue(lo <= float(row["x"]) <= hi)
                    self.assertTrue(bot <= float(row["y"]) <= top)
                    self.assertGreaterEqual(int(row["hp"]), hp)
                    if ground:
                        self.assertIn("G", row["flags"])


if __name__ == "__main__":
    unittest.main()
