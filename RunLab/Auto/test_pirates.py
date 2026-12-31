"""Synthetic observations and project metadata only. Run with unittest discovery."""

import copy
import csv
import json
from pathlib import Path
import unittest

if __package__:
    from . import pirates as p
else:
    import pirates as p


LAB = Path(__file__).resolve().parents[1]
FLAGS = (p.SUB_OK, p.CREST, p.ASSAULT, p.DEPTHS, p.CREW, p.TAKEN, p.ARMADA,
         p.ENGINE, p.SEEN, p.UPGRADE)


def log(*missing):
    return {"all": 258, "complete": 258 - len(missing), "entries": [
        dict(name=name, have=0, want=1) for name in missing]}


def snapshot(scene, stage):
    flags = {name: i <= FLAGS.index(stage) for i, name in enumerate(FLAGS)}
    flags[p.BATTLE] = flags[p.CREST]
    journal = log(*[boss for boss, key in ((p.DREAD, p.CREW), (p.CAPTAIN, p.UPGRADE)) if not flags[key]])
    return dict(state=dict(scene=scene), room=dict(scene=scene), near=dict(scene=scene),
                progress=flags, journal=journal, bag=dict(items=[]))


def exits(answer):
    return [m["to"] for m in answer["route"] if "to" in m]


class RouteTests(unittest.TestCase):
    def advice(self, obs, expected, status="guide"):
        old = copy.deepcopy(obs)
        answer = p.next_step(obs)
        self.assertEqual(obs, old)
        self.assertEqual((answer["phase"], answer["status"]), (expected, status), answer)
        self.assertEqual(answer, json.loads(json.dumps(answer, allow_nan=False)))
        return answer

    def review(self, obs):
        self.assertEqual(p.next_step(obs)["status"], "review", p.next_step(obs))

    def test_no_observation_or_stale_room(self):
        for obs in (None, {}, {"progress": {}}, {"room": {"scene": p.F1}}, {"state": [], "progress": []}):
            self.review(obs)
        obs = snapshot(p.F12, p.CREST)
        obs["near"]["scene"] = p.F8
        self.review(obs)

    def test_invalid_boolean_and_unknown_assault(self):
        for value in ("False", 0, [], None):
            obs = snapshot(p.TOWN, p.CREST)
            obs["progress"][p.ASSAULT] = value
            self.review(obs)
        del obs["progress"][p.ASSAULT]
        self.review(obs)

    def test_sub_and_reef(self):
        obs = snapshot(p.F1, p.SUB_OK)
        obs["progress"][p.SUB_OK] = False
        self.advice(obs, "sub")
        obs["progress"].update(UnlockedBaySubmersible=True, DiscoveredLocation_Fort=False)
        self.advice(obs, "reef")

    def test_crest_no_locked_shortcut(self):
        answer = self.advice(snapshot(p.F1, p.SUB_OK), "crest")
        self.assertEqual(exits(answer), [p.F2, p.F6, p.F12, p.F8])
        self.assertEqual(answer["route"][-1]["xy"], [57.05, 38.15])
        obs = snapshot(p.F8, p.CREST)
        obs["progress"][p.BATTLE] = False
        self.advice(obs, "fort_battle")

    def test_additive_room_and_base_both_only_raid(self):
        for here in (p.TOWN, p.RAID):
            obs = snapshot(here, p.CREST)
            obs["progress"]["BayTownAssaultIsActive"] = True
            self.assertEqual(self.advice(obs, "assault")["route"][-1]["xy"], [124.78, 11.96])
            obs["room"]["foes"] = [{"name": "Bay Pirate Boss", "live": True, "hp": 7, "xy": "125.71,11.5"}]
            self.assertEqual(self.advice(obs, "assault")["route"][0]["xy"], [125.71, 11.5])
            obs["room"]["foes"] = []
            self.advice(obs, "assault")

    def test_raid_defeat_and_meego_variants(self):
        obs = snapshot(p.TOWN, p.ASSAULT)
        self.assertEqual(exits(self.advice(obs, "meego")), [p.SUB, p.F1, p.F2, p.F6, p.F12])
        obs = snapshot(p.F12, p.ASSAULT)
        self.assertEqual(len(self.advice(obs, "meego")["route"]), 2)
        obs["near"]["active"] = ["52.71,54.82 Bay Smeebug (Working)|Dialogue|Idle"]
        self.assertEqual(self.advice(obs, "meego")["route"][0]["xy"], [52.71, 54.82])
        obs["progress"]["smeebugSeafarerConvo"] = True
        self.advice(obs, "meego")

    def test_active_raid_rejects_mixed_late_evidence(self):
        self.review(snapshot(p.RAID, p.UPGRADE))
        obs = snapshot(p.TOWN, p.UPGRADE)
        obs["progress"]["BayTownAssaultIsActive"] = True
        self.review(obs)
        obs["progress"]["BayTownAssaultIsActive"] = False
        obs["room"]["foes"] = [dict(name="Bay Pirate Boss", live=True, hp=91, xy="127,11")]
        self.review(obs)

    def test_actual_hatch_target_overrides_old_location(self):
        obs = snapshot(p.SUB, p.DEPTHS)
        obs["progress"]["BaySubEnteredFromScene"] = p.F1
        obs["room"]["gates"] = [dict(name="top1", gate="bot_sub", to=p.C1, closed=False)]
        self.assertEqual(self.advice(obs, "dreadclaw")["route"][0]["name"], "top1")
        obs["room"]["gates"][0]["closed"] = True
        self.review(obs)
        obs["room"]["gates"][0]["to"] = p.F1
        self.assertEqual(self.advice(obs, "dreadclaw")["route"][0]["name"], "Machine")

    def test_closed_or_wrong_gate(self):
        obs = snapshot(p.C6, p.DEPTHS)
        for gates in ([], [dict(name="right3", to=p.WRECK, gate="left1", closed=True)],
                      [dict(name="right3", to="Bay_Cave_05", gate="left1", closed=False)]):
            obs["room"]["gates"] = gates
            self.review(obs)

    def test_cave_track_and_return(self):
        route = self.advice(snapshot(p.C1, p.DEPTHS), "dreadclaw")
        self.assertEqual(exits(route), list(p.CAVE[1:]))
        self.assertEqual([m["xy"] for m in route["route"] if "Tracking Object" in m["name"]],
                         [[115.96, 27.29], [85.99, 19.3], [88.31, 22.28], [39.45, 10.23],
                          [178.35, 29.23], [49.52, 11.27]])
        self.assertEqual(route["route"][-1]["xy"], [177.13, 53.36])
        ret = self.advice(snapshot(p.C11, p.TAKEN), "deliver")
        self.assertEqual(exits(ret), list(p.CAVE[-2::-1]) + [p.SUB, p.F1, p.F2, p.F6, p.F12])

    def test_kelp_boss_and_pickup_distinct(self):
        obs = snapshot(p.C11, p.DEPTHS)
        obs["room"]["foes"] = [dict(name="Bay Pirate Hulk Kelp Variant", live=True, hp=30, xy="161.2,54.3")]
        self.assertEqual(self.advice(obs, "dreadclaw")["route"][0]["kind"], "foe")
        obs = snapshot(p.C11, p.CREW)
        self.assertEqual(self.advice(obs, "pickup")["route"][-1]["xy"], [170.37, 51.79])
        del obs["progress"][p.CREW]
        self.advice(obs, "pickup")
        del obs["progress"][p.TAKEN]
        self.review(obs)
        obs["bag"]["items"] = [dict(name=p.STONE, n=1)]
        self.advice(obs, "deliver")

    def test_delivery_not_armada(self):
        obs = snapshot(p.F12, p.TAKEN)
        self.advice(obs, "deliver")
        obs["room"]["foes"] = [dict(name="Bay Pirate Hookshot (1)", live=True, hp=30, xy="36,53.2")]
        self.advice(obs, "defend_meego")
        obs["room"]["foes"] = []
        self.advice(obs, "deliver")
        obs["progress"][p.ARMADA] = True
        obs["progress"][p.TAKEN] = False
        self.assertEqual(exits(self.advice(obs, "sail")), [p.F6, p.F2, p.F1, p.SUB, p.FLEET])

    def test_ship_visits(self):
        a = self.advice(snapshot(p.FLEET, p.ARMADA), "ship")
        self.assertEqual(exits(a), list(p.SHIP[1:]))
        self.assertEqual([m["scene"] for m in a["route"] if m["name"] == "RestBench"], [p.S1, p.S9])
        self.assertEqual([m["scene"] for m in a["route"] if m["name"] == "Map Inspect"], [p.S1])
        for i, here in enumerate(p.SHIP):
            obs = snapshot(here, p.ARMADA)
            obs["progress"][p.MAP] = True
            obs["progress"]["respawnScene"] = p.S9 if i >= 7 else p.S1
            obs["progress"]["respawnMarkerName"] = "RestBench"
            obs["previous_scene"] = p.SHIP[i - 1] if i else ""
            ans = self.advice(obs, "engine" if here == p.S8 else "ship")
            self.assertEqual(exits(ans), list(p.SHIP[i + 1:]), i)

    def test_engine_before_and_after(self):
        obs = snapshot(p.S8, p.ARMADA)
        self.review(obs)
        obs["progress"][p.MAP] = True
        self.review(obs)
        obs["progress"]["respawnScene"] = p.S9
        obs["progress"]["respawnMarkerName"] = "RestBench"
        self.advice(obs, "engine")
        self.assertEqual(exits(self.advice(snapshot(p.S3, p.ARMADA), "ship")), [p.S2])
        for i, here in enumerate(p.EXIT[:-1]):
            obs = snapshot(here, p.ENGINE)
            obs["progress"][p.MAP] = False
            ans = self.advice(obs, "escape")
            self.assertEqual(exits(ans), list(p.EXIT[i + 1:]))
            self.assertEqual(ans["route"][-1]["entry"], "door_arrive")
            self.assertNotIn(p.S1, exits(ans))

    def test_final_encounter_is_not_a_victory(self):
        obs = snapshot(p.ISLAND, p.SEEN)
        obs["progress"]["bayPirateBossDefeated_posX"] = 292.5
        self.assertEqual(self.advice(obs, "final")["route"][0]["xy"], [295.0, 57.78])
        obs["journal"] = log()
        self.assertEqual(self.advice(obs, "bind")["route"][-1]["xy"], [300.126, 57.845])
        obs["progress"][p.UPGRADE] = True
        self.advice(obs, "epilogue", "complete")
        obs["room"]["foes"] = [dict(name="Bay Pirate Boss", live=True, hp=20, xy="301,58")]
        self.review(obs)

    def test_return_only_when_the_observed_hatch_leads_there(self):
        obs = snapshot(p.SUB, p.SEEN)
        self.review(obs)
        obs["room"]["gates"] = [dict(name="top1", gate="bot_sub", to=p.ISLAND, closed=False)]
        self.assertEqual(exits(self.advice(obs, "return")), [p.ISLAND])
        obs["journal"] = log()
        self.assertEqual(exits(self.advice(obs, "bind")), [p.ISLAND])
        obs["room"]["gates"][0]["closed"] = True
        self.review(obs)

    def test_linked_entries_not_confused_with_the_boss(self):
        links = json.loads((LAB / "Journal" / "relations.json").read_bytes())
        self.assertEqual(links[p.CAPTAIN], list(p.LINKED))
        obs = snapshot(p.TOWN, p.UPGRADE)
        obs["journal"] = log("Pirate Crab")
        self.assertEqual(self.advice(obs, "epilogue", "complete")["pending_linked"], ["Pirate Crab"])

    def test_all_ten_flags_four_journal_variants(self):
        # A missing stone after the hand-in must not regress the quest.
        obs = snapshot(p.TOWN, p.UPGRADE)
        for mask in range(1 << len(FLAGS)):
            flags = {key: bool(mask & (1 << i)) for i, key in enumerate(FLAGS)}
            obs["progress"] = flags
            for j in (log(), log(p.CAPTAIN), log(p.DREAD), log(p.DREAD, p.CAPTAIN)):
                obs["journal"] = j
                expected = not j["entries"] and all(v for k, v in flags.items() if k != p.TAKEN)
                self.assertEqual(p.next_step(obs)["status"] == "complete", expected, (flags, j))

    def test_incomplete_mismatched_or_invalid_journal(self):
        obs = snapshot(p.ISLAND, p.UPGRADE)
        for j in (None, {}, log(p.CAPTAIN), log(p.DREAD), log("a", "a"), dict(log(), complete=257),
                  dict(log(), all=1, complete=1), dict(log("a"), entries=[dict(name="a", have=1, want=1)])):
            obs["journal"] = j
            self.review(obs)

    def test_contradictions(self):
        for flag in (p.SUB_OK, p.CREST, p.ASSAULT, p.DEPTHS, p.CREW, p.ARMADA, p.ENGINE, p.SEEN):
            obs = snapshot(p.ISLAND, p.UPGRADE)
            obs["progress"][flag] = False
            self.review(obs)
        obs = snapshot(p.C11, p.CREW)
        obs["journal"] = log(p.DREAD, p.CAPTAIN)
        self.review(obs)
        obs["bag"]["items"] = [dict(name=p.STONE, n=1)]
        self.review(obs)

    def test_resume_prefers_observed_room_to_old_history(self):
        obs = snapshot(p.S2,p.ARMADA)
        obs["progress"].update(HasBayGalleonMap=True,respawnScene=p.S1,respawnMarkerName="RestBench")
        obs["previous_scene"] = p.S6
        result = p.resume(obs)
        self.assertEqual((result["module"],result["options"]),("ship",{"goal":"ready"}))
        self.assertEqual(exits(result)[0],p.S4)
        obs["room"]["player"] = dict(respawnScene=p.S9)
        self.assertEqual(p.resume(obs)["status"],"review")
        obs["progress"]["respawnScene"] = p.S9
        self.assertEqual(exits(p.resume(obs))[0],p.S7)
        obs["progress"]["respawnMarkerName"] = "Other"
        self.assertIsNone(p.resume(obs)["module"])
        obs["progress"][p.ENGINE] = True
        obs["progress"][p.MAP] = False
        result = p.resume(obs)
        self.assertEqual(result["options"],{"goal":"island"})
        self.assertEqual(exits(result)[0],p.S3)

    def test_restart_after_engine_or_boss_cannot_replay_early_steps(self):
        for here in (p.S8,p.S2,p.S3,p.ESCAPE):
            obs = snapshot(here,p.ENGINE)
            obs["progress"][p.CREST] = False
            del obs["progress"][p.ASSAULT]
            self.assertEqual(p.resume(obs)["status"],"review")
            self.assertIsNone(p.resume(snapshot(here,p.SEEN))["module"])
        self.assertEqual(p.resume(snapshot(p.ISLAND,p.SEEN))["module"],"treasure")
        later = snapshot(p.F8,p.UPGRADE)
        del later["progress"][p.BATTLE]
        self.assertEqual(p.resume(later)["phase"],"epilogue")

    def test_no_initial_armada_for_late_checkpoint_or_hidden_map(self):
        for here in (p.FLEET,p.S1):
            obs = snapshot(here,p.ARMADA)
            obs["progress"].update(HasBayGalleonMap=False,respawnScene=p.S1,respawnMarkerName="RestBench")
            self.assertEqual(p.resume(obs)["module"],"armada")
            obs["bag"]["items"] = [dict(name="BayGalleonMap",n=0,AmountWhileHidden=1)]
            self.assertIsNone(p.resume(obs)["module"])
            obs["bag"]["items"] = []
            obs["progress"]["respawnScene"] = p.S9
            self.assertIsNone(p.resume(obs)["module"])

    def test_hidden_stone_and_later_handoff(self):
        obs = snapshot(p.C11,p.CREW)
        obs["bag"]["items"] = [dict(name=p.STONE,n=0,AmountWhileHidden=1)]
        self.assertEqual(p.resume(obs)["status"],"review")
        obs["bag"]["items"] = [dict(name=p.STONE,n=1)]*2
        self.assertEqual(p.resume(obs)["status"],"review")
        obs["bag"]["items"] = []
        obs["progress"].update(HasBayKelpForestMap=True, collectedBayKelpPsalmCylinder=False)
        result = p.resume(obs)
        self.assertEqual(result["module"],"deepcave")
        self.assertEqual([i["observed"] for i in result["optional"]],[True,False,None])
        self.assertEqual(result["phase"],"pickup")
        obs["progress"][p.TAKEN] = True
        self.assertEqual(p.resume(obs)["phase"],"deliver")
        obs["progress"][p.ARMADA] = True
        self.assertIsNone(p.resume(obs)["module"])

    def test_upper_corridor_and_parallel_exits(self):
        obs = snapshot(p.S5,p.ARMADA)
        obs["progress"].update(HasBayGalleonMap=True,respawnScene=p.S1,respawnMarkerName="RestBench")
        obs["state"]["xy"] = "319.62,92.55"
        self.assertEqual(exits(p.resume(obs))[0],p.S9)
        obs["state"].update(scene=p.S2,xy="217.1,52.56")
        obs["room"].update(scene=p.S2,gates=[
            dict(name="right3",to=p.S4,gate="left1",closed=False),
            dict(name="right4",to=p.S4,gate="left2",closed=False)])
        obs["near"]["scene"] = p.S2
        self.assertEqual(p.resume(obs)["route"][0]["name"],"right3")

    def test_interrupted_delivery_not_replayed_as_missing_pickup(self):
        for here in (p.F12,p.TOWN,p.F6,p.SUB):
            obs = snapshot(here,p.CREW)
            obs["progress"]["BaySubEnteredFromScene"] = p.F1
            self.review(obs)
            self.assertIsNone(p.resume(obs)["module"])
        obs = snapshot(p.SUB,p.CREW)
        obs["room"]["gates"] = [dict(name="top1",to=p.C1,closed=False,gate="bot_sub")]
        obs["progress"]["BaySubEnteredFromScene"] = p.C1
        self.assertEqual(p.resume(obs)["module"],"deepcave")
        obs["progress"]["BaySubEnteredFromScene"] = p.F1
        self.assertIsNone(p.resume(obs)["module"])

    def test_manual_pause_predates_new_handoff(self):
        obs = snapshot(p.S8,p.ENGINE)
        for text in ("Bay_Ship_08 PAUSED/pause Menu/ContinueButton","Bay_Ship_08 PAUSED",
                     "Bay_Ship_08 Menu_Title","Bay_Ship_08 MainMenu"):
            obs["state"].update(state=text,autoPaused=False)
            self.assertEqual(p.resume(obs)["status"],"review")

    def test_late_journal_or_stone_supersedes_early_itinerary(self):
        for stage in (p.SUB_OK,p.CREST,p.ASSAULT):
            obs = snapshot(p.TOWN,stage)
            for j in (log(),log(p.CAPTAIN)):
                obs["journal"] = j
                self.review(obs)
            obs["journal"] = log(p.CAPTAIN,p.DREAD)
            for visible,hidden in ((1,0),(0,1)):
                obs["bag"]["items"] = [dict(name=p.STONE,n=visible,AmountWhileHidden=hidden)]
                self.review(obs)

    def test_hidden_map_observation_must_be_a_nonnegative_integer(self):
        obs = snapshot(p.S1,p.ARMADA)
        obs["progress"][p.MAP] = False
        for value in (-1, True, "1", None):
            obs["bag"]["items"] = [dict(name="BayGalleonMap",n=0,AmountWhileHidden=value)]
            self.review(obs)

    def test_closed_native_hatches_restart_at_the_mechanism_only(self):
        for here,stage,name,to,gate,xy,module in (
            (p.C1,p.TAKEN,"bot_sub",p.SUB,"top1","17.01,29.93","deepcave"),
            (p.FLEET,p.ARMADA,"bot2",p.S1,"top1","898.23,32.98","armada")):
            obs = snapshot(here,stage)
            obs["progress"].update(HasBayGalleonMap=False,BaySubEnteredFromScene=here)
            hatch = dict(name=name,to=to,gate=gate,closed=True,door=False,xy=xy)
            obs["room"]["gates"] = [hatch]
            result = p.resume(obs)
            self.assertEqual(result["module"],module,result)
            self.assertEqual(exits(result),[])
            hatch["xy"] = "34,28"
            self.assertIsNone(p.resume(obs)["module"])
            hatch.update(closed=False,xy=xy)
            self.assertEqual(p.resume(obs)["module"],module)
            obs["room"]["gates"].append(dict(hatch))
            self.assertIsNone(p.resume(obs)["module"])

    def test_restart_does_not_send_the_fleet_back_to_an_earlier_cannon(self):
        obs = snapshot(p.FLEET,p.ARMADA)
        obs["progress"][p.MAP] = False
        for x,count in ((12,3),(179,3),(225,2),(700,1),(895,0)):
            obs["state"]["xy"] = f"{x},36.23"
            result = p.resume(obs)
            self.assertEqual(result["module"],"armada")
            self.assertEqual(sum(m["name"]=="Pirate_Cannon_Mounted" for m in result["route"]),count)
        obs["near"]["here"] = "745.5,36.23"
        self.assertIsNone(p.resume(obs)["module"])

    def test_escape_restart_matches_synthetic_sequence_until_arrival(self):
        if __package__:
            from . import test_ship as fixtures, ship
        else:
            import test_ship as fixtures, ship
        sequence = fixtures.escape_examples()
        previous = {}
        for s,_ in sequence:
            scene = s["room"]["scene"]
            base = snapshot(scene,p.ENGINE)
            s["progress"] = {**base["progress"],**s["progress"]}
            s["journal"] = base["journal"]
            handoff = p.resume(s)
            continuous = ship.plan(s,previous)
            if scene == p.ISLAND:
                self.assertEqual(continuous,"DONE")
                self.assertTrue(ship.plan(s,{}).startswith("STOP"))
                self.assertEqual(handoff["module"],"treasure")
                continue
            self.assertEqual(handoff["module"],"ship",handoff)
            self.assertEqual(handoff["options"],{"goal":"island"})
            self.assertTrue(fixtures.rules(continuous,scene))
            self.assertEqual(ship.plan(s,handoff["options"]),continuous)

    def test_cave_roundtrip_handoff_at_every_room(self):
        if __package__:
            from . import test_deepcave as fixtures, deepcave
        else:
            import test_deepcave as fixtures, deepcave
        for stone in (False, True):
            for scene in (p.SUB,*p.CAVE):
                route = deepcave.BACK if stone and scene != p.SUB else deepcave.OUT
                s = fixtures.sample(scene,*route[scene][0].xy,stone=stone)
                base = snapshot(scene,p.TAKEN if stone else p.DEPTHS)
                s["progress"] = {**base["progress"],**s["progress"]}
                handoff = p.resume(s)
                if scene == p.SUB and stone:
                    self.assertIsNone(handoff["module"])
                    self.assertEqual(handoff["phase"],"deliver")
                else:
                    self.assertEqual(handoff["module"],"deepcave",handoff)
                    self.assertEqual(handoff["options"],{"goal":"roundtrip"})

    @unittest.skipUnless((LAB/"Auto"/"test_armada.py").is_file() and
                         (LAB/"Atlas"/"terrain"/"Bay_Ship_02.json").is_file(), "本地舰队交接数据")
    def test_armada_shaft_restart_with_empty_route_memory(self):
        import sys
        sys.path.insert(0,str(LAB))
        try:
            from Auto import test_armada as a, armada, ship
        finally:
            sys.path.pop(0)
        for scene,x,planner in ((p.S1,226.06,"armada"),(p.S2,233.4,"ship")):
            s = a.obs(scene,x,110.55,held=True,rested=True,rows=a.geometry(scene))
            s["room"]["gates"] = a.gates(scene)
            full = snapshot(scene,p.ARMADA)
            s.update(progress={**full["progress"],**s["progress"]},bag=full["bag"],journal=full["journal"])
            handoff = p.resume(s)
            self.assertEqual(handoff["module"],planner,handoff)
            if scene==p.S2:
                self.assertTrue(armada.plan(s,{}).startswith("STOP"))
            module = armada if scene==p.S1 else ship
            command = module.plan(s,handoff["options"])
            self.assertTrue(command.startswith("here="+scene+" "),command)


class MetadataTests(unittest.TestCase):
    def test_public_gate_pairs(self):
        with (LAB / "Atlas" / "gates.csv").open(encoding="utf-8-sig", newline="") as f:
            gates = list(csv.DictReader(f))
        for path in (*p.WALKS, p.SHIP, p.EXIT[:3], (p.S3, p.S2)):
            for a, b in zip(path, path[1:]):
                gate = p._gate(a, b)
                self.assertTrue(any(g["room"] == b and g["name"] == gate["entry"]
                                    and g["target"] == a and g["entry"] == gate["name"] for g in gates))
        for row in p._atlas("travel")["sub"]:
            if row["room"] != p.ISLAND:
                self.assertEqual(p._gate(row["room"], p.SUB)["entry"], "top1")

    def test_script_exits_and_conditions(self):
        layers = p._atlas("layers")
        invasion, = layers[p.TOWN]["layers"]
        self.assertEqual(invasion["target"], p.RAID)
        self.assertFalse(invasion["reposition"])
        self.assertEqual(set(invasion["fields"][0]), {p.SUB_OK, p.CREST, p.ASSAULT})
        self.assertEqual({o["field"] for o in layers[p.C11]["flags"]}, {p.CREW})
        self.assertEqual(p._script(p.S3, p.ESCAPE, "")["entry"], "door_escape")
        self.assertEqual(p._script(p.ESCAPE, p.ISLAND, "")["entry"], "door_arrive")
        self.assertIn("door_arrive", {o["name"] for o in p._atlas("rooms")[p.ISLAND]["gates"]})

    @unittest.skipUnless((LAB / "Bay" / "rooms.jsonl").is_file(), "本地场景交叉核对数据未随公开版分发")
    def test_local_cannon_and_plate_anchors(self):
        data = (LAB / "Bay" / "rooms.jsonl").read_text(encoding="utf-8-sig")
        rooms = {o["sc"]: o for o in map(json.loads, data.splitlines())}
        self.assertEqual(set(p.CANNONS), {(x, y) for name, x, y, _ in rooms[p.FLEET]["keys"]
                                         if name.startswith("Pirate_Cannon_Mounted")})
        plate, = (r for r in rooms[p.S6]["keys"] if r[0] == "Plate")
        self.assertEqual(p._via(p.S6, p.S5, {"progress": {}})[0]["xy"], plate[1:3])
        self.assertIn("bay_ship_glow_door", plate[3])
        for path in (*p.WALKS, p.SHIP, p.EXIT[:3]):
            for a, b in zip(path, path[1:]):
                edge = p._gate(a, b)
                self.assertIn([edge["name"], b, edge["entry"], *[round(n, 1) for n in edge["xy"]]], rooms[a]["pts"])

    @unittest.skipUnless((LAB / "Atlas" / "terrain" / "Bay_Cave_11.json").is_file(), "仅本地提供地形数据")
    def test_local_pickup_id(self):
        markers = p._atlas("terrain/Bay_Cave_11")["markers"]
        self.assertTrue(any(m.get("item") == p.STONE and m["x"] == 170.37 and m["y"] == 51.79 for m in markers))

    def test_requested_fields(self):
        terms = p.OBSERVE.split("read=")[1].lower().split(",")
        for k in (*FLAGS, p.MAP, p.BATTLE, "BayTownAssaultIsActive", "respawnScene"):
            self.assertTrue(any(f in k.lower() for f in terms), k)


if __name__ == "__main__":
    unittest.main()
