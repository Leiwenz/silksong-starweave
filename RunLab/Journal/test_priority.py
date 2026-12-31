"""Public catalogue fixtures only. No private logs, character data or controller."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import priority as Q

P, R, T = Q.P, Q.R, Q.T
FLAGS = (P.SUB_OK, P.CREST, P.ASSAULT, P.DEPTHS, P.CREW, P.TAKEN, P.ARMADA, P.ENGINE, P.SEEN, P.UPGRADE)


def journal(missing):
    entries = [dict(name=k, have=T.RECORDS[k]["want"] - n, want=T.RECORDS[k]["want"])
               for k, n in missing.items()]
    return dict(all=258, complete=258-len(entries), entries=entries)


def arrive(s, scene):
    s["room"].update(scene=scene, foes=[])
    s["state"]["scene"] = scene
    p = s["progress"]
    pools = []
    for row in R.POOLS.get(scene, []):
        x1, x2, y = row["bounds"][0]
        pools.append(dict(Scene=scene, Group=row["group"], Left=x1, Right=x2, Y=y,
                          Lava=row["water"] == "lava", Abundance=-1, Fallback=False,
                          Species=[R.NAMES[i] for i in row["ids"]]))
    if scene == R.CAVE and not p["defeatedBlueAngel"] and p["LinecasterToolState"] == 2:
        pools[0].update(Group=R.BOSS, Species=[])
    s["waters"] = dict(scene=scene, slot="f", lure=-1, pools=pools)


def snapshot(scene=P.SUB, *, last=P.UPGRADE, given=(), net=(), lure=0, angel=False, targets=None):
    given, net = set(given), Counter(net)
    p = {k: i <= FLAGS.index(last) for i, k in enumerate(FLAGS)}
    p.update(LinecasterToolState=lure, hasLavaLure=len(given) >= 22, HasLocketLure=len(given) >= 36,
             BayMansionAttendantGaveKey=len(given) >= 36, defeatedBlueAngel=angel, hasSuperJump=True,
             BayMansionAttendantGaveMemento=False, BayTownAssaultIsActive=False,
             bayFort08_battleCompleted=p[P.CREST], DiscoveredLocation_Mansion=True,
             DiscoveredLocation_Reef=True, DiscoveredLocation_Blue=True, DiscoveredLocation_Fort=True)
    missing = dict(targets or {})
    for name, field in ((P.DREAD, P.CREW), (P.CAPTAIN, P.UPGRADE), (Q.ANGEL, "defeatedBlueAngel")):
        if not p[field]:
            missing[name] = 1
    inventory = [dict(name=name, bag=net[i], given=i in given) for i, name in R.NAMES.items()]
    s = dict(state=dict(silk=8), room=dict(timer=120), progress=p, journal=journal(missing),
             fish=dict(count=len(given | set(net)), fish=inventory),
             bag=dict(items=[], tools=[dict(name="Linecaster", owned=True, equipped=True)]))
    arrive(s, scene)
    return s


def decide(s, **kwargs):
    old = deepcopy(s)
    d = Q.plan(s, **kwargs)
    assert s == old
    assert d == json.loads(json.dumps(d, allow_nan=False))
    assert not any(k in d for k in ("command", "keys", "input"))
    assert d["status"] in {"review", "guide", "complete"} and d["hint"] and d["verify"]
    assert d["hint"] in Q.describe(d)
    return d


def simulate(s, d):
    if d["scene"] != s["room"]["scene"]:
        arrive(s, d["scene"])
        return
    p, k = s["progress"], d["phase"]
    if k == "bench":
        s["bag"]["tools"][0]["equipped"] = True
        p["LinecasterToolState"] = d["lure"]
    elif k == "fish":
        assert d["observed"] and d["capacity"] > 0
        for i in d["targets"][:d["capacity"]]:
            row = next(x for x in s["fish"]["fish"] if x["name"] == R.NAMES[i])
            assert row["bag"] == 0 and not row["given"]
            row["bag"] = 1
            s["fish"]["count"] += 1
    elif k == "deposit":
        for row in s["fish"]["fish"]:
            if row["bag"]:
                row.update(given=True, bag=0)
    elif k == "boss":
        assert d["observed"]
        p["defeatedBlueAngel"] = True
        s["journal"] = journal({})
    else:
        flag = {"claim_lava": Q.LAVA, "claim_key": Q.KEY, "bedroom": Q.BLUE, "memento": Q.MEMENTO}[k]
        p[flag] = True
    arrive(s, s["room"]["scene"])


class TestFishing(unittest.TestCase):
    def phase(self, s, expected, **options):
        d = decide(s, **options)
        self.assertEqual(d["phase"], expected, d)
        return d

    def test_union_and_capacity(self):
        s = snapshot(given=[3], net=[3, 3, 4])
        d = self.phase(s, "fish")
        self.assertEqual(d["targets"], [7])
        self.assertEqual(d["fish"]["net"], 3)
        self.assertEqual(d["fish"]["pending"], [4])
        self.assertEqual((d["fish"]["known"], d["fish"]["given"]), (2, 1))
        self.assertEqual((d["fish"]["toCatch"], d["fish"]["toSell"]), (58, 59))
        self.assertEqual(self.phase(snapshot(net=[1] * 98), "fish")["capacity"], 1)
        self.phase(snapshot(net=[1] * 99), "deposit")

    def test_deposit_and_claim_each_milestone(self):
        for goal, flag, phase in ((22, Q.LAVA, "claim_lava"), (36, Q.KEY, "claim_key"), (60, Q.MEMENTO, "memento")):
            s = snapshot(given=range(1, goal), net=[goal])
            self.phase(s, "deposit")
            s = snapshot(given=range(1, goal+1))
            s["progress"][flag] = False
            if goal == 36:
                s["progress"][Q.BLUE] = False
            self.phase(s, phase)
        s = snapshot(given=range(1, 37))
        s["progress"][Q.BLUE] = False
        self.phase(s, "bedroom")

    def test_ten_pools_to_key(self):
        s = snapshot()
        captures = []
        for _ in range(60):
            d = decide(s)
            self.assertEqual(d["status"], "guide", d)
            if d["phase"] == "fish" and d["observed"]:
                captures.append(d["targets"])
            if d["phase"] == "claim_key":
                self.assertEqual(d["fish"]["given"], 36)
                break
            simulate(s, d)
        else:
            self.fail("never reached key")
        self.assertEqual(len(captures), 10)
        self.assertIn(list(range(25, 32)), captures)

    def test_local_fish_first_even_when_not_first_route_pool(self):
        s = snapshot("Bay_Cave_06", given=[15])
        d = self.phase(s, "fish")
        self.assertEqual(d["scene"], "Bay_Cave_06")
        self.assertEqual(d["targets"], [16, 17, 18])
        self.assertTrue(d["observed"])
        s["waters"]["pools"][0]["Abundance"] = 0
        self.assertNotEqual(self.phase(s, "fish")["scene"], "Bay_Cave_06")

    def test_current_known_or_filtered_species_are_skipped(self):
        s = snapshot("Bay_Mansion")
        w = s["waters"]["pools"][0]
        w["Species"] = [R.NAMES[4], R.NAMES[12]]
        self.assertEqual(self.phase(s, "fish")["targets"], [4])
        w["Species"] = [R.NAMES[12]]
        self.assertNotEqual(self.phase(s, "fish")["scene"], "Bay_Mansion")

    def test_lures_and_net_are_distinct_limits(self):
        s = snapshot("Bay_Mansion", net=[2]*98)
        d = self.phase(s, "fish")
        self.assertEqual(d["along"][0]["byLure"]["普通饵"], [3, 4, 7])
        self.assertEqual(d["along"][0]["byLure"]["蓝血饵"], [3, 4, 7, 12])
        self.assertNotIn(12, d["targets"])
        self.assertTrue(any("余位不足" in t for t in d["limits"]))
        self.assertTrue(any("未交售" in t for t in d["limits"]))

    def test_prefer_left_reef_and_alternative_when_blocked(self):
        s = snapshot("Bay_Island_Test")
        self.assertEqual(self.phase(s, "fish")["group"], "Bay Reef Left")
        d = self.phase(s, "fish", blocked=[("Bay_Island_Test", "Bay Reef Left")])
        self.assertNotEqual(d["group"], "Bay Reef Left")
        self.assertEqual(d["targets"], [8, 9, 10])

    def test_do_not_overrule_observed_empty_group(self):
        s = snapshot("Bay_Island_Test")
        for pool in s["waters"]["pools"]:
            pool["Abundance"] = 0
        d = self.phase(s, "fish")
        self.assertNotEqual(d["scene"], "Bay_Island_Test")
        self.assertEqual(d["along"][0]["fish"], [])

    def test_partial_deposit_uses_actual_inventory(self):
        s = snapshot(given=range(1, 20), net=[20, 20, 21, 22, 22, 22])
        d = self.phase(s, "deposit")
        self.assertEqual((d["fish"]["net"], d["fish"]["pending"], d["fish"]["toLava"]), (6, [20, 21, 22], 3))
        self.assertEqual((d["fish"]["toCatch"], d["fish"]["toSell"]), (38, 41))

    def test_avoid_local_pool_and_sensitive_stops(self):
        s = snapshot("Bay_Mansion")
        d = self.phase(s, "fish", blocked=["Bay_Mansion/Bay Mansion"])
        self.assertNotEqual(d["scene"], "Bay_Mansion")
        self.assertNotIn(self.phase(s, "fish", blocked=["Bay_Mansion"])["scene"],
                         {"Bay_Mansion", "Bay_Raft", "Bay_Open_Sea"})
        self.phase(snapshot(net=[3] * 99), "verify_access", blocked=[R.HALL])

    def test_shore_limits(self):
        s = snapshot("Bay_Mansion")
        s["state"]["silk"] = 0
        self.phase(s, "resupply")
        s["waters"]["slot"] = ""
        self.phase(s, "verify_slot")
        del s["waters"]
        self.phase(s, "verify_pool")

    def test_deep_pool_and_boss(self):
        s = snapshot(R.CAVE, given=range(23, 61), lure=0)
        d = self.phase(s, "fish")
        self.assertEqual(d["targets"], [21, 22])
        s = snapshot(R.CAVE, given=range(21, 61), lure=2)
        self.phase(s, "boss")
        s["waters"]["pools"] *= 2
        self.phase(s, "verify_boss")
        s["last"] = "boss-hooked"
        self.phase(s, "battle")

    def test_missing_harvest_and_inconsistent_rewards(self):
        s = snapshot()
        del s["fish"]
        self.assertIsNone(self.phase(s, "observe_fish")["fish"])
        for key in (Q.LAVA, Q.KEY, Q.BLUE, Q.MEMENTO):
            s = snapshot()
            s["progress"][key] = True
            self.phase(s, "observe")

    def test_all_single_species_gaps(self):
        for i in sorted(R.ALL):
            s = snapshot(given=R.ALL - {i}, lure=1 if i in R.LAVA else 2, angel=True)
            d = self.phase(s, "fish")
            self.assertEqual(d["targets"], [i])
            arrive(s, d["scene"])
            self.assertTrue(self.phase(s, "fish")["observed"])

    def test_random_progress_never_restarts(self):
        rng = random.Random(33502)
        for run in range(45):
            given = rng.sample(range(1, 61), rng.randrange(61))
            net = [rng.randrange(1, 61) for _ in range(rng.randrange(100))]
            lure = rng.choice([0] + ([1] if len(given) >= 22 else []) + ([2] if len(given) >= 36 else []))
            s = snapshot(given=given, net=net, lure=lure, angel=len(given) >= 36 and run % 2 == 0)
            for _ in range(105):
                d = decide(s)
                if d["phase"] == "visit_nuu":
                    self.assertEqual(d["fish"]["given"], 60)
                    break
                self.assertEqual(d["status"], "guide", (run, d))
                simulate(s, d)
            else:
                self.fail(f"cycle in case {run}")


class TestProgression(unittest.TestCase):
    def phase(self, s, expected, **kwargs):
        d = decide(s, **kwargs)
        self.assertEqual(d["phase"], expected, d)
        return d

    def test_fort_trial_and_missing_fish(self):
        s = snapshot(P.F8, last=P.CREST)
        s["progress"][P.BATTLE] = False
        del s["fish"]
        d = self.phase(s, "fort_battle")
        self.assertEqual(d["scene"], P.F8)
        self.assertIsNone(d["fish"])
        self.assertEqual(d["parallel"]["fishing"]["phase"], "observe_fish")
        s["progress"][P.BATTLE] = True
        self.assertEqual(self.phase(s, "assault")["destination"], P.TOWN)
        s["progress"]["HeroCorpseMoneyPool"] = 1
        self.phase(s, "recover")

    def test_harbor_not_final_or_fishing(self):
        s = snapshot(P.TOWN, last=P.CREST, net=[1]*99)
        s["progress"]["BayTownAssaultIsActive"] = True
        d = self.phase(s, "assault")
        self.assertFalse(d["bosses"]["captainRecorded"])
        self.assertEqual(d["scene"], P.TOWN)
        s["progress"][P.ASSAULT] = True
        self.assertEqual(decide(s)["status"], "review")
        s["progress"]["BayTownAssaultIsActive"] = False
        self.assertEqual(self.phase(s, "meego")["destination"], P.F12)

    def test_blocked_destination_not_just_next_exit(self):
        s = snapshot(P.SUB, last=P.ASSAULT)
        d = self.phase(s, "meego")
        self.assertEqual((d["scene"], d["destination"]), (P.F1, P.F12))
        self.phase(s, "verify_access", blocked=[P.F12])

    def test_rod_manor_and_rejoin(self):
        s = snapshot(P.F8, last=P.CREST)
        tool = s["bag"]["tools"][0]
        tool.update(owned=False, equipped=False)
        s["progress"]["DiscoveredLocation_Mansion"] = False
        self.assertEqual(self.phase(s, "unlock_manor")["scene"], P.F15)
        s["progress"]["DiscoveredLocation_Mansion"] = True
        arrive(s, R.HALL)
        self.phase(s, "tool")
        tool["owned"] = True
        self.assertEqual(self.phase(s, "bench")["scene"], R.TOP)
        tool["equipped"] = True
        self.assertEqual(self.phase(s, "rejoin")["scene"], "Bay_Mansion")
        s["room"]["gates"] = []
        self.assertEqual(decide(s)["status"], "review")

    def test_cave_group_before_stone_and_full_net(self):
        s = snapshot(P.C1, last=P.DEPTHS)
        self.assertEqual(self.phase(s, "fish")["targets"], [15, 16, 17, 18])
        s = snapshot(P.C6, last=P.DEPTHS, net=[1]*99)
        d = self.phase(s, "dreadclaw")
        self.assertEqual(d["destination"], P.C11)
        self.assertEqual(d["parallel"]["fishing"]["phase"], "deposit")
        self.assertEqual(d["fish"]["free"], 0)
        self.assertEqual(len(d["along"]), 3)

    def test_deep_battle_stone_delivery(self):
        self.phase(snapshot(P.C11, last=P.DEPTHS), "dreadclaw")
        s = snapshot(P.C11, last=P.CREW)
        self.phase(s, "pickup")
        s["bag"]["items"] = [dict(name="Bay Wayfinder Stone", n=1)]
        self.assertEqual(self.phase(s, "deliver")["destination"], P.F12)
        s = snapshot(P.F12, last=P.TAKEN)
        s["room"]["foes"] = [dict(name="Bay Pirate Hookshot", xy="47,54", hp=9, live=True)]
        self.phase(s, "defend_meego")
        s = snapshot(P.SUB, last=P.ARMADA)
        self.assertEqual(self.phase(s, "sail")["scene"], P.FLEET)

    def test_ship_checks_before_fishing_and_bind(self):
        s = snapshot(P.S2, last=P.ARMADA, net=[1]*99)
        self.assertIn("HasBayGalleonMap", self.phase(s, "check")["hint"])
        s["progress"][P.MAP] = True
        self.phase(s, "ship")
        self.phase(snapshot(P.S8, last=P.ENGINE), "escape")
        s = snapshot(P.ISLAND, last=P.SEEN)
        self.phase(s, "final")
        s["journal"] = journal({Q.ANGEL: 1})
        self.phase(s, "bind")
        s["progress"][P.UPGRADE] = True
        self.assertTrue(decide(s)["bosses"]["captainRecorded"])

    def test_committed_angel_before_captain(self):
        s = snapshot(R.CAVE, last=P.DEPTHS, given=range(1, 37), lure=2)
        self.phase(s, "boss")
        s["room"]["foes"] = [dict(name="Blue Angel", xy="35,17", hp=160, live=True)]
        self.phase(s, "battle")
        s["progress"]["defeatedBlueAngel"] = True
        s["journal"] = journal({P.CAPTAIN: 1, P.DREAD: 1})
        self.phase(s, "observe")

    def test_tentative_trigger_reentry(self):
        s = snapshot(P.SUB, given=range(1, 37), lure=2)
        s["progress"]["encounteredBlueAngel"] = True
        self.assertEqual(self.phase(s, "angel_retry")["scene"], R.CAVE)

    def test_hunts_along_route_visible_only(self):
        s = snapshot(P.C6, last=P.DEPTHS, targets={"Prawn Kelp": 3, "Jelly Giant": 4, "Jelly Tiny": 9,
                                                     "Pirate Hookshot": 17})
        s["room"]["foes"] = [dict(name="Bay Prawn Kelp", live=True, xy="54,49", hp=10),
                             dict(name="Bay Jelly Giant", live=True, xy="52,43", hp=80)]
        d = self.phase(s, "hunt_here")
        self.assertEqual(d["targets"], ["Prawn Kelp"])
        self.assertFalse(d["autoRefresh"])
        self.assertIn("Jelly Giant", d["along"][0]["special"])
        self.assertNotIn("Pirate Hookshot", d["along"][0]["deferred"])
        self.assertEqual(d["linked"][0]["children"]["Pirate Hookshot"], 17)
        self.assertEqual(d["along"][0]["ordinary"]["Jelly Tiny"]["live"], 0)
        self.phase(s, "fish", defer_hunts=True)
        s["room"]["foes"][0]["live"] = False
        self.phase(s, "fish")

    def test_fort_linked_foe_does_not_block_main_route(self):
        s = snapshot(P.F6, last=P.CREST, targets={"Pirate Hookshot": 29, "Pirate Hookfly": 14})
        s["room"]["foes"] = [dict(name="Bay Pirate Hookshot", live=True, xy="334,122", hp=80)]
        d = self.phase(s, "assault")
        self.assertEqual(d["along"][0]["deferred"], {"Pirate Hookshot": 29, "Pirate Hookfly": 14})
        self.assertEqual(d["along"][0]["liveCandidates"], [])

    def test_reef_puzzle_not_assumed(self):
        s = snapshot("Bay_Island_Test", targets={"Catcher Long": 5, "Catcher Fly": 3})
        s["room"]["foes"] = [dict(name="Bay Fisher Long (3)", live=True, xy="373,14", hp=64)]
        self.phase(s, "check_reef")
        s["switches"] = dict(scene="Bay_Island_Test", rows=[dict(name="Chime Sequence", done=True)])
        d = self.phase(s, "hunt_here")
        self.assertEqual(d["targets"], ["Catcher Long"])
        self.assertEqual(d["parallel"]["fishing"]["targets"], [8, 9, 10])

    def test_cleared_boss_with_remaining_links_requires_review(self):
        s = snapshot(given=R.ALL, angel=True, targets={"Pirate Huge": 1})
        s["progress"][Q.MEMENTO] = True
        d = self.phase(s, "verify_linked")
        self.assertEqual(d["journal"]["groups"]["review"], [1, 1])
        self.assertEqual(d["linked"][0]["status"], "review")

    def test_rescue_gull_and_bay_cleanup(self):
        s = snapshot(given=R.ALL, angel=True, targets={"Flying Reelbug": 20, "Gull Boss": 1})
        s["progress"].update(BayMansionAttendantGaveMemento=True, bayHugeGullChasedFromTavern=True)
        self.phase(s, "gullReport")
        s["journal"] = journal({"Flying Reelbug": 20})
        s["bag"]["items"] = [dict(name="Fort Cell Key", n=1)]
        self.phase(s, "rescue")
        s["progress"]["BoatbugReturned"] = True
        self.phase(s, "skippers")
        s["journal"] = journal({"Maggots": 23, "Catcher Long": 2, "Catcher Fly": 1})
        self.assertEqual(self.phase(s, "journal")["scene"], "Bay_Island_Test")

    def test_accounting_and_unknown_memento(self):
        s = snapshot(given=R.ALL, angel=True, targets={"Crawfather": 1, "Crowman Juror": 2})
        del s["progress"][Q.MEMENTO]
        self.phase(s, "verify_rewards")
        s["progress"][Q.MEMENTO] = True
        self.phase(s, "courtLever")
        s["journal"] = journal({})
        self.phase(s, "visit_nuu")
        s["progress"]["nuuMementoAwarded"] = True
        d = self.phase(s, "complete")
        self.assertEqual(d["status"], "complete")
        self.assertIn("平台", d["verify"])

    def test_invalid_snapshots_and_stale_water(self):
        for bad in (None, [], {}, {"progress": {}}):
            self.assertEqual(decide(bad)["status"], "review")
        for field in ("journal", "waters", "fish", "progress"):
            s = snapshot()
            s[field] = {}
            self.assertEqual(decide(s)["status"], "review")
        s = snapshot()
        s["waters"]["lure"] = 0
        self.phase(s, "observe")
        s["waters"]["lure"] = -1
        s["room"]["scene"] = "Other"
        self.phase(s, "observe")

    def test_conflicting_journal_never_completes(self):
        s = snapshot(given=R.ALL, angel=True)
        s["progress"].update(BayMansionAttendantGaveMemento=True, nuuMementoAwarded=True)
        for key in (P.CAPTAIN, P.DREAD, Q.ANGEL):
            s["journal"] = journal({key: 1})
            self.phase(s, "observe")
        s["journal"] = dict(all=258, complete=258, entries=[dict(name=Q.ANGEL, want=1, have=0)])
        self.phase(s, "observe")

    def test_journal_categories_from_synthetic_subset(self):
        targets = {"Gull Mid": 2, "Catcher Long": 5, "Catcher Fly": 3, "Pirate Hookshot": 29,
                   "Jelly Giant": 4, "Crowman Juror Tiny": 10, "Crawfather": 1}
        d = decide(snapshot(P.F8, last=P.CREST, targets=targets))
        self.assertEqual(d["journal"]["groups"]["linked"], [2, 39])
        self.assertEqual(d["journal"]["groups"]["ordinary"], [3, 10])
        self.assertEqual(d["journal"]["bayEntries"], 8)
        self.assertEqual(d["journal"]["bayDirectCounts"], 17)

    def test_timers_and_control_limits(self):
        s = snapshot()
        self.phase(s, "budget", deadline=120)
        self.phase(s, "budget", deadline=162.9)
        self.phase(s, "fish", deadline=163)
        for st in (dict(state="PAUSED/pause"), dict(remaining=1), dict(current="held"), dict(connected=False)):
            s = snapshot()
            s["state"].update(st)
            self.phase(s, "wait")


if __name__ == "__main__":
    unittest.main()
