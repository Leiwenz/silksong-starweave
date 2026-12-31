"""Offline-only armada fixtures, measured motion checks and ship handoff audit."""
import copy
import csv
import json
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from Auto import armada as a

PROOF = LAB / "proof" / "live"
ATLAS = LAB / "Atlas"
TERRAIN = (ATLAS / "rooms.json", *(ATLAS / "terrain" / (s+".json") for s in (a.FLEET, a.CABIN, a.SHAFT)))
TRACES = ("fort01-bow", "fort06-cross1", "gamorga-glide", "gamorga-return", "fort06-cannon", "fort06-cannon2",
          "fort01-up", "fort06-shot", "fort06-ring4", "fort06-chain1", "fort06-platform")


def rect(l,b,r,t, name="terrain", layer="Terrain"):
    return {"bounds": [l,b,r,t], "name": name, "layer": layer,
            "trigger": layer != "Terrain", "hazard": layer == "Hazard", "paths": None}


def door(name, target, gate, xy, closed=False):
    return dict(name=name, to=target, gate=gate, door=False, closed=closed, xy=xy)


def obs(scene, x, y, *, flags="G", velocity="0,0", frame=1, auto=False, locked=False,
        rested=False, held=False, hp=10, silk=12, rows=None):
    xy = f"{x},{y}"
    mode = "PAUSED/pause" if auto else "PLAYING"
    raw = f"{scene} {mode} {xy} hp{hp}/10 silk{silk} geo0 Hunter_v3 "
    raw += ("lock" if locked else "ok") + (" g>" if "G" in flags else " air>")
    if auto:
        raw += " _UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"
    respawn = a.CABIN if rested else "Bay_Submersible"
    if rows is None:
        rows = [rect(x-4, y-2.5, x+4, y-a.nav.FOOT)]
    return {
        "state": dict(state=raw, scene=scene, xy=xy, velocity=velocity, flags=flags,
                      connected=True, id="offline", current="", key="", remaining=0, autoPaused=auto, frame=frame),
        "room": dict(scene=scene, timer=float(frame), enabledStates=["onGround"] if "G" in flags else [],
                     movement="native", foes=[], gates=[], player=dict(
                         mode="Off", maxHealth=10, hasDash=True, hasBrolly=True, hasDoubleJump=True,
                         hasWalljump=True, hasHarpoonDash=True, respawnScene=respawn)),
        "near": dict(scene=scene, here=xy, prompt=False, active=[], samples=[]),
        "progress": dict(DiscoveredLocation_Armada=True, destroyedBayGalleonEngine=False, hasSuperJump=True,
                         respawnScene=respawn, respawnMarkerName="RestBench", HasBayGalleonMap=held,
                         HeroCorpseMoneyPool=0),
        "map": {"room": scene, "rows": rows}, "shapes": "", "fsms": "", "last": "",
    }


def ring(s, x, y, status="Idle", collider=True):
    path = "Rigging/Harpoon Ring Bay (1)"
    s["fsms"] += f"{x},{y} {path}|Control|{status}\n"
    if collider:
        s["shapes"] += f"Interactive Object* {x-1},{y-1} {x+1},{y+1} {path}\n"
    if status == "Grab Idle":
        s["fsms"] += f"{x},{y} Hero_Hornet(Clone)|Harpoon Dash|Ring Grabbing\n"


def cannon(s, index, mode):
    x, y = a.CANNONS[index]
    path = f"Boat/Pirate_Cannon_Mounted ({index+2})"
    s["fsms"] += f"{x},{y} {path}|cannon_control|{mode}\n"
    s["shapes"] += f"Hero Detector* {x-.75},{y+3.2} {x+.75},{y+3.8} {path}/Hero Detector\n"


def assert_proposal(s, line):
    """Check the pure validator using a fresh pair of simulated idle frames."""
    from Auto import guard
    q = s["state"]
    if not line.startswith(f"here={q['scene']} normal trace check="):
        raise AssertionError(line)
    if not 0 < a.nav.length(line.split()) <= 9000:
        raise AssertionError("Unbounded route")
    guard.check_submission(line, q, dict(q, frame=q["frame"]+1), scene=q["scene"],
                           age_s=.01, armed=True, disconnected=False, pending=False)


def geometry(scene):
    """Conservative obstacle boxes from the offline atlas. No inactive entities."""
    world = a.nav.Field.atlas(scene)
    kinds = {"gate": "Transition Gates", "hazard": "Hazard"}
    return [rect(l,b,r,t, name, kinds.get(kind, "Terrain")) for l,b,r,t,kind,name in world.objects]


def gates(scene):
    return [door(row["name"], row["target"], row["entry"], f"{row['x']},{row['y']}", row["inactive"])
            for row in json.loads((ATLAS / "rooms.json").read_text(encoding="utf-8-sig"))[scene]["gates"]
            if row["active"] and not row["door"]]


def main_deck(emit=None):
    """Feedback from the top of the main deck to bot2. No simulated combat."""
    rows, doors = geometry(a.FLEET), gates(a.FLEET)
    position = 745.5, 36.415
    m = {}
    for frame in range(1, 26):
        s = obs(a.FLEET, *position, rows=rows, frame=frame)
        s["room"]["gates"] = doors
        s["shapes"] = "Interactive Object 897.6,34.5 898.76,36.63 Ship_Hatch/Lever Top"
        line = a.plan(s,m)
        assert_proposal(s,line)
        data = m["armada"]
        stage = data["phase"]
        if emit:
            emit(f"{frame:2}  ({position[0]:.2f},{position[1]:.2f})  {stage}")
        if stage == "敲舱盖拉杆":
            # A synthetic state transition, never a change to the saved atlas.
            rows = [r for r in rows if r["name"] != "Platform"]
            continue
        if stage == "进入首舱":
            return frame, m
        pending = data.get("pilot_nav",{}).get("pending")
        if pending and pending["stamp"][0] == str(frame):
            position = pending["end"]
            continue
        anchor = next(target for target in a.DECKS if "甲板"+str(round(target[0])) == stage)
        p = a.nav.Field.snapshot(s["map"]).snap(*anchor,1.25,2.5)
        motion = a.motion.recommend(s,p.limit(anchor[0]),p.y,target="platform",min_hp=6)
        if motion["status"] != "candidate" or motion["keys"].replace(" check=", " normal trace check=",1) != line:
            raise AssertionError("Cannot use a different jump to predict feedback")
        position = motion["end"]
    raise AssertionError("Main deck exhausted the feedback budget")


def cabin_run(emit=None, *, prelude=False):
    """One stateful synthetic feedback loop, not independent single-point decisions."""
    from Auto import ship
    before, m = main_deck(emit) if prelude else (0, {})
    x, y = 348.9, 125.09
    cabin = geometry(a.CABIN)
    doors = gates(a.CABIN)
    rested = held = seated = False
    stages = []
    for frame in range(before+1, before+43):
        s = obs(a.CABIN, x, y, frame=frame, rested=rested, held=held, rows=cabin,
                flags="F" if seated else "G", locked=seated)
        s["room"]["gates"] = doors
        s["near"]["prompt"] = abs(x-366.85) < .55 or abs(x-252.67) < .85
        s["fsms"] = ("366.85,119.83 Base/RestBench|Bench Control|" + ("Resting" if seated else "Idle")
                     + "\n252.67,116.47 Base/map_collectable/Map Inspect|Control|Idle")
        line = a.plan(s, m)
        assert_proposal(s, line)
        stage = m["armada"]["phase"]
        stages.append(stage)
        if emit:
            emit(f"{frame:2}  ({x:.2f},{y:.2f})  {stage}")
        if stage == "休息":
            seated, rested = True, True
        elif stage == "离开长椅":
            x, y, seated = 364.8, 120.613, False
        elif stage == "微调地图起点":
            x = 257.
        elif stage == "延迟向左登台":
            x,y = 253.28, 116.646
        elif stage == "调查地图":
            held = True
        elif stage == "中井左门":
            break
        else:
            x,y = m["armada"]["pilot_nav"]["pending"]["end"]
    else:
        raise AssertionError("First cabin exhausted the feedback budget")
    arrival = obs(a.SHAFT, 233.4, 110.55, frame=frame+1, rested=rested, held=held, rows=geometry(a.SHAFT))
    arrival["room"]["gates"] = gates(a.SHAFT)
    if a.plan(arrival, m) != "DONE":
        raise AssertionError("Cabin did not accept shaft arrival")
    downstream = ship.plan(arrival, m)
    if not downstream.startswith("here=" + a.SHAFT + " "):
        raise AssertionError("Shaft did not accept the handoff: " + downstream)
    if emit:
        emit("中井模拟落点 (233.40,110.55) 已由 ship.plan 接受")
    return stages


def sweep(emit=None):
    fleet = geometry(a.FLEET)
    outcomes = []
    for start, target, low in [((78.2,23.45), (116.6,21.36), True),
                               ((118.2,21.36), (144,19.24), True),
                               ((237.43,21.07), (277,25.23), False),
                               ((355,22.11), (391,17.4), False),
                               ((454.5,20.03), (516,8.27), False),
                               ((582,12.66), (614,13.63), False)]:
        s = obs(a.FLEET, *start, rows=fleet)
        w = a.nav.Field.snapshot(s["map"])
        p, q = w.snap(*start), w.snap(*target)
        ok = p and q and a.glide_safe(w, start[0], p.y, q, target[0], low)
        line = a.plan(s, {})
        assert_proposal(s, line)
        if not ok or (a.LOW_GLIDE if low else a.GLIDE) not in line:
            raise AssertionError((start, target, line))
        outcomes.append((start,target))
        if emit:
            emit(f"跨船候选 {start} → {target}，2 条下滑线 × {len(a.motion.TRIALS)} 组离散检查通过")
    return outcomes


class Armada(unittest.TestCase):
    def proposal(self, s, fragment, m=None):
        m = {} if m is None else m
        original = copy.deepcopy(s)
        line = a.plan(s, m)
        self.assertEqual(s, original)
        assert_proposal(s, line)
        self.assertIn(fragment, line)
        json.dumps(m)
        return line

    def stopped(self, s, m=None):
        line = a.plan(s, {} if m is None else m)
        self.assertTrue(line.startswith("STOP"), line)

    def test_required_evidence(self):
        for k,v in [("DiscoveredLocation_Armada", False), ("destroyedBayGalleonEngine", True),
                    ("destroyedBayGalleonEngine", None), ("HeroCorpseMoneyPool", 55)]:
            s = obs(a.FLEET, 82, 23.45)
            s["progress"][k] = v
            self.stopped(s)
        for k,v in [("mode", "Steel"), ("mode", None)]:
            s = obs(a.FLEET, 82, 23.45)
            s["room"]["player"][k] = v
            self.stopped(s)
        for flags in ("H", "G!", "SF", "BF"):
            self.stopped(obs(a.CABIN, 257, 110.55, flags=flags))
        self.stopped(obs(a.CABIN, 251, 110.55, hp=3))
        self.stopped(obs(a.CABIN, 257, 110.55, velocity="nan,10"))
        self.stopped({})

    def test_inputs_and_new_frame(self):
        for key,value in [("connected",False), ("remaining",1), ("current","56:r"), ("key","j")]:
            s = obs(a.CABIN, 366.85, 120.61)
            s["state"][key] = value
            self.stopped(s)
        for which in ("room", "near", "map"):
            s = obs(a.CABIN, 366.85, 120.61)
            s[which]["room" if which=="map" else "scene"] = a.FLEET
            self.stopped(s)
        s = obs(a.CABIN, 366.85, 120.61)
        s["fsms"] = "366.85,119.83 Base/RestBench|Bench Control|Idle"
        m = {}
        self.proposal(s, "450:-", m)
        self.stopped(s, m)
        s["state"]["frame"] = 2
        self.proposal(s, "450:-", m)
        s["state"]["frame"] = 3
        self.stopped(s, m)

    def test_pause_menu(self):
        s = obs(a.CABIN, 366.85, 120.61, auto=True)
        s["fsms"] = "366.85,119.83 Base/RestBench|Bench Control|Idle"
        self.proposal(s, "450:-")
        s["state"]["autoPaused"] = False
        self.stopped(s)
        s["state"]["autoPaused"] = True
        s["state"]["state"] = s["state"]["state"].replace("ContinueButton", "OptionsButton")
        self.stopped(s)
        for last in ("manual menu", "wrong room", "input timeout", "safety now", "route stopped"):
            self.stopped(dict(obs(a.CABIN, 366.85, 120.61), last=last))

    def test_cannon_idle_and_mismatched_body(self):
        for n, (x,y) in enumerate(a.CANNONS[:2]):
            s = obs(a.FLEET, x-2.55, y+1.25)
            cannon(s, n, "Idle")
            self.proposal(s, "145:j 248:rj")
            self.stopped(dict(s, shapes=""))
            self.stopped(dict(s, fsms=s["fsms"]*2))
            self.stopped(dict(s, fsms=s["fsms"].replace("Idle", "Ready")))

    def test_all_cannon_seats(self):
        for n, (x,y) in enumerate(a.CANNONS):
            for flags in ("G","F"):
                s = obs(a.FLEET, x, y+1.23, flags=flags, locked=True)
                cannon(s, n, "Ready")
                self.proposal(s, "92:j 465:-")
                s["state"]["velocity"] = "0,-14"
                self.stopped(s)

    def test_cannon_in_air_requires_matching_shot(self):
        m = {}
        s = obs(a.FLEET, 178.4, 17.13, flags="F", locked=True)
        cannon(s, 0, "Ready")
        self.proposal(s, "92:j", m)
        flight = obs(a.FLEET, 221.75, 25.7, flags="F", velocity="12,-1", auto=True, frame=2,
                     rows=[rect(220.8,21.7,229.3,22.41)])
        self.stopped(flight)
        self.proposal(flight, "1970:-:land", copy.deepcopy(m))
        flight["state"]["velocity"] = "-24,12"
        self.stopped(flight, copy.deepcopy(m))
        flight["state"]["velocity"] = "12,-1"
        flight["map"]["rows"].append(rect(223,23.7,224,35, "shot hazard","Hazard"))
        self.stopped(flight, m)

    def test_constant_horizontal_speed_does_not_prove_landing(self):
        m = {}
        seat = obs(a.FLEET,178.4,17.13,flags="F",locked=True)
        cannon(seat,0,"Ready")
        self.proposal(seat,"92:j",m)
        flight = obs(a.FLEET,210,28,flags="F",velocity="24,12",auto=True,frame=2,
                     rows=[rect(220.8,21.7,229.3,22.41)])
        self.stopped(flight,copy.deepcopy(m))
        flight["state"]["velocity"] = "19,-3"
        ring(flight,219.2,26.7)
        self.proposal(flight,"315:rs",m)

    def test_hook_does_not_assume_an_enemy_is_a_ring(self):
        s = obs(a.FLEET, 64, 10.1, rows=[rect(53,7.7,65,8.547),rect(75,21,93,21.9)])
        self.stopped(s)
        ring(s, 85, 15.4)
        self.proposal(s, "435:rj 460:rc 65:r 315:rs")
        self.stopped(dict(s, shapes=""))
        self.stopped(dict(s, fsms=s["fsms"].replace("Harpoon Ring Bay", "Bay Pirate Hookshot Ring")))
        s["map"]["rows"].append(rect(74,12,76,19,"boom","Hazard"))
        self.stopped(s)

    def test_hanging_and_dismount(self):
        # The second ring is at the top of a measured-height jump.
        s = obs(a.FLEET, 330, 20, flags="F", locked=True, auto=True, rows=[rect(300,1,305,4)])
        ring(s,330,20,"Grab Idle")
        ring(s,336,25.16)
        self.proposal(s, "431:j 315:rs")
        self.stopped(dict(s, fsms=s["fsms"].replace("Ring Grabbing","Idle")))
        self.stopped(dict(s, shapes=""))
        s["room"]["player"]["hasHarpoonDash"] = False
        self.stopped(s)
        s = obs(a.FLEET, 340.4, 145.26, flags="F", auto=True, locked=True,
                rows=[rect(355.01,142.78,362.4,143.45)])
        ring(s,340.4,145.26,"Grab Idle")
        self.proposal(s, "445:rj 40:r 468:rj 315:rc")

    def test_combat_and_safe_healing(self):
        s = obs(a.FLEET, 82, 23.45, hp=7)
        self.proposal(s, "1400:b")
        s["room"]["foes"] = [dict(name="Bay Pirate Hookshot", hp=55, live=True, xy="87,23.45")]
        self.proposal(s, "!hold")
        s["map"]["rows"] = [rect(81.4,21,92,21.9)]
        self.stopped(s)

    def test_hatch_needs_platform_change_and_open_gate(self):
        gate = door("bot2", a.CABIN, "top1", "898.23,32.98")
        s = obs(a.FLEET, 895.54, 36.23, rows=[rect(889,30,896.49,34.68),rect(896.41,33.5,900,34.68)])
        s["room"]["gates"] = [gate]
        self.stopped(s)
        s["shapes"] = "Interactive Object 897.7,34.7 898.7,36.5 Ship_Hatch/Lever Top"
        m = {}
        self.proposal(s,"92:ra",m)
        s["map"]["rows"].pop()
        s["state"]["frame"] = 2
        gate["closed"] = True
        self.stopped(s,copy.deepcopy(m))
        gate["closed"] = False
        self.proposal(s, "in=Bay_Ship_01",m)
        gate["name"] = "bot1"
        self.stopped(s)

    def test_recovering_bench_is_not_a_map_pickup(self):
        s = obs(a.CABIN,366.85,120.61)
        s["fsms"] = "366.85,119.83 Base/RestBench|Bench Control|Idle"
        s["near"]["prompt"] = True
        self.proposal(s, "92:u")
        self.stopped(dict(s,fsms=""))
        self.assertEqual("DONE", a.plan(obs(a.CABIN,367,120.61,rested=True),{"armada_goal":"bench"}))
        self.stopped(obs(a.CABIN,253.28,116.65,held=True))
        s = obs(a.CABIN,253.28,116.65,rested=True)
        s["near"]["prompt"] = True
        self.stopped(s)
        s["fsms"] = "252.67,116.47 Base/map_collectable/Map Inspect|Control|Idle"
        self.proposal(s, "80:u")
        s["progress"][a.MAP] = True
        self.assertEqual("DONE",a.plan(s,{"armada_goal":"map"}))

    def test_cannot_claim_arrival_from_a_gate_alone(self):
        s = obs(a.SHAFT,233.4,110.55,rested=True,held=True)
        s["room"]["gates"] = [door("right1",a.CABIN,"left1","235.50,111.0")]
        self.stopped(s)
        m = {}
        c = obs(a.CABIN,226.06,110.55,rested=True,held=True)
        c["room"]["gates"] = [door("left1",a.SHAFT,"right1","224.5,111.5")]
        self.proposal(c, "in=Bay_Ship_02",m)
        s["state"]["frame"] = 2
        self.assertEqual("DONE",a.plan(s,copy.deepcopy(m)))
        s["room"]["gates"][0]["gate"] = "left2"
        self.stopped(s,m)


def trace(name):
    with (PROOF / (name+".csv")).open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def calibration(emit=None):
    """Compare measured sections before and after the deliberate low-flight splice."""
    bow = trace("fort01-bow")
    glide = trace("gamorga-glide")
    cross = trace("fort06-cross1")
    back = trace("gamorga-return")
    errors = {
        "short": max(abs(a.interpolate(a.SHELF_HEIGHT, int(v["ms"])/1000) - (float(v["y"])-10.24))
                     for v in bow if 0 <= int(v["ms"]) <= 965),
        "full": max(abs(a.interpolate(a.GLIDE_OFFSETS, float(v["x"])-394.67) - (float(v["y"])-85.56))
                    for v in glide if 2366 <= int(v["ms"]) <= 6350),
        "low_prefix": max(abs(a.interpolate(a.LOW_OFFSETS, float(v["x"])-336.53) - (float(v["y"])-21.57))
                          for v in cross if 1482 <= int(v["ms"]) <= 2600),
        "return_excess": max(float(v["y"]) - 132.05 - a.interpolate(a.GLIDE_OFFSETS, 315.3-float(v["x"]))
                             for v in back if int(v["ms"]) >= 2645 and 21 <= 315.3-float(v["x"]) <= 44.5),
    }
    if emit:
        emit("已记录片段与折线的最大高度差 " + " ".join(f"{k}={v:.3f}" for k,v in errors.items()))
    return errors


@unittest.skipUnless(all(p.is_file() for p in TERRAIN), "optional Atlas terrain unavailable")
class AtlasChecks(unittest.TestCase):
    def test_ship_01_to_shaft(self):
        stages = cabin_run()
        self.assertLess(stages.index("休息"), stages.index("延迟向左登台"))
        self.assertLess(stages.index("调查地图"), stages.index("中井左门"))

    def test_main_deck_through_shaft(self):
        self.assertEqual(cabin_run(prelude=True)[-1], "中井左门")

    def test_narrow_map_shelf(self):
        world = a.nav.Field.atlas(a.CABIN)
        shelf = world.snap(253.28,116.65)
        self.assertAlmostEqual(shelf.y,116.646,places=3)
        for x in (256.92,257.,257.05):
            self.assertTrue(a.shelf_safe(world,x,110.553,shelf))
        self.assertFalse(a.shelf_safe(world,257.1,110.553,shelf))
        world.add((256.68,114,257.32,114.3),"hazard")
        self.assertFalse(a.shelf_safe(world,257.,110.553,shelf))

    def test_sailing_clearance(self):
        self.assertEqual(len(sweep()), 6)
        world = a.nav.Field.atlas(a.FLEET)
        target = world.snap(116.6,21.36)
        self.assertFalse(a.glide_safe(world,78.2,23.454,target,116.6))
        self.assertTrue(a.glide_safe(world,78.2,23.454,target,116.6,True))
        world.add((101,25,102,32),"hazard")
        self.assertFalse(a.glide_safe(world,78.2,23.454,target,116.6,True))

    def test_landmarks_do_not_substitute_for_observation(self):
        m = geometry(a.FLEET)
        for x,y in ((62.1,10.11), (332.4,8.27), (614.98,13.63), (727.25,17.0)):
            line = a.plan(obs(a.FLEET,x,y,rows=m), {})
            self.assertTrue(line.startswith("STOP"), (x, y, line))
        self.assertIn("缺少本次状态机", a.plan(obs(a.FLEET,175.86,16.074,rows=m),{}))
        s = obs(a.FLEET,457.55,20.023,rows=m)
        cannon(s,1,"Idle")
        self.assertIn("145:j 248:rj", a.plan(s,{}))

    def test_conditional_wall_requires_outline_and_contact(self):
        # The atlas records only bounds. These knots are synthetic vertical
        # faces to test what happens if a live map really has such edges.
        fleet = geometry(a.FLEET)
        for row in fleet:
            if row["name"] == "shell collider":
                l,b,r,t = row["bounds"]
                row["paths"] = [[[l,b],[l,t],[r,t],[r,b]]]
        for start, wall in (((62.1,10.11),(77.159,18.25)),((329,8.27),(342.389,16.65))):
            m = {}
            grounded = obs(a.FLEET,*start,rows=fleet)
            first = a.plan(grounded,m)
            self.assertIn(":wall", first)
            assert_proposal(grounded,first)
            for flags in ("F","WCF"):
                sample = obs(a.FLEET,*wall,rows=fleet,flags=flags,velocity="0,-5.4",auto=True,frame=2)
                line = a.plan(sample,copy.deepcopy(m))
                if flags == "F":
                    self.assertTrue(line.startswith("STOP"), line)
                else:
                    self.assertIn("197:lj",line)
                    assert_proposal(sample,line)

    def test_map_is_a_single_item_even_with_duplicate_markers(self):
        data = json.loads((ATLAS / "terrain" / (a.CABIN+".json")).read_text(encoding="utf-8-sig"))
        pickups = [m for m in data["markers"] if m["kind"] == "pickup"]
        self.assertEqual({(m["name"],m["item"],m["x"],m["y"]) for m in pickups},
                         {("Map Inspect","BayGalleonMap",252.67,116.47)})
        self.assertEqual([g["name"] for g in gates(a.FLEET) if g["to"] == a.CABIN], ["bot2"])


@unittest.skipUnless(all((PROOF / (name+".csv")).is_file() for name in TRACES),
                     "optional local movement traces unavailable")
class TraceChecks(unittest.TestCase):
    def test_quadrature_and_independent_return(self):
        differences = calibration()
        self.assertLess(differences["short"], .20)
        self.assertLess(differences["full"], .17)
        self.assertLess(differences["low_prefix"], .1)
        self.assertAlmostEqual(differences["return_excess"], 1.131, places=2)

    def test_cannon_seats_and_different_launch_speeds(self):
        for row, center in ((trace("fort06-cannon")[-1],78.23),
                            (trace("fort06-cannon2")[-1],102.33),
                            (trace("fort01-up")[0],14.17)):
            self.assertAlmostEqual(float(row["y"])-center, 1.23, places=2)
        velocities = []
        for name in ("fort06-shot", "fort06-ring4", "fort01-up"):
            first = next(r for r in trace(name) if abs(float(r["vx"])) > 8)
            velocities.append((float(first["vx"]), float(first["vy"])))
        self.assertEqual(velocities, [(-31.72,30.72), (-26.58,35.11), (13.62,52.09)])

    def test_ring_and_dismount_references(self):
        v = trace("fort06-chain1")
        first = next(r for r in v if r["key"]=="ls")
        self.assertAlmostEqual(float(first["y"])-float(v[0]["y"]), a.CASTS[0].dy, delta=.06)
        v = trace("fort06-platform")
        self.assertAlmostEqual(float(v[-1]["x"])-float(v[0]["x"]), 19.64, places=2)
        self.assertAlmostEqual(float(v[-1]["y"])-float(v[0]["y"]), -.24, places=2)


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        calibration(print)
        sweep(print)
        cabin_run(print, prelude=True)
        print("舰队尚无全程实录。首舱使用静态碰撞与模拟落点和交互状态。")
    else:
        unittest.main()
