"""No controller. Local graph, catalogue and synthetic observation checks."""
from collections import deque
from copy import deepcopy
import json
import re
import unittest

import inland_route as i


def rect(l, b, r, t, name="support", layer="Terrain"):
    return dict(name=name, layer=layer, trigger=layer != "Terrain",
                oneway=False, hazard=layer == "Hazard", bounds=[l,b,r,t], paths=None)


def fixture(room="Shellwood_19", pos=(45., 6.56), *, side="<", frame=1, held=(), given=(), wet=False):
    x, y = pos
    xy = f"{x},{y}"
    known = set(held) | set(given)
    items = [dict(name=name, given=n in given, bag=held.count(n)) for n,name in i.fish.NAMES.items()]
    pools = []
    for p in i.fish.POOLS.get(room, ()):
        for l, r, level in p["bounds"]:
            pools.append(dict(Scene=room, Group=p["group"], Left=l, Right=r, Y=level,
                              Lava=p["water"]=="lava", Fallback=False, Abundance=-1,
                              Species=[i.fish.NAMES[n] for n in p["ids"]],
                              Needed=[i.fish.NAMES[n] for n in p["ids"] if n not in known]))
    gates = []
    rows = [rect(x-4, y-2.4, x+4, y-i.harbor.FOOT)] if not wet else [rect(190., 0., 328., 1.)]
    for p in i.harbor.ROOMS[room]["gates"]:
        if not p["active"]:
            continue
        gates.append(dict(name=p["name"], xy=f"{p['x']},{p['y']}", to=p["target"], gate=p["entry"],
                          door=p["door"], closed=False))
        if p.get("box") and not p["door"]:
            rows.append(rect(*p["box"], name=p["name"], layer="Transition Gates"))
    posture = "air" + side + " swim" if wet else "g" + side
    return dict(state=dict(scene=room, xy=xy, velocity="0,0", connected=True, current="", key="",
                           remaining=0, flags="S" if wet else "G", frame=frame, id="fixture", autoPaused=False,
                           state=f"{room} PLAYING {xy} hp10/10 silk8 geo0 Hunter_v3 ok {posture} "),
                room=dict(scene=room, movement="native", player=dict(mode="Off", hasDoubleJump=True,
                          hasDash=True, hasWalljump=True), foes=[], gates=gates),
                near=dict(scene=room, here=xy, prompt=False, samples=[]), map=dict(room=room, rows=rows),
                progress=dict(UnlockedBaySubmersible=True, HeroCorpseMoneyPool=0,
                              LinecasterToolState=0, hasLavaLure=False, HasLocketLure=False,
                              hasSuperJump=True, BayTownAssaultIsActive=False),
                bag={"tools": [dict(name="Linecaster", equipped=True, owned=True)]},
                fish=dict(fish=items, count=len(known)), waters=dict(scene=room, lure=-1, slot="f", pools=pools),
                last="", fsms="", shapes="")


def fish_step(site, **opts):
    return dict(step=dict(kind="fish", site=site, scene=i.ALL_BANKS[site][0]), **opts)


def gate_step(room, dest, **opts):
    return dict(step=dict(kind="gate", scene=room, dest=dest), **opts)


def decide(s, m):
    before = deepcopy(s)
    text = i.plan(s, m)
    assert s == before
    assert json.loads(json.dumps(m, allow_nan=False)) == m
    if text != "DONE" and not text.startswith("STOP"):
        assert text.startswith("here=" + s["state"]["scene"] + " check="), text
        timeout = 0
        for token in text.split()[1:]:
            if token.startswith("check="):
                continue
            assert re.fullmatch(r"\d+:(?:[-]|[lrudjcs]+|[~%][-.,\drc]+|[?][a-z,]+)(?::[\w=<>. -]+)?", token), text
            timeout += int(token.split(":")[0])
        assert 0 < timeout <= 45000, text
    return text


def replay_atlas(*, key=False):
    """Replay a fixed bank approach or return with one simulated response per tick.

    No game data is updated. The archive omits live entities and moving geometry.
    Even if a planner accepts the rectangular proxy of a polygon, verify every
    predicted stance against the original Atlas platform set as a second check.
    """
    trails = []
    pairs = (("grove", i.AQ), ("forest", "Shellwood_03"), ("woods", "Shellwood_03"),
             ("drain", i.LAKE), ("swamp", "Bellway_Shadow"), ("snow", "Peak_01"),
             ("cavern", "Tut_01"), ("canal", "lake"), ("lake", "canal"))
    if key:
        pairs = (("fields", "Bellway_03"), ("forge", "Bellway_02"), ("journal_woods", "Shellwood_16"))
    for name, door in pairs:
        room, _, point, side = i.ALL_BANKS[name]
        world = i.Field.atlas(room)
        rows = [dict(name=label or "atlas", layer={"gate":"Transition Gates","hazard":"Hazard"}.get(kind,"Terrain"),
                     trigger=kind in ("gate","hazard"), oneway=kind=="oneway",
                     hazard=kind=="hazard", bounds=[l,b,r,t], paths=None)
                for l,b,r,t,kind,label in world.objects]
        entrance = (i.BANKS[door][2] if door in i.BANKS else
                    i.ALL_DOORS[room,door][1] if (room,door) in i.ALL_DOORS else i.BELL[room])
        if name in i.HOT_SITES:
            for pool in i.fish.POOLS[room]:
                rows.extend(rect(l,-10.,r,t,"Lava Box","Hazard") for l,r,t in pool["bounds"])
        for inbound in (True,False):
            if not inbound and door in i.BANKS:
                continue
            if inbound:
                pos = entrance
                m = fish_step(name, approach_only=True)
            elif (room,door) in i.ALL_DOORS:
                if not key:
                    pos = point
                m = gate_step(room,door)
            else:
                pos = point
                m = {"step":dict(kind="travel",scene=room,dest=door)}
            facing = "<" if side < 0 else ">"
            silk = 3 if name == "fields" and not inbound else 8
            log = dict(site=name, scene=room, inbound=inbound, start=pos, segments=[])
            for frame in range(1,25):
                s = fixture(room,pos,side=facing,frame=frame,given=i.DEMO22 if key else ())
                s["map"]["rows"] = rows
                if key:
                    s["progress"].update(hasLavaLure=True, LinecasterToolState=int(name in i.HOT_SITES))
                    s["state"]["state"] = s["state"]["state"].replace("silk8",f"silk{silk}")
                cmd = decide(s,m)
                if cmd == "DONE":
                    assert inbound and m["inland"]["bank"]["casts"],(name,cmd)
                    if key:
                        shot = decide(s,fish_step(name))
                        assert "?auto," in shot, (name,shot)
                        log["cast_proposal"] = shot
                    log["end"] = "bank"
                    break
                if ":in=" in cmd:
                    assert not inbound and (":in=" + door) in cmd
                    log.update(end="gate", gate_proposal=cmd)
                    break
                if cmd.startswith("STOP"):
                    assert name=="grove" and not inbound and "核对钟道兽" in cmd,(name,cmd,pos)
                    assert abs(pos[0]-i.BELL[room][0]) < .45
                    log["end"] = "station"
                    break
                previous = pos
                if m["inland"]["phase"] == "面向水池":
                    pos = [round(pos[0] + side*.31, 3), pos[1]]
                else:
                    pos = m["inland"]["landing"]
                if abs(pos[0]-previous[0]) > .05:
                    facing = "<" if pos[0] < previous[0] else ">"
                assert world.snap(*pos,.12,.28),(room,pos)
                silk -= cmd.count(":%")
                assert silk >= 0
                log["segments"].append(dict(proposal=cmd, estimated=pos))
            else:
                raise AssertionError((name,"step limit"))
            trails.append(log)
    return dict(source="Atlas static collisions, synthetic responses, no live movement",trails=trails)


class RouteTests(unittest.TestCase):
    @unittest.skipUnless((i.harbor.ATLAS/"terrain"/"Tut_02.json").exists(), "local Atlas required")
    def test_archived_approaches_and_returns(self):
        trails = replay_atlas()["trails"]
        self.assertEqual(len(trails), 16)
        self.assertEqual(sum(t["end"]=="bank" for t in trails), 9)
        self.assertEqual(sum(t["end"]=="gate" for t in trails), 6)
        self.assertEqual(sum(t["end"]=="station" for t in trails), 1)
        self.assertEqual(i.DOORS["Tut_02","Tut_01"][0]["entry"], "left3")
    def test_paired_doors(self):
        self.assertEqual(len(i.DOORS), 64)
        for (src, dst), (gate, _) in i.DOORS.items():
            other, _ = i.DOORS[dst, src]
            self.assertEqual((other["name"], other["target"], other["entry"]),
                             (gate["entry"], src, gate["name"]))

    def test_credited_species_examples(self):
        for known, hops, num in ((i.DEMO15+(21,),30,20), (i.DEMO15+(21,22),29,19),
                                 (i.DEMO22,31,14), (i.DEMO15,34,21)):
            r = i.itinerary(known)
            self.assertEqual((r["transitions"],len(r["gain"]),r["projected"]), (hops,num,36))
            seen = set(known)
            current = i.PORT
            for row in r["steps"]:
                self.assertEqual(row["scene"], current)
                if row["kind"] == "fish":
                    gain = set(row["targets"])
                    self.assertEqual(gain, i.species(row["site"]) - seen)
                    self.assertFalse(gain & (i.fish.LAVA | i.fish.BLUE))
                    seen.update(gain)
                current = i._step_goal(row)
            self.assertEqual((current,len(seen)), (i.harbor.SUB,36))

    def test_minimum_for_17_species_independent_room_bfs(self):
        # Independent unweighted graph oracle, free collection when passing
        # a room. This ignores the secondary objective of fewer banks.
        graph = i._edges(None, False, set())
        stock = {r:set() for r in i.ROOMS}
        for key, (scene, _, _, _) in i.BANKS.items():
            if key != "ice":
                stock[scene].update(i.species(key))
        start = frozenset(i.DEMO15+(21,22))
        queue, seen = deque([(i.PORT, start, 0)]), set()
        while queue:
            at, known, hops = queue.popleft()
            known |= stock[at]
            if at == i.PORT and len(known) >= 36:
                self.assertEqual(hops, i.itinerary(start)["transitions"])
                return
            if (at, known) in seen:
                continue
            seen.add((at, known))
            queue.extend((n, known, hops+1) for n, _ in graph[at])
        self.fail("missing round-trip path")

    def test_west_switch_and_blocked_links(self):
        r = i.itinerary(i.DEMO15+(21,22), west=True)
        self.assertEqual(r["transitions"], 27)
        self.assertIn("Shadow_23", [z["scene"] for z in r["steps"]])
        known = range(1,37)
        r = i.itinerary(known, start=i.AQ)
        self.assertEqual((r["transitions"], r["fishing_stops"]), (6,0))
        r = i.itinerary(known, start=i.AQ, blocked=[(i.AQ, "Aqueduct_02")])
        self.assertEqual(r["steps"][0]["dest"], "Aqueduct_06")
        r = i.itinerary(known, start="Shellwood_16")
        self.assertEqual(r["transitions"],9)
        with self.assertRaises(i.Stop):
            i.itinerary(known, start="Shellwood_16", stations=[])

    def test_current_route_at_net_capacity_and_after_threshold(self):
        s = fixture(held=[23]*99)
        r = i.current_route(s, stations=list(i.BELL))
        self.assertEqual((r["known"],r["net"],r["fishing_stops"]), (1,99,0))
        self.assertTrue(r["deposit_due"])
        s = fixture(given=range(1,29), held=tuple(range(29,37))+(3,3))
        r = i.current_route(s, stations=list(i.BELL))
        self.assertEqual((r["given"],r["known"],r["net"],r["fishing_stops"]), (28,36,10,0))
        self.assertTrue(r["deposit_due"])

    def test_no_unearned_unlock_or_guaranteed_coverage(self):
        r = i.itinerary(i.DEMO15, stations=[], exclude=["lake"])
        self.assertGreater(r["missing"],0)
        self.assertFalse(any(t["kind"] == "travel" for t in r["steps"]))
        self.assertFalse(any(t.get("site") == "ice" for t in i.itinerary(i.DEMO22)["steps"]))
        self.assertIn("ice", [t.get("site") for t in i.itinerary(i.DEMO22, high=True)["steps"]])

    def test_all_banks_positive_weight_and_standing_arc(self):
        table = json.loads((i.fish.ROOT/"fishing.json").read_text(encoding="utf-8-sig"))
        for key, (scene,group,point,side) in i.BANKS.items():
            with self.subTest(site=key):
                roster = {table["roster"][k]["id"] for k,p in table["groups"][group].items()
                          if p>0 and table["roster"][k]["lure"] in (-1,0)}
                self.assertEqual(i.species(key), roster)
                if (i.harbor.ATLAS/"terrain"/(scene+".json")).exists():
                    field = i.Field.atlas(scene)
                    self.assertIsNotNone(field.snap(*point,.08,.18))
                    bounds = [b for p in i.fish.POOLS[scene] if p["group"] == group for b in p["bounds"]]
                    self.assertTrue(i.harbor._casts(field, point, side, bounds))


class SegmentTests(unittest.TestCase):
    def test_start_aboard_currently_docked_sub(self):
        s = fixture(i.harbor.SUB,(22.,8.413),given=i.DEMO22)
        s["room"]["gates"][0].update(to=i.PORT,gate="bot_sub")
        r = i.current_route(s, stations=list(i.BELL))
        self.assertEqual(r["steps"][0]["kind"],"disembark")
        self.assertIn(":in=Bay_01",decide(s,dict(step=r["steps"][0])))
        s["room"]["gates"][0].update(to="Bay_Mansion")
        with self.assertRaises(i.Stop):
            i.current_route(s, stations=list(i.BELL))
    def test_all_15_fishing_banks_with_observed_floors(self):
        for name,(room,group,at,side) in i.BANKS.items():
            with self.subTest(site=name):
                s = fixture(room,at,side="<" if side < 0 else ">")
                m = fish_step(name, approach_only=True)
                self.assertEqual(decide(s,m),"DONE")
                self.assertEqual(m["inland"]["bank"]["group"],group)
                self.assertTrue(m["inland"]["bank"]["casts"])

    def test_shellwood_from_station_and_back(self):
        def wood(at,frame,side="<"):
            s = fixture(pos=(at,6.56), frame=frame, side=side)
            s["map"]["rows"] = [rect(39.84,4.43,61.11,5.007)]
            return s
        m = fish_step("grove", approach_only=True)
        self.assertIn("here=Shellwood_19",decide(wood(58.11,1),m))
        self.assertEqual(decide(wood(45,2),m),"DONE")
        m = {"step":dict(kind="travel",scene="Shellwood_19",dest=i.AQ)}
        self.assertIn("here=Shellwood_19",decide(wood(45,3),m))
        s = wood(58.11,4)
        s["near"]["prompt"] = True
        s["fsms"] = "58.11,5.63 Bone Beast NPC/Travel Interaction|Control|Idle"
        self.assertIn("确认钟道换乘",decide(s,m))
        self.assertEqual(decide(fixture(i.AQ,i.BELL[i.AQ],frame=5),m),"DONE")

    def test_travel_does_not_guess_interaction(self):
        m = {"step":dict(kind="travel",scene="Shellwood_19",dest=i.AQ)}
        s = fixture(pos=i.BELL["Shellwood_19"])
        s["near"]["prompt"] = True
        self.assertIn("核对钟道兽",decide(s,m))
        self.assertNotIn("transfer",m["inland"])

    def test_collection_and_stop_at_threshold(self):
        m = fish_step("grove")
        m["step"].update(until=36)
        given = tuple(range(1,36))
        self.assertIn("?auto",decide(fixture(given=given),m))
        s = fixture(frame=2,given=given,held=[38])
        s["last"] = "pickup-event "+i.fish.NAMES[38]+" 0.00,0.00"
        self.assertEqual(decide(s,m),"DONE")
        self.assertEqual(m["inland"]["catches"],[38])
        self.assertEqual(m["inland"]["missing"],[39,49])

    def test_unshifted_festival_layer_and_mismatched_offset(self):
        s = fixture(i.LAKE, i.BANKS["lake"][2], side=">")
        white = next(p for p in s["waters"]["pools"] if p["Group"] == "White Lake")
        white["Scene"] = "Aqueduct_05_festival"
        self.assertIn("?auto",decide(s,fish_step("lake")))
        white["Left"] += 2
        self.assertIn("偏移",decide(s,fish_step("lake")))
        s["waters"]["pools"].remove(white)
        self.assertTrue(decide(s,fish_step("lake")).startswith("STOP"))

    def test_western_checkpoint_and_closed_gate(self):
        s = fixture("Shadow_23",(49.,7.553))
        s["map"]["rows"] = [rect(0,5,50.5,6.)]
        m = gate_step("Shadow_23","Bay_04")
        self.assertIn("挡板",decide(s,m))
        s["progress"]["bay04_brokeReturnWall"] = True
        m = gate_step("Shadow_23","Bay_04")
        self.assertIn(":in=Bay_04",decide(s,m))
        self.assertEqual(decide(fixture("Bay_04",(4.5,10.553),frame=2),m),"DONE")
        next(g for g in s["room"]["gates"] if g["name"]=="right1")["closed"] = True
        self.assertIn("出口关闭",decide(s,gate_step("Shadow_23","Bay_04")))

    def test_travel_station_to_drain_and_observed_gate(self):
        s = fixture(i.AQ,(38.,22.553))
        s["map"]["rows"] = [rect(36.5,20.,54.2,21.)]
        m = gate_step(i.AQ,"Aqueduct_02")
        self.assertIn(":in=Aqueduct_02",decide(s,m))
        s["state"]["frame"] += 1
        self.assertIn("预期换房",decide(s,m))

    def test_east_lake_wall_blocks_harbor_return(self):
        s = fixture(i.LAKE,(325.,16.553))
        s["map"]["rows"].append(rect(327.924,14.444,330.821,20.601,"Breakable Wall"))
        self.assertIn("墙体",decide(s,gate_step(i.LAKE,"Bay_05")))

    def test_long_water_is_not_a_walkable_floor(self):
        s = fixture(i.LAKE,(318.25,16.553))
        s["map"]["rows"].append(rect(189.,0.,325.,1.))
        self.assertIn("东岸边缘",decide(s,fish_step("lake")))
        s = fixture(i.LAKE,(287.5,8.775))
        self.assertIn("中央小台",decide(s,fish_step("canal")))
        m = fish_step("lake",approach_only=True)
        self.assertEqual(decide(s,m),"DONE")
        self.assertEqual(m["inland"]["bank"]["casts"][0]["x"],275.83)

    def test_surface_progress_and_no_implicit_entry(self):
        s = fixture(i.LAKE,(244.,5.1),wet=True)
        self.assertTrue(decide(s,fish_step("lake")).startswith("STOP"))
        m = fish_step("lake",surface=True)
        self.assertIn("520:l:x<",decide(s,m))
        s["state"]["frame"] = 2
        self.assertIn("没有进展",decide(s,m))
        s = fixture(i.LAKE,(240.,5.1),wet=True,side=">")
        self.assertIn("520:r:x>",decide(s,gate_step(i.LAKE,"Bay_05",surface=True)))
        s["map"]["rows"].append(rect(241.,0.,246.,12.))
        self.assertIn("已近岸",decide(s,gate_step(i.LAKE,"Bay_05",surface=True)))

    def test_bad_conditions_and_unrelated_rooms(self):
        for change in (lambda s:s["state"].update(current="530:l"),
                       lambda s:s["state"].update(key="r"),
                       lambda s:s["state"].update(connected=False),
                       lambda s:s["state"].update(autoPaused=True),
                       lambda s:s["state"].update(state="Shellwood_19 PAUSED/pause"),
                       lambda s:s["progress"].update(HeroCorpseMoneyPool=1),
                       lambda s:s["progress"].update(LinecasterToolState=2),
                       lambda s:s["room"]["player"].update(mode="Steel"),
                       lambda s:s["room"].update(foes=[dict(xy="45,6",live=True,hp=10)]),
                       lambda s:s["waters"].update(pools=[]),
                       lambda s:s["waters"]["pools"][0].update(Scene="Aqueduct_05_festival"),
                       lambda s:s["fish"].update(count=60),
                       lambda s:s["map"].update(room="other")):
            s = fixture()
            change(s)
            self.assertTrue(decide(s,fish_step("grove")).startswith("STOP"))
        self.assertTrue(decide(fixture(),gate_step("Shellwood_19","Bay_01")).startswith("STOP"))
        self.assertTrue(decide(fixture(),fish_step("drain")).startswith("STOP"))

    def test_repeated_observation_or_changed_step(self):
        s = fixture(side=">")
        m = fish_step("grove")
        self.assertIn("38:l",decide(s,m))
        self.assertIn("未更新",decide(s,m))
        m = fish_step("grove")
        self.assertIn("38:l",decide(s,m))
        s["state"]["frame"] = 2
        m["step"]["targets"] = [38]
        self.assertIn("切换路线段",decide(s,m))


def lava_fixture(site, *, given=i.DEMO22, held=(), frame=1):
    room, _, pos, side = i.ALL_BANKS[site]
    s = fixture(room, pos or (20.,10.557), side="<" if side == -1 else ">",
                frame=frame, given=given, held=held)
    s["progress"].update(hasLavaLure=True, LinecasterToolState=1, BayMansionAttendantGaveKey=False,
                         defeatedBlueAngel=False, DiscoveredLocation_DeepCave=True)
    for p in s["waters"]["pools"]:
        s["map"]["rows"].append(rect(p["Left"],-10.,p["Right"],p["Y"],"Lava Box","Hazard"))
    return s


class KeyCircuits(unittest.TestCase):
    @unittest.skipUnless((i.harbor.ATLAS/"terrain"/"Bone_East_07.json").exists(), "local Atlas required")
    def test_archived_key_banks_continue_from_the_observed_cast_side(self):
        trails = replay_atlas(key=True)["trails"]
        self.assertEqual(len(trails), 6)
        for inbound, outbound in zip(trails[::2],trails[1::2]):
            self.assertEqual((inbound["end"],outbound["end"]), ("bank","gate"))
            self.assertEqual(inbound["segments"][-1]["estimated"],outbound["start"])
            self.assertIn("?auto,", inbound["cast_proposal"])
            if outbound["site"] == "fields":
                self.assertEqual(sum(m["proposal"].count(":%") for m in outbound["segments"]), 3)

    def test_phase_two_room_counts_and_observed_handoff(self):
        for variant,hops in (("journal",29),("ten",27),("compact",23)):
            result = i.key_circuit(variant)
            self.assertEqual((result["transitions"], result["projected"]), (hops,36))
            self.assertEqual(result["given"], sorted(i.DEMO22))
            at, lure, seen = i.PORT, 0, set(result["given"])
            for segment in result["steps"]:
                self.assertEqual(at, segment["scene"])
                at = i._step_goal(segment)
                if segment["kind"] == "fish":
                    self.assertEqual(lure, segment["lure"])
                    self.assertEqual(i.species(segment["site"]) - seen, set(segment["targets"]))
                    seen.update(segment["targets"])
                if segment["kind"] == "bench":
                    self.assertEqual(at, "Bellway_03")
                    lure = 1
            self.assertEqual((at, len(seen)), (i.harbor.SUB, 36))
        with self.assertRaises(i.Stop):
            i.key_circuit(stations=[i.AQ])

    @unittest.skipUnless((i.harbor.ATLAS/"terrain"/"Dock_05.json").exists(), "local Atlas required")
    def test_662_room_graph_and_unreachable_dock(self):
        r = i.key_review()
        self.assertEqual(r["atlas_rooms"], 662)
        self.assertEqual(r["circuits"]["compact"]["legs"],[3,4,2,2,1,3,8])
        dock = r["lava"]["Dock_05"]
        self.assertLess(dock["max_cast_x"], dock["bounds"][0][0])
        self.assertEqual(len(r["lava"]), 6)
        self.assertFalse(any(q["in_room_samples"] for q in r["lava"].values()))
        self.assertTrue(r["banks"]["forge_mid"]["local_only"])
        self.assertTrue(all(bank["shots"] for bank in r["banks"].values()))
        self.assertEqual(set().union(*(set(bank["targets"]) for bank in r["banks"].values())), set(range(25,32)))
        for site in ("fields","forge","journal_woods"):
            room,group,point,side = i.ALL_BANKS[site]
            w = i.Field.atlas(room)
            self.assertIsNotNone(w.snap(*point,.08,.18))
            bounds = [b for p in i.fish.POOLS[room] if p["group"]==group for b in p["bounds"]]
            self.assertTrue(i.harbor._casts(w,point,side,bounds))

    def test_switch_requires_both_deposit_and_confirmation(self):
        bench = dict(step=dict(kind="bench",scene="Bellway_03",lure=1))
        s = fixture("Bellway_03", i.KEY_BENCH[1], held=i.DEMO22)
        s["progress"]["hasLavaLure"] = True
        self.assertIn("先交付",decide(s,deepcopy(bench)))
        s = fixture("Bellway_03", i.KEY_BENCH[1], given=i.DEMO22)
        s["progress"]["hasLavaLure"] = True
        s["near"]["prompt"] = True
        s["shapes"] = "RestBench"
        self.assertIn("选择熔岩饵",decide(s,deepcopy(bench)))
        s["progress"]["LinecasterToolState"] = 1
        self.assertEqual(decide(s,deepcopy(bench)), "DONE")

    def test_matching_lava_trigger_only_and_live_arc(self):
        for site in ("fields", "forge", "forge_mid"):
            s = lava_fixture(site)
            memory = dict(step=dict(kind="fish",site=site,scene=s["state"]["scene"]))
            self.assertIn("?auto,mid",decide(s,deepcopy(memory)))
            s["map"]["rows"][-1]["name"] = "Spike Collider"
            self.assertTrue(decide(s,deepcopy(memory)).startswith("STOP"))
            s["map"]["rows"][-1]["name"] = "Lava Box"
            s["map"]["rows"][-1]["bounds"][3] += .4
            self.assertTrue(decide(s,deepcopy(memory)).startswith("STOP"))
            s = lava_fixture(site, given=i.DEMO22[:-1])
            self.assertIn("交满",decide(s,deepcopy(memory)))
            s = lava_fixture(site)
            s["progress"]["LinecasterToolState"] = 0
            self.assertIn("熔岩饵",decide(s,deepcopy(memory)))
        s = lava_fixture("dock")
        r = decide(s,dict(step=dict(kind="fish",site="dock",scene="Dock_05")))
        self.assertTrue(r.startswith("STOP"),r)

    def test_three_planners_use_actual_progress(self):
        stations = list(i.ALL_BELL)
        s = fixture("Bay_Mansion",(308.096,10.113))
        s["progress"].update(defeatedBlueAngel=False, BayMansionAttendantGaveKey=False)
        r = i.key_journey(s,stations=stations)
        self.assertEqual(r["memory"]["station"], "Bay_Mansion")
        s = fixture(i.PORT,(48.47,11.613),given=i.DEMO22)
        s["progress"].update(defeatedBlueAngel=False, BayMansionAttendantGaveKey=False)
        self.assertEqual(i.key_journey(s,stations=stations)["objective"]["kind"],"claim_lava")
        s["progress"]["hasLavaLure"] = True
        r = i.key_journey(s,stations=stations)
        self.assertEqual(r["steps"][-1]["site"], "canal")
        self.assertEqual(r["steps"][-1]["targets"], [55,56])
        self.assertEqual(r["memory"]["step"]["dest"],"Bay_02")
        normal = [55,56,38,39,49,33,34,35]
        s = lava_fixture("fields",held=normal)
        r = i.key_journey(s,stations=stations)
        self.assertEqual(r["steps"][-1]["targets"], [25,28,30,31])
        self.assertIn("?auto", decide(s, r["memory"]))
        s = lava_fixture("forge",held=normal+[25,28,30,31])
        r = i.key_journey(s,stations=stations)
        self.assertEqual(r["steps"][-1]["targets"], [26,27])
        self.assertIn("?auto", decide(s, r["memory"]))
        s = lava_fixture("forge",held=normal+[25,28,30,31,26,27])
        r = i.key_journey(s,stations=stations)
        self.assertEqual(r["objective"]["kind"], "deposit")
        self.assertEqual(r["steps"][-1]["kind"], "berth")
        with self.assertRaises(i.Stop):
            i.key_journey(s, stations=None)
        s["room"]["scene"] = s["state"]["scene"] = i.fish.HALL
        r = i.key_journey(s,stations=stations)
        self.assertEqual(r["steps"], [])
        self.assertNotIn("required_port",r)


if __name__ == "__main__":
    unittest.main()
