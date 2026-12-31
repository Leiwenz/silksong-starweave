"""Offline journal regression. A private handoff is optional in published copies."""
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
import io
import itertools
import json
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import tracker as T


def journal(*keys):
    rows = [{k: T.RECORDS[key][k] for k in ("name", "want", "have")} for key in keys]
    return dict(all=258, complete=258 - len(rows), entries=rows)


def initial_sample():
    """Construct a fresh, minimal 160/258 fixture from the published route index."""
    return journal(*T.RECORDS)


def fish(sold=(), bag=()):
    rows = [dict(name=k, given=e["id"] in sold, bag=int(e["id"] in bag)) for k, e in T.FISH.items()]
    return dict(count=len(set(sold) | set(bag)), fish=rows)


# A synthetic sample has the same set of missing keys as the handoff. No other
# player's progress or unrestricted raw game files are needed for these tests.
SAMPLE = journal(*(k for k in T.RECORDS if k not in {"Clam Air", "Catcher", "Blueblood Whale"}))


class ProgressTests(unittest.TestCase):
    @unittest.skipUnless(T.HANDOFF.is_file(), "local handoff not included")
    def test_actual_handoff(self):
        d = T.analyze(T.load(T.HANDOFF))
        self.assertEqual(tuple(d[k] for k in ("all", "complete", "missing", "zero", "remaining")),
                         (258, 163, 95, 23, 699))
        self.assertEqual(tuple(d[k] for k in ("linked", "linkedCounts", "direct", "directCounts", "gained")),
                         (9, 136, 86, 563, 47))
        self.assertEqual(set(d["newlyComplete"]), {"Clam Air", "Catcher", "Blueblood Whale"})
        self.assertEqual({b: sum(rows.values()) for b, rows in d["boss"].items()},
                         {"Pirate Boss": 104, "Crawfather": 32})
        bay = [x for k, x in d["records"].items() if T.RECORDS[k]["primary"].startswith("Bay_")]
        self.assertEqual((len(bay), sum(x["remaining"] for x in bay)), (24, 312))

    @unittest.skipUnless(T.HANDOFF.is_file() and T.HANDOFF.with_name("fort-reached-journal.json").is_file(),
                         "local comparison files not included")
    def test_same_completed_count_still_advances(self):
        old = T.load(T.HANDOFF.with_name("fort-reached-journal.json"))
        latest = T.load(T.HANDOFF)
        d = T.analyze(latest, since=old)
        self.assertEqual((d["gained"], d["newlyComplete"]), (1, []))
        self.assertEqual(d["records"]["Pirate Hookshot"]["remaining"], 31)
        with self.assertRaises(ValueError):
            T.analyze(old, since=latest)

    def test_initial_snapshot(self):
        sample = initial_sample()
        self.assertEqual((sample["complete"], len(sample["entries"])), (160, 98))
        self.assertTrue(all(set(row) == {"name", "have", "want"} for row in sample["entries"]))
        d = T.analyze(sample)
        self.assertEqual((d["remaining"], d["linkedCounts"], d["gained"]), (746, 137, 0))
        self.assertEqual(d["records"]["Blueblood Whale"]["sources"], ["Bay_Island_Basement_boss"])

    def test_completed_not_presumed_awarded(self):
        d = T.analyze(journal(), room="Halfway_01")
        self.assertEqual((d["missing"], d["direct"], d["minimum"], d["nearby"]), (0, 0, 0, None))
        out = io.StringIO()
        with redirect_stdout(out):
            T.describe(d)
        self.assertIn("nuuMementoAwarded", out.getvalue())
        self.assertIn("JOURNAL_FULL", out.getvalue())

    def test_credits_wait_for_confirmation(self):
        old = journal("Pirate Boss", "Pirate Huge", "Crowman")
        d = T.analyze(old)
        self.assertEqual((d["linked"], d["direct"]), (1, 2))
        self.assertNotIn("Pirate Huge", sum(d["solo"].values(), []))
        d = T.analyze(journal("Pirate Huge", "Crowman"), since=old)
        self.assertEqual(d["checkAfterBoss"], ["Pirate Huge"])
        self.assertEqual(d["directCounts"], 12)
        self.assertEqual(d["newlyComplete"], ["Pirate Boss"])
        d = T.analyze(journal("Crowman"), since=old)
        self.assertEqual((d["checkAfterBoss"], d["linked"], d["direct"]), ([], 0, 1))

    def test_no_false_progress_on_invalid_counts(self):
        row = journal("Bone Roller")["entries"][0]
        for delta in ({"name": "unknown"}, {"want": 31}, {"have": 15}, {"have": 30}, {"have": 31},
                      {"have": True}, {"want": 30.0}, {"have": 22.5}, {"name": []}):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                T.deficits(dict(all=258, complete=257, entries=[row | delta]))
        for bad in ({}, None, journal("Bone Roller", "Bone Roller"), journal() | {"all": 257},
                    journal() | {"complete": 257}, journal() | {"complete": 258.0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                T.deficits(bad)
        with self.assertRaises(ValueError):
            T.analyze(journal("Maggots"), since=journal("Sand Centipede"))

    def test_key_order_and_localized_labels_do_not_matter(self):
        old = deepcopy(SAMPLE)
        current = deepcopy(old)
        current["entries"].reverse()
        current["entries"][0]["label"] = "translated"
        self.assertEqual(T.analyze(current), T.analyze(old))
        self.assertEqual(old, SAMPLE)


class RouteTests(unittest.TestCase):
    def test_room_opportunity_and_gates(self):
        d = T.analyze(SAMPLE, room="Bay_Fort_02")
        self.assertIn([37.0, 84.41, "堡垒初期"], d["here"]["targets"]["Squid"])
        self.assertIn("Pirate Hookshot", d["here"]["linked"])
        self.assertEqual(d["nearby"]["room"], "Bay_Fort_06")
        self.assertEqual(d["nearby"]["targets"], ["Gull Mid"])
        self.assertEqual(d["nearby"]["via"],
                         [dict(room="Bay_Fort_02", gate="left1", x=-0.5, y=138, to="Bay_Fort_06")])
        self.assertTrue(all(g["x"] > -4 for g in T.available_gates("Bay_Fort_06")))
        with self.assertRaises(ValueError):
            T.analyze(SAMPLE, room="not a scene")

    def test_expended_events_and_minigame(self):
        d = T.analyze(SAMPLE)
        sources = {r for item in d["records"].values() for r in item["sources"]}
        self.assertFalse(any(r.startswith("Bay_Island_Basement") or r == "Bay_Raft" for r in sources))
        self.assertEqual(d["records"]["Flying Reelbug"]["sources"], ["Bay_Open_Sea"])
        self.assertEqual(d["records"]["Maggots"]["sources"], ["Bay_04"])
        self.assertEqual(d["records"]["Sand Centipede"]["remaining"], 40)
        self.assertNotIn("Catcher", d["records"])

    def test_fish_bag_is_not_sale(self):
        j = journal("Blueblood Angel")
        d = T.analyze(j, room="Bay_Cave_12", fish=fish(range(1, 36), (1, 36)))
        self.assertEqual(d["fishCounts"], {"caught": 36, "sold": 35, "pending": [36]})
        self.assertIsNone(d["nearby"])
        d = T.analyze(j, room="Bay_Cave_12", fish=fish(range(1, 37)))
        self.assertEqual(d["nearby"]["room"], "Bay_Cave_10")
        self.assertEqual(d["remaining"], 1)

    def test_invalid_fish_data(self):
        for field, value in (("name", "unknown"), ("bag", -1), ("bag", 100), ("given", 1)):
            bad = fish()
            bad["fish"][0][field] = value
            bad["count"] = int(field == "bag" and value > 0)
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                T.catches(bad)
        bad = fish()
        bad["fish"][0] = bad["fish"][1]
        for data in (bad, fish() | {"count": 1}, {"fish": [], "count": 0}):
            with self.assertRaises(ValueError):
                T.catches(data)

    def test_delivery_does_not_change_hunt(self):
        d = T.analyze(SAMPLE, room="Bay_Island_Test", fish=fish(range(1, 61)), merge=True)
        self.assertEqual((d["fishRooms"], d["combined"], d["extra"]), ({}, 49, 49))
        self.assertEqual(d["here"]["fish"], [])
        self.assertEqual(set(d["here"]["targets"]), {"Catcher Long", "Catcher Fly", "Gull Mid"})
        self.assertEqual(d["records"], T.analyze(SAMPLE)["records"])

    def test_route_format_and_lure(self):
        route = [{"kind": "bench"}, dict(kind="fish", scene="Bay_Cave_07", targets=[15, 19, 20], lure=2)]
        d = T.analyze(SAMPLE, fish_route=route, fish=fish([19], [15]))
        self.assertEqual(d["fishRooms"], {"Bay_Cave_07": [20]})
        for delta in ({"targets": [0]}, {"lure": 0}, {"lure": 1}, {"scene": "Bay_Fort_06"}):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                T.analyze(SAMPLE, fish_route=[route[1] | delta])

    def test_cli_json(self):
        out = io.StringIO()
        # Exercise the real path reader and CLI parser, even on a public checkout.
        with TemporaryDirectory(prefix="test_tracker_", dir=BASE) as tmp:
            source = Path(tmp) / "synthetic.json"
            source.write_text(json.dumps(initial_sample()), encoding="utf-8")
            argv = ["tracker.py", str(source), "--room", "Bay_04", "--json"]
            with patch.object(sys, "argv", argv), redirect_stdout(out):
                T.main()
        result = json.loads(out.getvalue())
        self.assertEqual((result["complete"], result["here"]["room"]), (160, "Bay_04"))
        self.assertEqual(result["records"]["Maggots"]["remaining"], 80)


class CoverageTests(unittest.TestCase):
    def test_small_cases_against_exhaustive_search(self):
        rng = random.Random(33502)
        for _ in range(80):
            rooms = list("ABCDEFG")
            options = {str(i): rng.sample(rooms, rng.randint(1, 5)) for i in range(9)}
            scheduled = set(rng.sample(rooms, rng.randrange(8)))
            best = min((len(set(combo) - scheduled), len(combo))
                       for n in range(8) for combo in itertools.combinations(rooms, n)
                       if all(set(combo).intersection(rs) for rs in options.values()))
            cost, chosen = T.cover(options, scheduled)
            self.assertEqual((cost, len(chosen)), best)
            self.assertEqual(Counter(itertools.chain.from_iterable(chosen.values())), Counter(options.keys()))

    def test_unmerged_sources(self):
        d = T.analyze(SAMPLE)
        self.assertEqual((d["minimum"], d["extra"], d["combined"]), (49, 38, 62))
        self.assertEqual((len(d["groups"]), len(d["fishRooms"])), (25, 24))
        for mode in ("solo", "joint"):
            assignment = d[mode]
            counts = Counter(itertools.chain.from_iterable(assignment.values()))
            self.assertEqual(counts, Counter(k for k, row in d["records"].items() if not row["linkedTo"]))
            for room, keys in assignment.items():
                self.assertTrue(keys and all(room in d["records"][k]["sources"] for k in keys))

    def test_merged_sources(self):
        d = T.analyze(SAMPLE, merge=True)
        self.assertEqual(d["combined"], 59)
        self.assertEqual(len(set(d["joint"]) | set(d["fishRooms"])), 59)
        self.assertEqual(Counter(itertools.chain.from_iterable(d["fishRooms"].values())), Counter(range(1, 61)))
        for group in d["groups"]:
            room, ids, lure = group["room"], group["ids"], group["lure"]
            self.assertTrue(any(set(ids) <= set(p["ids"]) and (lure == 1) == (p["water"] == "lava")
                                and (p["initiallyActive"] or room == "Bay_Cave_10") for p in T.POOLS[room]))
        self.assertEqual(d["fishRooms"]["Bay_Cave_06"], [15, 16, 17, 18, 19, 20])
        self.assertEqual(d["fishRooms"]["Bay_Cave_10"], [21, 22])
        self.assertTrue(set(d["fishRooms"]).isdisjoint({"Bay_Open_Sea", "Bay_Raft"}))

    def test_independent_lower_bounds(self):
        # A single room cannot serve two items from a pairwise disjoint family.
        # Together with the constructive assignments this proves both minima.
        d = T.analyze(SAMPLE, merge=True)
        choices = {row["id"]: set(row["sources"]) for row in d["records"].values() if row["sources"]}
        scenes = set().union(*choices.values(), {s["room"] for s in T.STOPS}) - {"Bay_Open_Sea", "Bay_Raft"}
        for i, group in enumerate(T.STOPS, 101):
            choices[i] = {room for room in scenes
                          if any(set(group["ids"]) <= set(p["ids"])
                                 and (p["water"] == "lava") == (group["lure"] == "熔岩饵")
                                 and (p["initiallyActive"] or room == "Bay_Cave_10")
                                 for p in T.POOLS.get(room, []))}
        common = {1, 3, 6, 8, 9, 13, 15, 17, 18, 19, 20, 25, 26, 27, 28, 32, 33, 34, 35, 36, 37,
                  41, 42, 43, 51, 53, 54, 55, 56, 62, 63, 65, 66, 69, 72, 74, 82, 85, 86, 88, 89, 93, 96, 98}
        alone = common | {29, 45, 47, 71, 94}
        merged = common | {48, 95, 101, 102, 104, 110, 111, 113, 114, 116, 117, 118, 119, 122, 123}
        for witness, count in ((alone, d["minimum"]), (merged, d["combined"])):
            self.assertEqual(len(witness), count)
            self.assertTrue(all(choices[i] for i in witness))
            self.assertTrue(all(choices[i].isdisjoint(choices[j]) for i, j in itertools.combinations(witness, 2)))


if __name__ == "__main__":
    unittest.main()
