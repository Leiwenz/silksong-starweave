"""Isolated integration of the four Bay planners. Run with Python -I -B.

All input snapshots are synthetic. A scripted change of room or inventory is
explicit evidence in this test, never a consequence inferred from proposed keys.
No runner/controller imports, game, session, save, network or command dispatch.
"""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))

from Auto import assault, guard, manor, migo, pirates, voyage
from Auto import test_assault as town, test_manor as estate
from Auto import test_migo as hall, test_voyage as vessel


PORT = voyage.TARGETS
SUB = voyage.SUB


def requested(module, full):
    """Supply only fields requested by the real module's OBSERVE declaration."""
    words = module.OBSERVE.split()
    read, = [w.removeprefix("read=") for w in words if w.startswith("read=")]
    match = read.lower().split(",")
    out = {name: full[name] for name in {"state", "near", "room", "last", "shapes", "fsms"}}
    for key in ("bag", "map", "journal", "waters"):
        if key in words:
            out[key] = full[key]
    out["progress"] = {k: v for k, v in full["progress"].items() if any(t in k.lower() for t in match)}
    return deepcopy(out)


class Story:
    """One progression history, independent route memories and fresh sensor IDs."""
    def __init__(self):
        self.frame = 80
        self.events = []
        self.p = dict(
            UnlockedBaySubmersible=True, BaySubmersibleDidFirstTravel=True, completedMemory_seafarer=True,
            bayFort08_battleCompleted=True, Bay_Fort_06_shortcut_progress=1.0, HeroCorpseMoneyPool=0,
            hasSuperJump=True, DiscoveredLocation_Mansion=True, DiscoveredLocation_Fort=True,
            MetBayMansionAttendant=False, BayMansionAttendantOfferedRodQuest=False,
            hasLavaLure=False, HasLocketLure=False, LinecasterToolState=0,
            defeatedBayTownAssault=False, BayTownAssaultIsActive=False, smeebug_met=True,
            smeebugTaskConvo=True, smeebugSeafarerConvo=False, smeebugRequestedLodestone=False,
            DiscoveredLocation_DeepCave=False, defeatedKelpPirateCrew=False, collectedPirateLodestone=False,
            DiscoveredLocation_Armada=False, destroyedBayGalleonEngine=False,
            respawnScene=manor.UPPER, respawnMarkerName="RestBench")
        self.rod, self.slot, self.stone = False, "none", False
        self.berth("Mansion")

    def berth(self, name):
        self.port = PORT[name]
        # IDs without an archived observation are deliberately synthetic.
        location = self.port.observed_id or 100 + voyage.PORTS.index(self.port)
        self.p.update(BaySubEnteredFromScene=self.port.scene, BaySubmersibleLocation=location)

    def ship(self, pos=(22, 8.43), *, selected=None, seated=False):
        if selected is not None:
            pos = (27.12, 8.43)
        if seated:
            pos = (23.94, 8.73)
        data = vessel.snapshot(origin=self.port, pos=pos, flags="F" if seated else "G",
                               lock=selected is not None or seated,
                               selected=("_UIManager/Canvas/BaySubTravel/List/" + selected
                                         if selected is not None else ""))
        data["map"]["rows"] = [hall.box("floor", [18, 5.86, 28.16, 6.86])]
        return data

    def deck(self):
        if self.port.scene == assault.TOWN:
            return town.snapshot(48.47, 11.78)
        return vessel.snapshot(origin=self.port, cabin=False)

    def observe(self, module, data):
        self.frame += 10
        s = deepcopy(data)
        q = s["state"]
        # Keep one synthetic combat profile across fixture modules.
        q["state"] = q["state"].replace(" Seafarer ", " Hunter_v3 ")
        q.update(frame=self.frame, id="offline-" + str(self.frame))
        q.setdefault("key", "")
        q.setdefault("velocity", "0,0")
        s["room"].update(state=q["state"], movement="native")
        s["room"]["player"].update(respawnScene=self.p["respawnScene"])
        s["near"]["status"] = q["state"]
        s["near"].setdefault("active", [])
        s.setdefault("fsms", "0.00,0.00 Scene|Control|Idle\n")
        s.setdefault("shapes", "")
        s["progress"] = self.p.copy()
        s["waters"] = dict(scene=q["scene"], slot=self.slot, lure=-1)
        s["bag"] = dict(tools=[dict(name="Linecaster", owned=self.rod, equipped=self.slot in manor.SLOTS)],
                        items=[dict(name=pirates.STONE, n=1)] if self.stone else [])
        s["journal"] = {}  # No assertion about final kills or platform achievements.
        return requested(module, s)


class RouteCase(unittest.TestCase):
    def setUp(self):
        self.story = Story()

    def call(self, module, memory, data, expected):
        s = self.story.observe(module, data)
        old = deepcopy(s)
        answer = module.plan(s, memory)
        self.assertEqual(old, s, "a planner changed an observation")
        json.dumps(memory, allow_nan=False)
        q = s["state"]
        self.story.events.append((module.__name__, q["scene"], answer))
        if expected == "DONE":
            self.assertEqual(answer, expected)
        elif expected == "STOP":
            self.assertTrue(answer.startswith("STOP "), answer)
        else:
            self.assertTrue(answer.startswith("here=" + q["scene"] + " "), answer)
            self.assertIn(expected, answer)
            self.assertNotIn(" menu ", answer)
            self.assertNotIn(":p", answer)
            self.assertLessEqual(answer.count(":z"), 1, answer)
            # Pure preflight on two synthetic idle frames, never a submission.
            after = dict(q, frame=q["frame"] + 1)
            guard.check_plan(q, after)
            guard.check_submission(answer, q, after, scene=q["scene"], age_s=.01, armed=True,
                                   disconnected=False, pending=False)
        return answer

    def chart(self, module, memory, destination):
        self.call(module, memory, self.story.ship((27.12, 8.43)), "65:u")
        self.call(module, memory, self.story.ship(selected=destination), "320:-")
        self.call(module, memory, self.story.ship(selected=destination), "65:z")

    def port_settled(self):
        self.story.berth("Bay")
        self.story.p.update(defeatedBayTownAssault=True, BayTownAssaultIsActive=False)

    def after_crew(self):
        self.port_settled()
        self.story.berth("PirateCove")
        self.story.p.update(DiscoveredLocation_DeepCave=True, defeatedKelpPirateCrew=True)
        self.story.stone = True


class BayChain(RouteCase):
    def test_mansion_to_armada_with_explicit_unsupported_segments(self):
        """One narrative order. Each STOP requires independent new observations."""
        story = self.story
        rod = {"goal": "rod"}
        self.call(manor, rod, estate.snap(manor.MAIN, 388.91, 26.97), "695:rj")
        self.call(manor, rod, estate.snap(manor.MAIN, 390.66, 34.32), "695:lj")
        self.call(manor, rod, estate.snap(manor.MAIN, 387.06, 40.55), "~361.08")
        self.call(manor, rod, estate.snap(), "70:u")
        locked = estate.snap()
        locked["state"]["state"] = locked["state"]["state"].replace(" ok ", " lock ")
        story.p.update(MetBayMansionAttendant=True, BayMansionAttendantOfferedRodQuest=True)
        self.assertIn("仪式", self.call(manor, rod, locked, "STOP"))
        self.assertFalse(story.rod)

        # Confirm the offered quest and tool award outside this planner.
        story.rod = True
        self.call(manor, {"goal": "rod"}, estate.snap(), "DONE")
        gear = {"goal": "ready", "lure": 0}
        for x, y, action in [(361.1, 40.55, "~387.08"), (387.08, 40.55, "r:x>391.39"),
                             (393.31, 34.32, "695:rj"), (395.18, 40.47, "695:lj"),
                             (389.1, 46.92, "695:rj"), (393.18, 53.77, "430:j:scene")]:
            self.call(manor, gear, estate.snap(manor.MAIN, x, y), action)
        self.call(manor, gear, estate.snap(manor.UPPER, 389.3, 66.55), "~365.7")
        self.call(manor, gear, estate.snap(manor.UPPER, 365.7, 66.55), "~363.35")
        bench = estate.snap(manor.UPPER, 358, 67.55)
        self.assertIn("红色工具槽", self.call(manor, gear, bench, "STOP"))
        story.slot = "uf"  # New equipment observation after the tool menu.
        self.call(manor, {"goal": "ready"}, bench, "DONE")
        self.call(voyage, {"target": "Bay"}, bench, "STOP")

        # Upper-floor exit, exterior and the return to the hull are not covered.
        sail = {"goal": "sail", "target": "Bay"}
        self.call(voyage, sail, story.deck(), "~304.39:scene")
        self.call(voyage, sail, story.ship(), "~27.12")
        self.chart(voyage, sail, "Bay")
        story.berth("Bay")
        self.call(voyage, sail, story.deck(), "DONE")
        port = {"goal": "sub_rest"}
        first = self.call(assault, port, story.deck(), "~49.")
        if ":rj" not in first:
            self.call(assault, port, town.snapshot(49.415, 11.61), ":rj")
        for x, y, cmd in [(57.84, 9.61, "~66."), (66.51, 9.61, "200:rj"),
                          (81.7, 13.57, "360:rj"), (93.64, 10.55, "~108.5")]:
            self.call(assault, port, town.snapshot(x, y), cmd)
        story.p["BayTownAssaultIsActive"] = True
        self.call(assault, port, town.enemy(town.snapshot()), "610:*")
        self.call(assault, port, town.snapshot(), "510:-")
        captain = town.enemy(town.snapshot(scene=assault.OVERLAY), 4, assault.CAPTAIN, "Dive", "119,16.3", 400)
        self.call(assault, port, captain, "*uj")
        self.call(assault, port, town.outro(town.snapshot(124.8, prompt=True)), "70:u")
        for line in ("BAY_ASSAULT_OUTRO_1", "BAY_ASSAULT_OUTRO_2"):
            self.call(assault, port, town.outro(town.snapshot(124.8, lock=True), action=line), "70:z")
        story.p["defeatedBayTownAssault"] = True
        self.call(assault, port, town.snapshot(scene=assault.OVERLAY), "510:-")
        story.p["BayTownAssaultIsActive"] = False
        self.call(assault, port, town.snapshot(), "510:-")
        self.call(assault, port, town.snapshot(), "~99.2")
        self.call(assault, port, town.snapshot(92.665), "360:lj")
        self.call(assault, port, town.snapshot(73.916, 13.57), "480:lj")
        self.call(assault, port, town.snapshot(57.206, 9.61), "480:lj")
        self.call(assault, port, story.deck(), "~44.76:scene")
        self.call(assault, port, story.ship(), "~24.1")
        self.call(assault, port, story.ship((24, 8.43)), "92:u")
        story.p.update(respawnScene=SUB, respawnMarkerName="RestBench")
        self.call(assault, port, story.ship(seated=True), "DONE")

        # Menu paths here are synthetic. A numerical row is tested separately.
        outbound = {"target": "PirateCove"}
        self.call(voyage, outbound, story.ship(seated=True), "362:r")
        self.chart(voyage, outbound, "PirateCove")
        story.berth("PirateCove")
        self.call(voyage, outbound, story.deck(), "DONE")

        # Resume after the independent fort traversal on a verified 12F snapshot.
        visit = {"goal": "migo", "finish": "sail"}
        self.call(migo, visit, hall.snapshot(), "70:u")
        self.call(migo, visit, hall.snapshot(ready=False, speech="Task Convo"), "70:z")
        story.p.update(smeebugRequestedLodestone=True)
        self.call(migo, visit, hall.snapshot(), "520:-")
        self.call(migo, visit, hall.snapshot(), "70:u")
        story.p["DiscoveredLocation_DeepCave"] = True
        self.call(migo, visit, hall.snapshot(ready=False, speech="BAY_SMEEBUG_2"), "70:z")
        for _ in range(2):
            self.call(migo, visit, hall.snapshot(), "520:-")
        self.call(migo, visit, hall.snapshot(x=21.12), "~18.74")
        # External fort_return section from the shaft to a new cabin observation.
        self.chart(migo, visit, "KelpCaves")
        story.berth("KelpCaves")
        self.call(migo, visit, story.deck(), "DONE")
        self.assertEqual(visit["migo"]["depart"]["target"], "KelpCaves")

        # The cave battle, pickup and return to the pier belong to deepcave.
        story.p["defeatedKelpPirateCrew"] = True
        self.assertIn("磁石", self.call(migo, {}, story.deck(), "STOP"))
        story.p["collectedPirateLodestone"] = story.stone = True
        back = {"target": "PirateCove"}
        self.call(voyage, back, story.deck(), "~17.00:scene")
        self.chart(voyage, back, "PirateCove")
        story.berth("PirateCove")
        self.call(voyage, back, story.deck(), "DONE")

        # Another verified 12F observation. Do not infer delivery from a button.
        delivery = {"goal": "next", "finish": "sail"}
        self.call(migo, delivery, hall.snapshot(), "70:u")
        story.stone = False
        self.call(migo, delivery, hall.snapshot(ready=False, speech="Task Convo"), "70:z")
        self.call(migo, delivery, hall.attacker(hall.snapshot(prompt=False), state="Jump In Setup"), "520:-")
        self.call(migo, delivery, hall.attacker(hall.snapshot(prompt=False)), "565:*")
        self.call(migo, delivery, hall.snapshot(form="Working"), "520:-")
        self.call(migo, delivery, hall.snapshot(form="Working"), "70:u")
        story.p["DiscoveredLocation_Armada"] = True
        self.call(migo, delivery, hall.snapshot(form="Working", ready=False, speech="Talk 2"), "70:z")
        for _ in range(2):
            self.call(migo, delivery, hall.snapshot(form="Working"), "520:-")
        self.call(migo, delivery, hall.snapshot(form="Working", x=21.12), "~18.74")
        self.chart(migo, delivery, "Armada")
        story.berth("Armada")
        self.call(migo, delivery, story.deck(), "DONE")
        self.assertEqual(delivery["migo"]["target"], "armada")
        self.assertEqual(delivery["migo"]["depart"]["target"], "Armada")
        self.assertEqual({name for name, _, _ in story.events}, {f"Auto.{name}" for name in (
            "manor", "voyage", "assault", "migo")})

    def test_tool_filter_is_not_equipment_and_stale_room_is_rejected(self):
        story = self.story
        story.rod, story.slot = True, "df"
        story.p.update(HasLocketLure=True)
        s = story.observe(manor, estate.snap(manor.UPPER, 358, 67.55))
        s["waters"]["lure"] = 2
        self.assertIn("蓝血饵", manor.plan(s, {"goal": "ready", "lure": 2}))
        story.p["LinecasterToolState"] = 2
        confirmed = story.observe(manor, estate.snap(manor.UPPER, 358, 67.55))
        self.assertEqual(manor.equipment(confirmed, 2), "df")
        confirmed["waters"]["scene"] = manor.MAIN
        self.assertTrue(manor.plan(confirmed, {"goal": "ready", "lure": 2}).startswith("STOP "))

    def test_no_automatic_path_between_upper_bench_and_port(self):
        story = self.story
        story.rod, story.slot = True, "uf"
        at_bench = estate.snap(manor.UPPER, 358, 67.55)
        self.call(manor, {"goal": "ready"}, at_bench, "DONE")
        self.call(voyage, {"target": "Bay"}, at_bench, "STOP")
        self.call(assault, {}, at_bench, "STOP")
        self.call(migo, {}, at_bench, "STOP")
        at_gate = estate.snap(manor.OUT, 335.75, 8.55)
        self.call(voyage, {"target": "Bay"}, at_gate, "STOP")
        self.call(voyage, {"target": "Bay"}, story.deck(), "~304.39:scene")

    def test_menu_index_or_changed_highlight_never_issues_submit(self):
        for value in ("Station7", "Button5", "ContinueButton", "孵育崖", "加莫加"):
            m = {"target": "Bay"}
            self.call(voyage, m, self.story.ship((27.12, 8.43)), "65:u")
            self.assertIn("截图", self.call(voyage, m, self.story.ship(selected=value), "STOP"))
            self.call(voyage, m, self.story.ship(selected="Bay"), "STOP")
        m = {"target": "Bay"}
        self.call(voyage, m, self.story.ship((27.12, 8.43)), "65:u")
        self.call(voyage, m, self.story.ship(selected="Bay"), "320:-")
        self.call(voyage, m, self.story.ship(selected="PirateCove"), "STOP")
        self.assertFalse(any(":z" in row[-1] for row in self.story.events))

    def test_pending_voyage_requires_fresh_landing_after_an_in_cabin_stop(self):
        m = {"target": "Bay"}
        self.chart(voyage, m, "Bay")
        # The first-voyage trace has the new numeric berth before the source
        # scene is updated. It must not produce another Submit inside the cabin.
        self.story.p["BaySubmersibleLocation"] = 100
        self.assertIn("已确认一次", self.call(voyage, m, self.story.ship((27.12, 8.43)), "STOP"))
        self.story.berth("Bay")
        self.call(voyage, m, self.story.deck(), "STOP")
        self.call(voyage, {"target": "Bay"}, self.story.deck(), "DONE")
        self.assertEqual(sum(cmd.count(":z") for _, _, cmd in self.story.events), 1)

    def test_wrong_room_wrong_berth_and_old_gate_do_not_resume(self):
        story = self.story
        for module, options, data in (
            (manor, {}, estate.snap()),
            (voyage, {"goal": "rest"}, story.ship()),
            (assault, {}, town.snapshot()),
            (migo, {}, hall.snapshot()),
        ):
            with self.subTest(module=module.__name__):
                bad = deepcopy(data)
                bad["map"]["room"] = "Bay_Treasure_Island"
                self.call(module, options.copy(), bad, "STOP")
                bad = deepcopy(data)
                bad["near"]["scene"] = "Bay_Treasure_Island"
                self.call(module, options.copy(), bad, "STOP")
                bad = deepcopy(data)
                bad["state"]["state"] = bad["state"]["state"].replace("PLAYING", "PAUSED/pause")
                self.call(module, options.copy(), bad, "STOP")
        story.berth("Bay")
        story.p["BaySubEnteredFromScene"] = manor.OUT
        self.call(assault, {}, story.deck(), "STOP")
        self.call(voyage, {"target": "Bay"}, story.deck(), "STOP")
        story.berth("Bay")
        wrong = story.deck()
        wrong["room"]["gates"][0]["xy"] = "304.39,6.74"
        self.call(assault, {}, wrong, "STOP")
        self.call(voyage, {"target": "Bay"}, wrong, "STOP")

    def test_overlay_cleanup_and_regression_do_not_start_another_stage(self):
        self.port_settled()
        m = {"goal": "migo"}
        self.call(migo, m, town.snapshot(scene=assault.OVERLAY), "510:-")
        self.call(migo, m, town.enemy(town.snapshot()), "510:-")
        self.call(migo, m, town.snapshot(), "510:-")
        self.story.p["defeatedBayTownAssault"] = False
        self.assertIn("回退", self.call(migo, m, town.snapshot(), "STOP"))
        self.assertNotIn("sail_fort", m["migo"])
        self.assertFalse(any(":z" in cmd for _, _, cmd in self.story.events))

    def test_active_port_and_completed_greeting_do_not_replace_a_real_unlock(self):
        self.story.p.update(BayTownAssaultIsActive=True, smeebugSeafarerConvo=True,
                            smeebugRequestedLodestone=True, smeebugOfferedQuest=True)
        self.call(migo, {}, hall.snapshot(), "STOP")
        self.port_settled()
        self.story.berth("PirateCove")
        self.call(migo, {}, hall.snapshot(), "70:u")
        self.story.p.update(DiscoveredLocation_DeepCave=True)
        self.call(migo, {"finish": "sail"}, self.story.ship((27.12, 8.43)), "65:u")
        self.call(voyage, {"target": "Armada"}, self.story.ship((27.12, 8.43)), "STOP")

    def test_cave_battle_alone_does_not_return_for_delivery(self):
        self.port_settled()
        self.story.berth("KelpCaves")
        self.story.p.update(DiscoveredLocation_DeepCave=True, defeatedKelpPirateCrew=True)
        self.assertIn("磁石", self.call(migo, {"goal": "armada"}, self.story.deck(), "STOP"))
        self.story.stone = True
        self.call(migo, {"goal": "armada"}, self.story.deck(), "~17.00:scene")
        self.story.p["defeatedKelpPirateCrew"] = False
        self.call(migo, {"goal": "armada"}, self.story.deck(), "STOP")

    def test_loss_of_both_stone_signals_needs_preserved_interaction_history(self):
        self.after_crew()
        m = {"goal": "armada"}
        self.call(migo, m, hall.snapshot(), "70:u")
        self.story.stone = False
        wave = hall.attacker(hall.snapshot(prompt=False))
        self.call(migo, m, wave, "565:*")
        # Starting without the in-memory offer, flag or inventory cannot prove
        # delivery. This is a recovery gap, not a reason to assume a new pickup.
        self.assertIn("磁石", self.call(migo, {"goal": "armada"}, wave, "STOP"))
        self.story.p["collectedPirateLodestone"] = True
        self.call(migo, {"goal": "armada"}, wave, "565:*")

    def test_no_departure_with_an_active_defence_or_a_lost_unlock(self):
        self.after_crew()
        self.story.p["DiscoveredLocation_Armada"] = True
        m = {"finish": "sail"}
        self.call(migo, m, hall.attacker(hall.snapshot(prompt=False)), "565:*")
        self.call(migo, m, hall.snapshot(), "520:-")
        self.story.p["DiscoveredLocation_Armada"] = False
        self.assertIn("回退", self.call(migo, m, hall.snapshot(), "STOP"))
        self.assertNotIn("depart", m["migo"])

    def test_unrecognised_offer_cannot_be_resumed_by_a_new_dialogue_label(self):
        self.after_crew()
        m = {"goal": "armada"}
        self.call(migo, m, hall.snapshot(), "70:u")
        self.assertIn("截图", self.call(migo, m, hall.snapshot(ready=False, speech="Offer Quest"), "STOP"))
        self.call(migo, m, hall.snapshot(ready=False, speech="Task Convo"), "STOP")
        self.assertFalse(any(":z" in cmd for _, _, cmd in self.story.events))


class Counterexamples(RouteCase):
    """Replay, stale markers and out-of-order handoffs must stop before input."""

    def test_replayed_frame_cannot_prove_an_inventory_change(self):
        s = self.story.observe(manor, estate.snap())
        memory = {"goal": "rod"}
        self.assertIn("70:u", manor.plan(s, memory))
        # Reuse the exact frame + request id, replacing only the bag payload.
        s["bag"]["tools"][0]["owned"] = True
        for frame in (s["state"]["frame"], s["state"]["frame"] - 1, None, True):
            stale = deepcopy(s)
            stale["state"]["frame"] = frame
            self.assertIn("观测帧未更新", manor.plan(stale, memory))
        self.story.rod = True
        self.call(manor, memory, estate.snap(), "DONE")

    def test_arrival_cannot_override_contradictory_fleet_flags(self):
        self.after_crew()
        self.story.p["DiscoveredLocation_Armada"] = True
        memory = {"target": "Armada"}
        self.chart(voyage, memory, "Armada")
        self.story.berth("Armada")
        for discovered, destroyed in ((False, True), (False, False), (True, True)):
            with self.subTest(discovered=discovered, destroyed=destroyed):
                self.story.p.update(DiscoveredLocation_Armada=discovered, destroyedBayGalleonEngine=destroyed)
                self.call(voyage, deepcopy(memory), self.story.deck(), "STOP")
        self.story.p.update(DiscoveredLocation_Armada=True, destroyedBayGalleonEngine=False)
        self.call(voyage, memory, self.story.deck(), "DONE")

    def test_open_chart_cannot_hand_off_directly_to_hall_dialogue(self):
        self.port_settled()
        memory = {}
        self.call(migo, memory, self.story.ship((27.12, 8.43)), "65:u")
        # No landing, no fort entry, and the old port is still in progress.
        reason = self.call(migo, memory, hall.snapshot(), "STOP")
        self.assertIn("未复核堡垒停靠", reason)
        self.assertNotIn("pending", memory["migo"])
        self.assertNotIn("arrived_fort", memory["migo"])

    def test_shifted_distant_npc_cannot_inherit_confirm_permission(self):
        self.after_crew()
        memory = {}
        self.call(migo, memory, hall.snapshot(), "70:u")
        for position, present, text in (("40.04", False, "Task Convo"), ("40.04", True, "Task Convo"),
                                        ("51.73", False, "Task Convo"), ("51.73", True, "Offer Quest"),
                                        ("49.25", True, "Task Convo")):
            with self.subTest(position=position, present=present, text=text):
                moved = hall.snapshot(ready=False, speech="Task Convo")
                moved["near"]["active"] = [f"{position},54.8 Bay Smeebug|Dialogue|{text}"] if present else []
                moved["fsms"] = moved["fsms"].replace("51.73,54.8", f"{position},54.8")
                self.assertIn("未确认本次米戈对白", self.call(migo, deepcopy(memory), moved, "STOP"))
        self.call(migo, memory, hall.snapshot(ready=False, speech="Task Convo"), "70:z")


if __name__ == "__main__":
    unittest.main(verbosity=2)
