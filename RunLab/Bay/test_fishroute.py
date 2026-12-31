"""Synthetic snapshots and local static tables only. No controller imports."""
from collections import Counter
from copy import deepcopy
import itertools
import json
import random
import unittest

import fishroute as f


def snapshot(scene=f.HALL, *, given=(), net=(), lure=0, **flags):
    given = set(given)
    flags = {"LinecasterToolState": lure, "hasLavaLure": len(given) >= 22,
             "HasLocketLure": len(given) >= 36, "BayMansionAttendantGaveKey": len(given) >= 36,
             "defeatedBlueAngel": False, "BayMansionAttendantGaveMemento": False,
             "hasSuperJump": True, "DiscoveredLocation_DeepCave": True, **flags}
    net = Counter(net)
    rows = [{"name": k, "given": i in given, "bag": net[i]} for i, k in f.NAMES.items()]
    s = {"state": {"silk": 7}, "room": {"timer": 100.0}, "progress": flags,
         "fish": {"fish": rows, "count": len(given | set(net))},
         "bag": {"tools": [{"name": "Linecaster", "owned": True, "equipped": True}]}}
    arrive(s, scene)
    return s


def arrive(s, scene):
    """Generate a consistent local view, including the conditional cave water."""
    s["room"]["scene"] = s["state"]["scene"] = scene
    pools = []
    for pool in f.POOLS.get(scene, ()):
        for a, b, y in pool["bounds"]:
            pools.append(dict(Scene=scene, Group=pool["group"], Left=a, Right=b, Y=y,
                              Lava=pool["water"] == "lava", Fallback=False, Abundance=-1,
                              Species=[f.NAMES[x] for x in pool["ids"]], Needed=[]))
    p = s["progress"]
    if scene == f.CAVE and p["LinecasterToolState"] == 2 and not p["defeatedBlueAngel"]:
        pools[0].update(Group=f.BOSS, Species=[])
    s["waters"] = dict(scene=scene, slot="f", lure=-1, pools=pools)


def step(s, **opts):
    original = deepcopy(s)
    result = f.plan(s, **opts)
    assert original == s
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    return result


def simulate(s, goal):
    """Advance a synthetic fixture only after the destination has been reached."""
    k = goal["kind"]
    p = s["progress"]
    tool = s["bag"]["tools"][0]
    if k == "tool":
        tool["owned"] = True
    elif k == "bench":
        tool["equipped"] = True
        p["LinecasterToolState"] = goal["lure"]
    elif k == "fish":
        for n in goal["targets"][:goal["counts"]["free"]]:
            row = next(x for x in s["fish"]["fish"] if x["name"] == f.NAMES[n])
            assert not row["bag"] and not row["given"]
            row["bag"] = 1
            s["fish"]["count"] += 1
    elif k == "deposit":
        for row in s["fish"]["fish"]:
            if row["bag"]:
                row.update(given=True, bag=0)
    elif k == "boss":
        assert goal["observed"] and "angler" not in goal
        p["defeatedBlueAngel"] = True
    else:
        flag = {"claim_lava": "hasLavaLure", "claim_key": "BayMansionAttendantGaveKey",
                "bedroom": "HasLocketLure", "memento": "BayMansionAttendantGaveMemento"}[k]
        p[flag] = True
    arrive(s, goal["scene"])


class Coverage(unittest.TestCase):
    def test_23_pools_22_rooms_are_lower_bounds(self):
        witness = {i for _, i in f.STOPS}
        self.assertEqual(len(witness), 23)
        self.assertEqual(len(f.POOLS), 152)
        self.assertEqual(sum(map(len, f.POOLS.values())), 248)
        for name, pools in f.POOLS.items():
            for pool in pools:
                self.assertLessEqual(len(witness.intersection(pool["ids"])), 1, name)
            room = set().union(*(set(p["ids"]) for p in pools))
            self.assertLessEqual(len(room & (witness - {58})), 1, name)
        fish = [r for r in f.reference_route() if r["kind"] == "fish"]
        self.assertEqual((len(fish), len({r["scene"] for r in fish})), (23, 22))

    def test_each_target_has_positive_weight_and_correct_lure(self):
        table = json.loads((f.ROOT / "fishing.json").read_text(encoding="utf-8-sig"))
        caught = []
        for row in f.reference_route():
            if row["kind"] != "fish":
                continue
            bait = row["lure"]
            pools = [w for w in f.POOLS[row["scene"]] if w["group"] == row["group"]]
            self.assertTrue(any(p["bounds"] == row["bounds"] and
                                (p["water"] == "lava") == (bait == 1) for p in pools))
            for n in row["targets"]:
                name = f.NAMES[n]
                self.assertGreater(table["groups"][row["group"]][name], 0)
                self.assertIn(table["roster"][name]["lure"], (-1, bait))
                self.assertTrue(any(n in p["ids"] for p in pools))
                caught.append(n)
            self.assertEqual(len(caught), row["cumulative"])
        self.assertEqual(sorted(caught), list(range(1, 61)))

    def test_itinerary_benches_and_cave_passages(self):
        atlas = f.ROOT.parent / "Atlas"
        rooms = json.loads((atlas / "rooms.json").read_text(encoding="utf-8-sig"))
        for scene, xy in f.BENCH.items():
            self.assertTrue(any([x["x"], x["y"]] == xy and x["kind"] == "bench"
                                for x in rooms[scene]["points"]), scene)
        passage = ("Bay_Cave_01 Bay_Cave_09 Bay_Cave_06 Bay_Cave_Sub Bay_Cave_04 "
                   "Bay_Cave_12 Bay_Cave_10 Bay_Cave_12 Bay_Cave_07 Bay_Cave_12 Bay_Cave_10").split()
        for a, b in zip(passage, passage[1:]):
            self.assertTrue(any(x["target"] == b for x in rooms[a]["gates"]), (a, b))
        benches = [x["lure"] for x in f.reference_route() if x["kind"] == "bench"]
        self.assertEqual(benches, [0, 2, 1])

    def test_static_itinerary_connectivity_with_unlocked_transit(self):
        atlas = f.ROOT.parent / "Atlas"
        graph = json.loads((atlas / "graph.json").read_text(encoding="utf-8-sig"))
        travel = json.loads((atlas / "travel.json").read_text(encoding="utf-8-sig"))
        adjacent = {scene: {e["target"] for e in links if e["startup"] and
                    e["status"] in ("paired", "directed")} for scene, links in graph.items()}
        # Only grant departures from the submarine itself. To board, a regular
        # transition must exist. The mainland legs are checked separately.
        adjacent[f.SUB].update(x["room"] for x in travel["sub"] if x["active"])
        for system in ("bellway", "tube"):
            stations = {x["room"] for x in travel[system] if x["active"]}
            for src in stations:
                adjacent[src].update(stations - {src})
        scenes = [row["scene"] for row in f.reference_route()]
        for start, end in zip(scenes, scenes[1:]):
            reached, queue = {start}, [start]
            for src in queue:
                if end in reached:
                    break
                queue.extend(adjacent[src] - reached)
                reached.update(adjacent[src])
            self.assertIn(end, reached, (start, end))

    def test_replay_one_specimen_at_a_time(self):
        s = snapshot()
        tool = s["bag"]["tools"][0]
        tool.update(owned=False, equipped=False)
        deposits = []
        for goal in f.reference_route():
            k = goal["kind"]
            r = step(s)
            self.assertEqual((k, goal["scene"]), (r["kind"], r["scene"]), r)
            arrive(s, r["scene"])
            r = step(s)
            self.assertEqual(k, r["kind"], r)
            if k == "fish":
                self.assertEqual(r["targets"], goal["targets"])
                for n in goal["targets"]:
                    r = step(s)
                    self.assertEqual(r["kind"], "fish")
                    self.assertTrue(r["observed"])
                    if r["scene"] == "Dock_05":
                        # The static certificate does not prove a cast. Advance
                        # only a synthetic ledger here, never issue a rod option.
                        self.assertTrue(r["requires_live_arc"])
                        self.assertNotIn("angler", r)
                        self.assertIn(n, r["targets"])
                    else:
                        self.assertIn(n, r["angler"]["targets"])
                    simulate(s, dict(r, targets=[n]))
                continue
            if k == "deposit":
                deposits.append(s["fish"]["count"])
            simulate(s, r)
        self.assertEqual(deposits, [41, 60])
        end = step(s)
        self.assertEqual(end["kind"], "done")
        self.assertEqual(end["counts"], dict(known=60, given=60, net=0, free=99))

    def test_each_possible_single_gap(self):
        for n in range(1, 61):
            s = snapshot(given=f.ALL - {n}, defeatedBlueAngel=True, lure=1 if n in f.LAVA else 2)
            with self.subTest(n=n):
                r = step(s)
                self.assertEqual((r["kind"], r.get("targets")), ("fish", [n]), r)
                arrive(s, r["scene"])
                local = step(s)
                if r["scene"] == "Dock_05":
                    self.assertTrue(local["requires_live_arc"])
                    self.assertNotIn("angler", local)
                else:
                    self.assertEqual(local["angler"]["targets"], [n])

    def test_250_partial_inventories_without_cycles(self):
        rng = random.Random(991)
        for run in range(250):
            given = set(rng.sample(range(1, 61), rng.randrange(61)))
            net = [rng.randrange(1, 61) for _ in range(rng.randrange(100))]
            scene = rng.choice(list(f.POOLS) + [f.SUB, f.HALL, f.TOP])
            lure = rng.choice([0] + ([1] if len(given) >= 22 else []) + ([2] if len(given) >= 36 else []))
            s = snapshot(scene, given=given, net=net, lure=lure,
                         defeatedBlueAngel=len(given) >= 36 and rng.randrange(2) == 1)
            for _ in range(100):
                r = f.plan(s)
                if r["kind"] == "done":
                    self.assertEqual(r["counts"]["given"], 60)
                    break
                self.assertIsNotNone(r["scene"], (run, r))
                if r["scene"] != s["state"]["scene"]:
                    arrive(s, r["scene"])
                else:
                    simulate(s, r)
            else:
                self.fail((run, "cycle", r))


class LedgerAndGates(unittest.TestCase):
    def test_overlap_and_duplicates(self):
        s = snapshot("Bay_Mansion", given={3}, net=[3, 3, 7])
        r = step(s)
        self.assertEqual(r["counts"], dict(known=2, given=1, net=3, free=96))
        self.assertEqual(r["targets"], [4])
        self.assertEqual(r["angler"]["targets"], [4])

    def test_full_net_and_last_space(self):
        self.assertEqual(step(snapshot("Bay_Mansion", net=[3]*99))["kind"], "deposit")
        s = snapshot("Bay_Mansion", net=[3]*98)
        self.assertEqual(step(s)["angler"]["max_casts"], 1)
        self.assertEqual(step(snapshot("Bay_Mansion", net=[3]*100))["kind"], "observe")

    def test_bag_and_reward_are_independent(self):
        r = step(snapshot(net=range(1, 37)))
        self.assertEqual(r["kind"], "deposit")
        self.assertEqual(r["counts"]["given"], 0)
        self.assertEqual(step(snapshot(given=range(1, 23), hasLavaLure=False))["kind"], "claim_lava")
        s = snapshot(given=range(1, 37), HasLocketLure=False, BayMansionAttendantGaveKey=False)
        self.assertEqual(step(s)["kind"], "claim_key")
        s["progress"]["BayMansionAttendantGaveKey"] = True
        self.assertEqual(step(s)["kind"], "bedroom")
        self.assertEqual(step(snapshot(net=f.ALL))["kind"], "deposit")
        self.assertEqual(step(snapshot(given=f.ALL))["kind"], "memento")
        self.assertEqual(step(snapshot(given=f.ALL, BayMansionAttendantGaveMemento=True))["kind"], "bench")

    def test_defer_early_lava_trip(self):
        s = snapshot("Bonegrave", net=range(1, 23))
        r = step(s)
        self.assertEqual((r["kind"], r["lure"], r["targets"]), ("fish", 0, [23, 24, 25]))

    def test_optional_high_pools(self):
        for n in (32, 48):
            s = snapshot(given=f.ALL-{n}, defeatedBlueAngel=True, hasSuperJump=False)
            r = step(s)
            self.assertEqual((r["kind"], r["targets"]), ("verify_access", [n]))
        s = snapshot("Peak_05e", hasSuperJump=False)
        self.assertEqual(step(s)["targets"], [46, 47])

    def test_late_lava_batch_can_include_25(self):
        s = snapshot("Dock_05", given=f.ALL-f.LAVA-{25}, defeatedBlueAngel=True, lure=1)
        self.assertEqual(step(s)["targets"], list(range(25, 32)))
        s = snapshot("Dock_05", given=f.ALL-{25}, defeatedBlueAngel=True, lure=1)
        # It is still legal to collect 25 here if all special lava fish are done.
        self.assertEqual(step(s)["targets"], [25])

    def test_manor_and_cave_gates(self):
        s = snapshot(DiscoveredLocation_Mansion=False)
        s["bag"]["tools"][0]["owned"] = False
        self.assertEqual(step(s)["kind"], "unlock_manor")
        s = snapshot(given=f.OUTER, DiscoveredLocation_DeepCave=False,
                     UnlockedBaySubmersible=False, BaySubmersibleDidFirstTravel=False, completedMemory_seafarer=False,
                     defeatedBayTownAssault=False)
        for field, k in (("UnlockedBaySubmersible", "unlock_sub"),
                         ("BaySubmersibleDidFirstTravel", "first_voyage"),
                         ("completedMemory_seafarer", "unlock_crest"),
                         ("defeatedBayTownAssault", "assault"),
                         ("DiscoveredLocation_DeepCave", "migo")):
            self.assertEqual(step(s)["kind"], k)
            s["progress"][field] = True
        self.assertEqual(step(s)["scene"], f.CAVE)
        self.assertEqual(step(snapshot("Bay_01", BayTownAssaultIsActive=True))["kind"], "assault")

    def test_deadline_never_credits_catches(self):
        s = snapshot("Bay_Mansion")
        self.assertEqual(step(s, deadline=143)["kind"], "fish")
        for end in (100, 142.9):
            r = step(s, deadline=end)
            self.assertEqual(r["kind"], "budget")
            self.assertNotIn("angler", r)
        del s["room"]["timer"]
        self.assertEqual(step(s, deadline=160)["kind"], "observe")
        self.assertEqual(step(s)["kind"], "fish")

    def test_bad_snapshots_never_advance(self):
        for change in (lambda s: s["fish"].update(count=1),
                       lambda s: s["fish"]["fish"].pop(),
                       lambda s: s["fish"]["fish"][0].update(given="False"),
                       lambda s: s["fish"]["fish"][0].update(bag=-1),
                       lambda s: s["fish"]["fish"][0].update(name=f.NAMES[2]),
                       lambda s: s["room"].update(scene="wrong"),
                       lambda s: s["waters"].update(scene="wrong"),
                       lambda s: s["waters"].update(lure=1),
                       lambda s: s["progress"].update(HasLocketLure=True),
                       lambda s: s["progress"].update(LinecasterToolState=2),
                       lambda s: s["progress"].pop("defeatedBlueAngel")):
            s = snapshot("Bay_Mansion")
            change(s)
            self.assertEqual(step(s)["kind"], "observe")


class Waters(unittest.TestCase):
    def test_early_blue_lure_does_not_skip_21_22(self):
        s = snapshot(f.CAVE, given=f.OUTER, lure=2)
        r = step(s)
        self.assertEqual((r["kind"], r["scene"], r["lure"]), ("bench", f.SEAT, 0))
        self.assertEqual(step(s, blocked=[f.SEAT])["scene"], "Bay_Cave_Sub")
        s["progress"]["LinecasterToolState"] = 0
        self.assertEqual(step(s)["kind"], "reenter")
        arrive(s, f.CAVE)
        self.assertEqual(step(s)["targets"], [21, 22])

    def test_boss_absent_hooked_and_beaten(self):
        s = snapshot(f.CAVE, given=f.ALL-{12, 13, 14}, lure=2)
        self.assertEqual(step(s)["kind"], "boss")
        s["waters"]["pools"] = []
        self.assertEqual(step(s)["kind"], "verify_boss")
        s["last"] = "boss-hooked"
        self.assertEqual(step(s)["kind"], "battle")
        s["progress"]["defeatedBlueAngel"] = True
        self.assertEqual(step(s)["scene"], "Bay_Island")
        s = snapshot(f.CAVE, given=f.ALL-{21}, lure=2, defeatedBlueAngel=True)
        self.assertEqual(step(s)["angler"]["targets"], [21])

    def test_local_pool_substitutions(self):
        s = snapshot("Bay_Cave_06", given=f.OUTER | f.DEEP, lure=2)
        self.assertEqual(step(s)["targets"], list(range(15, 21)))
        s = snapshot("Shellwood_02")
        self.assertEqual(step(s)["scene"], "Shellwood_02")
        s = snapshot("Under_19", given=f.ALL-f.LAVA, defeatedBlueAngel=True, lure=1)
        self.assertEqual(step(s)["targets"], [43, 44])
        s = snapshot("Bay_Island", given=f.OUTER, lure=2)
        self.assertEqual(step(s)["targets"], [12, 13, 14])

    def test_missing_white_lake_and_festival_layer(self):
        s = snapshot("Aqueduct_05", given=f.ALL-{58}, lure=2, defeatedBlueAngel=True)
        self.assertEqual(step(s)["group"], "White Lake")
        s["waters"]["pools"][-1]["Scene"] = "Aqueduct_05_festival"
        self.assertTrue(step(s)["observed"])
        s["waters"]["pools"].pop()
        self.assertEqual(step(s)["scene"], "Bay_05")
        self.assertEqual(step(s, blocked=["Bay_05"])["kind"], "verify_pool")

    def test_depleted_and_fallback_not_credited(self):
        s = snapshot("Sprintmaster_Cave", given=f.ALL-{32}, defeatedBlueAngel=True)
        for props in ({"Abundance": 0}, {"Abundance": -1, "Fallback": True}):
            s["waters"]["pools"][0].update(props)
            r = step(s)
            self.assertEqual((r["kind"], r["counts"]["known"]), ("verify_pool", 59))
            self.assertNotIn("angler", r)

    def test_tool_and_silk_before_cast(self):
        s = snapshot("Bay_Mansion")
        s["waters"]["slot"] = "none"
        self.assertEqual(step(s)["kind"], "verify_slot")
        s["waters"]["slot"] = "uf"
        s["state"]["state"] = "PLAYING hp7/9 silk0 geo100"
        self.assertEqual(step(s)["kind"], "resupply")
        s["state"]["state"] = "PLAYING hp7/9 silk1 geo100"
        self.assertIn("angler", step(s))
        del s["waters"]
        self.assertNotIn("angler", step(s))


class KeyRoute(unittest.TestCase):
    def test_ten_pool_bound_and_ledger(self):
        # Independent count over catalogue rows, without trusting a room name.
        table = json.loads((f.ROOT / "fishing.json").read_text(encoding="utf-8-sig"))
        groups = {frozenset(p["ids"]) - f.BLUE for pools in f.POOLS.values() for p in pools}
        maximal = [g for g in groups if not any(g < q for q in groups)]
        self.assertEqual([sorted(g) for g in maximal if len(g)>4], [list(range(25,32))])
        four = [g for g in maximal if len(g)==4]
        disjoint = max(n for n in range(len(four)+1)
                       if any(len(set().union(*sets)) == 4*n for sets in itertools.combinations(four,n)))
        self.assertEqual(disjoint, 3)
        self.assertEqual(7 + 4*disjoint + 3*(9-1-disjoint), 34)
        ordinary = [p for ps in f.POOLS.values() for p in ps if p["water"] != "lava"]
        ordinary4 = {frozenset(p["ids"])-f.BLUE for p in ordinary if len(set(p["ids"])-f.BLUE)==4}
        self.assertFalse(any(len(set().union(*sets))==16 for sets in itertools.combinations(ordinary4,4)))
        self.assertEqual(4*3+3*3, 21)
        for variant, size in (("journal",10), ("ten",10), ("compact",12)):
            for early in (False,True):
                rows = f.key_route(variant, early_moor=early)
                self.assertEqual((len(rows), rows[6]["cumulative"], rows[-1]["cumulative"]), (size,22,36))
                self.assertTrue(all(not row["lure"] for row in rows[:7]))
                if early:
                    self.assertEqual(rows[7]["scene"], "Bay_Cave_01")
                seen = set()
                for row in rows:
                    self.assertEqual(set(row["targets"]),set(row["pool_ids"])-seen)
                    for n in row["pool_ids"]:
                        name = f.NAMES[n]
                        self.assertGreater(table["groups"][row["group"]][name], 0)
                        self.assertIn(table["roster"][name]["lure"], (-1,row["lure"]))
                    seen.update(row["targets"])
                self.assertFalse(seen & f.BLUE)
        journal = f.key_route("journal")
        self.assertEqual([r["cumulative"] for r in journal], [3,5,8,11,15,19,22,26,29,36])
        self.assertEqual(journal[8]["targets"], [37,38,39])
        self.assertEqual(journal[9]["targets"], list(range(25,32)))
        self.assertEqual(f.key_route("journal",early_moor=True)[4]["scene"], "Greymoor_16")

    def test_two_verified_deposits_and_lure_change(self):
        for variant in f.KEY_FINISH:
            s = snapshot(f.TOP)
            opts = dict(goal="key",variant=variant)
            rows = f.key_route(variant)
            deposits = []
            for row in rows:
                if row["index"] == 8:
                    self.assertEqual(step(s, **opts)["kind"], "deposit")
                    self.assertEqual(step(s, **opts)["counts"]["given"], 0)
                    deposits.append(s["fish"]["count"])
                    simulate(s, dict(kind="deposit", scene=f.HALL))
                    self.assertEqual(step(s, **opts)["kind"], "claim_lava")
                    simulate(s, dict(kind="claim_lava",scene=f.HALL))
                next_item = step(s, **opts)
                if next_item["kind"] == "bench":
                    self.assertEqual((next_item["scene"], next_item["lure"]), ("Bellway_03",1))
                    simulate(s, next_item)
                    next_item = step(s,**opts)
                self.assertEqual((next_item["scene"],next_item["targets"]), (row["scene"],row["targets"]))
                arrive(s, row["scene"])
                obj = step(s, **opts)
                self.assertEqual((obj["kind"],obj["lure"],obj["observed"]),("fish",row["lure"],True))
                simulate(s,obj)
            self.assertEqual(step(s,**opts)["kind"], "deposit")
            deposits.append(s["fish"]["count"])
            self.assertEqual(deposits, [22,36])
            simulate(s, dict(kind="deposit",scene=f.HALL))
            self.assertEqual(step(s,**opts)["kind"], "claim_key")
            simulate(s, dict(kind="claim_key",scene=f.HALL))
            self.assertEqual(step(s,**opts)["kind"], "key_ready")

    def test_no_catch_credit_from_a_lure(self):
        s = snapshot(f.TOP, net=range(1,23), hasLavaLure=True, LinecasterToolState=1)
        self.assertEqual(step(s, goal="key")["kind"], "observe")
        s = snapshot(f.TOP, given=range(1,23), hasLavaLure=False)
        self.assertEqual(step(s, goal="key")["kind"], "claim_lava")

    def test_full_ledger_can_finish_without_the_unreachable_lava_box(self):
        for blocked in (["Dock_05"], [("Dock_05","Lava")]):
            s = snapshot(f.SUB, given=f.ALL-set(range(25,32)), defeatedBlueAngel=True, lure=1)
            for scene, targets in (("Bone_East_07",[25,28,30,31]),("Bone_East_01",[26,27]),("Room_Forge",[29])):
                goal = step(s, blocked=blocked)
                self.assertEqual((goal["scene"],goal["targets"]), (scene,targets))
                arrive(s, scene)
                self.assertEqual(step(s, blocked=blocked)["angler"]["targets"], targets)
                simulate(s,goal)
            self.assertEqual(step(s,blocked=blocked)["kind"], "deposit")


if __name__ == "__main__":
    unittest.main()
