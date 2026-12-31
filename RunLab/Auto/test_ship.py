"""Offline input-contract, stage, dynamic-object and local Atlas tests."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import re
from time import perf_counter
import unittest
from unittest.mock import patch

if __package__:
    from . import ship as h
else:
    import ship as h


LAB = Path(__file__).resolve().parents[1]
HAS_ATLAS = (LAB / "Atlas" / "terrain" / "Bay_Ship_08.json").is_file()
S1,S2,S3,S4,S5,S6,S7,S8,S9 = h.S1,h.S2,h.S3,h.S4,h.S5,h.S6,h.S7,h.S8,h.S9


def row(name, bounds, layer="Terrain"):
    return dict(name=name, bounds=bounds, layer=layer, hazard=False, trigger=False, oneway=False, paths=None)


def sample(scene, x, y, frame=1, *, escape=False, rest=False, flags="G", rows=None):
    xy = f"{x:.3f},{y:.3f}"
    q = dict(scene=scene, state=f"{scene} PLAYING {xy} hp10/10 silk12 geo1300 Hunter_v3 ok g>",
             frame=frame, id=str(frame), flags=flags, xy=xy, connected=True, autoPaused=False,
             key="", remaining=0, current="", velocity="0,0")
    gates = [dict(name=name, to=other, gate=entry, door=False, closed=False, xy=f"{gx:.2f},{gy:.2f}")
             for (here,name),(other,entry,gx,gy) in h.DOORS.items() if here == scene]
    room = dict(scene=scene, timer=300+frame*.5, movement="native", gates=gates, enabledStates=[],
                player=dict(mode="Off", respawnScene=S9 if rest else S1,
                            hasSuperJump=True, hasDoubleJump=True, hasWalljump=True,
                            hasDash=True, hasHarpoonDash=True, hasBrolly=True, nailDamage=21), foes=[])
    near = dict(scene=scene, here=xy, active=[], samples=[], prompt=False)
    p = {h.ENGINE:escape, h.MAP:True, "DiscoveredLocation_Armada":True, "HeroCorpseMoneyPool":0,
         "respawnScene":S9 if rest else S1, "respawnMarkerName":"RestBench", "hasSuperJump":True}
    if rows is None:
        rows = [row("floor", [x-32,y-3,x+32,y-h.FOOT])]
    return dict(state=q, room=room, near=near, map=dict(room=scene,rows=rows),
                progress=p, fsms="", shapes="", last="")


def update(s):
    q = s["state"]
    q.update(frame=q["frame"]+1)
    s["room"]["timer"] += .2
    return s


def gate(s,name):
    return next(g for g in s["room"]["gates"] if g["name"] == name)


def reactor(s):
    s["fsms"] = "11.60,74.12 Scene Control/Initial/Bay Galleon Engine|Control|Idle"
    return s


def dining(x, *, opened=False,rest=False,y=75.56,frame=1):
    rows = [row("floor",[224,71,249,74]), row("floor",[249,71,325,76]),
            row("persistent collider",[228.2,78,229.4,84.3])]
    if not opened:
        rows += [row("active collider",[228.2,73.1,229.4,78.3]),row("Plate",[238.253,73.3,240.802,75.519])]
    return sample(S6,x,y,frame=frame,rest=rest,rows=rows)


def rules(answer, scene):
    if not answer.startswith(f"here={scene} check=") or not 0 < h.elapsed_ms(answer) <= 6000:
        return False
    for w in answer.split():
        if w == "here="+scene or re.fullmatch(r"check=-?[\d.]+(?:,-?[\d.]+){5}",w):
            continue
        if not re.fullmatch(r"\d+:(?:-|[lrudjacbs]+|!hold|!|%[-.\d]+|~[-.\d]+(?:,0,c)?)(?::[\w=.<>-]+)?",w):
            return False
    return True


class Decisions(unittest.TestCase):
    def test_closed_escape_roof_blocks_well_launch(self):
        s = sample(S2,213,83.57,escape=True)
        roof = row("Escape/Roof Collider_Basic (33)",[205.88,87.365,222.257,101.236])
        s["map"]["rows"].append(roof)
        self.assertIn("中井船壳封顶", h.plan(s,{}))
        roof["active"] = False
        self.assertNotIn("中井船壳封顶", h.plan(s,{}))

    def move(self,s,m=None,expected=None):
        old = copy.deepcopy(s)
        memory = {} if m is None else m
        answer = h.plan(s,memory)
        self.assertEqual(old,s)
        self.assertTrue(rules(answer,s["room"]["scene"]),answer)
        if expected:
            self.assertIn(expected, answer)
        json.dumps(memory,allow_nan=False)
        return answer

    def stop(self,s,m=None,reason=""):
        answer = h.plan(s,{} if m is None else m)
        self.assertTrue(answer.startswith("STOP "),answer)
        self.assertIn(reason,answer)

    def test_preflight_refuses_unsafe_frames(self):
        for k,field,value in [
                ("state","connected",False),("state","frame",None),("state","current","120:j"),
                ("state","key","p"),("state","remaining",2),("state","velocity","nan,0"),
                ("near","here","114,54"),("near","scene",S8),("room","timer",float("inf")),
                ("room","movement","other"),("room","enabledStates",["dead"]),("map","room",S4),
                ("map","rows",[]),("progress",h.ENGINE,1),("progress","HeroCorpseMoneyPool",10),
                ("progress","DiscoveredLocation_Armada",False)]:
            s = sample(S2,232,110.6)
            s[k][field] = value
            self.stop(s)
        for last in ("manual menu","safety","input timeout","error invalid","wrong room","disconnect"):
            s = sample(S2,232,110.6)
            s["last"] = last
            self.stop(s)
        s = sample(S2,232,110.6)
        s["room"]["player"]["mode"] = "Steel"
        self.stop(s)
        s = sample(S2,232,110.6)
        s["state"]["state"] = s["state"]["state"].replace("hp10","hp3")
        self.stop(s)
        self.stop(sample(S1,225,111))
        self.stop(sample(S2,232,110.6),{"goal":"unknown"})

    def test_manual_pause_menu(self):
        for auto,end in ((False,h.CONTINUE),(True,"/OptionsButton"),(True,"/ClearSaveButton")):
            s = sample(S2,232,110.6)
            q = s["state"]
            q["autoPaused"] = auto
            q["state"] = q["state"].replace("PLAYING","PAUSED/pause") + end
            self.stop(s)
        q["state"] = q["state"].replace("/ClearSaveButton",h.CONTINUE)
        self.move(s)

    def test_lifecycle(self):
        s,m = sample(S2,232,110.6),{}
        self.move(s,m)
        self.stop(s,m,"帧号")
        s["room"]["timer"] = 1
        self.stop(update(s),m,"时间回退")
        self.stop(sample(S3,174,110.6,3),m,"非计划转场")

    def test_map_rest_guard_and_stage_change(self):
        for key,val in ((h.MAP,False),("respawnScene","Bay_Submersible"),("respawnMarkerName","unknown")):
            s = sample(S2,232,110.6)
            s["progress"][key] = val
            self.stop(s)
        self.stop(sample(S8,14,72.55),reason="09")
        s = sample(S8,29,72.55,escape=True)
        s["progress"].update(HasBayGalleonMap=False,respawnScene="Other")
        m = {}
        self.move(s,m)
        s["progress"].update(HasBayGalleonMap=True,destroyedBayGalleonEngine=False,respawnScene=S9)
        self.stop(update(s),m,"引擎标记回退")
        self.stop(sample(S6,320,77.56,escape=True))
        self.stop(sample(S8,30,72.53,escape=True),{"goal":"ready"})

    def test_branch_well_low_door_cannot_ignore_panel(self):
        s = sample(S2,213,41.55)
        gate(s,"right3")["closed"] = True
        s["map"]["rows"].append(row("terrain collider non slider",[217.1,38.2,226.5,44]))
        self.stop(s,reason="两条通道")
        s["map"]["rows"].pop()
        self.move(s)
        s = sample(S2,217.1,52.58)
        self.move(s,expected=":in=Bay_Ship_04")
        s["map"]["rows"].append(row("Platform",[218.7,51.04,220.1,57.8]))
        self.move(s,expected=":ra ")
        s = sample(S4,220.48,52.58)
        s["map"]["rows"][0]["bounds"][2] = 262.0
        s["map"]["rows"].append(row("Platform",[218.7,51.04,220.1,57.8]))
        self.assertNotIn(":ra ", self.move(s))

    def test_gate_disallows_stale_label_and_physical_blockage(self):
        for delta in (dict(to=S1),dict(gate="left3"),dict(closed=True),dict(door=True),dict(xy="223,76")):
            s = sample(S8,177.5,83.55,escape=True)
            gate(s,"right1").update(delta)
            self.stop(s)
        s = sample(S8,177.5,83.55,escape=True)
        s["map"]["rows"].append(row("unexpected",[178.25,82,179,86]))
        self.stop(s,reason="通道仍被阻挡")

    def test_plate_recheck_support_and_gate(self):
        m = {"goal":"plate"}
        s = dining(239.5,y=77.07)
        self.move(s,m,":j ")
        self.move(update(s),m,"380:-")
        self.assertFalse(m["ship"].get("plate"))
        s = dining(239.5,opened=True,frame=3)
        self.assertEqual(h.plan(s,m),"DONE")
        gate(s,"left1")["closed"] = True
        self.assertNotEqual(h.plan(update(s),m),"DONE")
        self.assertFalse(m["ship"]["plate"])
        s = dining(239.5,opened=True)
        s["map"]["rows"][0]["bounds"][0] = 230.5
        self.assertFalse(h.plate_open(h.Field.snapshot(s["map"]),s["room"]))

    def test_dining_and_east_return_directions(self):
        m = {}
        s = dining(323.2,y=77.55,opened=True)
        self.move(s,m,":in=Bay_Ship_05")
        self.assertTrue(m["ship"]["plate"])
        self.move(sample(S5,319.5,92.55,frame=2),m,":in=Bay_Ship_09")
        self.move(sample(S9,33,6.89,frame=3,rest=True),m,":in=Bay_Ship_05")
        self.move(sample(S5,319.6,77.55,frame=4,rest=True),m,":in=Bay_Ship_06")
        self.move(dining(225.8,opened=True,rest=True,frame=5),m,":in=Bay_Ship_02")
        self.move(sample(S2,183.6,41.55,frame=6,rest=True),m,":in=Bay_Ship_07")

    def test_bench_interaction_confirmation(self):
        m = {"goal":"bench"}
        s = sample(S9,14.73,6.89)
        self.stop(s,reason="长椅未见提示")
        s["near"]["prompt"] = True
        s["fsms"] = "14.73,6.12 RestBench|Bench Control|Idle"
        self.move(s,m,":u ")
        s["progress"]["respawnScene"] = S9
        s["room"]["player"]["respawnScene"] = S9
        s["fsms"] = "14.73,6.12 RestBench|Bench Control|Resting"
        s["state"]["state"] = s["state"]["state"].replace(" ok "," lock ")
        self.move(update(s),m,"315:r")
        s["state"]["state"] = s["state"]["state"].replace(" lock "," ok ")
        self.assertEqual(h.plan(update(s),m),"DONE")

    def test_fresh_bench_state_and_previous_saves(self):
        s = sample(S9,14.73,6.89,rest=True)
        s["state"]["state"] = s["state"]["state"].replace(" ok "," lock ")
        self.assertNotIn("315:r",self.move(s))
        s["near"]["active"] = ["14.73,6.12 RestBench|Bench Control|Resting"]
        self.move(s,expected="315:r")
        s["room"]["player"]["respawnScene"] = S1
        self.stop(s,reason="重生点不一致")
        s = sample(S9,14.73,6.89)
        s["near"]["prompt"] = True
        s["fsms"] = "14.73,6.12 Another NPC|Bench Control|Idle"
        self.stop(s,reason="长椅")

    def test_true_floor_prioritizes_upper_corridor_on_cold_start(self):
        s = sample(S5,319.61,92.55)
        self.move(s,expected=":in=Bay_Ship_09")
        s = sample(S5,319.61,77.56,rest=True)
        self.move(s,expected=":in=Bay_Ship_06")
        m = {}
        self.move(s,m)
        s["progress"]["respawnScene"] = S1
        s["room"]["player"]["respawnScene"] = S1
        self.stop(update(s),m,reason="09 重生点回退")

    def test_no_early_room_while_on_late_flags(self):
        for flag in ("upgradedSeafarerCrest","bayPirateBossFinalEncountered"):
            s = sample(S8,14,72.53,rest=True)
            s["progress"][flag] = True
            self.stop(reactor(s),reason="终战")
        s = sample(S2,233.4,110.55)
        s["progress"][h.MAP] = False
        s["bag"] = {"items":[dict(name="BayGalleonMap",n=0,AmountWhileHidden=1)]}
        self.stop(s,reason="地图物品")
        s["progress"][h.ENGINE] = True
        s["room"]["player"]["respawnScene"] = "Other"
        # The escape has priority over backtracking to prior checkpoints.
        s["state"]["xy"] = s["near"]["here"] = "183.5,110.55"
        s["map"]["rows"] = [row("floor",[180,107,210,109])]
        self.move(s,expected=":in=Bay_Ship_03")

    def test_hidden_chest_requires_both_live_sources_and_cannot_rewind_escape(self):
        s = sample(S2,233.4,110.55)
        s["fsms"] = "187.8,64.3 Bay Chest Variant|Control|Unopened"
        self.move(s)
        s["map"]["rows"].append(row("Bay Chest Variant",[186.01,61.995,189.51,64.145]))
        self.stop(s,reason="未开的宝箱")
        s["fsms"] = s["fsms"].replace("Unopened","Opened")
        m = {}
        self.move(s,m)
        self.assertEqual(m["ship"]["side_observation"]["states"],["Opened"])
        s["progress"][h.ENGINE] = True
        s["fsms"] = s["fsms"].replace("Opened","Closed")
        self.move(update(s),m)
        self.assertNotIn("side_observation",m["ship"])

    def test_pickup_range_is_not_a_missing_ship_map(self):
        s = reactor(sample(S8,14,72.53,rest=True))
        s["map"]["rows"].append(row("Pickup Range",[101.1,79,102.3,80.5],"Interactive Object"))
        m = {"goal":"ready"}
        self.assertEqual(h.plan(s,m),"DONE")
        self.assertEqual(m["ship"]["side_observation"]["name"],"Pickup Range")
        s = sample(S8,101.65,81.12,rest=True)
        s["near"]["prompt"] = True
        s["fsms"] = "101.7,79.9 Pickup Range|Control|Idle"
        self.stop(s,reason="支线物件")

    def test_battle_gates_and_stalled_foe(self):
        s = sample(S6,292,77.56)
        s["room"]["foes"] = [dict(name="Bay Pirate Cannon",live=True,xy="290,78",hp=50)]
        m = {}
        self.move(s,m,"1150:!")
        for _ in range(5):
            self.move(update(s),m,"1150:!")
        self.stop(update(s),m,"血量变化")
        s["room"]["foes"] = []
        s["map"]["rows"].append(row("Battle Gate Bay",[273.2,76,274.86,81.05]))
        s["state"]["xy"] = s["near"]["here"] = "285,77.56"
        self.move(s,{}, "380:-")

    def test_furnace_lid_and_gate(self):
        self.move(sample(S7,134,51.56,rest=True),expected=":rj")
        s = sample(S7,134,60.56,flags="W",rest=True)
        s["map"]["rows"].append(row("Platform",[131.83,63.25,136.21,64.66]))
        self.move(s,expected=":ua ")
        s["map"]["rows"].pop()
        self.move(s,expected=":in=Bay_Ship_08")

    def test_no_reactor_guess(self):
        s = sample(S8,14,72.53,rest=True)
        self.stop(s,reason="引擎主体")
        s["fsms"] = "13.2,74.1 engine piece small mid|Control|Idle"
        self.stop(s,reason="引擎主体")
        reactor(s)
        self.assertEqual(h.plan(s,{"goal":"ready"}),"DONE")
        s["room"]["player"]["hasDoubleJump"] = False
        self.stop(s,reason="能力")
        s["room"]["player"]["hasDoubleJump"] = True
        s["state"]["state"] = s["state"]["state"].replace("silk12","silk1")
        self.stop(s,reason="两丝")

    def test_reactor_live_object_path(self):
        s = sample(S8,14,72.53,rest=True)
        s["fsms"] = "10.51,74.57 Base/Bay_break_engine|Control|Idle"
        self.assertEqual(h.plan(s,{"goal":"ready"}),"DONE")
        for line in ("10.51,74.57 Base/Bay_break_engine/Breakable Range",
                     "10.51,74.57 Base/Bay_break_engine_piece",
                     "48.51,74.57 Base/Bay_break_engine"):
            s["fsms"] = line+"|Control|Idle"
            self.stop(s,reason="引擎主体")

    def test_reactor_limited_attempts(self):
        s,m = reactor(sample(S8,14,72.53,rest=True)),{}
        for _ in range(4):
            self.move(update(s),m)
            self.assertFalse(m["ship"]["escape"])
        self.stop(update(s),m,"重复尝试")
        s["progress"][h.ENGINE] = True
        self.move(update(s),m,"~32.8")
        self.assertTrue(m["ship"]["escape"])
        self.assertEqual(m["ship"]["observed_game_s"],0.)

    def test_breaks_distinct(self):
        a = sample(S8,48.55,92.7,flags="W",escape=True,
                   rows=[row("Breakable Wall A",[48.915,92.015,51.11,97.189])])
        self.move(a,expected=":ra ")
        b = sample(S8,128,68.55,escape=True)
        b["map"]["rows"].append(row("Breakable Wall B",[125.062,71.58,131.02,73.58]))
        self.move(b,expected=":ua ")
        b["map"]["rows"][-1]["name"] = "other hazard"
        self.stop(b, reason="未知阻挡")

    def test_no_ascent_on_disabled_ability_and_settle(self):
        s = sample(S8,128,68.55,escape=True)
        s["map"]["rows"].append(row("ceiling",[124,85.3,170,93]))
        self.assertIn(":%",self.move(s))
        s["progress"]["hasSuperJump"] = False
        self.assertNotIn(":%",self.move(s))
        self.move(sample(S2,213.15,109.7,flags="F"),expected=":land")
        self.move(sample(S3,54.5,121.5,flags="F",escape=True),expected="330:-:land")

    def test_window_requires_activated_script(self):
        s = sample(S3,54.3,120.55,escape=True)
        self.stop(s,reason="玻璃")
        s["fsms"] = "52.45,123.16 Scene Control/Escape/Bay Galleon Break Window|Control|Idle"
        self.move(s,expected=":la:scene")
        s["progress"][h.ENGINE] = False
        s["map"]["rows"][0]["bounds"][2] = 78
        # In the initial phase the actual bridge has a separate lower room.
        s["state"]["xy"] = s["near"]["here"] = "175,110.55"
        s["map"]["rows"].append(row("entry",[165,107,177,109]))
        self.assertNotIn(":la:scene",self.move(s))

    def test_scripted_transfer_may_skip_cut(self):
        for skip in (True,False):
            m = {}
            s = sample(S3,54.5,120.55,escape=True)
            s["shapes"] = "Hero Detector* 52.1,122.0 52.9,124.2 Scene Control/Escape/Bay Galleon Break Window"
            self.move(s,m)
            if not skip:
                self.move(sample(h.CUT,733.5,13.5,frame=2,escape=True,flags="F"),m,":in=Bay_Treasure_Island")
            self.assertEqual(h.plan(sample(h.ISLAND,217.47,9.9,frame=3,escape=True),m),"DONE")
        self.stop(sample(h.ISLAND,270,58.18,escape=True),reason="登陆点")
        self.stop(sample(h.ISLAND,217.47,9.9,escape=False))
        self.stop(sample(h.ISLAND,217.47,9.9,escape=True),reason="连续观测")

    def test_flood_override_and_no_repeated_jump(self):
        s = sample(S3,80.3,105.0,escape=True,flags="SF",rows=[row("ledge",[70,100,77.5,106.1])])
        s["state"]["state"] = s["state"]["state"].replace("ok g>","lock air< swim")
        s["near"].update(up=-1,right=-1,left=-1,floor=[-1.]*33)
        s["room"]["enabledStates"] = ["swimming","falling","inSaltWater"]
        s["waters"] = dict(scene=S3,lure=-1,pools=[dict(Scene=S3,Left=65.5,Right=172.9,Y=103.4,Lava=False)])
        m = {}
        self.move(s,m,":lj ")
        self.assertEqual(m["ship"]["water_stage"],"escape")
        s["state"]["id"] = "new"
        self.stop(update(s),m,"船内落水")
        s["waters"]["scene"] = S5
        self.stop(s,reason="船内落水")


def _dry():
    return {
        S2: ((232.5,110.6),(216.72,110.55),(213.1,105.3),(213.06,70.4),(213.06,58.55),(217.1,52.56)),
        S4: ((220.5,52.58),(259.8,52.55),(263.5,41.55),(300.5,41.55),(322,37.55)),
        S5: ((320,37.55),(331.7,35.55),(331.85,64.58),(324.6,77.56),(319.6,92.56),(319.6,77.56)),
        S6: ((322.5,77.55),(316.1,77.55)),
        S7: ((192.5,41.55),(169.7,21.55),(141,38.55),(113,21.56),(111.4,51.56),(134,51.56)),
        S8: ((130,68.56),(120.1,68.56),(85.2,68.55),(80.82,54.55),(30.7,72.53),(17.91,72.53),(13.95,72.53)),
        S9: ((32.5,6.89),(14.73,6.89),(33,6.89))
    }


def verify_terrain():
    """Local platform candidates with unchanged serialized geometry."""
    rows = []
    for scene, pts in _dry().items():
        world = h.Field.atlas(scene)
        for a,b in zip(pts,pts[1:]):
            r = h.nav.plan(world, a,b, {"wall","double","soar","dash"}, 3, limit=30)
            rows.append((scene,a,b,r["status"],r.get("end"),len(r["segments"])))
    return rows


def geometry(scene, remove=(), activate=()):
    """Reproduce a conditional fixture, retaining ground, other gates and hazards."""
    from field import terrain_slabs
    data = json.loads((LAB / "Atlas" / "terrain" / (scene+".json")).read_bytes())
    rows = [row("tile", slab) for slab in terrain_slabs(data)]
    for obj in data["obstacles"]:
        if (obj["active"] or obj["id"] in activate) and obj["id"] not in remove:
            rows.append(row(obj["name"],obj["bounds"]))
    for mark in data["markers"]:
        if mark.get("hazardType")==2 and mark["active"]:
            x,y = mark["x"],mark["y"]
            rows.append(row(mark["name"],[x-1,y-1,x+1,y+1],"Spikes"))
    return rows


def escape_examples():
    """Selected independent feedback snapshots, deliberately not simulated gameplay.

    A point is an observation input, not the measured result of the previous keys.
    The list includes the two breaks, an obstruction, a gate, turns, rises and the
    scripted cutscene. The aggregate is a planner benchmark, not a run timer.
    """
    seq = []
    def add(scene,x,y, *, flags="G", support=None, extra=(), phase=None):
        f = sample(scene,x,y,len(seq)+1,escape=True,rest=True,flags=flags)
        if support:
            f["map"]["rows"][0]["bounds"][0], f["map"]["rows"][0]["bounds"][2] = support
        f["map"]["rows"].extend(extra)
        seq.append((f,phase))
        return f
    add(S8,19.9,72.53,support=(12,34.4))
    add(S8,32.8,72.53,support=(12,34.4))
    add(S8,48.55,83.7,flags="W",extra=[row("terrain collider",[48.91,76,52,92])])
    add(S8,48.55,92.7,flags="W",extra=[row("Breakable Wall A",[48.915,92.015,51.11,97.189])],phase="破墙 A")
    add(S8,51.8,93.55,support=(49,63))
    add(S8,62,93.55,support=(49,63))
    add(S8,64.93,77.16,support=(62,67),extra=[row("block",[67,75,76,79])])
    add(S8,69.9,80.55,support=(67,76),extra=[row("Solid",[71.659,61.004,76.005,85.102])],phase="破墙 oneway")
    add(S8,70.6,80.55,support=(67,76))
    add(S8,80.72,74.6,flags="F")
    add(S8,85.45,68.55,support=(84,92))
    add(S8,122,68.55,support=(119,132))
    add(S8,128,68.55,support=(119,132),extra=[row("Breakable Wall B",[125.06,71.58,131.02,73.58])],phase="破墙 B")
    add(S8,128.1,68.55,support=(119,132),extra=[row("ceiling",[124,85.3,170,93])])
    add(S8,131.2,83.55,support=(130,141.1))
    add(S8,148.3,83.55,support=(144,155.6))
    add(S8,166,83.55,support=(162,182))
    add(S8,177.52,83.55,support=(162,182),extra=[row("Solid",[178.22,75,183.38,87])])
    add(S8,177.52,83.55,support=(162,182),phase="过门 right1")
    add(S2,180.5,83.55,support=(178,183.4))
    add(S2,202.43,83.55,support=(199,210),extra=[row("Platform",[203.2,81.8,204.6,87.4])])
    add(S2,205.35,83.55,support=(199,210),extra=[row("Platform",[206.6,82,208,96])])
    add(S2,205.97,83.55,support=(199,210),extra=[row("Platform",[206.6,82,208,96])])
    add(S2,209.5,83.55,support=(199,210))
    add(S2,210.8,96.2,flags="W",extra=[row("wall",[208,83,210.45,99])])
    add(S2,213.06,105.25,support=(211.4,214.85))
    add(S2,207.64,110.55,extra=[row("Hero Solid",[203.9,108.2,207.209,115.55])])
    add(S2,206.1,110.55,support=(181,210))
    add(S2,187.28,110.55,extra=[row("Hero Solid",[182.92,107.66,186.22,114.98])])
    add(S2,183.5,110.55,phase="过门 left1")
    add(S3,174.1,110.55,support=(165,177))
    add(S3,149.6,110.55,support=(139.2,158))
    add(S3,134.1,103.55,extra=[row("Hero Solid",[128.876,102.9,132.14,115.3])])
    add(S3,134.1,103.55,support=(114,165))
    add(S3,111.2,99.55,support=(102,116),extra=[row("ledge",[84,100,104,102])])
    add(S3,105.9,99.55,support=(102,116),extra=[row("ledge",[84,100,104,102])])
    add(S3,100.3,103.65,support=(84,104))
    add(S3,85.9,103.65,support=(84,104))
    add(S3,76.6,99.55,support=(74,87),extra=[row("ceiling",[69,126,83,130])])
    add(S3,72.3,120.55,support=(50,74))
    p = add(S3,54.5,120.55,support=(50,74),phase="玻璃窗")
    p["fsms"] = "52.445,123.163 Scene Control/Escape/Bay Galleon Break Window|Control|Idle"
    add(h.CUT,733.5,13.5,flags="F",phase="等待剧情")
    add(h.ISLAND,217.47,9.9)
    return seq


def benchmark():
    seq = escape_examples()
    mem, by_room, latency, limits = {}, {}, [], []
    for index,(s, phase) in enumerate(seq):
        t0 = perf_counter()
        result = h.plan(s,mem)
        latency.append((perf_counter()-t0)*1000)
        if index == len(seq)-1:
            if result != "DONE":
                raise AssertionError(result)
            break
        if not rules(result,s["room"]["scene"]):
            raise AssertionError((index,s["state"]["xy"],result))
        if phase and mem["ship"]["phase"] != phase:
            raise AssertionError((index,phase,mem["ship"]["phase"]))
        by_room.setdefault(s["room"]["scene"],[]).append(mem["ship"]["phase"])
        limits.append(h.elapsed_ms(result))
    return dict(calls=len(seq),phases=by_room,peak_ms=max(latency),sum_ms=sum(latency),
                segment_limit_ms=max(limits),sum_limits_ms=sum(limits))


class Metadata(unittest.TestCase):
    @unittest.skipUnless((LAB/"Bay"/"rooms.jsonl").is_file(),"本机场景核对")
    def test_optional_objects_are_anchors_not_ownership(self):
        rooms = {q["sc"]:q for q in map(json.loads,(LAB/"Bay"/"rooms.jsonl").read_text(
            encoding="utf-8-sig").splitlines())}
        for scene,(name,x,y) in h.SIDE_OBJECTS.items():
            self.assertIn([name,x,y],rooms[scene]["objects"])

    def test_anchors_levers_and_scripts(self):
        rooms = json.loads((LAB/"Atlas"/"rooms.json").read_bytes())
        special = json.loads((LAB/"Atlas"/"special.json").read_bytes())
        for (scene,key),(dest,entry,x,y) in h.DOORS.items():
            gate, = (g for g in rooms[scene]["gates"] if g["name"] == key)
            self.assertEqual((gate["target"],gate["entry"],gate["x"],gate["y"]),(dest,entry,x,y))
            back, = (g for g in rooms[dest]["gates"] if g["name"] == entry)
            self.assertEqual((back["target"],back["entry"]),(scene,key))
        for scene,x,y in h.LEVER.values():
            self.assertTrue(any(p["name"]=="Lever Top" and p["x"]==x and p["y"]==y
                                for p in rooms[scene]["points"]),(scene,x,y))
        for scene,(name,x,y,dest,entry) in h.SCRIPTS.items():
            rule, = (r for r in special[scene] if r["name"]==name and r["kind"]=="script")
            self.assertTrue(rule["matched"])
            self.assertEqual((rule["x"],rule["y"],rule["target"],rule["entry"]),(x,y,dest,entry))
        self.assertIn("door_arrive",{g["name"] for g in rooms[h.ISLAND]["gates"]})

    def test_no_global_search_after_engine(self):
        with patch.object(h.nav,"navigate",side_effect=AssertionError("escape called navigator")):
            data = benchmark()
        self.assertLessEqual(data["segment_limit_ms"],6000)
        self.assertEqual(set(data["phases"]),{S8,S2,S3,h.CUT})
        self.assertGreaterEqual(data["calls"],40)

    @unittest.skipUnless((LAB/"Auto"/"guard.py").is_file(),"可选纯检查模块")
    def test_escape_input_grammar(self):
        if __package__:
            from . import guard
        else:
            import guard
        m = {}
        for s,_ in escape_examples()[:-1]:
            self.assertEqual(guard._kind(h.plan(s,m),s["room"]["scene"]),"action")


@unittest.skipUnless(HAS_ATLAS,"本地地形未随公开源码分发")
class Terrain(unittest.TestCase):
    def test_independent_actual_landings(self):
        for scene,points in _dry().items():
            for (x,y) in points:
                if scene == S8 and x == 13.95:
                    continue
                self.assertTrue(h.Field.atlas(scene).snap(x,y), (scene,x,y))

    def test_dry_runs(self):
        rows = verify_terrain()
        for scene,a,b,status,end,_ in rows:
            if scene == S8 and b[0] == 13.95:
                self.assertIsNone(h.Field.atlas(S8).snap(*b))
                self.assertEqual(status,"unresolved")
                continue
            if scene == S2 and a[0] == 216.72:
                self.assertEqual(status,"partial")
                continue
            self.assertEqual(status,"candidate",(scene,a,b,status,end))
            self.assertLess(math.dist(end,b),.59)

    def test_well_drop_sweep_with_overlapping_floors(self):
        from arcs import DX, ACC, DT, hits
        world = h.Field.atlas(S2)
        for delta in (-.2,0,.2):
            x = 216.72 + delta
            support = [p for p in world.platforms if p.margin(x) >= 0 and abs(p.y - 110.55) < .2]
            z = max(p.z for p in support)
            edge = min(p.left for p in support)-.62
            target = world.snap(213.15,105.3)
            v, path = 0., [(x,z)]
            for _ in range(55):
                if x <= edge:
                    v -= ACC
                    z = max(target.z,z+v*DT)
                x = max(213.15,x-DX)
                path.append((x,z))
            self.assertFalse(hits(path,world.objects))
            self.assertEqual(target.z,z)
            self.assertTrue(target.margin(x) > .6)

    def test_plate_independent_from_battle_colliders(self):
        boxes = json.loads((LAB/"Atlas"/"terrain"/(S6+".json")).read_bytes())["obstacles"]
        low, = (b for b in boxes if b["name"] == "active collider")
        initial = h.Field.atlas(S6)
        room = sample(S6,239.5,77.07)["room"]
        self.assertFalse(h.plate_open(initial,room))
        after = h.Field.snapshot(dict(room=S6,rows=geometry(S6,remove=(low["id"],))))
        self.assertTrue(h.plate_open(after,room))
        self.assertTrue(any("Battle Gate Bay" in o[5] for o in after.objects))

    def test_initial_barriers_and_conditional_anchors(self):
        world = h.Field.atlas(S2)
        self.assertTrue(h._near_body(world,221.9,41.55,4.15))
        initial = h.Field.atlas(S8)
        self.assertTrue(h._near_body(initial,180.14,84.23))
        boxes = json.loads((LAB/"Atlas"/"terrain"/(S8+".json")).read_bytes())["obstacles"]
        for key in ("A","B"):
            _,x,y,name = h.BREAKS[key]
            wall, = (o for o in boxes if o["name"]==name)
            a,b,c,t = wall["bounds"]
            self.assertTrue(a<x<c and b<y<t and not wall["active"])
            variant = h.Field.snapshot(dict(room=S8,rows=geometry(S8,activate=(wall["id"],))))
            self.assertIn(name,[o[5] for o in h._near_body(variant,x,y)])

    def test_first_candidates_by_room(self):
        for scene,(x,y) in ((S2,(232.5,110.6)),(S3,(174,110.55)),(S4,(220.5,52.55)),
                            (S5,(320,37.55)),(S6,(320,77.56)),(S7,(192.5,41.55)),
                            (S8,(129.5,68.55)),(S9,(32.5,6.89))):
            s = sample(scene,x,y,rows=geometry(scene),rest=scene in (S7,S8))
            result = h.plan(s,{})
            self.assertTrue(rules(result,scene),(scene,result))


if __name__ == "__main__":
    unittest.main()
