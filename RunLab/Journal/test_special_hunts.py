"""Cross-check catalogues, game-data exports and synthetic quest branches offline."""
from collections import Counter
import csv
from itertools import chain, combinations, product
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import special_hunts as S
from test_tracker import initial_sample

T = S.T
PROOF = T.HANDOFF.parent


def sample(*completed):
    # The same incomplete set as the 164 snapshot, with initial per-record counts.
    done = {68, 70, 73, 92, *completed}
    rows = [{k: e[k] for k in ("name", "have", "want")} for e in T.RECORDS.values() if e["id"] not in done]
    return dict(all=258, complete=258 - len(rows), entries=rows)


def bag(*names, rod=True, equipped=True):
    return dict(items=[dict(name=n, n=1) for n in names],
                tools=[dict(name="Linecaster", owned=rod, equipped=equipped)])


def fish(sold, pending=()):
    supplied = set(sold)
    return dict(count=len(supplied | set(pending)),
                fish=[dict(name=n, bag=int(v["id"] in pending), given=v["id"] in supplied)
                      for n, v in T.FISH.items()])


class TestEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.refs = T.load(ROOT / "refs.json")
        cls.layers = T.load(ROOT / "../Atlas/layers.json")
        cls.rooms = T.load(ROOT / "../Atlas/rooms.json")
        cls.anchors = T.load(ROOT / "anchors.json")
        with (ROOT / "../Routes/pickups.tsv").open(encoding="utf-8-sig") as file:
            cls.items = list(csv.reader(file, delimiter="\t"))

    def test_special_and_conditional_keys_are_disjoint(self):
        j = sample()
        cat = S.catalogue(j)
        self.assertEqual(len(cat), len({x["key"] for x in cat}))
        self.assertEqual(Counter(x["group"] for x in cat), {"conditional": 3, "special": 21})
        self.assertEqual({x["id"] for x in cat if x["group"] == "conditional"}, {8, 61, 88})
        self.assertEqual(sum(x["remaining"] for x in cat if x["group"] == "special"), 218)
        self.assertTrue(all(x["room"] in self.rooms and x["at"] and x["sources"] for x in cat))
        initial = S.catalogue(initial_sample())
        self.assertEqual(len(initial), 26)
        self.assertEqual({r["id"] for r in initial} - {r["id"] for r in cat}, {70, 92})

    def test_invasion_loader_and_two_ship_battles(self):
        loader = next(r for r in self.layers["Bay_01"]["layers"] if r["target"] == "Bay_01_boss")
        self.assertEqual(set(loader["fields"][0]),
                         {"UnlockedBaySubmersible", "completedMemory_seafarer", "defeatedBayTownAssault"})
        self.assertFalse(loader["questFilter"])
        self.assertTrue(any(r["obj"] == "Award Boss Journal Entry" and r["name"] == "Pirate Boss"
                            for r in self.refs["Bay_Treasure_Island"]))
        self.assertFalse(any(r["obj"] == "Award Boss Journal Entry" for r in self.refs["Bay_01_boss"]))
        self.assertIn("Bay Wayfinder Stone", {r[5] for r in self.items if r[0] == "Bay_Cave_11"})
        self.assertEqual({r["field"] for r in self.layers["Bay_Cave_11"]["flags"]}, {"defeatedKelpPirateCrew"})

    def test_both_gull_encounters_and_conditional_drop(self):
        for scene in ("Bay_Island_Pillars", "Bay_Island_Tavern"):
            self.assertTrue(any(r["obj"] == "Bay Gull Huge" and r["name"] == "Gull Boss" for r in self.refs[scene]))
        self.assertTrue(any(r["field"] == "defeatedBayGull" and r["script"] == "DeactivateIfPlayerdataFalse"
                            for r in self.layers["Bay_Island_Pillars"]["flags"]))
        self.assertTrue(any(r[0] == "Bay_Island_Pillars" and r[5] == "Giant Gull Remains" for r in self.items))
        self.assertTrue(any(r[0] == "Bay_02" and r[5] == "Bay Gull Egg" for r in self.items))

    def test_airship_switches_differ_from_wreck(self):
        reef = self.rooms["Bay_Island_Test"]["points"]
        self.assertTrue(any(x["name"] == "Chime Sequence" and x["parent"].endswith("/pre") for x in reef))
        self.assertTrue(any(x["name"] == "Inspect Region Battle Start" and x["parent"].endswith("/present")
                            for x in reef))
        self.assertTrue(any(x["field"] == "bayCrashedAirshipBattleCompleted" and x["script"].endswith("True")
                            for x in self.layers["Bay_Island_Test"]["flags"]))
        self.assertTrue(any(r[0] == "Bay_Island_Test" and r[5] == "Fort Cell Key" for r in self.items))
        self.assertEqual({g["name"] for g in T.GRAPH["Bay_Fort_03"] if g["target"] == "Bay_Fort_11"},
                         {"right5", "right4"})
        self.assertTrue({"Bay Fort Lock", "Boatbug Cell", "Hermit Crab Cell"} <=
                        {p["name"] for p in self.rooms["Bay_Fort_11"]["points"]})

    def test_minigame_requires_return_flag_and_has_own_key(self):
        self.assertTrue(any(r["name"] == "Bay Boatbug Game Pre" and r["field"] == "BoatbugReturned"
                            and r["script"] == "DeactivateIfPlayerdataFalse" for r in self.layers["Bay_01"]["flags"]))
        self.assertTrue(any(r["obj"] == "Catching Game Control" and r["name"] == "Flying Reelbug"
                            for r in self.refs["Bay_Open_Sea"]))
        self.assertFalse("Flying Reelbug" in T.FISH)

    def test_maggot_override_and_nuu_references(self):
        water = [r for r in self.refs["Bay_04"] if r["script"] == "MaggotRegion" and r["override"]["IsEnabled"]]
        self.assertEqual(Counter(x["override"]["Value"] for x in water), {0: 2, 1: 2})
        forced = {x["go"] for x in water if x["override"]["Value"]}
        self.assertEqual(forced, {p["sceneObjectId"] for p in T.RECORDS["Maggots"]["rooms"]["Bay_04"]})
        self.assertTrue(all(x["amount"] == {"Start": 15, "End": 25} for x in water))
        self.assertEqual({x["name"] for x in self.refs["Halfway_01"] if x["obj"] == "Nuu"},
                         {"Maggots", "Sand Centipede"})

    def test_court_and_watcher(self):
        self.assertTrue(any(x["field"] == "hitCrowCourtSwitch" for x in self.layers["Room_CrowCourt"]["flags"]))
        self.assertTrue(any(x["obj"] == "craw_court_summons_pin" for x in self.anchors["Belltown"]))
        self.assertTrue(any(r["name"] == "Crawfather" and r["parent"].endswith("Wave 6")
                            for r in self.refs["Room_CrowCourt_02"]))
        self.assertEqual(len(T.LINKS["Crawfather"]), 3)
        self.assertEqual(len(T.LINKS["Pirate Boss"]), 6)
        self.assertTrue(any(x["field"] == "defeatedGreyWarrior" for x in self.layers["Coral_39"]["flags"]))

    def test_deep_lure_is_not_the_shop_purchase(self):
        pickups = [r for r in self.items if r[0] == "Bay_Mansion_Interior_top" and r[5] == "Mansion Locket"]
        self.assertEqual(len(pickups), 2)
        self.assertEqual({(r[2], r[3]) for r in pickups}, {("410.44", "84.73")})
        self.assertTrue(all("fakecollectables" in r[6] for r in pickups))
        old = S.report(sample(), {"PurchasedBayMemoryLocket": True}, bag=bag())
        self.assertEqual(old["branches"]["angel"]["phase"], "checkSales")

    def test_all_summons_pins_and_same_room_benches(self):
        self.assertEqual(len(S.PINS), 10)
        self.assertEqual(sum(map(len, S.PINS.values())), 11)
        for scene, points in S.PINS.items():
            self.assertTrue(any(x["script"] == "RestBench" for x in self.rooms[scene]["points"]))
            self.assertEqual(any(x["initiallyActive"] for x in points), scene != "Dust_11")
            row = S.court(T.deficits(sample()), {"hitCrowCourtSwitch": True}, scene)
            self.assertEqual(row["scene"], scene)
            self.assertTrue(all(str(p["x"]) in row["hint"] for p in points))
        self.assertEqual(S.report(sample(25))["summonsPins"], {})
        for source, dest in (("Shellwood_02", "Shellwood_01b"), ("Bone_East_24", "Bone_East_27"),
                             ("Wisp_02", "Wisp_04"), ("Bay_04", "Shadow_23")):
            self.assertTrue(any(g["target"] == dest and g["status"] == "paired" for g in T.GRAPH[source]))

    def test_route_fish_coverage_and_independent_groups(self):
        raw = T.load(ROOT / "pool-groups.json")
        for early in (False, True):
            plan = S.key_route(early_moor=early)
            self.assertEqual([s["upper"] for s in plan][6:], [22, 26, 29, 36])
            self.assertEqual([x["lure"] for x in plan], [0] * 9 + [1])
            self.assertEqual(len(set(chain.from_iterable(s["new"] for s in plan))), 36)
            for step in plan:
                allowed = {T.FISH["Reelbug " + key]["id"] for key, req in raw[step["group"]].items()
                           if req["lure"] in (-1, step["lure"])}
                self.assertTrue(set(step["new"]) <= allowed)
        self.assertEqual(S.key_route()[-1]["new"], list(range(25, 32)))
        self.assertEqual(S.key_route()[-2]["new"], [37, 38, 39])

    def test_number_of_pools_lower_bound(self):
        self.assertEqual(S.check_pool_bound(), {"largest": 7, "disjointFour": 3,
                                                 "nineUpper": 34, "sixOrdinaryUpper": 21})
        pools = {frozenset(p["ids"]) - {12, 13, 14, 19, 20} for ps in T.POOLS.values() for p in ps}
        self.assertEqual(max(len(x) for x in pools), 7)
        self.assertTrue(all(len(x) <= 4 or x <= set(range(25, 32)) for x in pools))
        four = [p for p in pools if len(p) == 4 and not p <= set(range(25, 32))]
        self.assertTrue(all(len(set.union(*map(set, sub))) < 16 for sub in combinations(four, 4)))


class TestEvents(unittest.TestCase):
    def test_memory_does_not_clear_fort(self):
        p = dict(completedMemory_seafarer=True, bayFort08_battleCompleted=False, HeroCorpseMoneyPool=1,
                 defeatedBayTownAssault=False, UnlockedBaySubmersible=True, DiscoveredLocation_Mansion=True)
        d = S.report(sample(), p, scene="Bay_Fort_08")
        self.assertEqual([x["phase"] for x in d["priority"][:2]], ["recover", "fortBattle"])
        self.assertNotIn("HeroCorpseMoneyPool", d["evidence"])
        self.assertEqual(S.report(sample(), p, scene="Bay_01")["branches"]["captain"]["phase"], "harbor")
        p.update(bayFort08_battleCompleted=True, HeroCorpseMoneyPool=0)
        self.assertEqual(S.report(sample(), p, scene="Bay_Fort_08")["priority"][0]["phase"], "harbor")

    def test_captain_flags_do_not_grant_journal(self):
        keys = ("UnlockedBaySubmersible", "completedMemory_seafarer", "bayFort08_battleCompleted",
                "defeatedBayTownAssault", "DiscoveredLocation_DeepCave", "defeatedKelpPirateCrew",
                "collectedPirateLodestone", "DiscoveredLocation_Armada", "destroyedBayGalleonEngine",
                "upgradedSeafarerCrest")
        need = T.deficits(sample())
        for values in product((True, False), repeat=len(keys)):
            p = dict(zip(keys, values))
            result = S.captain(need, p, set(), "Bay_01")
            self.assertNotEqual(result["status"], "recorded")
            if result["phase"] == "harbor":
                self.assertTrue(values[0] and values[1] and not values[3])

    def test_captain_order_and_pickup(self):
        def phase(j, p, items=()):
            return S.report(j, p, bag=bag(*items))["branches"]["captain"]["phase"]
        self.assertEqual(phase(sample(), {}), "checkHarbor")
        self.assertEqual(phase(sample(), {"BayTownAssaultIsActive": True}), "assaultActive")
        self.assertEqual(phase(sample(), {"defeatedBayTownAssault": True}), "meego")
        self.assertEqual(phase(sample(), {"DiscoveredLocation_DeepCave": True}), "claw")
        self.assertEqual(phase(sample(), {"defeatedKelpPirateCrew": True}), "verifyClaw")
        self.assertEqual(phase(sample(86), {"defeatedKelpPirateCrew": True}), "pickStone")
        self.assertEqual(phase(sample(86), {}, ("Bay Wayfinder Stone",)), "giveStone")
        self.assertEqual(phase(sample(86), {"DiscoveredLocation_Armada": True}), "armada")
        self.assertEqual(phase(sample(86), {"DiscoveredLocation_Armada": True,
                                         "destroyedBayGalleonEngine": True}), "finalIsland")
        self.assertEqual(phase(sample(82, 86), {}), "afterBattle")
        self.assertEqual(phase(sample(82, 86), {"upgradedSeafarerCrest": True}), "captainRecorded")

    def test_incomplete_link_credit_is_reviewed(self):
        for captain, court in product((True, False), repeat=2):
            ids = ([82] if captain else []) + ([25] if court else [])
            rows = {r["boss"]: r for r in S.links(sample(*ids))}
            self.assertEqual(rows["Pirate Boss"]["status"], "review" if captain else "wait")
            self.assertEqual(rows["Crawfather"]["status"], "review" if court else "wait")
            self.assertFalse({"Crowman", "Crowman Dagger"} & rows["Crawfather"]["children"].keys())
        result = S.links(sample(22, 23, 24, 25, *range(76, 83)))
        self.assertTrue(all(row["status"] == "clear" for row in result))

    def test_gull_roof_and_final_are_separate(self):
        need = T.deficits(sample())
        self.assertEqual(S.bird(need, {}, {"Bay Gull Egg"})["phase"], "gullHunt")
        self.assertEqual(S.bird(need, {"bayHugeGullAttackingTavern": True}, set())["phase"], "gullRoof")
        self.assertEqual(S.bird(need, {"bayHugeGullChasedFromTavern": True}, set())["phase"], "gullReport")
        self.assertEqual(S.bird(need, {"DiscoveredLocation_Pillars": True}, set())["phase"], "pillars")
        self.assertEqual(S.bird(need, {}, {"Giant Gull Remains"})["phase"], "verifyGull")
        self.assertEqual(S.bird(T.deficits(sample(69)), {}, set())["status"], "recorded")

    def test_airship_key_rescue_and_minigame_do_not_overlap(self):
        q = T.deficits(sample(82))
        self.assertEqual(S.boatbug(q, {}, set(), None)["phase"], "wreck")
        self.assertEqual(S.boatbug(q, {"bayCrashedAirshipBattleCompleted": True}, set(), None)["phase"], "brigKey")
        self.assertEqual(S.boatbug(q, {}, {"Fort Cell Key"}, None)["phase"], "rescue")
        self.assertEqual(S.boatbug(q, {"collectedFortCellKey": True}, set(), None)["phase"], "rescue")
        self.assertEqual(S.boatbug(q, {"BoatbugReturned": True}, set(), None)["phase"], "skippers")
        self.assertEqual(S.boatbug(q, {}, set(), "Bay_Open_Sea")["phase"], "skippers")
        self.assertEqual(S.boatbug(T.deficits(sample(72)), {}, set(), None)["status"], "recorded")

    def test_species_sales_and_actual_bait(self):
        def case(p, fish_data=None, equipment=None):
            return S.report(sample(), p, bag=equipment or bag(), fish=fish_data)["branches"]["angel"]["phase"]
        self.assertEqual(case({}, equipment=bag(rod=False, equipped=False)), "rod")
        self.assertEqual(case({}, fish(range(1, 22), [22])), "deposit")
        self.assertEqual(case({}, fish(range(1, 23))), "lava")
        self.assertEqual(case({}, fish(range(1, 36), [36])), "deposit")
        self.assertEqual(case({}, fish(range(1, 37))), "claimKey")
        self.assertEqual(case({"BayMansionAttendantGaveKey": True}), "bedroom")
        self.assertEqual(case({"HasLocketLure": True}), "deepAccess")
        p = dict(HasLocketLure=True, DiscoveredLocation_DeepCave=True, LinecasterToolState=0)
        self.assertEqual(case(p, fish([])), "ordinaryDeep")
        self.assertEqual(case(p, fish([21, 22])), "blueBait")
        p.update(LinecasterToolState=2)
        self.assertEqual(case(p, equipment=bag(equipped=False)), "blueBait")
        self.assertEqual(case(p), "angelPool")
        self.assertEqual(case({"encounteredBlueAngel": True}), "angelRetry")
        self.assertEqual(case({"defeatedBlueAngel": True}), "verifyAngel")

    def test_journal_and_sales_do_not_prove_platform_unlock(self):
        j = {"all": 258, "complete": 258, "entries": []}
        d = S.report(j, {}, fish=fish(range(1, 61)))
        self.assertEqual(d["special"], [])
        self.assertEqual(d["routeToKey"], [])
        self.assertEqual(d["branches"]["nuu"]["phase"], "visitNuu")
        d = S.report(sample(), {"nuuMementoAwarded": True})
        self.assertEqual(d["branches"]["nuu"]["phase"], "checkPlatform")
        self.assertEqual(d["missing"], 94)

    def test_bad_inputs_and_no_false_flags(self):
        for bad in ({"BoatbugReturned": 1}, {"LinecasterToolState": True}, {"HeroCorpseMoneyPool": -1}):
            with self.assertRaises(ValueError):
                S.report(sample(), bad)
        for bad in ({}, {"items": [dict(name="Fort Cell Key", n=True)], "tools": []}):
            with self.assertRaises(ValueError):
                S.report(sample(), bag=bad)
        with self.assertRaises(ValueError):
            S.report(sample(), scene="Unlisted")
        with self.assertRaises(ValueError):
            S.report(sample(), fish={"count": 36, "fish": []})

    @unittest.skipUnless(all((PROOF / name).is_file() for name in
                             ("fort06-164-journal.json", "fort08-trial1-journal.json",
                              "fort08-trial2-journal.json", "fort08-trial2-progress.json")), "local history not included")
    def test_historical_trial(self):
        old = T.load(S.F.BASELINE)
        a = T.load(PROOF / "fort08-trial1-journal.json")
        b = T.load(PROOF / "fort08-trial2-journal.json")
        self.assertEqual(S.F.compare(old, a)["gain"], {"Pirate Hookshot": 1})
        self.assertEqual(S.F.compare(a, b)["gain"], {})
        d = S.report(b, T.load(PROOF / "fort08-trial2-progress.json"), scene="Bay_Fort_08")
        self.assertEqual((d["remaining"], d["complete"], d["counts"]["linked"]), (694, 164, [9, 133]))
        self.assertEqual(d["priority"][0]["phase"], "fortBattle")
        self.assertEqual(sum(x["remaining"] for x in d["special"] if x["group"] == "special"), 218)
        self.assertNotIn("肥胖格罗尔", str(d["bayCandidates"]))


if __name__ == "__main__":
    unittest.main()
