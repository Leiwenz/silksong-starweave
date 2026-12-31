"""Offline synthetic decisions plus optional Atlas and archived-wave checks."""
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
from Auto import assault as a

ATLAS = LAB / "Atlas"
ARCHIVE = LAB / "proof" / "live"
FRAMES = itertools.count(1)


def box(name, *bounds):
    return dict(name=name, layer="Terrain", trigger=False, bounds=bounds, paths=None, oneway=False, hazard=False)


def snapshot(x=118, y=10.55, *, scene=a.TOWN, completed=False, active=False, hp=10,
             flags="G", lock=False, prompt=False, marker=None):
    inside = scene == a.SUB
    xy = f"{x},{y}"
    raw = (f"{scene} PLAYING {xy} hp{hp}/10 silk8 geo123 Seafarer " + ("lock" if lock else "ok")
           + (" g>" if "G" in flags else " air>"))
    gate = (dict(name="top1", xy="22,13.5", to=a.TOWN, gate="bot_sub", door=False, closed=False)
            if inside else dict(name="bot_sub", xy="44.76,8.24", to=a.SUB, gate="top1", door=False, closed=True))
    # Static test platforms follow the published coordinate convention, with
    # no implied activation of the two conditional lifts or the post-attack NPCs.
    rows = [
        box("terrain collider front", 46.089, 9.345, 50.928, 10.005),
        box("terrain collider", 47.12, 9.26, 49.82, 10.06),
        box("terrain collider (9)", 41.15, 19.0, 65.84, 20.22),
        box("terrain collider (11)", 56.801, 6.961, 67.174, 8.06),
        box("terrain collider (10)", 73.25, 10.92, 82.37, 12.02),
        box("terrain collider", 75.015, 19.29, 81.07, 20.44),
        box("Chunk", 92, 8, 136, 9),
        box("terrain collider (8)", 133, 6.95, 157.57, 8.009),
        dict(name="Open Range", layer="Hero Detector", trigger=True, bounds=[40.8, 10.6, 47.5, 18.9]),
    ]
    respawn = marker or a.SUB
    return {
        "state": dict(state=raw, xy=xy, frame=next(FRAMES), scene=scene, id="sample", velocity="0,0",
                      flags=flags, connected=True, remaining=0, current="", key="", autoPaused=False),
        "room": dict(state=raw, scene=scene, movement="native", gates=[gate], foes=[],
                     player=dict(mode="Off", hasDoubleJump=True, hasDash=True, respawnScene=respawn)),
        "near": dict(scene=scene, here=xy, prompt=prompt, samples=[], active=[], status=raw),
        "progress": dict(defeatedBayTownAssault=completed, BayTownAssaultIsActive=active,
                         completedMemory_seafarer=True, UnlockedBaySubmersible=True,
                         BaySubEnteredFromScene=a.TOWN, BaySubmersibleLocation=27,
                         HeroCorpseMoneyPool=0, respawnScene=respawn, respawnMarkerName="RestBench"),
        "map": dict(room=scene, rows=rows),
        "fsms": "46.30,7.70 Ocean Parent/submersible_outer|Control|Outside\n", "shapes": "", "last": "",
    }


def enemy(s, wave=1, name="Bay Pirate Hookshot", action="Slash", xy="120.5,10.7", hp=85):
    s["room"]["foes"].append(dict(name=name, hp=hp, xy=xy, live=True))
    s["fsms"] += f"{xy} Battle Scene/Wave {wave}/{name}|Control|{action}\n"
    return s


def outro(s, name=a.NPC, action="Ready", point="124.78,11.96"):
    s["fsms"] += f"{point} Battle Scene/Wave 4/Bay Pirate Boss/{name}|Dialogue|{action}\n"
    s["near"]["active"].append(f"{point} {name}|Dialogue|{action}")
    return s


def fresh(s):
    s = deepcopy(s)
    s["state"]["frame"] = next(FRAMES)
    return s


class Decisions(unittest.TestCase):
    def action(self, s, m, fragment):
        old = deepcopy(s)
        cmd = a.plan(s, m)
        self.assertEqual(s, old)
        self.assertTrue(cmd.startswith("here=" + s["state"]["scene"] + " "), cmd)
        self.assertIn(fragment, cmd)
        total = 0
        for word in cmd.split()[1:]:
            if word in ("normal", "trace") or word.startswith("check="):
                continue
            match = re.fullmatch(r"(\d+):(-|[lrudjcabz]+|\*[lrudj]*|~[0-9.,c]+)(?::[\w=<>.]+)?", word)
            self.assertIsNotNone(match, word)
            self.assertTrue(0 < int(match[1]) <= 8000)
            total += int(match[1])
        self.assertTrue(0 < total <= 12000)
        return cmd

    def stopped(self, s, m=None):
        cmd = a.plan(s, {} if m is None else m)
        self.assertTrue(cmd.startswith("STOP "), cmd)
        return cmd

    def test_base_and_additive_wave(self):
        for scene in (a.TOWN, a.OVERLAY):
            s = enemy(snapshot(scene=scene, active=True))
            enemy(s, 2, "Bay Pirate Cannon", "Fly In Ready", "112.6,16.4", 60)
            enemy(s, 4, a.CAPTAIN, "Jump In Setup", "124.78,11.96", 400)
            report = a.assess(s)
            self.assertEqual(report["phase"], "wave")
            self.assertEqual(len(report["staged"]), 2)
            self.assertEqual(report["actors"][0]["hp"], 85)
            self.action(s, {}, "610:*")

    def test_crew_and_captain_are_distinct(self):
        s = enemy(snapshot(active=True), 4, a.CAPTAIN, "Dive", "119,16.3", 400)
        self.assertEqual(a.assess(s)["phase"], "captain")
        self.action(s, {}, "*uj")
        s = enemy(snapshot(), 3, a.CAPTAIN)
        self.assertEqual(a.assess(s)["phase"], "unmatched")
        s = enemy(snapshot(), 2, "Bay Pirate Hook Fly Variant", "Fly Aggro", "131,16", 50)
        self.action(s, {}, "380:*r")
        s = enemy(snapshot(), 1, "Bay Pirate Cannonball(Clone)", "Explode")
        self.assertFalse(a.assess(s)["actors"])
        s = enemy(snapshot(), 1, "Bay Pirate Unknown")
        self.assertEqual(a.assess(s)["phase"], "unmatched")

    def test_staged_not_eligible_even_if_alive(self):
        s = enemy(snapshot(), 1, "Bay Pirate Cannon", "Fly In Ready", "112.63,16.37", 60)
        enemy(s, 2, "Bay Pirate Cannon", "Fly Aggro", "129.9,16.37", 39)
        r = a.assess(s)
        self.assertEqual([x["hp"] for x in r["actors"]], [39])
        self.assertEqual([x["hp"] for x in r["staged"]], [60])
        s = enemy(snapshot(), 1, "Bay Pirate Cannon", "Fly In Ready", "112.63,16.37", 60)
        s["fsms"] += "112.63,16.37 Battle Scene/Wave 1/Bay Pirate Cannon|Fly Anim|Fly Anim\n"
        self.assertEqual(a.assess(s)["phase"], "waiting")
        self.action(s, {}, "510:-")
        s["room"]["foes"][0]["xy"] = "119.5,15.2"
        self.assertEqual(a.assess(s)["phase"], "unmatched")

    def test_no_completion_from_wave_gaps_or_finale(self):
        s = snapshot(active=True)
        s["progress"].update(bayPirateBossDefeated_posX=124.8, bayPirateBossFinalEncountered=True,
                             upgradedSeafarerCrest=True, DiscoveredLocation_DeepCave=True)
        self.assertEqual(a.assess(s)["phase"], "waiting")
        self.action(s, {}, "510:-")
        self.stopped(snapshot(scene="Bay_Treasure_Island", completed=True))
        self.stopped(snapshot(scene="Bay_Fort_08", completed=True))
        self.stopped(snapshot(scene="Bay_01_boss_old", completed=True))

    def test_ongoing_overlay_prevents_clear(self):
        for s in (snapshot(completed=True, active=True), snapshot(completed=True, scene=a.OVERLAY),
                  enemy(snapshot(completed=True)), outro(snapshot(completed=True))):
            self.assertEqual(a.assess(s)["phase"], "settling")
            self.action(s, {}, "510:-")
        s = snapshot(completed=True)
        s["map"]["rows"].append(box("Battle Gate Bay", 93, 9, 96, 15))
        self.assertEqual(a.assess(s)["phase"], "settling")
        s = snapshot(completed=True)
        s["fsms"] += "95.50,11.20 Battle Scene/Gates/Battle Gate Bay|BG Control|Double Close"
        self.assertEqual(a.assess(s)["phase"], "settling")
        s = snapshot(completed=True)
        s["fsms"] += "124.78,11.96 Battle Scene/Wave 4/Bay Pirate Boss|Control|Swipe"
        self.assertEqual(a.assess(s)["phase"], "settling")

    def test_clear_needs_two_distinct_unlocked_observations(self):
        s, m = snapshot(completed=True), {}
        self.action(s, m, "510:-")
        self.stopped(s, m)
        m = {}
        self.action(s, m, "510:-")
        self.action(snapshot(completed=True, active=True), m, "510:-")
        self.action(fresh(s), m, "510:-")
        self.assertEqual(a.plan(fresh(s), m), "DONE")
        m = {}
        self.action(snapshot(completed=True), m, "510:-")
        self.stopped(snapshot(), m)
        s = snapshot(completed=True, lock=True)
        self.action(s, {}, "510:-")

    def test_postfight_dialogue_is_bound_to_its_own_event(self):
        s = outro(snapshot(124.8, prompt=True, active=True))
        m = {}
        self.action(s, m, "70:u")
        locked = outro(snapshot(124.8, lock=True, active=True), action="BAY_ASSAULT_OUTRO_1")
        self.action(locked, m, "70:z")
        self.stopped(fresh(locked), m)
        self.stopped(fresh(locked))
        self.stopped(outro(snapshot(124.8, active=True, prompt=False)))
        self.stopped(outro(snapshot(124.8, active=True, prompt=True), point="250,11"))
        s = outro(snapshot(124.8, prompt=True, active=True))
        s["near"]["active"].clear()
        self.stopped(s)
        for other in a.CONFLICTS:
            conflict = outro(outro(snapshot(124.8, prompt=True)), other)
            self.assertEqual(a.assess(conflict)["phase"], "ambiguous")
            self.stopped(conflict)
        same_xy = outro(snapshot(124.8, prompt=True), name="Final Defeat NPC")
        self.assertNotEqual(a.assess(same_xy)["phase"], "outro")
        self.action(same_xy, {}, "510:-")

    def test_no_submit_during_unknown_conversation(self):
        m = {}
        self.action(outro(snapshot(124.8, prompt=True)), m, "70:u")
        self.stopped(outro(snapshot(124.8, lock=True), action="Choice"), m)
        self.stopped(enemy(snapshot(active=True, prompt=True)))
        s = outro(snapshot(124.8, prompt=True))
        s["near"]["active"].append("124.78,11.96 Crest Get Shrine|Control|Ready")
        self.stopped(s)

    def test_prompt_goals_and_distinct_benches(self):
        for goal, x, line in (("greeter", 113.18, "113.18,10.63 Hermit Man|Dialogue|Ready"),
                              ("wishwall", 122.36, "122.36,12.63 Quest_Board Bay Variant|Control|Ready")):
            s = snapshot(x, completed=True, prompt=True)
            s["near"]["active"].append(line)
            m = {"goal": goal}
            self.action(s, m, "510:-")
            self.assertEqual(a.plan(fresh(s), m), "DONE")
        s = snapshot(122.36, completed=True, prompt=True)
        s["near"]["active"].append("122.36,12.63 Quest_Board Bay Broken Variant|Control|Ready")
        m = {"goal": "wishwall"}
        self.action(s, m, "510:-")
        self.stopped(fresh(s), m)
        s, m = snapshot(103.22, completed=True, prompt=True), {"goal": "town_rest"}
        s["shapes"] = "Hero Detector* 102,9 104,12 pirate states/post/square regular after/RestBench/Interact"
        self.action(s, m, "510:-")
        self.action(fresh(s), m, "80:u")
        seat = snapshot(103.22, 10.9, completed=True, lock=True, flags="F", marker=a.TOWN)
        seat["shapes"] = s["shapes"]
        wrong = fresh(seat)
        wrong["progress"]["respawnMarkerName"] = "RestBench_Boat"
        self.action(wrong, deepcopy(m), "510:-")
        self.assertEqual(a.plan(fresh(seat), m), "DONE")

    def test_approach_uses_current_geometry(self):
        for x, y, part in [(48.47, 11.61, "~49."), (49.415, 11.61, "480:rj"),
                           (58.4, 9.61, "~66."), (66.51, 9.61, "200:rj"),
                           (81.7, 13.57, "360:rj"), (93.64, 10.55, "~108.5")]:
            self.action(snapshot(x, y), {}, part)
        s = snapshot(66.51, 9.61)
        s["map"]["rows"] = [box("missing support", 0, 1, 2, 3)]
        self.stopped(s)
        s = snapshot(48.47, 11.61)
        s["room"]["gates"].clear()
        self.stopped(s)

    def test_verified_return_to_sub_and_rest(self):
        m = {"goal": "sub_rest"}
        self.action(snapshot(completed=True), m, "510:-")
        self.action(snapshot(completed=True), m, "~99.2")
        self.action(snapshot(99.2, completed=True), m, "~95.8")
        self.action(snapshot(92.665, completed=True), m, "360:lj")
        self.action(snapshot(73.916, 13.57, completed=True), m, "480:lj")
        self.action(snapshot(57.206, 9.61, completed=True), m, "480:lj")
        deck = snapshot(48.5, 11.61, completed=True)
        self.action(deck, m, "~44.76:scene")
        self.action(snapshot(22, 8.43, completed=True, scene=a.SUB), m, "~24.1")
        self.action(snapshot(24, 8.43, completed=True, scene=a.SUB, prompt=True), m, "92:u")
        seated = snapshot(23.94, 8.73, scene=a.SUB, flags="F", lock=True, completed=True)
        self.assertEqual(a.plan(seated, m), "DONE")

    def test_mooring_requires_real_gate_not_boat(self):
        s = snapshot(completed=True)
        self.assertEqual(a.dock(s), (44.76, 8.24))
        for change in ({"name": "door_arriveByBoat"}, {"name": "door_fastTravelExit"},
                       {"xy": "329.1,7.3"}, {"to": a.TOWN}, {"closed": None}, {"gate": "bot_sub"}):
            data = deepcopy(s)
            data["room"]["gates"][0].update(change)
            self.assertIsNone(a.dock(data))
        s["progress"]["BaySubmersibleLocation"] = 6
        self.assertIsNone(a.dock(s))
        m = {"goal": "sub"}
        self.action(s, m, "510:-")
        self.stopped(fresh(s), m)
        wrong = snapshot(22, 8.43, scene=a.SUB, completed=True)
        wrong["progress"]["BaySubEnteredFromScene"] = "Bay_Fort_01"
        self.stopped(wrong, {"goal": "sub_rest"})

    def test_wait_and_damage_limits(self):
        m = {}
        for _ in range(8):
            self.action(snapshot(active=True), m, "510:-")
        self.stopped(snapshot(active=True), m)
        m = {}
        for _ in range(7):
            self.action(enemy(snapshot(active=True)), m, "610:*")
        self.stopped(enemy(snapshot(active=True)), m)
        s = snapshot(active=True, hp=5)
        s["state"]["state"] = s["state"]["state"].replace("silk8", "silk10")
        self.action(s, {}, "1450:b")
        s["near"]["samples"] = [{"risk": 1, "xy": "118,12"}]
        self.action(s, {}, "510:-")

    def test_preflight_stop(self):
        for field, edits in (
                ("state", {"xy": "NaN,0"}), ("state", {"remaining": 1}), ("state", {"key": "a"}),
                ("state", {"current": "65:u"}), ("state", {"connected": False}), ("state", {"flags": "G!"}),
                ("room", {"movement": ""}), ("near", {"here": "11,5"}), ("map", {"rows": []}),
                ("map", {"room": "Bay_01_boss"}), ("progress", {"HeroCorpseMoneyPool": 3}),
                ("progress", {a.ACTIVE: 0}), ("progress", {a.MEMORY: False}), ("progress", {a.OWN: False})):
            s = snapshot()
            s[field].update(edits)
            self.stopped(s)
        for field, val in [("fsms", ""), ("fsms", "invalid"), ("last", "manual menu"),
                           ("last", "route stopped"), ("last", "safety"), ("last", "disconnect")]:
            s = snapshot()
            s[field] = val
            self.stopped(s)
        s = snapshot()
        s["room"]["player"]["mode"] = "SteelSoul"
        self.stopped(s)
        s = snapshot()
        q = s["state"]
        q["state"] = q["state"].replace("PLAYING", "PAUSED/pause") + " /NewPauseMenuScreen/Container/Controls/ContinueButton"
        self.stopped(s)
        q["autoPaused"] = True
        q["state"] = q["state"].replace("ContinueButton", "OptionsButton")
        self.stopped(s)
        self.stopped(snapshot(hp=2))
        self.stopped(snapshot(), {"goal": "unlock"})


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def available(*paths):
    return unittest.skipUnless(all(p.is_file() for p in paths), "optional local records not exported")


class EvidenceChecks(unittest.TestCase):
    @available(ATLAS / "layers.json", ATLAS / "points.csv", ATLAS / "gates.csv")
    def test_additive_binding_and_post_only_assets(self):
        layers = read(ATLAS / "layers.json")[a.TOWN]["layers"]
        loader, = [row for row in layers if row["target"] == a.OVERLAY]
        self.assertEqual(loader["script"], "SceneAdditiveLoadConditional")
        self.assertFalse(loader["reposition"])
        self.assertFalse(loader["questFilter"])
        self.assertEqual(set(loader["fields"][0]), {a.DEFEATED, a.OWN, a.MEMORY})
        with (ATLAS / "points.csv").open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        points = {r["name"]: (float(r["x"]), float(r["y"]), r["parent"])
                  for r in rows if r["room"] == a.OVERLAY and r["kind"] == "npc"}
        self.assertEqual(points[a.NPC], (124.78, 11.96, "Battle Scene/Wave 4/Bay Pirate Boss"))
        for name in a.CONFLICTS:
            self.assertEqual(points[name], points[a.NPC])
        bench = [r for r in rows if r["name"] == "RestBench" and r["kind"] == "bench"
                 and r["room"] == a.TOWN]
        self.assertEqual({r["parent"].split("/")[1] for r in bench}, {"pre", "post"})
        self.assertEqual({float(r["x"]) for r in bench}, {103.22})
        with (ATLAS / "gates.csv").open(encoding="utf-8-sig", newline="") as stream:
            gates = [g for g in csv.DictReader(stream) if g["room"] == a.TOWN]
        hatch, = [g for g in gates if g["name"] == "bot_sub"]
        self.assertEqual((float(hatch["x"]), float(hatch["y"]), hatch["target"], hatch["entry"]),
                         (44.76, 8.24, a.SUB, "top1"))

    @available(ATLAS / "terrain" / (a.OVERLAY + ".json"))
    def test_all_health_marker_types_in_overlay(self):
        markers = read(ATLAS / "terrain" / (a.OVERLAY + ".json"))["markers"]
        health = [r for r in markers if r["kind"] == "health"]
        self.assertEqual(len(health), 9)
        self.assertEqual({(a.PIRATE.fullmatch(r["name"])[1], r["hp"]) for r in health},
                         {("Cannon", 60), ("Hookshot", 85), ("Hook Fly Variant", 50), ("Boss", 400)})

    @available(ATLAS / "rooms.json", ATLAS / "terrain" / (a.TOWN + ".json"),
               ATLAS / "clearance" / (a.TOWN + ".json"))
    def test_candidate_outward_and_home(self):
        world = a.nav.Field.atlas(a.TOWN)
        deck, bench = (48.47, 11.78), (103.22, 10.55)
        for start, goal in ((deck, bench), (bench, deck)):
            route = a.nav.plan(world, start, goal, skills=("double", "dash", "wall"), limit=50)
            self.assertEqual(route["status"], "candidate")
            self.assertGreaterEqual(len(route["reviewAt"]), 3)

    @available(*(ARCHIVE / f"{trial}-{suffix}" for trial in ("fort08-wave1a", "fort08-3rush")
                 for suffix in ("room.json", "fsms.txt")))
    def test_archived_control_phases_only(self):
        # Similar pirate units, different encounter. Never treat this as a
        # Bay_01 run or transfer the fort's wave composition to the port.
        for tag, wave in (("fort08-wave1a", 1), ("fort08-3rush", 2)):
            room = read(ARCHIVE / (tag + "-room.json"))
            fsms = (ARCHIVE / (tag + "-fsms.txt")).read_text(encoding="utf-8-sig")
            self.assertEqual(room["scene"], "Bay_Fort_08")
            result = a.actors(fsms, room["foes"])
            self.assertEqual([actor["wave"] for actor in result["actors"]], [wave, wave])
            self.assertIn("Bay Pirate Hulk", result["unknown"])
            if wave == 1:
                self.assertEqual({r["action"] for r in result["staged"]}, {"Jump In Setup", "Fly In Ready"})
                self.assertEqual({r["hp"] for r in result["actors"]}, {66})


if __name__ == "__main__":
    unittest.main()
