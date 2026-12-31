"""Synthetic checks and optional local evidence checks. Never loads the controller."""
from copy import deepcopy
import argparse
import csv
import json
import math
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from Auto import fort as bridge, fort06 as route

PROOF = LAB / "proof" / "live"
SCENE, DEST = route.ROOM, route.TARGET


def sample(x, y, *, hp=10, silk=11, frame=1, attached=None, cannon=None,
           velocity=(0, 0), flags=None, scene=SCENE):
    """Input fixture in the Pad snapshot format, including separate per-object states."""
    if flags is None:
        flags = "F" if attached else "G"
    status = "lock" if cannon or attached else "ok"
    raw = f"{scene} PLAYING {x},{y} hp{hp}/10 silk{silk} geo0 Hunter_v3 {status} "
    raw += "g<" if "G" in flags else "air<"
    state = dict(state=raw, scene=scene, frame=frame, id="test", connected=True, flags=flags,
                 xy=f"{x},{y}", velocity=f"{velocity[0]},{velocity[1]}", remaining=0, current="", key="", autoPaused=False)
    player = dict(mode="Off", hasHarpoonDash=True, hasDoubleJump=True, hasDash=True, hasWalljump=False)
    gate = dict(name="right1", to=DEST, gate="left1", closed=False, door=False)
    if scene == DEST:
        gate.update(name="left1", to=SCENE, gate="right1")
    fsms, shapes = [], []
    for n, (model, (u, v), _) in route.CANNONS.items():
        fsms.append(f"{u},{v} {model}|cannon_control|" + ("Ready" if cannon == n else "Idle"))
    hero = "Ring Grabbing" if attached else "Idle"
    fsms.append(f"{x},{y} Hero_Hornet(Clone)|Harpoon Dash|{hero}")
    for n, (u, v) in route.RINGS.items():
        label = f"Rigging/Harpoon Ring Bay ({n})"
        fsms.append(f"{u},{v} {label}|Control|" + ("Grab Idle" if attached == n else "Idle"))
        shapes.append(f"Interactive Object* {u-1},{v-1} {u+1},{v+1} {label}")
    steps = [[355.01, 142.78, 360.04, 143.45], [362.88, 150.86, 387.67, 152.04],
             [382.86, 153.95, 395.12, 155.05], [391, 157, 400, 158]]
    return dict(state=state, room=dict(scene=scene, movement="native", player=player, foes=[], gates=[gate]),
                near=dict(scene=scene, here=f"{x},{y}", samples=[], prompt=False),
                progress=dict(HeroCorpseMoneyPool=0),
                map=dict(room=scene, rows=[dict(layer="Terrain", bounds=b) for b in steps]),
                shapes="\n".join(shapes), fsms="\n".join(fsms))


def hanging(n, **kw):
    return sample(*route.RINGS[n], attached=n, **kw)


class Fort(unittest.TestCase):
    def proposal(self, s, expected, memory=None):
        copy = deepcopy(s)
        text = route.plan(s, {} if memory is None else memory)
        self.assertEqual(s, copy)
        self.assertTrue(text.startswith("here=Bay_Fort_06 normal trace check="), text)
        self.assertIn(expected, text)
        duration = 0
        for word in text.split()[3:]:
            if word.startswith("check="):
                self.assertEqual(len(word[6:].split(",")), 6)
                continue
            self.assertRegex(word, r"^\d+:(?:-|\*[jlracs]*|[jlracs]+|[~%][\d.]+)(?::(?:x[<>][\d.]+|y[<>][\d.]+|danger|land|wall|control|scene|in=Bay_Fort_12))?$")
            duration += int(word.split(":")[0])
        self.assertTrue(0 < duration <= (11200 if ":%" in text or ":scene" in text else 6000), text)
        return text

    def stop(self, s, memory=None):
        text = route.plan(s, {} if memory is None else memory)
        self.assertTrue(text.startswith("STOP "), text)
        return text

    def test_entry_and_two_cannons(self):
        self.proposal(sample(397.86, 79.57), "~388.1")
        self.proposal(sample(388.12, 79.57), "175:j 250:~385.93")
        self.proposal(sample(386., 79.46, cannon=1), "180:rs 280:- 370:lj")
        self.proposal(sample(373.66, 103.57), "206:j 360:~375.15")
        self.proposal(sample(375.15, 103.56, cannon=2), "90:j 705:- 310:ls")

    def test_ready_must_belong_to_occupied_cannon(self):
        for n, (_, _, pos) in route.CANNONS.items():
            self.stop(sample(*pos))
            self.stop(sample(*pos, cannon=3-n))
            self.stop(sample(*pos, cannon=n, silk=0))
            s = sample(*pos, cannon=n)
            s["fsms"] = s["fsms"].replace("|Ready", "|Fire")
            self.stop(s)
        self.stop(sample(385.93, 83.07, cannon=1))
        self.proposal(sample(375.15, 103.56, flags="", cannon=2), ",0 90:j 705:-")

    def test_ascent_needs_ability_support_and_clearance(self):
        s = sample(373.44, 28.88)
        s["progress"]["hasSuperJump"] = True
        self.stop(s)
        s["map"]["rows"] = [dict(layer="Terrain", bounds=row) for row in
                            [[371.63, 26.1, 385.93, 27.317], [373.11, 100.685, 387, 102]]]
        self.proposal(s, "6150:%93 check=")
        s["progress"]["hasSuperJump"] = False
        self.stop(s)
        s["progress"]["hasSuperJump"] = True
        s["map"]["rows"].append(dict(layer="Attack", hazard=True, bounds=[370, 90, 380, 92]))
        self.stop(s)
        self.proposal(sample(374.1, 41.22, flags="F", velocity=(0, -39.2)), "1550:-:control")

    def test_lower_shortcut_wall_jump(self):
        s = sample(323.25, 4.60)
        self.stop(s)
        s["room"]["player"]["hasWalljump"] = True
        self.proposal(s, "~321.3")
        s = sample(321.27, 4.60)
        s["room"]["player"]["hasWalljump"] = True
        self.proposal(s, "180:r:wall 84:r check=")
        s["state"]["state"] = s["state"]["state"].replace("hp10/", "hp6/")
        self.stop(s)

    def test_crossing_requires_a_ring(self):
        self.proposal(sample(325.32, 21.57), "~336.6")
        self.proposal(sample(336.54, 21.57), "435:rj 460:rc")
        s = sample(336.54, 21.57)
        s["shapes"] = ""
        self.stop(s)
        self.stop(sample(336.54, 21.57, silk=0))
        self.proposal(hanging(27), "1160:r:x>374.8")
        self.stop(hanging(27, flags="HF", hp=7))

    def test_real_ring_decisions(self):
        for num, expected in [(72, "445:rj 310:rs"), (78, "450:lj 50:l"),
                               (86, "430:j 59:-"), (93, "315:rc 460:r"),
                               (113, "431:j 270:ls"), (119, "315:rs"), (124, "315:ls"),
                               (129, "345:rj 310:ls"), (137, "358:j 310:rs"), (145, "1030:r:x>357.46")]:
            with self.subTest(ring=num):
                self.proposal(hanging(num), expected)
        self.stop(hanging(86, silk=0))
        self.proposal(hanging(93, silk=0), "315:rc")

    def test_ring_needs_two_independent_states(self):
        for old, new in [("Ring Grabbing", "Idle"), ("Grab Idle", "Idle"),
                         ("|Control|Idle", "|Control|Cooldown")]:
            s = hanging(78)
            s["fsms"] = s["fsms"].replace(old, new)
            self.stop(s)
        s = hanging(78)
        s["shapes"] = ""
        self.stop(s)
        self.stop(sample(340.43, 145.29, attached=78))
        self.stop(hanging(86, velocity=(0, -22)))
        self.stop(sample(352.1, 86.54, flags="F"))

    def test_flykill_is_a_single_observed_engagement_not_a_kill_claim(self):
        s = hanging(113)
        s["room"]["foes"] = [dict(name="Bay Pirate Hookshot", live=True, hp=85, xy="334.30,122.73")]
        mem = {}
        self.proposal(s, "123:lja 345:*l", mem)
        s["state"]["frame"] = 2
        self.stop(s, mem)
        s["state"]["frame"] = 3
        s["room"]["foes"][0]["live"] = False
        self.proposal(s, "431:j 270:ls", mem)

    def test_not_a_live_or_unrestricted_controller(self):
        for key, value in [("key", "r"), ("velocity", ""), ("frame", False)]:
            s = sample(388.12, 79.57)
            s["state"][key] = value
            self.stop(s)
        for k, value in [("movement", "unknown"), ("foes", None)]:
            s = sample(388.12, 79.57)
            s["room"][k] = value
            self.stop(s)
        s = sample(388.12, 79.57)
        s["progress"]["HeroCorpseMoneyPool"] = 1
        self.stop(s)
        s = sample(388.12, 79.57)
        s["last"] = "route stopped"
        self.stop(s)

    def test_recovery_windows(self):
        for x, y, vx, expected in [(360.01, 75.55, -2.2, "180:rs"),
                                   (343.37, 98, -.25, "y<87.4 check="),
                                   (344.2, 106.39, 0, "y<87.4 check="),
                                   (343.07, 85.91, -.14, "y<73.4 check="),
                                   (348.93, 100.64, 0, "715:l:y<87.41 check=")]:
            self.proposal(sample(x, y, flags="F", velocity=(vx, -39.2)), expected)
        for x, y, vy in [(344, 71, -39), (344, 105, -4), (341, 101, -39), (344, 108, 20)]:
            self.stop(sample(x, y, flags="F", velocity=(0, vy)))

    def test_resource_and_ability_guards(self):
        self.stop(sample(386, 79.46, cannon=1, silk=1))
        for field, num in [("hasHarpoonDash", 113), ("hasDoubleJump", 78), ("hasDash", 93)]:
            s = hanging(num)
            s["room"]["player"][field] = False
            self.stop(s)
        self.stop(sample(344, 98, hp=3, flags="F", velocity=(0, -39.2)))
        self.proposal(sample(344, 98, hp=4, flags="F", velocity=(0, -39.2)), "320:rs")

    def test_route_memory_survives_recovery(self):
        memory = {}
        self.proposal(sample(375.15, 103.56, cannon=2), "705:-", memory)
        self.proposal(sample(344.2, 106.39, flags="F", velocity=(0, -39.2), frame=2), "320:rs", memory)
        self.proposal(hanging(86, frame=3), "304:rj", memory)
        self.proposal(hanging(93, frame=4), "315:rc", memory)
        self.proposal(sample(374.01, 103.57, frame=5), "206:j", memory)
        self.proposal(sample(375.15, 103.56, cannon=2, frame=6), "705:-", memory)
        self.assertEqual(memory["fort06"]["counts"]["二炮"], 2)

    def test_no_menu_or_unsafe_inputs(self):
        for field, value in [("connected", False), ("current", "j"), ("remaining", 1),
                             ("state", SCENE + " PAUSED/pause hp5/10 silk8 lock g<"),
                             ("state", SCENE + " PLAYING hp6/10 silk8 ok g< /OptionsMenu"),
                             ("flags", "GH"), ("xy", "nan,25")]:
            s = sample(388.12, 79.57)
            s["state"][field] = value
            self.stop(s)
        for data in [None, {}, {"state": []}, sample(388.12, 79.57, hp=3)]:
            self.stop(data)
        s = sample(388.12, 79.57)
        s["room"]["player"]["mode"] = "SteelSoul"
        self.stop(s)
        s = hanging(86)
        s["near"]["here"] = "12,11"
        self.stop(s)
        s = hanging(86)
        s["room"]["foes"] = [dict(name="enemy", hp=2, live=True, xy="351,86")]
        self.stop(s)

    def test_standard_auto_pause_only(self):
        s = hanging(86)
        q = s["state"]
        q["state"] = q["state"].replace("PLAYING", "PAUSED/pause") + " /NewPauseMenuScreen/Container/Controls/ContinueButton"
        self.stop(s)
        q["autoPaused"] = True
        self.proposal(s, "304:rj")
        q["state"] = q["state"].replace("ContinueButton", "OptionsButton")
        self.stop(s)

    def test_repeated_frames_and_no_progress(self):
        memory = {}
        self.proposal(hanging(86), "430:j", memory)
        self.stop(hanging(86), memory)
        self.proposal(hanging(86, frame=2), "430:j", memory)
        self.stop(hanging(86, frame=3), memory)
        json.dumps(memory)

    def test_no_done_without_exit_evidence(self):
        memory = {}
        arrived = sample(2.2, 4.57, scene=DEST, frame=2)
        self.stop(arrived)
        wrong = sample(396, 159.56)
        wrong["room"]["gates"][0]["to"] = "Bay_Fort_05"
        self.stop(wrong)
        self.proposal(sample(396, 159.56, frame=2), "1980:r:scene", memory)
        self.stop(sample(396, 103.55, frame=3), deepcopy(memory))
        self.stop(sample(2.2, 4.57, scene="Bay_Fort_05", frame=4), deepcopy(memory))
        self.assertEqual(route.plan(sample(2.14, 4.57, scene=DEST, frame=5), memory), "DONE")


class SectionHandoff(unittest.TestCase):
    def test_runner_bridge_reuses_one_pure_policy(self):
        self.assertIs(bridge.plan, route.through)
        self.assertEqual(bridge.OBSERVE, route.OBSERVE)
        filters = [w[5:] for w in bridge.OBSERVE.split() if w.startswith("read=")]
        self.assertEqual(len(filters), 1)
        self.assertTrue({"BaySub", "Bay_Fort_06_shortcut_progress", "HeroCorpseMoneyPool",
                         "hasSuperJump"} <= set(filters[0].split(",")))
        self.assertEqual(command_budget("here=Bay_Fort_06 normal trace 137:j 240:- 425:r:x>11 "
                                        "800:~7 1100:!hold 160:*r 41:ls"), (178, 2903))

    @staticmethod
    def dock_or_shaft(scene, x, y, frame, flags="G"):
        dock, shaft = "Bay_Fort_01", "Bay_Fort_02"
        gates = {
            dock: [("right1", shaft, "left2", "400.5,12"), ("top1", SCENE, "bot1", "319,55.5")],
            shaft: [("left2", dock, "right1", "-0.5,16"), ("left1", SCENE, "right3", "-0.5,138")],
            SCENE: [("bot1", dock, "top1", "318,-.5"), ("right3", shaft, "left1", "400.5,80")],
        }
        s = sample(x, y, scene=scene, frame=frame, flags=flags)
        s["room"]["player"]["hasWalljump"] = True
        s["room"]["gates"] = [dict(name=n, to=dest, gate=g, xy=xy, door=False, closed=False)
                              for n, dest, g, xy in gates[scene]]
        s["progress"].update(BaySubmersibleLocation=6, UnlockedBaySubmersible=True,
                             hasSuperJump=True, Bay_Fort_06_shortcut_progress=1.)
        return s

    def test_east_and_shaft_need_correct_arrival(self):
        m = {}
        for i, (room, x, y, cmd) in enumerate([
            ("Bay_Fort_01", 398, 11.57, ":in=Bay_Fort_02"),
            ("Bay_Fort_02", 2.14, 15.57, ":%45.05"),
            ("Bay_Fort_02", 11.76, 137.57, ":in=Bay_Fort_06"),
            (SCENE, 397.86, 79.57, "~388.1"),
        ]):
            s = self.dock_or_shaft(room, x, y, i + 1)
            if room == SCENE:
                wrong = self.dock_or_shaft(SCENE, 374.1, 28.88, i + 1)
                self.assertTrue(route.through(wrong, deepcopy(m)).startswith("STOP"))
            proposal = route.through(s, m)
            self.assertIn(cmd, proposal)
            self.assertTrue(proposal.startswith(f"here={room} normal trace "))
        self.assertEqual(m["fort06_link"]["leg"], "rigging")
        m["fort01_goal"] = "06"
        self.assertTrue(route.through(s, m).startswith("STOP"))

    def test_crane_path_completes_cliff_before_rigging(self):
        m = {"fort01_goal": "06"}
        s = self.dock_or_shaft("Bay_Fort_01", 312.52, 15.4, 1, flags="F")
        s["fsms"] += ("\n312.52,14.17 Cannon Crane Platform/Cannon Platform/Plat Collider/"
                      "Pirate_Cannon_Mounted (5)|cannon_control|Ready")
        self.assertIn(":in=Bay_Fort_06", route.through(s, m))
        self.assertIn("180:r:wall", route.through(self.dock_or_shaft(SCENE, 323.25, 4.6, 2), m))
        self.assertEqual(m["fort06_link"]["leg"], "dock")
        self.assertIn("~336.65", route.through(self.dock_or_shaft(SCENE, 325.51, 21.57, 3), m))
        self.assertEqual(m["fort06_link"]["leg"], "rigging")


def replay_rows(memory=None, first_frame=1, shortcut=False):
    """Stitch observed decision points, never inferred motion or unrecorded HP/silk."""
    # A CSV includes pose, velocity, resource counters and flags. FSM labels,
    # frame numbers, control/menu state, threats and capabilities are fixtures.
    points = [
        ("approach", 0, None, None, "1450:~388.1"),
        ("approach", -1, None, None, "175:j 250:~385.93"),
        ("cannon", -1, None, 1, "180:rs 280:- 370:lj 120:ls"),
        ("ring1", -1, 78, None, "450:lj 50:l 380:lj 320:ls"),
        ("ring2", -1, 86, None, "430:j 59:- 304:rj 270:rs"),
        ("ring3", -1, 93, None, "445:rj 40:r 468:rj 315:rc"),
        ("east", -1, None, None, "206:j 360:~375.15"),
        ("cannonready", -1, None, 2, "90:j 705:- 310:ls"),
        ("chain2", 3936, 113, None, "431:j 270:ls"),
        ("chain2", 5374, 119, None, "431:j 315:rs"),
        ("chain2", 6795, 124, None, "431:j 315:ls"),
        ("chain2", -1, 129, None, "430:j 54:- 345:rj 310:ls"),
        ("hook137", -1, 137, None, "430:j 54:- 358:j 310:rs"),
        ("hook145", -1, 145, None, "445:rj 40:r 468:rj 315:rc"),
        ("platform", -1, None, None, "390:j 56:- 137:j 286:rj"),
        ("land", -1, None, None, "368:rj 65:r 390:*r 870:~388.7"),
        ("fort12", 2899, None, None, "350:rj 960:*r:x>396.4"),
        ("fort12", -1, None, None, "DONE"),
    ]
    if shortcut:
        # cross2 begins in hazard recovery. Do not feed that row to the planner.
        # The independent ascent4 record starts after the player has recovered.
        points = [
            ("cross1", 1456, None, None, "435:rj 460:rc"),
            ("cross1", -1, 27, None, "1160:r:x>374.8"),
            ("ascent4", 0, None, None, "~373.44"),
            ("ascent4", 208, None, None, "6150:%93"),
            ("ascent4", -1, None, None, "206:j 360:~375.15"),
        ] + points[7:]
    geometry = json.loads((PROOF / "fort06-map.json").read_text(encoding="utf-8-sig"))
    shapes = (PROOF / "fort06-shapes.txt").read_text(encoding="utf-8-sig")
    arrival = json.loads((PROOF / "fort12-room.json").read_text(encoding="utf-8-sig"))
    inputs = (PROOF / "fort06-inputs-local.txt").read_text(encoding="utf-8-sig")
    if memory is None:
        memory = {}
    for frame, (label, ms, attached, cannon, expected) in enumerate(points, start=first_frame):
        filename = ("fort06-" + label if label != "fort12" else label) + ".csv"
        with (PROOF / filename).open(encoding="utf-8-sig") as inp:
            rows = list(csv.DictReader(inp))
        row = rows[ms] if ms <= 0 else next(r for r in rows if int(r["ms"]) == ms)
        scene = DEST if expected == "DONE" else SCENE
        s = sample(row["x"], row["y"], hp=int(row["hp"]), silk=int(row["silk"]), frame=frame,
                   flags=row["flags"], velocity=(row["vx"], row["vy"]),
                   attached=attached, cannon=cannon, scene=scene)
        if scene == SCENE:
            s.update(map=geometry, shapes=shapes)
            s["room"]["gates"].append(dict(name="right3", to="Bay_Fort_02", gate="left1",
                                            xy="400.5,80", closed=False, door=False))
            s["progress"]["hasSuperJump"] = True
        else:
            s["room"] = arrival
        result = bridge.plan(s, memory)
        if expected not in result or (expected != "DONE" and expected not in inputs):
            raise AssertionError(f"{label} at {row['ms']} expected {expected}, got {result}")
        if result != "DONE":
            start = result.split()[3]
            l, r, b, t, hp, ground = map(float, start.removeprefix("check=").split(","))
            if not (l <= float(row["x"]) <= r and b <= float(row["y"]) <= t and
                    hp <= int(row["hp"]) and (not ground or "G" in row["flags"])):
                raise AssertionError("Start guard disagrees with " + label)
        yield dict(scene=scene, source=filename, ms=int(row["ms"]), x=float(row["x"]), y=float(row["y"]),
                   hp=int(row["hp"]), silk=int(row["silk"]), action=result)


def full_replay(goal):
    """Use one dispatch memory across sibling planners, with explicit evidence breaks."""
    if goal == "rigging":
        yield from replay_rows()
        return
    from Auto import test_fort01 as dock
    memory = {"fort01_goal": goal}
    if goal == "02":
        # The three steps across the east dock have endpoints in notes only.
        prefix = [(label + " (notes)", s) for _, label, s, _ in dock.eastern()]
        for label, index in (("climb", -1), ("small", 0), ("small", -1), ("middle", -1),
                             ("top", 0), ("fight", 0), ("fight", -1)):
            s = dock.sample("Bay_Fort_02", "fort02-" + label, index)
            if label == "climb":
                s["room"]["foes"] = [dict(xy="27.78,75.65", hp=85, live=True)]
            if label == "fight" and index == 0:
                s["room"]["foes"] = [dict(xy="30.04,140.82", hp=50, live=True)]
            prefix.append((f"fort02-{label}.csv[{index}]", s))
    elif goal in ("06", "roundtrip"):
        prefix = [(label, s) for _, label, s, _ in dock.recorded()]
        if goal == "06":
            prefix = prefix[4:]  # begin at the occupied, rested bench
        clear = prefix[-1][1]
        clear.update(map=dock.saved("fort01-up-map"),
                     fsms=(PROOF / "fort06-fsms.txt").read_text(encoding="utf-8-sig"),
                     shapes=(PROOF / "fort06-shapes.txt").read_text(encoding="utf-8-sig"))
    else:
        raise ValueError("Unknown Fort route")
    for frame, (label, s) in enumerate(prefix, 1):
        s["state"]["frame"] = frame
        x, y = route.nav.xy(s["state"]["xy"])
        result = bridge.plan(s, memory)
        if not result.startswith(f"here={s['state']['scene']} normal trace "):
            raise AssertionError(f"{goal} {label}: {result}")
        yield dict(scene=s["state"]["scene"], source=label, x=x, y=y, action=result)
    yield from replay_rows(memory, len(prefix)+1, shortcut=goal != "02")


# Disjoint traces per route. Never count the same cannon load twice, the
# failed cross2 dismount, optional hollow-wall loot or repeated fall recoveries.
GROUPS = {
    "rest_loop": ("fort06-crane", "fort01-short", "fort01-board", "fort06-rest"),
    "leave_sub": ("fort01-exit",),
    "shaft": tuple("fort02-" + name for name in "climb small left middle right top fight".split()),
    "shaft_gate": ("fort06",),
    "first_cannon": tuple("fort06-" + name for name in "approach cannon shot ring1 ring2 ring3 east".split()),
    "crane": ("fort01-bow", "fort01-cannon4", "fort01-up", "fort06-cliff", "fort06-gull4"),
    "bottom_ring": ("fort06-cross1",),
    "ascent": ("fort06-ascent4",),
    "high_rings": tuple("fort06-" + name for name in "chain2 hook137 hook145 platform land".split()),
    "exit_gate": ("fort12",),
}
PATHS = {
    "rigging": ("first_cannon", "high_rings", "exit_gate"),
    "02": ("leave_sub", "shaft", "shaft_gate", "first_cannon", "high_rings", "exit_gate"),
    "06": ("leave_sub", "crane", "bottom_ring", "ascent", "high_rings", "exit_gate"),
}
PATHS["roundtrip"] = ("rest_loop",) + PATHS["06"]
TRANSITIONS = {
    "fort01-short": "06/bot1 -> 01/top1", "fort01-board": "01/bot_sub -> sub/top1",
    "fort01-exit": "sub/top1 -> 01/bot_sub", "fort01-up": "01/top1 -> 06/bot1",
    "fort06": "02/left1 -> 06/right3", "fort12": "06/right1 -> 12/left1",
}


def trace_time(name):
    """Cover intervals only with an identical nonempty command at both ends."""
    with (PROOF / (name+".csv")).open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    if name == "fort01-cannon4":
        rows = rows[18:]  # first grounded takeoff, after the observed fall
    if not rows or any("H" in r["flags"] or int(r["hp"]) < 1 for r in rows):
        raise ValueError("trace contains hazard recovery, death or no samples: "+name)
    keyed, crossings = 0, []
    for before, after in zip(rows, rows[1:]):
        left, right = max(0, int(before["ms"])), max(0, int(after["ms"]))
        if left > right:
            raise ValueError("time reversal in "+name)
        if any(abs(float(before[k])-float(after[k])) > 8 for k in ("x", "y")):
            crossings.append((left, right))
        elif before["key"] and before["key"] == after["key"]:
            keyed += right-left
    if len(crossings) != int(name in TRANSITIONS):
        raise ValueError("unexpected scene boundary in "+name)
    def end_state(row):
        return dict(x=float(row["x"]), y=float(row["y"]), hp=int(row["hp"]), silk=int(row["silk"]))
    return dict(source=name+".csv", sampled_key_ms=keyed,
                sample_span_ms=int(rows[-1]["ms"])-max(0, int(rows[0]["ms"])),
                start=end_state(rows[0]), end=end_state(rows[-1]),
                gate=TRANSITIONS.get(name), transition_ms=crossings)


def command_budget(line):
    """Nominal durations only. Dynamic aiming, exit conditions and neutral holds differ."""
    fixed = cap = 0
    for part in line.split():
        if ":" not in part:
            continue
        ms, keys, *condition = part.split(":")
        cap += int(ms)
        if not condition and keys and all(k in "lrudjacbsnfvzx" for k in keys):
            fixed += int(ms)
    return fixed, cap


def timing_report(goal):
    events = list(full_replay(goal))
    if events[-1]["action"] != "DONE" or any(e["action"] == "DONE" for e in events[:-1]):
        raise AssertionError("unexpected completion point")
    fixed, cap = zip(*(command_budget(e["action"]) for e in events[:-1]))
    groups, boundaries, previous = [], [], None
    for group in PATHS[goal]:
        traces = [trace_time(name) for name in GROUPS[group]]
        for current in traces:
            if previous:
                old, new = previous["end"], current["start"]
                delta = {k: round(new[k]-old[k], 2) for k in old}
                if abs(delta["x"]) > .5 or abs(delta["y"]) > .5 or delta["hp"] or delta["silk"]:
                    boundaries.append(dict(before=previous["source"], after=current["source"], delta=delta))
            previous = current
        groups.append(dict(group=group, sampled_key_ms=sum(row["sampled_key_ms"] for row in traces),
                           sample_span_ms=sum(row["sample_span_ms"] for row in traces), traces=traces))
    gaps = ["06 首炮发射到回钩间的空中衔接"] if goal in ("02", "rigging") else [
        "吊炮返程后直接翻檐及清场交接", "27 环到右台实录包含危险复位，跳过 cross2 后用 ascent4 重新定位"]
    if goal == "02":
        gaps += ["01 跨水、木板和右门无逐帧 CSV", "02 底层接近、平台清敌、蹬墙接合存在记录空档"]
    if goal == "roundtrip":
        gaps += ["拉杆至下落、进舱至长椅之间有未记录的状态变化"]
    return dict(goal=goal, segments=len(events)-1, terminal=events[-1]["action"],
                sampled_key_ms=sum(g["sampled_key_ms"] for g in groups),
                sample_span_ms=sum(g["sample_span_ms"] for g in groups),
                fixed_input_ms=sum(fixed), declared_ms=sum(cap), gaps=gaps,
                boundary_changes=boundaries, groups=groups)


@unittest.skipUnless((PROOF / "fort06-map.json").is_file(), "optional local Fort 06 evidence absent")
class OfflineEvidence(unittest.TestCase):
    def test_complete_route_timings(self):
        expected = {
            "rigging": (17, 17003, 31118, 12713, 44921, 1),
            "02": (29, 38481, 62548, 29669, 127286, 3),
            "06": (23, 23594, 48227, 18129, 82117, 3),
            "roundtrip": (27, 28725, 61160, 19181, 105044, 5),
        }
        for goal, totals in expected.items():
            try:
                data = timing_report(goal)
            except FileNotFoundError as exc:
                self.skipTest("optional route evidence absent: " + Path(exc.filename).name)
            traces = [t for group in data["groups"] for t in group["traces"]]
            actual = (data["segments"], data["sampled_key_ms"], data["sample_span_ms"],
                      data["fixed_input_ms"], data["declared_ms"], sum(bool(t["gate"]) for t in traces))
            self.assertEqual(actual, totals, goal)
            self.assertEqual(data["terminal"], "DONE")
            self.assertEqual(len(traces), len({t["source"] for t in traces}))
            self.assertTrue(all(0 < t["sampled_key_ms"] <= t["sample_span_ms"] for t in traces))
            self.assertNotIn("fort06-cross2.csv", {t["source"] for t in traces})
            self.assertEqual(traces[-1]["transition_ms"], [(4906, 5159)])
            self.assertTrue(data["boundary_changes"])
            if goal in ("06", "roundtrip"):
                self.assertIn("fort06-cross1.csv", {b["before"] for b in data["boundary_changes"]})
        self.assertRaises(ValueError, trace_time, "fort06-cross2")

    @unittest.skipUnless((PROOF / "fort06-inputs-local.txt").is_file(), "optional local input transcript absent")
    def test_all_saved_decision_points(self):
        events = list(replay_rows())
        self.assertEqual(len(events), 18)
        self.assertEqual(events[-1]["action"], "DONE")
        self.assertEqual((events[-1]["x"], events[-1]["y"]), (2.14, 4.57))
        self.assertIn(":in=Bay_Fort_12", events[-2]["action"])

    def trace(self, name):
        source = PROOF / f"fort06-{name}.csv"
        if not source.is_file():
            self.skipTest("optional local trace absent")
        with source.open(encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))

    def test_rigging_objects_and_upper_geometry(self):
        s = sample(388.12, 79.57)
        for key in ("fsms", "shapes"):
            s[key] = (PROOF / f"fort06-{key}.txt").read_text(encoding="utf-8-sig")
        s["map"] = json.loads((PROOF / "fort06-map.json").read_text(encoding="utf-8-sig"))
        rig = route.Rigging(s, route._observe(s))
        for n in route.RINGS:
            rig.target(n)
        self.assertEqual(len(rig.boxes), 16)
        self.assertIn("175:j", route.plan(s, {}))
        world = route.nav.Field.snapshot(s["map"])
        self.assertIsNone(world.snap(365.6, 17.57))
        path = route.nav.plan(world, (358.7, 145), (396, 159.55), ("double", "dash"))
        self.assertEqual(path["status"], "candidate")
        self.assertEqual([p["action"] for p in path["segments"] if p["action"] != "walk"],
                         ["double", "jump", "jump"])

    def test_saved_fall_starts_match_recovery(self):
        for name, action in [("ring1", "180:rs"), ("recover1", "87.4 check="), ("retake2", "l:y<87.4"),
                             ("recover2", "87.4 check="), ("recover3", "73.4 check=")]:
            row = self.trace(name)[0]
            s = sample(float(row["x"]), float(row["y"]), hp=int(row["hp"]), silk=int(row["silk"]),
                       velocity=(row["vx"], row["vy"]), flags=row["flags"])
            self.assertIn(action, route.plan(s, {}))

    def test_saved_arrivals_and_known_misses(self):
        for name, number in [("cross1", 27), ("ring1", 78), ("ring2", 86), ("ring3", 93), ("ring4", 113),
                             ("hook5", 119), ("recover1", 86), ("recover3", 72),
                             ("recover4", 86), ("retake", 113), ("chain1", 129), ("chain2", 129),
                             ("flykill", 113), ("hook137", 137), ("hook145", 145)]:
            row = self.trace(name)[-1]
            position = float(row["x"]), float(row["y"])
            self.assertLess(math.dist(position, route.RINGS[number]), .65, name)
            self.assertIn("F", row["flags"])
            self.assertLess(math.hypot(float(row["vx"]), float(row["vy"])), 1., name)
        for name in ("ring5", "attack1"):
            row = self.trace(name)[-1]
            self.assertLess(float(row["vy"]), -20, name)
            self.assertNotIn("G", row["flags"])

    def test_hazard_respawn_is_not_a_successful_jump(self):
        first = self.trace("cross2")[0]
        self.assertIn("H", first["flags"])
        snapshot = sample(float(first["x"]), float(first["y"]), flags=first["flags"])
        self.assertTrue(route.plan(snapshot, {}).startswith("STOP "))

    def test_saved_shortcut_ascent(self):
        rows = self.trace("ascent4")
        start = next(r for r in rows if r["key"] == "d")
        s = sample(float(start["x"]), float(start["y"]))
        s["progress"]["hasSuperJump"] = True
        s["map"] = json.loads((PROOF / "fort06-map.json").read_text(encoding="utf-8-sig"))
        self.assertIn("6150:%93", route.plan(s, {}))
        last = rows[-1]
        self.assertIn("G", last["flags"])
        self.assertAlmostEqual(float(last["y"]), 103.57, delta=.08)
        self.assertLess(abs(float(last["x"]) - 373.74), .35)
        self.assertEqual(int(start["silk"]) - int(last["silk"]), 1)


if __name__ == "__main__":
    if "--replay" in sys.argv or "--timing" in sys.argv:
        parser = argparse.ArgumentParser(description="堡垒单段或接合路线离线复核，不发送输入")
        mode = parser.add_mutually_exclusive_group(required=True)
        mode.add_argument("--replay", action="store_true")
        mode.add_argument("--timing", action="store_true")
        parser.add_argument("--route", choices=PATHS, default="rigging")
        args = parser.parse_args()
        try:
            if args.timing:
                print(json.dumps(timing_report(args.route), ensure_ascii=False, indent=2))
            else:
                print("离线分段复核。状态机由测试夹具补充，不代表连续实机通过。")
                for event in full_replay(args.route):
                    print(json.dumps(event, ensure_ascii=False))
        except FileNotFoundError as error:
            parser.exit(2, "缺少本机离线证据 " + Path(error.filename).name + "\n")
    else:
        unittest.main()
