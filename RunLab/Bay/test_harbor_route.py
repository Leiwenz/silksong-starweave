"""Replay only. Synthetic state, local Atlas geometry and catalogue metadata."""
from copy import deepcopy
import json
import re
import unittest

import harbor_route as h


def rect(name, l, b, r, t, layer="Terrain"):
    return dict(name=name, layer=layer, bounds=[l, b, r, t], paths=None,
                trigger=layer != "Terrain", oneway=False, hazard=layer == "Hazard")


def fixture(station="Bay_Mansion", scene=None, frame=1, at=None, side="<", given=(), bag=()):
    chain, _, bank, _ = h._station(station)
    scene = scene or chain[-1]
    port = chain[0]
    gates = []
    rows = []
    for g in h.ROOMS[scene]["gates"]:
        if not g["active"] or g["door"]:
            continue
        to, entry = (port, "bot_sub") if scene == h.SUB else (g["target"], g["entry"])
        gates.append(dict(name=g["name"], xy=f"{g['x']},{g['y']}", to=to, gate=entry,
                          door=False, closed=False))
        if g.get("box"):
            rows.append(rect(g["name"], *g["box"], layer="Transition Gates"))
    if scene == h.SUB:
        at = at or (22., 8.413)
        rows.append(rect("terrain collider (1)", 13.76, 5.86, 28.16, 6.86))
    elif scene == port:
        front, rear, (x, y) = h._dock(port)
        at = at or front
        z = rear[1] - h.FOOT
        rows.extend([rect("terrain collider back", x-5.5, z-.6, x-1.30, z),
                     rect("hatch collider", x-1.36, z-.6, x+3.27, z),
                     rect("terrain collider front", x+1.33, z-.6, x+6.16, z),
                     rect("terrain collider", front[0]-1.35, z-.6, front[0]+1.35, front[1]-h.FOOT)])
    if station in h.BANK and scene == chain[-1]:
        x, y = bank
        rows.append(rect("shore", x-4.1, y-h.FOOT-.75, x+4.1, y-h.FOOT))
        at = at or bank
    x, y = at
    xy = f"{x},{y}"
    known = set(given) | set(bag)
    fish = [dict(name=k, given=n in given, bag=list(bag).count(n)) for n, k in h.fish.NAMES.items()]
    pools = []
    for p in h.fish.POOLS.get(scene, ()):
        for a, b, level in p["bounds"]:
            pools.append(dict(Scene=scene, Group=p["group"], Left=a, Right=b, Y=level,
                              Lava=False, Fallback=False, Abundance=-1,
                              Species=[h.fish.NAMES[i] for i in p["ids"]],
                              Needed=[h.fish.NAMES[i] for i in p["ids"] if i not in known]))
    return dict(state=dict(scene=scene, xy=xy, velocity="0,0", connected=True, current="", key="",
                           remaining=0, flags="G", frame=frame, id="case", autoPaused=False,
                           state=f"{scene} PLAYING {xy} hp10/10 silk8 geo0 Hunter_v3 ok g{side} "),
                room=dict(scene=scene, movement="native", player=dict(mode="Off", hasDoubleJump=True,
                          hasDash=True, hasWalljump=True), foes=[], gates=gates),
                near=dict(scene=scene, here=xy, prompt=False, samples=[]), map=dict(room=scene, rows=rows),
                progress=dict(UnlockedBaySubmersible=True, HeroCorpseMoneyPool=0,
                              LinecasterToolState=0, hasLavaLure=False, HasLocketLure=False,
                              hasSuperJump=False, BayTownAssaultIsActive=False),
                bag={"tools": [dict(name="Linecaster", equipped=True, owned=True)]},
                fish=dict(fish=fish, count=len(known)), waters=dict(scene=scene, lure=-1, slot="f", pools=pools),
                last="")


def step(s, m):
    before = deepcopy(s)
    cmd = h.plan(s, m)
    assert before == s
    assert json.loads(json.dumps(m, allow_nan=False)) == m
    if cmd != "DONE" and not cmd.startswith("STOP"):
        assert cmd.startswith("here=" + s["state"]["scene"] + " check="), cmd
        duration = 0
        for word in cmd.split()[1:]:
            if word.startswith("check="):
                continue
            assert re.fullmatch(r"\d+:(?:[lrudjcs]+|[-]|[~%][-.,\drc]+|[?][a-z,]+)(?::[\w=<>. -]+)?", word), cmd
            duration += int(word.split(":")[0])
        assert 0 < duration <= 45000, cmd
    return cmd


class InventoryAndTerrain(unittest.TestCase):
    def test_first_seven_key_stations_match_harbor_memory(self):
        bag = []
        for row in h.fish.key_route("journal")[:7]:
            s = fixture(row["station"], at=h._station(row["station"])[2], bag=bag)
            s["progress"].update(defeatedBlueAngel=False, BayMansionAttendantGaveKey=False,
                                 DiscoveredLocation_DeepCave=True)
            entry = h.key_handoff(s, variant="journal")
            self.assertEqual(entry["kind"], "fish")
            self.assertEqual(entry["memory"]["station"], row["station"])
            self.assertEqual(entry["memory"]["targets"], row["targets"])
            self.assertEqual(entry["port"], h._station(row["station"])[0][0])
            self.assertEqual(entry["memory"]["goal"], "trip")
            self.assertEqual(entry["memory"]["until"], 22)
            bag.extend(row["targets"])
        self.assertEqual(len(set(bag)), 22)
        s = fixture("Bay_05", bag=bag)
        s["progress"].update(defeatedBlueAngel=False, BayMansionAttendantGaveKey=False)
        handoff = h.key_handoff(s)
        self.assertEqual(handoff["kind"], "deposit")
        self.assertNotIn("memory", handoff)

    def test_accidental_catches_do_not_force_a_whole_station(self):
        bag = list(range(8,29))
        s = fixture(scene=h.SUB,bag=bag)
        s["progress"].update(defeatedBlueAngel=False, BayMansionAttendantGaveKey=False)
        memory = h.key_handoff(s)["memory"]
        self.assertEqual(memory["targets"], [3,4,7])
        s = fixture(scene=h.SUB,bag=bag+[3])
        self.assertEqual(step(s,memory), "DONE")
        s = fixture(scene=h.SUB,given=bag+[3])
        s["progress"].update(defeatedBlueAngel=False, BayMansionAttendantGaveKey=False, hasLavaLure=True)
        memory = h.key_handoff(s)["memory"]
        self.assertEqual((memory["targets"], memory["until"]), ([4,7],36))
        self.assertIn("in=Bay_Mansion",step(s,memory))

    def test_complete_upper_bounds(self):
        info = h.itinerary()
        self.assertEqual(info["ceilings"], dict(sea=11, decks=14, ports=15, without_deep=23, bay=25))
        self.assertEqual(h.coverage_bounds(), [4, 8, 11, 14, 17, 20, 22])
        self.assertEqual(info["projected"], 22)
        self.assertEqual([r["total"] for r in info["stops"]], [3, 5, 8, 11, 15, 19, 22])
        left = h.itinerary(right_pool=False)
        self.assertEqual((left["stops"][-1]["station"], left["projected"]), ("Bay_06", 22))
        for deep, maximum in ((False, 23), (True, 25)):
            info = h.itinerary(goal=36, deep=deep)
            self.assertEqual(info["projected"], maximum)
            self.assertEqual(info["shortfall"], 36-maximum)
            self.assertEqual(info["bay_shortfall"], 11)
            self.assertTrue(all(s["scene"].startswith("Bay_") for s in info["stops"]))
            ids = [n for s in info["stops"] for n in s["targets"]]
            self.assertEqual(len(set(ids)), maximum)
            self.assertFalse(set(ids) & (h.fish.LAVA | h.fish.BLUE))

    def test_skip_existing_and_never_duplicate(self):
        info = h.itinerary([3, 4, 7, 23, 24, 25])
        self.assertEqual(info["stops"][0]["station"], "Bay_Island_Twins")
        self.assertEqual(info["stops"][0]["targets"], [1, 2])
        self.assertFalse(h.itinerary(range(1, 23))["stops"])

    @unittest.skipUnless((h.ATLAS/"terrain"/"Bay_Mansion.json").exists(), "local terrain required")
    def test_anchors_match_actual_atlas_and_static_cast(self):
        for port in h.DECK:
            with self.subTest(port=port):
                a, b, hatch = h._dock(port)
                terrain = json.loads((h.ATLAS/"terrain"/(port+".json")).read_text(encoding="utf-8-sig"))
                for x, y in (a, b):
                    self.assertTrue(any(r["active"] and r["shape"] == "box" and r["bounds"][0] < x < r["bounds"][2]
                                        and abs(r["bounds"][3]+h.FOOT-y) < .003 for r in terrain["obstacles"]))
                self.assertTrue(any(r["name"] == "Hazard Respawn Marker" and abs(r["x"]-b[0]) < .01
                                    for r in terrain["markers"]))
                world = h.Field.atlas(port)
                for pos in (a, b):
                    support = world.snap(*pos, .03, .12)
                    if port == h.KELP:
                        self.assertIsNone(support)
                        continue
                    self.assertIsNotNone(support)
                    bounds = [box for p in h.fish.POOLS[port] if p["group"] == h.DECK[port] for box in p["bounds"]]
                    self.assertTrue(h._casts(world, pos, -1, bounds))

    def test_all_direct_harbors_with_fresh_ground(self):
        for station in h.DECK:
            with self.subTest(station=station):
                m = dict(station=station)
                r = step(fixture(station), m)
                self.assertEqual(r, "DONE", r)
                self.assertTrue(m["harbor"]["bank"]["casts"])
                self.assertEqual(m["harbor"]["bank"]["side"], -1)

    def test_all_local_bank_stances(self):
        for station, (_, group, pos, side) in h.BANK.items():
            with self.subTest(station=station):
                m = dict(station=station)
                r = step(fixture(station, at=pos, side=">" if side == 1 else "<"), m)
                self.assertEqual(r, "DONE", r)
                self.assertEqual(m["harbor"]["bank"]["group"], group)


class Segments(unittest.TestCase):
    def test_deck_trip_with_feedback_and_real_angler(self):
        for station in h.PRIMARY:
            with self.subTest(station=station):
                m = dict(station=station, goal="trip")
                self.assertIn("~22", step(fixture(station, scene=h.SUB, at=(24., 8.413)), m))
                self.assertIn(":in="+station, step(fixture(station, scene=h.SUB, frame=2), m))
                self.assertIn(":l ", step(fixture(station, frame=3, side=">"), m))
                self.assertIn("?auto,mid", step(fixture(station, frame=4), m))
                ids = sorted(h._ids(station, h.DECK[station]))
                for count, n in enumerate(ids, 1):
                    s = fixture(station, frame=4+count, bag=ids[:count])
                    s["last"] = f"pickup-event {h.fish.NAMES[n]} 0.00,0.00"
                    decision = step(s, m)
                    self.assertIn("?auto,mid" if count != len(ids) else ":scene", decision)
                self.assertEqual(m["harbor"]["catches"], ids)
                _, rear, hatch = h._dock(station)
                above = fixture(station, frame=8, at=(hatch[0], rear[1]), bag=ids)
                self.assertIn("65:d ", step(above, m))
                self.assertEqual(step(fixture(station, scene=h.SUB, frame=9, bag=ids), m), "DONE")

    def test_entering_open_hatch_does_not_issue_another_key(self):
        m = dict(station="Bay_Mansion", goal="return")
        self.assertIn(":scene", step(fixture(), m))
        self.assertEqual(step(fixture(scene=h.SUB, frame=2), m), "DONE")

    def test_ambiguous_hatch_stops(self):
        _, rear, hatch = h._dock("Bay_Mansion")
        for check in ("closed", "prompt", "other"):
            s = fixture(at=(hatch[0], rear[1]))
            if check == "closed":
                next(t for t in s["room"]["gates"] if t["name"] == "bot_sub")["closed"] = True
            elif check == "prompt":
                s["near"]["prompt"] = True
            else:
                next(t for t in s["map"]["rows"] if t["name"] == "hatch collider")["name"] = "ground"
            self.assertTrue(step(s, dict(station="Bay_Mansion", goal="return")).startswith("STOP"))

    def test_no_repeated_cast_when_pickup_failed(self):
        m = dict(station="Bay_Mansion", goal="trip")
        self.assertIn("?auto", step(fixture(), m))
        s = fixture(frame=2)
        s["last"] = "depleted 0,0"
        self.assertTrue(step(s, m).startswith("STOP"))
        self.assertEqual(m["harbor"]["casts"], 1)
        self.assertTrue(step(fixture(frame=3), m).startswith("STOP"))

    def test_return_only_after_matching_net_delta(self):
        m = dict(station="Bay_Mansion", goal="trip", targets=[4])
        self.assertIn("?auto", step(fixture(), m))
        s = fixture(frame=2, bag=[4])
        s["last"] = "pickup-event Reelbug Prawn Baby 0,0"
        self.assertIn("不一致", step(s, m))
        self.assertNotIn("catches", m["harbor"])

    def test_duplicate_spends_a_cast_and_stops_at_cap(self):
        m = dict(station="Bay_Mansion", goal="trip", targets=[4], max_casts=1)
        self.assertIn("?auto", step(fixture(given=[3]), m))
        s = fixture(frame=2, given=[3], bag=[3])
        s["last"] = "pickup-event Reelbug Prawn Baby 0.00,0.00"
        self.assertIn("上限", step(s, m))
        self.assertEqual(m["harbor"]["missing"], [4])

    def test_station_can_start_at_town_front_then_reach_other_bank(self):
        station = h.TOWN + ".right"
        m = dict(station=station)
        first = step(fixture(station), m)
        self.assertIn("rj", first)
        self.assertNotIn("?auto", first)
        bank = h.BANK[station][2]
        self.assertEqual(step(fixture(station, frame=2, at=bank, side=">"), m), "DONE")
        self.assertEqual(m["harbor"]["bank"]["targets"], [2, 3, 5])
        back = step(fixture(station, at=bank), dict(station=station, goal="return"))
        self.assertIn("here=Bay_01", back)

    def test_gate_checks_and_crossing_confirmation(self):
        station = "Bay_04"
        s = fixture(station, h.TOWN, at=(23.5, 34.553))
        s["map"]["rows"].append(rect("west", 22.5, 31., 82.9, 33.))
        m = dict(station=station)
        self.assertIn(":in=Bay_03", step(s, m))
        s["state"]["frame"] += 1
        self.assertIn("未完成预期换房", step(s, m))
        next(g for g in s["room"]["gates"] if g["name"] == "left1")["closed"] = True
        self.assertIn("未开放", step(s, dict(station=station)))

    def test_high_exit_requires_measured_perch(self):
        s = fixture("Bay_05", "Bay_02", at=(181., 159.55))
        s["map"]["rows"].append(rect("measured", 176., 157., 183., 158.))
        self.assertIn("起跳平台", step(s, dict(station="Bay_05")))
        s = fixture("Bay_05", "Bay_02", at=(203.5, 178.553))
        s["map"]["rows"].append(rect("measured", 201., 176., 206., 177.))
        self.assertIn("430:j:scene", step(s, dict(station="Bay_05")))
        s["room"]["player"]["hasDoubleJump"] = False
        self.assertIn("二段跳", step(s, dict(station="Bay_05")))

    def test_bay02_breakable_wall_requires_new_evidence(self):
        s = fixture("Bay_06", "Bay_02", at=h.BREAK_WALL)
        s["map"]["rows"].extend([rect("walkway", 0., 78., 11., 80.),
                                 rect("Breakable Wall", 1.411, 80.06, 6.13, 85.715)])
        self.assertIn("挡墙", step(s, dict(station="Bay_06")))
        s["map"]["rows"].pop()
        self.assertIn("here=Bay_02", step(s, dict(station="Bay_06")))

    def test_staging_terminal_before_unlinked_water(self):
        s = fixture("Bay_04", "Bay_04", at=(208., 9.553))
        s["map"]["rows"].append(rect("east bank", 181., 6., 210., 8.))
        m = dict(station="Bay_04")
        self.assertIn("here=Bay_04", step(s, m))
        self.assertEqual(m["harbor"]["phase"], "抵达长水道东岸")
        s = fixture("Bay_04", "Bay_04", at=h.WEST_LEDGE, frame=2)
        s["map"]["rows"].append(rect("east bank", 181., 6., 210., 8.))
        self.assertIn("干地路线未连通", step(s, m))

    def test_no_route_over_submerged_floor(self):
        station = h.KELP + ".right"
        s = fixture(station)
        s["map"]["rows"].append(rect("below sea level", 22, 16, 82, 18))
        self.assertIn("干地路线未连通", step(s, dict(station=station)))

    def test_cave_new_map_must_confirm_clearance_and_island(self):
        station = h.KELP + ".right"
        s = fixture(station)
        s["map"]["rows"].extend([rect("edge", 32.26, 27., 42., 30.), rect("rise", 42., 27., 63., 32.),
                                 rect("upper", 63., 27., 83., 30.)])
        cmd = step(s, dict(station=station))
        self.assertIn("rj", cmd)
        # A plain wall here is climbable. This barrier cannot be wall-jumped.
        s["map"]["rows"].append(rect("blocked corridor", 25., 27., 30., 60., layer="Hazard"))
        self.assertTrue(step(s, dict(station=station)).startswith("STOP"))

    def test_rear_deck_stays_on_same_side_of_hatch(self):
        for port in h.PRIMARY:
            _, rear, _ = h._dock(port)
            m = dict(station=port)
            self.assertEqual(step(fixture(port, at=rear), m), "DONE")
            self.assertEqual(m["harbor"]["bank"]["xy"], list(rear))

    def test_cannot_exit_from_wrong_port(self):
        s = fixture(scene=h.SUB)
        s["room"]["gates"][0]["to"] = "Bay_Island_Twins"
        self.assertIn("停靠房间", step(s, dict(station="Bay_Mansion")))

    def test_bad_and_stale_observations(self):
        for change in (lambda s: s["state"].update(remaining=1),
                       lambda s: s["state"].update(connected=False),
                       lambda s: s["state"].update(key="j"),
                       lambda s: s["state"].update(flags="S"),
                       lambda s: s["state"].update(velocity="3,0"),
                       lambda s: s["state"].update(state="Bay_Mansion PAUSED/pause hp10/10 silk8 ok g<"),
                       lambda s: s["room"]["player"].update(mode="Steel"),
                       lambda s: s["room"].update(foes=[dict(hp=8, live=True, xy="309,10")]),
                       lambda s: s["progress"].update(LinecasterToolState=2),
                       lambda s: s["progress"].update(HeroCorpseMoneyPool=1),
                       lambda s: s["map"].update(rows=[]),
                       lambda s: s["waters"].update(scene="Bay_01"),
                       lambda s: s["waters"]["pools"][0].update(Needed=[]),
                       lambda s: s["waters"]["pools"][0].update(Abundance=0),
                       lambda s: s["waters"]["pools"][0].update(Fallback=True),
                       lambda s: s["near"].update(here="4,0"),
                       lambda s: s["near"].update(samples=[dict(xy="308,9", size="1,1", risk=1, name="spikes")]),
                       lambda s: s["near"].update(prompt=True),
                       lambda s: s["fish"].update(count=58),
                       lambda s: s["bag"]["tools"][0].update(equipped=False)):
            s = fixture()
            change(s)
            self.assertTrue(step(s, dict(station="Bay_Mansion")).startswith("STOP"))
        s = fixture(side=">")
        m = dict(station="Bay_Mansion")
        self.assertIn("38:l", step(s, m))
        self.assertIn("观测帧", step(s, m))

    def test_unsupported_and_inland_rejected(self):
        for station in ("Bay_Island", "Bay_Cave_10", "Aqueduct_05", "Bay_Armada"):
            self.assertTrue(step(fixture(), dict(station=station)).startswith("STOP"))
        self.assertIn("普通饵", step(fixture(), dict(station="Bay_Mansion", targets=[12])))


if __name__ == "__main__":
    unittest.main()
