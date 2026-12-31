"""Offline replay of recorded endpoints and fixtures. Never submits controls.

Run from RunLab with python -B -m Auto.test_fort01 --replay for a readable log.
"""

import copy
import csv
import json
import math
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from Auto import fort01 as f, fort02plan


PROOF = LAB / "proof" / "live"
GATES = {
    f.SUB: [("top1", f.DOCK, "bot_sub", "22.00,13.50")],
    f.DOCK: [("right1", f.EAST, "left2", "400.50,12.00"), ("top1", f.CRANE, "bot1", "319,55.5"),
             ("bot_sub", f.SUB, "top1", "329.09,6.62")],
    f.EAST: [("left2", f.DOCK, "right1", "-.5,16"), ("left1", f.CRANE, "right3", "-.5,138")],
    f.CRANE: [("bot1", f.DOCK, "top1", "318,-.5"), ("right3", f.EAST, "left1", "400.5,80")],
}
CANNON = "312.52,14.17 Cannon Crane Platform/Cannon Platform/Plat Collider/Pirate_Cannon_Mounted (5)|cannon_control|"
CONTINUE = " _UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"


def state(scene, x, y, flags="G", hp=10, silk=11, velocity="0,0", *, lock=False,
          cannon="Idle", shortcut=1., gull=False, auto=False):
    """Synthesize the observation envelope. XY, flags, HP and velocity may come from a trace."""
    pos = f"{x},{y}"
    mode = "PAUSED/pause" if auto else "PLAYING"
    raw = f"{scene} {mode} {pos} hp{hp}/10 silk{silk} geo0 Hunter_v3 "
    raw += ("lock" if lock else "ok") + (" g>" if "G" in flags else " air<")
    raw += (" swim" if "S" in flags else "") + (CONTINUE if auto else "")
    gates = [dict(name=n, to=d, gate=g, xy=xy, door=False, closed=n == "bot_sub")
             for n, d, g, xy in GATES[scene]]
    return {
        "state": dict(frame=1, id="offline", scene=scene, state=raw, flags=flags, xy=pos,
                      velocity=velocity, connected=True, autoPaused=auto, key="", current="", remaining=0),
        "room": {"scene": scene, "movement": "native", "gates": gates,
                 "foes": [dict(name="Bay Gull Small", xy="332.86,21.00", hp=40, live=True)] if gull else [],
                 "player": dict(mode="Off", hasDoubleJump=True, hasDash=True, hasWalljump=True,
                                hasHarpoonDash=True, respawnScene=f.SUB)},
        "near": {"scene": scene, "here": pos, "prompt": False, "samples": []},
        "progress": {f.SHORTCUT: shortcut, "BaySubmersibleLocation": 6, "UnlockedBaySubmersible": True,
                     "HeroCorpseMoneyPool": 0, "hasSuperJump": True},
        "fsms": CANNON + cannon, "shapes": "Interactive Object 322.18,20.47 323.67,23.06 Cannon Crane Platform/Bay Pirate Lever",
        "last": "",
    }


def sample(scene, name, row=0, **kw):
    with (PROOF / (name + ".csv")).open(encoding="utf-8-sig") as data:
        v = list(csv.DictReader(data))[row]
    return state(scene, v["x"], v["y"], v["flags"], v["hp"], v["silk"], v["vx"] + "," + v["vy"], **kw)


def saved(name):
    return json.loads((PROOF / (name + ".json")).read_text(encoding="utf-8-sig"))


def admit(segment, s):
    """Check the command syntax and the initial guard against its input sample."""
    scene = s["state"]["scene"]
    tokens = segment.split()
    if tokens[:3] != ["here=" + scene, "normal", "trace"] or not tokens[3].startswith("check="):
        raise AssertionError(f"Missing room/position guard: {segment}")
    check_sample(tokens[3], s["state"]["xy"], s["state"]["flags"], int(s["state"]["state"].split(" hp")[1].split("/")[0]))
    total = sum(int(w.split(":")[0]) for w in tokens if ":" in w)
    if not 0 < total < 20000 or any(w in tokens for w in ("menu", "halt", "safe")):
        raise AssertionError("Unbounded or non-gameplay proposal")
    if any(set("pzxf") & set(w.split(":")[1]) for w in tokens if ":" in w):
        raise AssertionError("Unexpected menu or tool key")


def check_sample(token, xy, flags, hp):
    left, right, bottom, top, required, ground = map(float, token[6:].split(","))
    x, y = map(float, xy.split(","))
    if (not left <= x <= right or not bottom <= y <= top or hp < required or
            (ground and "G" not in flags)):
        raise AssertionError(f"Guard {token} rejected {xy} {flags}")


def sequence(rows, goal, emit=None):
    """Use one route memory from the first snapshot to DONE, without resetting at a room change."""
    memory = {"fort01_goal": goal}
    for frame, (phase, label, s, expected) in enumerate(rows, 1):
        s["state"]["frame"] = frame
        baseline = copy.deepcopy(s)
        got = f.plan(s, memory)
        if s != baseline:
            raise AssertionError("Planner mutated an observation")
        if got != "DONE" and not got.startswith("STOP"):
            admit(got, s)
        stage = got if got == "DONE" or got.startswith("STOP") else memory["fort01"]["stage"]
        if emit:
            emit(f"{phase} {label}  {s['state']['xy']}  {stage}")
        if stage != expected:
            raise AssertionError(f"{label} got {stage}, expected {expected}")
    return memory


def recorded():
    """Use the successful route pieces only. These are not contiguous game frames."""
    c, d = f.CRANE, f.DOCK
    first = sample(c, "fort06-crane", shortcut=0.)
    first["shapes"] = (PROOF / "fort06-shapes.txt").read_text(encoding="utf-8-sig")
    water = sample(d, "fort01-short", -1, auto=True, lock=True)
    water["progress"][f.SHORTCUT] = saved("fort01-short-progress")[f.SHORTCUT]
    water["room"]["gates"] = saved("fort01-short-room")["gates"]
    seat = sample(f.SUB, "fort06-rest", -1, lock=True)
    seat["room"]["gates"] = saved("fort06-rest-room")["gates"]
    deck = sample(d, "fort01-exit", -1)
    deck["room"]["gates"] = saved("fort01-exit-room")["gates"]
    deck["fsms"] = (PROOF / "fort01-short-fsms.txt").read_text(encoding="utf-8-sig")
    ready = sample(d, "fort01-up", lock=True, cannon="Ready", auto=True)
    # The contemporaneous cannon FSM was reported separately from the CSV.
    ready["fsms"] = ready["fsms"].replace("312.52", "312.47")
    low = sample(c, "fort01-up", -1)
    low["room"]["gates"] = saved("fort01-up-room")["gates"]
    fight = sample(c, "fort06-gull4", auto=True)
    fight["room"]["foes"] = saved("fort01-up-room")["foes"]
    clear = sample(c, "fort06-gull4", -1)
    # The enemy list was captured later while on the first hook. Never use the
    # hook position as a simultaneous observation at the lever.
    clear["room"]["foes"] = saved("fort06-aftergulls-room")["foes"]
    return [
        (1, "06 lever", first, "拉杆"),
        (1, "06 descent", sample(c, "fort01-short"), "下落"),
        (1, "01 water", water, "登艇"),
        (2, "sub entry", sample(f.SUB, "fort06-rest"), "休息"),
        (2, "sub bench", seat, "出舱"),
        (3, "01 deck", deck, "艇尾"),
        (3, "01 stern", sample(d, "fort01-bow", -1), "对准吊炮"),
        (3, "01 load", sample(d, "fort01-cannon4", 18), "入炮"),
        (3, "01 ready (reported FSM)", ready, "发射"),
        (4, "06 lower", low, "翻檐"),
        (4, "06 ledge", fight, "清场"),
        (4, "06 clear (later foes)", clear, "DONE"),
    ]


def eastern():
    # Coordinates transcribed from door transition notes. These have no CSV.
    return [
        ("E", "bench", state(f.SUB, 23.94, 8.73, "F", lock=True), "出舱"),
        ("E", "dock", state(f.DOCK, 332.63, 10.64), "跨水"),
        ("E", "step", state(f.DOCK, 387.74, 9.57), "木板"),
        ("E", "planks", state(f.DOCK, 398.12, 11.57), "右门"),
        ("E", "east gate", state(f.EAST, 2.14, 15.57), "DONE"),
    ]


def boundaries():
    """Compare actual adjacent trace endpoints, separately from the proposed actions.

    A close match is still not evidence that no manual or unrecorded input intervened.
    Include the first frame after the fight, before the later stored enemy list.
    """
    names = ("fort06-crane", "fort01-short", "fort01-board", "fort06-rest", "fort01-exit",
             "fort01-bow", "fort01-cannon4", "fort01-up", "fort06-cliff", "fort06-gull4", "fort06-cross1")
    previous = None
    for name in names:
        with (PROOF / (name + ".csv")).open(encoding="utf-8-sig") as data:
            rows = list(csv.DictReader(data))
        # cannon4 starts in a fall. Only the grounded launch from the stern is reused.
        start = rows[18] if name == "fort01-cannon4" else rows[0]
        if previous:
            prev_name, end = previous
            distance = math.hypot(float(start["x"]) - float(end["x"]), float(start["y"]) - float(end["y"]))
            changes = {k: (end[k], start[k]) for k in ("hp", "silk", "flags", "vx", "vy") if end[k] != start[k]}
            yield prev_name, name, round(distance, 2), changes
        previous = name, rows[-1]


def verify_windows():
    """Check inserted guards using samples at the measured action transitions."""
    checked = 0
    for segment, name, times in ((f.LEVER, "fort06-crane", [1030]),
                                 (f.REST, "fort06-rest", [718]),
                                 (f.FIRE, "fort01-up", [812]),
                                 (f.CLIFF, "fort06-cliff", [347, 1321, 2464])):
        tokens = [t for t in segment.split() if t.startswith("check=")]
        if len(tokens) != len(times):
            raise AssertionError(f"{name} guard/sample count mismatch")
        with (PROOF / (name + ".csv")).open(encoding="utf-8-sig") as data:
            rows = {int(r["ms"]): r for r in csv.DictReader(data)}
        for token, ms in zip(tokens, times):
            row = rows[ms]
            check_sample(token, row["x"] + "," + row["y"], row["flags"], int(row["hp"]))
            checked += 1
    return checked


def handoffs(emit=None):
    """Run both entry branches through the real dispatcher without applying its output."""
    from Auto import fort06
    east = [row[2] for row in eastern()]
    for name, row in (("climb", -1), ("small", 0), ("small", -1), ("middle", -1),
                      ("top", 0), ("fight", 0), ("fight", -1)):
        s = sample(f.EAST, "fort02-" + name, row)
        if name == "climb":
            s["room"]["foes"] = [dict(xy="27.78,75.65", hp=85, live=True)]
        if name == "fight" and row == 0:
            s["room"]["foes"] = [dict(xy="30.04,140.82", hp=50, live=True)]
        east.append(s)
    east.append(sample(f.CRANE, "fort06", -1))
    returning = [row[2] for row in recorded()]
    for goal, seq, wanted in (("02", east, ["dock", "shaft", "rigging"]),
                              ("roundtrip", returning, ["dock", "rigging"])):
        m = {"fort01_goal": goal}
        seq[-1]["map"] = saved("fort06-map" if goal == "02" else "fort01-up-map")
        seq[-1]["fsms"] = (PROOF / "fort06-fsms.txt").read_text(encoding="utf-8-sig")
        seq[-1]["shapes"] = (PROOF / "fort06-shapes.txt").read_text(encoding="utf-8-sig")
        visited = []
        for frame, s in enumerate(seq, 1):
            s["state"]["frame"] = frame
            proposal = fort06.through(s, m)
            if not proposal.startswith("here=" + s["state"]["scene"] + " "):
                raise AssertionError(f"{goal} sample {frame}: {proposal}")
            leg = m["fort06_link"]["leg"]
            if not visited or visited[-1] != leg:
                visited.append(leg)
        if visited != wanted or "fort06" not in m:
            raise AssertionError(f"{goal} wrong route: {visited}")
        if emit:
            emit(f"fort06.through {goal}  {len(seq)} 份观测  " + " → ".join(visited))


def replay(emit=None):
    """Trace four legs through the same memory, then check the actual sibling planners."""
    from Auto import fort06
    east = eastern()
    m = sequence(east, "02", emit)
    if fort02plan.LOWER not in fort02plan.plan(east[-1][2], m):
        raise AssertionError("Fort 02 did not accept east arrival")
    if emit:
        emit("E -> fort02plan  已接受左下门落点")
    rows = recorded()
    m = sequence(rows, "roundtrip", emit)
    s = rows[-1][2]
    s["map"] = saved("fort01-up-map")
    s["fsms"] = (PROOF / "fort06-fsms.txt").read_text(encoding="utf-8-sig")
    s["shapes"] = (PROOF / "fort06-shapes.txt").read_text(encoding="utf-8-sig")
    action = fort06.plan(s, m)
    if not action.startswith("here=Bay_Fort_06 "):
        raise AssertionError(f"Fort 06 did not accept post-combat arrival: {action}")
    handoffs(emit)
    checked = verify_windows()
    if emit:
        emit("4 -> fort06  已接受拉杆台清场观测")
        emit(f"已对照实录核对 {checked} 处途中位置检查")
        for a, b, distance, changes in boundaries():
            extra = " ".join(f"{key}={u}->{v}" for key, (u, v) in changes.items())
            emit(f"{a} -> {b}  Δxy={distance:.2f} {extra}".rstrip())
        emit("回放使用分段轨迹、另存的房间和状态机以及合成观测。没有执行连续游戏操作。")
    return m


class TestFort01(unittest.TestCase):
    def test_east_and_handoff(self):
        rows = eastern()
        memory = sequence(rows, "02")
        self.assertIn(fort02plan.LOWER, fort02plan.plan(rows[-1][2], memory))
        self.assertTrue(f.plan(rows[-1][2], {}).startswith("STOP"))

    def test_sub_only_and_shortcut_only(self):
        sequence([
            (1, "return", state(f.CRANE, 325.09, 21.57, hp=3), "下落"),
            (1, "hatch", state(f.DOCK, 316.02, 5.21, "SF", hp=3, lock=True, auto=True), "登艇"),
            (1, "cabin", state(f.SUB, 22, 8.43, hp=3), "DONE"),
        ], "sub")
        sequence([
            (3, "hatch", state(f.SUB, 22, 8.43), "出舱"),
            (3, "deck", state(f.DOCK, 332.8, 10.3), "艇尾"),
            (3, "stern", state(f.DOCK, 325.8, 10.4), "入炮"),
            (3, "load", state(f.DOCK, 312.49, 15.4, "F", lock=True, cannon="Ready"), "发射"),
            (4, "low", state(f.CRANE, 321.22, 4.6), "翻檐"),
            (4, "high", state(f.CRANE, 325.32, 21.57, gull=True), "清场"),
            (4, "clear", state(f.CRANE, 325.32, 21.57), "DONE"),
        ], "06")

    def test_stop_on_uncertain_arrival(self):
        for goal, snapshot in [
                ("roundtrip", state(f.DOCK, 316, 5.2, "SF")),
                ("roundtrip", state(f.SUB, 22, 8.43)),
                ("sub", state(f.CRANE, 325, 21.57, shortcut=.5)),
                ("sub", state(f.CRANE, 325, 21.57, gull=True)),
                ("sub", state(f.DOCK, 310, 5, "SF")),
                ("06", state(f.CRANE, 325, 21.57)),
                ("06", state(f.DOCK, 332.8, 10.3, shortcut=0.)),
                ("06", state(f.DOCK, 312.49, 15.4, "F", cannon="Idle")),
                ("06", state(f.DOCK, 312.49, 15.4, "F", velocity="0,-12", cannon="Ready")),
                ("06", state(f.DOCK, 312.49, 15.4, "SF", cannon="Ready")),
                ("06", state(f.DOCK, 321.18, 28.3, "F")),
                ("02", state(f.DOCK, 360, 7.5)),
                ("unknown", state(f.DOCK, 332.8, 10.3))]:
            self.assertTrue(f.plan(snapshot, {"fort01_goal": goal}).startswith("STOP"), goal)

    def test_idle_gate_and_corpse_guards(self):
        for group, key, value in [
                ("state", "current", "44:r"), ("state", "key", "j"), ("state", "remaining", 1),
                ("state", "connected", False), ("state", "xy", "nan,10.30"), ("state", "flags", "GH"),
                ("room", "movement", ""), ("room", "scene", f.SUB), ("room", "gates", []),
                ("near", "here", "340.2,10.3"), ("progress", "HeroCorpseMoneyPool", 5)]:
            s = state(f.DOCK, 332.8, 10.3)
            s[group][key] = value
            self.assertTrue(f.plan(s, {}).startswith("STOP"), (group, key))
        s = state(f.SUB, 22, 8.43)
        s["progress"]["BaySubmersibleLocation"] = 8
        self.assertTrue(f.plan(s, {}).startswith("STOP"))
        s = state(f.DOCK, 332.8, 10.3)
        s["room"]["gates"][0]["closed"] = True
        self.assertTrue(f.plan(s, {}).startswith("STOP"))
        for marker in ("manual menu", "route stopped", "safety now", "input timeout"):
            s = state(f.DOCK, 332.8, 10.3)
            s["last"] = marker
            self.assertTrue(f.plan(s, {}).startswith("STOP"))

    def test_manual_pause_and_disallowed_views(self):
        s = state(f.DOCK, 332.8, 10.3, auto=True)
        self.assertIn(f.ACROSS, f.plan(s, {}))
        s["state"]["autoPaused"] = False
        self.assertTrue(f.plan(s, {}).startswith("STOP"))
        for item in ("OptionsButton", "QuitTo", "ClearSave", "Remap", "Delete"):
            s = state(f.DOCK, 332.8, 10.3, auto=True)
            s["state"]["state"] = s["state"]["state"].replace("ContinueButton", item)
            self.assertTrue(f.plan(s, {}).startswith("STOP"))

    def test_stale_frames_and_bounded_recovery(self):
        s = state(f.DOCK, 306.99, 5.25, "SF", auto=True)
        m = {"fort01_goal": "06"}
        self.assertIn(f.RECOVER, f.plan(s, m))
        self.assertTrue(f.plan(s, m).startswith("STOP"))
        s["state"]["frame"] += 1
        self.assertIn(f.RECOVER, f.plan(s, m))
        s["state"]["frame"] += 1
        self.assertTrue(f.plan(s, m).startswith("STOP"))
        m["fort01_goal"] = "sub"
        self.assertTrue(f.plan(s, m).startswith("STOP"))

    def test_no_invented_completion(self):
        rows = [
            (1, "return", state(f.CRANE, 325.09, 21.57), "下落"),
            (1, "water", state(f.DOCK, 316.02, 5.21, "SF", lock=True), "登艇"),
            (2, "rest", state(f.SUB, 22, 8.43), "休息"),
        ]
        m = sequence(rows, "roundtrip")
        s = state(f.SUB, 23.94, 8.73, "F", hp=5, lock=True)
        s["state"]["frame"] = 4
        self.assertTrue(f.plan(s, m).startswith("STOP"))
        s = state(f.CRANE, 325.32, 21.57, gull=True)
        s["state"]["frame"] = 4
        self.assertTrue(f.plan(s, m).startswith("STOP"))

    def test_recorded_four_leg_replay(self):
        try:
            m = replay()
        except FileNotFoundError as missing:
            self.skipTest("Missing local recording: " + Path(missing.filename).name)
        self.assertEqual(len(m["fort01"]["attempts"]), 11)
        self.assertEqual(m["fort01"]["stage"], "清场")

    def test_interrupted_recordings_stay_visible(self):
        try:
            gaps = {b: (delta, changes) for a, b, delta, changes in boundaries()}
        except FileNotFoundError as missing:
            self.skipTest("Missing local recording: " + Path(missing.filename).name)
        self.assertEqual(len(gaps), 10)
        self.assertEqual(gaps["fort01-short"], (10.97, {"hp": ("5", "3")}))
        self.assertEqual(gaps["fort06-rest"][1]["flags"], ("F", "G"))
        self.assertEqual(gaps["fort01-exit"][1]["silk"], ("8", "21"))
        self.assertAlmostEqual(gaps["fort01-cannon4"][0], .49)
        self.assertEqual(gaps["fort01-up"], (0, {}))
        self.assertEqual(gaps["fort06-cliff"][0], 2.03)
        self.assertEqual(gaps["fort06-cross1"], (0, {}))

    def test_recorded_guard_windows(self):
        try:
            self.assertEqual(verify_windows(), 6)
        except FileNotFoundError as missing:
            self.skipTest("Missing local recording: " + Path(missing.filename).name)


if __name__ == "__main__":
    if sys.argv[1:] == ["--replay"]:
        replay(print)
    else:
        unittest.main()
