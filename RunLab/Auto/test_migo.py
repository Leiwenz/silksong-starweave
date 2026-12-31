"""Migo route tests. Snapshots never enter a controller or a game process."""
from copy import deepcopy
import csv
import itertools
import json
from pathlib import Path
import re
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from Auto import migo as g

P = g.pirates
ARCHIVE = LAB / "proof" / "live"
FRAMES = itertools.count(1)


def box(name, bounds, trigger=False):
    return dict(name=name, bounds=bounds, trigger=trigger, layer="Hero Detector" if trigger else "Terrain",
                hazard=False, oneway=False, paths=None)


def snapshot(scene=g.HALL, *, x=51.7, y=54.57, port=P.F1, ready=True, flags="G", prompt=True,
             form="Alive", speech="Meet Ready", stone=False, **progress):
    name = g.NAMES.get(form, "none")
    npc_x = 51.73 if form == "Alive" else 52.71
    xy = f"{x},{y}"
    raw = (f"{scene} PLAYING {xy} hp10/10 silk12 geo515 Hunter_v3 "
           + ("ok" if ready else "lock") + (" g>" if "G" in flags else " air>"))
    state = dict(scene=scene, state=raw, frame=next(FRAMES), id="local", flags=flags,
                 xy=xy, velocity="0,0", autoPaused=False, key="", current="", remaining=0, connected=True)
    player = dict(mode="Off", hasDoubleJump=True, hasWalljump=True, hasDash=True, respawnScene=g.SUB)
    near = dict(scene=scene, status=raw, here=xy, prompt=prompt, active=[], samples=[], up=57.4)
    p = dict(UnlockedBaySubmersible=True, HeroCorpseMoneyPool=0, bayFort08_battleCompleted=True,
             completedMemory_seafarer=True, defeatedBayTownAssault=True, BayTownAssaultIsActive=False,
             DiscoveredLocation_Fort=True, DiscoveredLocation_DeepCave=False, DiscoveredLocation_Armada=False,
             defeatedKelpPirateCrew=False, collectedPirateLodestone=False, destroyedBayGalleonEngine=False,
             BaySubEnteredFromScene=port, BaySubmersibleDidFirstTravel=True, BaySubmersibleLocation=6 if port == P.F1 else 20,
             Bay_Fort_06_shortcut_progress=1.0, hasSuperJump=True, respawnScene=g.SUB,
             respawnMarkerName="RestBench", smeebug_met=True, smeebugTaskConvo=True,
             smeebugSeafarerConvo=False, smeebugRequestedLodestone=False, smeebugOfferedQuest=False)
    p.update(progress)
    if scene == g.HALL:
        gates = [dict(name="left1", xy="-.5,5", to=P.F6, gate="right1", closed=False, door=False)]
        fsms = f"0.00,0.00 Bay Smeebug Scene|State Control|{form}\n"
        rows = [box("ground", [0, 0, 33, 3]), box("ledge", [33, 0, 46, 2]), box("floor", [20.36, 52, 59, 53])]
        if form in g.NAMES:
            fsms += f"{npc_x},54.8 Bay Smeebug Scene/{form}/{name}|Dialogue|{speech}\n"
            near["active"].append(f"{npc_x},54.8 {name}|Dialogue|{speech}")
            rows.append(box(name, [npc_x-4, 52.96, npc_x+4, 53.5], True))
    elif scene == g.SUB:
        fsms = "27.79,7.84 Machine|Control|Idle\n"
        gates = [dict(name="top1", xy="22,13.5", to=port, gate="bot_sub", closed=False, door=False)]
        rows = [box("floor", [18, 5.86, 28.16, 6.86])]
    else:
        fsms = "46.30,7.7 Ocean Parent/submersible_outer|Control|Outside\n"
        gates = [dict(name="bot_sub", xy="44.76,8.24", to=g.SUB, gate="top1", closed=True, door=False)]
        rows = [box("Open Range", [40.8, 10.6, 47.5, 18.9], True), box("floor", [92, 8, 136, 9])]
    room = dict(scene=scene, state=raw, movement="native", player=player, foes=[], gates=gates)
    items = [dict(name=P.STONE, n=1)] if stone else []
    return dict(state=state, room=room, near=near, progress=p, map=dict(room=scene, rows=rows),
                fsms=fsms, bag=dict(items=items), shapes="", last="")


def refresh(s):
    s = deepcopy(s)
    s["state"]["frame"] = next(FRAMES)
    return s


def delivery(**values):
    return snapshot(DiscoveredLocation_DeepCave=True, defeatedKelpPirateCrew=True, **values)


def attacker(s, wave=1, name="Bay Pirate Hookshot", state="Slash Antic", point="50.3,54.7", hp=85):
    s["room"]["foes"].append(dict(name=name, xy=point, hp=hp, live=True))
    s["fsms"] += f"{point} Bay Smeebug Scene/Alive/Battle Scene/Wave {wave}/{name}|Control|{state}\n"
    return s


class Decisions(unittest.TestCase):
    def action(self, s, memory, text):
        original = deepcopy(s)
        cmd = g.plan(s, memory)
        self.assertEqual(original, s)
        self.assertTrue(cmd.startswith("here=" + s["state"]["scene"] + " "), cmd)
        self.assertIn(text, cmd)
        total = 0
        for w in cmd.split()[1:]:
            if w in ("normal", "trace") or w.startswith("check="):
                continue
            part = re.fullmatch(r"(\d+):(-|[lrudjcabz]+|\*[lrudj]*|[%~][0-9.,c]+)(?::[\w=<>.]+)?", w)
            self.assertIsNotNone(part, w)
            self.assertTrue(0 < int(part[1]) <= 8000)
            total += int(part[1])
        self.assertTrue(0 < total <= 12000)
        return cmd

    def stop(self, s, m=None):
        answer = g.plan(s, {} if m is None else m)
        self.assertTrue(answer.startswith("STOP "), answer)
        return answer

    def test_progress_is_not_a_conversation_count(self):
        for phase, s in (("prerequisites", snapshot(completedMemory_seafarer=False, defeatedBayTownAssault=False)),
                         ("port", snapshot(defeatedBayTownAssault=False)),
                         ("port", snapshot(BayTownAssaultIsActive=True)),
                         ("request", snapshot(smeebugRequestedLodestone=True, smeebugOfferedQuest=True,
                                              smeebugSeafarerConvo=True, smeebugSentQuest=True)),
                         ("depths", snapshot(DiscoveredLocation_DeepCave=True)),
                         ("pickup", delivery()), ("deliver", delivery(stone=True)),
                         ("deliver", delivery(collectedPirateLodestone=True)),
                         ("unlocked", delivery(DiscoveredLocation_Armada=True))):
            self.assertEqual(g.progress(s)["phase"], phase)
        self.stop(snapshot(completedMemory_seafarer=False, defeatedBayTownAssault=False))

    def test_do_not_repeat_pre_port_visit(self):
        s = snapshot(x=21.12, defeatedBayTownAssault=False)
        self.action(s, {}, "~18.74")
        self.assertEqual(g.progress(s)["visit"], False)
        opts = {}
        s = snapshot(g.TOWN, x=118, y=10.55, port=g.TOWN, defeatedBayTownAssault=False, BayTownAssaultIsActive=True)
        self.action(s, opts, "510:-")
        self.action(snapshot(g.TOWN, x=48.47, y=11.78, port=g.TOWN), opts, "510:-")
        self.action(snapshot(g.TOWN, x=48.47, y=11.78, port=g.TOWN), opts, "~44.76:scene")
        self.action(snapshot(g.SUB, x=22, y=8.43, port=g.TOWN), opts, "~24.1")
        self.action(snapshot(g.SUB, x=24, y=8.43, port=g.TOWN), opts, "92:u")
        self.action(snapshot(g.SUB, x=23.94, y=8.73, port=g.TOWN, ready=False, flags="F"), opts, "~27.12")
        self.assertTrue(opts["migo"]["port_done"])
        self.assertEqual(opts["migo"]["sail_fort"]["target"], "PirateCove")

    def test_seafarer_hall_entry_and_live_detector(self):
        self.action(snapshot(x=2.14, y=4.57), {}, "~41.03")
        s = snapshot(x=18.74, y=4.57, respawnScene=g.HALL, respawnMarkerName="RestBench (1)")
        self.action(s, {}, "4550:%55")
        self.action(snapshot(x=22.87, prompt=False), {}, "~51.73")
        self.action(snapshot(x=22.87, form="Working", prompt=False), {}, "~52.71")
        self.action(snapshot(form="Working"), {}, "70:u")
        s = snapshot()
        s["near"]["active"].clear()
        self.action(s, {}, "520:-")

    def test_migo_request_requires_new_destination(self):
        opts = {}
        self.action(snapshot(), opts, "70:u")
        self.action(snapshot(ready=False, speech="Task Convo"), opts, "70:z")
        self.action(snapshot(smeebugRequestedLodestone=True), opts, "520:-")
        self.action(snapshot(smeebugRequestedLodestone=True), opts, "70:u")
        self.action(snapshot(ready=False, speech="BAY_SMEEBUG_2", DiscoveredLocation_DeepCave=True), opts, "70:z")
        unlocked = snapshot(DiscoveredLocation_DeepCave=True)
        self.action(unlocked, opts, "520:-")
        self.action(refresh(unlocked), opts, "520:-")
        self.assertEqual(g.plan(refresh(unlocked), opts), "DONE")

    def test_no_unowned_or_ambiguous_confirm(self):
        self.action(snapshot(ready=False, speech="Task Convo"), {}, "520:-")
        for text in ("Offer", "Yes No", "Confirm", "Choice", "Unknown State"):
            opts = {}
            self.action(snapshot(), opts, "70:u")
            self.stop(snapshot(ready=False, speech=text), opts)
        opts = {}
        self.action(snapshot(), opts, "70:u")
        self.stop(snapshot(form="Working", ready=False, speech="Convo"), opts)
        self.stop(snapshot(form="Dead"))
        s = snapshot()
        s["fsms"] += "52.71,54.80 Bay Smeebug Scene/Working/Bay Smeebug (Working)|Dialogue|Idle\n"
        self.stop(s)
        s = snapshot()
        s["map"]["rows"].append(s["map"]["rows"][-1])
        self.stop(s)

    def test_pickup_not_kill_and_no_unneeded_journey(self):
        self.stop(delivery())
        self.stop(snapshot(DiscoveredLocation_DeepCave=True), {"goal": "armada"})
        self.stop(snapshot(stone=True))
        self.stop(snapshot(defeatedBayTownAssault=False, DiscoveredLocation_DeepCave=True))
        self.stop(snapshot(DiscoveredLocation_Armada=True))
        self.stop(delivery(stone=True), {"goal": "migo", "finish": "sail"})
        self.stop(delivery(stone=True), {"goal": "migo", "finish": "rest"})
        s = delivery(stone=True)
        s["bag"]["items"][0]["n"] = True
        self.stop(s)
        s = delivery(stone=True)
        s["journal"] = dict(all=258, complete=257, entries=[dict(name=P.DREAD, have=0, want=1)])
        self.stop(s)

    def test_consumed_stone_stays_on_site_through_defence(self):
        opts = {}
        self.action(delivery(stone=True), opts, "70:u")
        self.action(delivery(ready=False, speech="Task Convo"), opts, "70:z")
        self.action(attacker(delivery(prompt=False), state="Jump In Setup"), opts, "520:-")
        self.action(attacker(delivery(prompt=False)), opts, "565:*")
        self.action(delivery(form="Working"), opts, "520:-")
        self.action(delivery(form="Working"), opts, "70:u")
        self.action(delivery(form="Working", ready=False, speech="Talk 2", DiscoveredLocation_Armada=True), opts, "70:z")
        open_port = delivery(form="Working", DiscoveredLocation_Armada=True)
        self.action(open_port, opts, "520:-")
        self.action(refresh(open_port), opts, "520:-")
        self.assertEqual(g.plan(refresh(open_port), opts), "DONE")
        self.assertEqual(opts["migo"]["target"], "armada")
        self.assertNotIn("to_sub", opts["migo"])

    def test_no_early_departure_during_raid(self):
        opts = {"finish": "rest"}
        s = delivery(DiscoveredLocation_Armada=True, prompt=False)
        s["map"]["rows"].append(box("Battle Gate Bay", [28.8, 52.9, 30.1, 57.9]))
        self.action(s, opts, "520:-")
        s = attacker(delivery(DiscoveredLocation_Armada=True, prompt=False), name="Bay Pirate Bomber")
        self.action(s, opts, "565:*")
        self.assertNotIn("to_sub", opts["migo"])
        self.action(delivery(DiscoveredLocation_Armada=True), opts, "520:-")
        self.action(delivery(DiscoveredLocation_Armada=True), opts, "520:-")
        self.action(delivery(x=21.12, DiscoveredLocation_Armada=True), opts, "~18.74")

    def test_lodestone_scene_prop_and_gulls_do_not_count(self):
        s = delivery(stone=True)
        s["room"]["foes"].append(dict(name="Bay Gull Small", hp=40, live=True, xy="31.14,73.18"))
        s["fsms"] += "37.40,55.80 Bay Smeebug Scene/Alive/Bay Pirate Boss Lodestone|Control|Idle\n"
        self.assertFalse(g.hall(s)["enemies"])
        self.action(s, {}, "70:u")
        s = attacker(delivery(stone=True, prompt=False), name="Bay Pirate Crab", point="52,54")
        s = attacker(s, name="Bay Pirate Cannon", point="34.8,58", state="Fly In Ready")
        self.assertEqual(len(g.hall(s)["enemies"]), 1)
        self.assertEqual(len(g.hall(s)["staged"]), 1)
        s["room"]["foes"][0]["xy"] = "30,54"
        self.action(s, {}, "520:-")

    def test_voyage_target_is_updated_without_an_extra_fort_visit(self):
        for cave, target in ((False, "PirateCove"), (True, "KelpCaves")):
            s = snapshot(g.SUB, x=27.12, y=8.43, port=g.TOWN, DiscoveredLocation_DeepCave=cave)
            m = {"finish": "sail"}
            self.action(s, m, "65:u")
            key = "depart" if cave else "sail_fort"
            self.assertEqual(m["migo"][key]["target"], target)
            s = refresh(s)
            s["state"]["state"] = s["state"]["state"].replace(" ok ", " lock ")
            self.assertIn("截图", self.stop(s, m))
        m = {"finish": "sail"}
        s = delivery(scene=g.SUB, x=27.12, y=8.43, DiscoveredLocation_Armada=True)
        self.action(s, m, "65:u")
        self.assertEqual(m["migo"]["depart"]["target"], "Armada")
        s["progress"]["destroyedBayGalleonEngine"] = True
        self.stop(s, {"finish": "sail"})

    def test_sail_requires_an_actual_matching_berth_before_climbing(self):
        m = {}
        self.action(snapshot(g.SUB, x=22, y=8.43), m, "443:j")
        not_fort = snapshot(P.F1, x=332.8, y=10.28, port=g.TOWN)
        self.stop(not_fort, m)
        self.assertNotIn("to_hall", m["migo"])

    def test_observe_union_and_known_plan_shapes(self):
        words = g.OBSERVE.split()
        base = {"room", "near", "scan", "map", "bag", "journal"}
        self.assertEqual(set(words[:-1]), base)
        self.assertRegex(words[-1], r"^read=[A-Za-z0-9_,]+$")
        terms = words[-1][5:].casefold().split(",")
        for key in (P.SUB_OK, P.CREST, P.BATTLE, P.ASSAULT, P.ARMADA, P.DEPTHS, P.CREW, P.TAKEN,
                    P.ENGINE, g.assault.ACTIVE, "BaySubEnteredFromScene", "BaySubmersibleLocation",
                    "Bay_Fort_06_shortcut_progress", "HeroCorpseMoneyPool", *g.DIALOGUE_FLAGS):
            self.assertTrue(any(term in key.casefold() for term in terms), key)
        self.assertEqual(g.DESTINATIONS["armada"][1], g.voyage.TARGETS["Armada"].scene)
        self.assertEqual(g.DESTINATIONS["migo"][1], g.voyage.TARGETS["KelpCaves"].scene)

    def test_guards_and_stale_progress(self):
        for group, patch in [("state", {"key": "u"}), ("state", {"current": "300:r"}),
                             ("state", {"remaining": 2}), ("state", {"connected": False}),
                             ("state", {"flags": "G!"}), ("room", {"movement": ""}),
                             ("progress", {P.ASSAULT: 1}), ("progress", {g.TAKEN: None}),
                             ("progress", {"HeroCorpseMoneyPool": 4}), ("near", {"here": "0,0"}),
                             ("map", {"room": "Bay_01"})]:
            s = snapshot()
            s[group].update(patch)
            self.stop(s)
        s = snapshot()
        s["room"]["player"]["mode"] = "SteelSoul"
        self.stop(s)
        for signal in ("manual menu", "route stopped", "safety", "disconnect", "timeout"):
            s = snapshot()
            s["last"] = signal
            self.stop(s)
        s = snapshot()
        s["state"]["state"] = s["state"]["state"].replace("PLAYING", "PAUSED/pause")
        self.stop(s)
        m, s = {}, snapshot()
        self.action(s, m, "70:u")
        self.stop(s, m)
        m = {}
        self.action(snapshot(DiscoveredLocation_DeepCave=True), m, "520:-")
        self.stop(snapshot(), m)
        self.stop(snapshot("Bay_Treasure_Island"))
        self.stop(snapshot(), {"goal": "escort_unlock"})


def record(filename):
    return json.loads((ARCHIVE / filename).read_text(encoding="utf-8-sig"))


def optional(*paths):
    return unittest.skipUnless(all(p.is_file() for p in paths), "optional offline evidence absent")


class Evidence(unittest.TestCase):
    @optional(*(ARCHIVE / name for name in ("fort12-fsms.txt", "fort12-map.json", "fort12-room.json")))
    def test_first_visit_position_is_dynamic(self):
        s = dict(room=record("fort12-room.json"), map=record("fort12-map.json"),
                 fsms=(ARCHIVE / "fort12-fsms.txt").read_text(encoding="utf-8-sig"))
        status = g.hall(s)
        self.assertEqual(status["form"], "Alive")
        self.assertEqual(status["npc"]["pos"], (51.73, 54.8))
        self.assertEqual(status["npc"]["text"], "Meet Ready")
        self.assertEqual(status["npc"]["target"], 51.74)
        self.assertEqual(status["enemies"], [])
        self.assertFalse(status["gate"])

    @optional(*(ARCHIVE / name for name in ("migo-met-progress.json", "fort08-shrine-progress.json",
                                             "migo-met-room.json", "migo-task.csv")))
    def test_met_then_task_does_not_open_the_chart(self):
        early = record("migo-met-progress.json")
        late = record("fort08-shrine-progress.json")
        self.assertTrue(early["smeebug_met"])
        self.assertFalse(early["smeebugTaskConvo"])
        self.assertTrue(late["smeebugTaskConvo"])
        for p in (early, late):
            self.assertFalse(p[P.ASSAULT])
            self.assertFalse(p[P.DEPTHS])
            self.assertFalse(p[P.ARMADA])
            self.assertFalse(p["smeebugRequestedLodestone"])
        self.assertIn("44.04,54.57", record("migo-met-room.json")["state"])
        with (ARCHIVE / "migo-task.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertTrue(any(row["key"] == "z" and row["x"] == "44.67" for row in rows))

    @optional(*(P.ATLAS / name for name in ("rooms.json", "travel.json", "special.json")))
    def test_pirates_next_step_interface(self):
        for data, phase, route in ((snapshot(), "request", "meego"), (snapshot(form="Working"), "request", "meego"),
                                  (delivery(stone=True), "deliver", "deliver"), (delivery(), "pickup", "pickup"),
                                  (snapshot(DiscoveredLocation_DeepCave=True), "depths", "dreadclaw"),
                                  (delivery(DiscoveredLocation_Armada=True), "unlocked", "sail")):
            original = deepcopy(data)
            report = g.advice(data)
            self.assertEqual(data, original)
            self.assertEqual(report["phase"], phase)
            self.assertEqual(report["pirates"]["phase"], route)
        self.assertEqual(g.advice(snapshot(form="Working"))["pirates"]["route"][0]["name"],
                         "Bay Smeebug (Working)")

    @optional(P.ATLAS / "terrain" / "Bay_Fort_12.json")
    def test_all_hall_pirate_markers_are_initially_off(self):
        t = json.loads((P.ATLAS / "terrain" / "Bay_Fort_12.json").read_text(encoding="utf-8-sig"))
        enemies = [row for row in t["markers"] if row["kind"] == "health"
                   and row["name"].startswith("Bay Pirate ")]
        self.assertEqual(len(enemies), 10)
        for r in enemies:
            self.assertFalse(r["active"])
            self.assertRegex(r["name"], g.ACTOR)
        self.assertNotIn("Bay Pirate Boss Lodestone", {r["name"] for r in enemies})


if __name__ == "__main__":
    unittest.main()
