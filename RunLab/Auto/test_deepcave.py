"""Local 33502 geometry checks and independent synthetic feedback for deepcave."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import re
import unittest
from unittest.mock import patch

try:
    from . import deepcave as d
except ImportError:
    import deepcave as d

LAB = Path(__file__).resolve().parents[1]
P = d.pirates


def row(name, bounds, layer="Terrain", **extra):
    return dict(name=name, bounds=bounds, layer=layer, trigger=layer == "Hero Detector",
                oneway=False, hazard=False, paths=None, **extra)


def atlas_map(scene, *, opened=()):
    """Conservative offline geometry. Polygon bounds are never claimed as exact paths."""
    from field import terrain_slabs
    t = json.loads((LAB / "Atlas" / "terrain" / (scene + ".json")).read_bytes())
    rows = [row("tile", b) for b in terrain_slabs(t)]
    for o in t["obstacles"]:
        if not o["active"] or o["name"] in opened:
            continue
        rows.append(row(o["name"], o["bounds"]))
    for o in t["markers"]:
        if o.get("hazardType") == 2 and o["active"]:
            x, y = o["x"], o["y"]
            rows.append(row(o["name"], [x - 1, y - 1, x + 1, y + 1], "Spikes"))
    rows.extend(row(g["name"], g["box"], "Hero Detector")
                for g in P._atlas("rooms")[scene]["gates"] if g.get("box") and g["active"] and not g["door"])
    return {"room": scene, "rows": rows}


def sample(scene, x, y, frame=1, *, stone=False, won=False, geometry=None, rest=False):
    pos = f"{x:.3f},{y:.3f}"
    q = dict(scene=scene, xy=pos, state=f"{scene} PLAYING {pos} hp10/10 silk13 geo210 Hunter_v3 ok g>",
             flags="G", frame=frame, connected=True, key="", remaining=0, current="", id=str(frame),
             velocity="0,0", autoPaused=False)
    gates = [dict(name=key, xy=f"{gx:.2f},{gy:.2f}", to=dest, gate=door, closed=False, door=False)
             for (here, key), (dest, door, gx, gy) in d.GATES.items() if here == scene]
    room = dict(scene=scene, player=dict(mode="Off", respawnScene=scene if rest else d.SUB,
                hasDash=True, hasDoubleJump=True, hasWalljump=True,
                hasBrolly=True, hasHarpoonDash=True, nailDamage=21), movement="native", gates=gates,
                enabledStates=["onGround"], foes=[])
    near = dict(scene=scene, here=pos, prompt=False, samples=[], active=[])
    prog = {P.SUB_OK: True, P.DEPTHS: True, P.CREW: won or stone, P.TAKEN: stone, P.ARMADA: False,
            "hasSuperJump": True, "HeroCorpseMoneyPool": 0, "respawnScene": scene if rest else d.SUB,
            "respawnMarkerName": "RestBench", "BaySubEnteredFromScene": d.C1}
    missing = [P.CAPTAIN] + ([] if prog[P.CREW] else [P.DREAD])
    journal = dict(all=258, complete=258 - len(missing),
                   entries=[dict(name=n, have=0, want=1) for n in missing])
    if geometry is None:
        geometry = dict(room=scene, rows=[row("test floor", [x-8, y-2.5, x+8, y-d.FOOT])])
        if scene == d.C1:
            geometry["rows"].append(row("Open Range", [15, 29, 19, 35], "Hero Detector"))
    return dict(state=q, room=room, near=near, map=geometry, progress=prog, journal=journal,
                fsms="", bag={"items": []}, last="")


def next_frame(s):
    s["state"]["frame"] += 1
    s["state"]["id"] = str(s["state"]["frame"])
    return s


def wet_frame(frame=1, *, auto=False, x=79.4):
    s = sample(d.C2, x, 8.3, frame)
    view = "PAUSED/pause" if auto else "PLAYING"
    s["state"].update(flags="SF", autoPaused=auto, velocity="-1.5,0",
                      state=f"{d.C2} {view} {x},8.3 hp9/10 silk9 geo0 Hunter_v3 lock air< swim "
                            "_UIManager/UICanvas" + d.CONTINUE)
    s["room"]["enabledStates"] = ["swimming", "falling", "inSaltWater"]
    s["near"].update(up=-1, left=-1, right=-1, floor=[-1.]*33)
    s["waters"] = dict(scene=d.C2, lure=-1, pools=[
        dict(Scene=d.C2,Left=60.1,Right=169.3,Y=6.7,Lava=False)])
    s["map"]["rows"] = [row("ledge", [83.7, 1, 96, 9.9])]
    return s


def opening(s, name, side=.54):
    x, y, _, _ = d.BARRIERS[name]
    s["map"]["rows"].append(row({
        "upper": "Battle Gate Bay", "lower": "Battle Gate Bay (2)", "wall5": "Breakable Wall",
        "arena": "Battle Gate Kelp", "wall11": "Breakable Wall", "plank": "Hero Solid",
    }[name], [x-side, y-1.5, x+side, y+4]))


def actor(name, x, y, hp=60):
    return dict(name=name, xy=f"{x},{y}", hp=hp, live=True)


class Feedback(unittest.TestCase):
    def check_move(self, s, m, pattern=None):
        old = copy.deepcopy(s)
        result = d.plan(s, m)
        self.assertEqual(s, old)
        self.assertTrue(result.startswith("here=" + s["state"]["scene"] + " check="), result)
        self.assertLessEqual(d.nav.length(result.split()), 6000)
        for word in result.split()[1:]:
            if word == "here=" + s["state"]["scene"]:
                continue
            if word.startswith("check="):
                self.assertEqual(len(word[6:].split(",")), 6)
            else:
                self.assertRegex(word, r"^\d+:(?:[lrudjacs bz]+|-|!hold|!|%[-.\d]+|~[-.\d]+(?:,0,c)?)(?::[\w=.<>-]+)?$")
        self.assertNotIn(",,", result)
        json.dumps(m, allow_nan=False)
        if pattern:
            self.assertRegex(result, pattern)
        return result

    def stop(self, s, m=None, reason=""):
        result = d.plan(s, {} if m is None else m)
        self.assertTrue(result.startswith("STOP "), result)
        self.assertIn(reason, result)

    def test_launch_in_sub_and_post_transition(self):
        s = sample(d.SUB, 22, 8.43)
        m = {}
        self.check_move(s, m, r":j:scene")
        self.assertEqual(m["deepcave"]["expect"], d.C1)
        self.stop(s, m, "帧号")
        self.stop(sample(d.C2, 2, 11.55, 2), m, "转场")
        self.check_move(sample(d.C1, 31, 31.59, 3), m, r"~35")

    def test_dock_only_by_gate(self):
        for value in ({"to": d.C9}, {"gate": "top1"}, {"xy": "5,4"}, {"closed": True}):
            s = sample(d.SUB, 22, 8.43)
            s["room"]["gates"][0].update(value)
            self.stop(s)

    def test_invalid_guard(self):
        for target, key, value in [
                ("state", "connected", False), ("state", "current", "2:j"), ("state", "key", "j"),
                ("state", "remaining", 1), ("state", "xy", "nan,7"), ("near", "here", "70,8.4"),
                ("map", "room", d.C1), ("map", "rows", []), ("room", "scene", d.C9),
                ("state", "frame", None), ("progress", "HeroCorpseMoneyPool", 10),
                ("progress", P.DEPTHS, False), ("progress", P.ARMADA, True),
                ("progress", P.CREW, 1), ("progress", P.TAKEN, True), ("state", "flags", "H")]:
            s = sample(d.SUB, 22, 8.43)
            s[target][key] = value
            self.stop(s)
        for last in ("safety", "manual menu", "input timeout", "error invalid", "disconnect", "wrong room"):
            s = sample(d.SUB, 22, 8.43)
            s["last"] = last
            self.stop(s)
        s = sample(d.SUB, 22, 8.43)
        s["room"]["player"]["mode"] = "Steel"
        self.stop(s)

    def test_manual_pause_and_menu(self):
        for auto, suffix in ((False, d.CONTINUE), (True, "/OptionsButton"), (True, "/SaveProfileScreen")):
            s = sample(d.SUB, 22, 8.43)
            q = s["state"]
            q["state"] = q["state"].replace("PLAYING", "PAUSED/pause") + suffix
            q["autoPaused"] = auto
            self.stop(s)
        s = sample(d.SUB, 22, 8.43)
        q = s["state"]
        q["state"] = q["state"].replace("PLAYING", "PAUSED/pause").replace(" ok ", " lock ") + d.CONTINUE
        q["autoPaused"] = True
        self.check_move(s, {})

    def test_locks_and_limits(self):
        s, m = sample(d.SUB, 22, 8.43), {}
        self.check_move(s, m)
        self.check_move(next_frame(s), m)
        self.stop(next_frame(s), m, "重复")
        self.stop(sample(d.SUB, 22, 8.43), {"goal": "unlock"})
        s = sample(d.SUB, 22, 8.43)
        s["state"]["state"] = s["state"]["state"].replace("hp10", "hp3")
        self.stop(s)

    def test_clearance_required_for_plank(self):
        s, m = sample(d.C6, 38.5, 18.55), {}
        opening(s, "plank")
        self.check_move(s, m, ":ra ")
        self.check_move(next_frame(s), m, ":ra ")
        s["map"]["rows"].pop()
        self.check_move(next_frame(s), m, ":r:scene")
        self.assertEqual(m["deepcave"]["expect"], d.W)

    def test_upper_and_lower_separate(self):
        for task, x, y in (("upper", 47.6, 33.56), ("lower", 45.73, 18.56)):
            s, m = sample(d.W, x, y, rest=True), {}
            opening(s, task)
            self.check_move(s, m, ":ua ")
            self.check_move(next_frame(s), m, ":ua ")
            self.assertNotIn("expect", m["deepcave"])
            self.assertEqual(m["deepcave"]["pending"], task)
        s = sample(d.W, 47.6, 33.56)
        opening(s, "upper")
        s["map"]["rows"][-1]["name"] = "unknown"
        self.stop(s, reason="未知阻挡")

    def test_activated_trail_not_inferred_from_lever(self):
        s, m = sample(d.W, 115.66, 28.57), {"goal": "track"}
        s["near"]["prompt"] = True
        self.check_move(s, m, "650:-")
        self.assertNotIn("clues", m["deepcave"])
        s["near"]["active"] = ["115.96,27.29 Tracking Object|Control|Idle"]
        self.check_move(next_frame(s), m, ":u ")
        self.assertNotIn("clues", m["deepcave"])
        s["state"]["state"] = s["state"]["state"].replace(" ok ", " lock ")
        s["near"]["active"] = ["115.96,27.29 Tracking Object|Control|Cancelable"]
        self.check_move(next_frame(s), m, ":z ")
        s["state"]["state"] = s["state"]["state"].replace(" lock ", " ok ")
        s["near"]["prompt"] = False
        s["fsms"] = "113.3,30.2 Bay Cave Trail Parent/Active/Tracking Trail|Tracking|Idle"
        self.check_move(next_frame(s), m, "650:-")
        self.assertNotIn("clues", m["deepcave"])
        s["fsms"] = "113.3,30.2 Bay Cave Trail Parent/Active/Tracking Trail|Control|Active"
        self.assertEqual(d.plan(next_frame(s), m), "DONE")

    def test_real_ledge_in_water_prefers_dry_arc(self):
        s = sample(d.C2, 61.9, 11.55)
        s["map"]["rows"] = [row("ground", [50, 8, 63, 10]), row("islet", [67, 7.5, 74, 10])]
        point = d.OUT[d.C2][2]
        a = d.Route(s, {}, "roundtrip")
        self.assertTrue(67 < a.islet(point, d.SURFACE[d.C2]).x < 74)
        m = {}
        self.check_move(s, m)
        self.assertEqual(m["deepcave"]["phase"], "平台 walk")

    def test_bench_requires_respawn(self):
        s = sample(d.C11, 77.21, 13.72)
        s["near"]["prompt"] = True
        s["near"]["active"] = ["77.21,12.67 RestBench|Bench Control|Idle"]
        m = {"goal": "bench"}
        self.check_move(s, m, ":u ")
        s["progress"]["respawnScene"] = d.C11
        s["room"]["player"]["respawnScene"] = d.C11
        self.assertEqual(d.plan(next_frame(s), m), "DONE")

    def test_water_recovery(self):
        s, m = sample(d.C2, 61.9, 11.55), {}
        self.check_move(s, m, ":rc ")
        wet = wet_frame(2)
        self.check_move(wet, m, ":rj ")
        wet["state"]["state"] = wet["state"]["state"].replace("hp9", "hp4")
        self.stop(next_frame(wet), m)

    def test_swim_locked_and_auto_pause_preempt_lock_and_combat(self):
        for auto in (True, False):
            s, m = wet_frame(auto=auto), {}
            sw = d._swimmer()
            with patch.object(sw,"recovery",wraps=sw.recovery) as rescue:
                with patch.object(d.Route, "lock_response", side_effect=AssertionError("ordinary lock")):
                    self.check_move(s, m, "390:rj")
                    self.stop(s, m, "帧号")
            self.assertEqual(rescue.call_count, 1)
            self.assertIs(rescue.call_args.args[0], s)
            self.assertEqual(rescue.call_args.kwargs["target_x"], 86.1)
            self.assertEqual(m["deepcave"]["rescue_stage"], "escape")
            self.stop(next_frame(s), m, "游泳恢复")

    def test_no_rescue_on_manual_takeover_or_stale_surfaces(self):
        for field, value in (("connected", False), ("autoPaused", False),
                             ("remaining", 1), ("flags", "F")):
            s = wet_frame(auto=True)
            s["state"][field] = value
            self.stop(s)
        for field, val in (("scene",d.C1), ("lure",0), ("pools",[])):
            s = wet_frame()
            s["waters"][field] = val
            self.stop(s, reason="游泳恢复")
        s = wet_frame()
        s["room"]["enabledStates"] = []
        self.stop(s, reason="游泳恢复")
        s = wet_frame()
        s["near"]["samples"] = [dict(name="spike",xy="79.5,8.3",risk=1)]
        self.stop(s, reason="游泳恢复")

    def test_swim_target_pulse_and_landing_resets_only_local_prediction(self):
        s,m = wet_frame(x=72),{}
        self.check_move(s,m,":r:x>")
        data = m["deepcave"]
        self.assertEqual(data["rescue_stage"], "approach")
        self.check_move(wet_frame(2,x=79.4),m,"390:rj")
        self.assertIn("water_rescue",data)
        data["local"]["before_water"] = True
        data["landing"] = "reverse"
        dry = sample(d.C2,86.1,11.45,3)
        dry["near"]["floor"] = [1.87]*33
        dry["map"]["rows"] = [row("ledge",[83.7,1,96,9.9])]
        self.check_move(dry,m,"~95.4")
        self.assertEqual(data["rescue_stage"],"landed")
        self.assertNotIn("water_rescue",data)
        self.assertNotIn("before_water",data["local"])
        self.assertNotIn("landing",data)
        self.assertEqual(data["i"],3)

    def test_no_ordinary_action_in_air_after_rescue(self):
        s,m = wet_frame(),{}
        self.check_move(s,m)
        dry = sample(d.C2,84.5,13.9,2)
        dry["state"].update(flags="F",velocity="2,-3")
        dry["room"]["enabledStates"] = ["falling"]
        self.stop(dry,m,"游泳恢复")
        self.assertEqual(m["deepcave"]["rescue_stage"],"air")

    def test_low_ceiling_and_no_ability(self):
        s = sample(d.C2, 61.9, 11.55)
        s["map"]["rows"].append(row("roof", [61, 14, 69, 16]))
        self.stop(s, reason="净空")
        s["map"]["rows"].pop()
        s["room"]["player"]["hasDoubleJump"] = False
        self.stop(s, reason="二段跳")

    def test_inspect_fight_wave_gap_then_pickup(self):
        s, m = sample(d.C11, 177.12, 52.67, rest=True), {"goal": "stone"}
        s["near"].update(prompt=True, active=["177.1,53.3 Inspect Region|Control|Idle"])
        self.check_move(s, m, ":u ")
        s["near"]["prompt"] = False
        s["room"]["foes"] = [actor("Bay Pirate Cannon Kelp Variant", 174, 53)]
        self.check_move(next_frame(s), m, ":!hold")
        s["room"]["foes"] = []
        self.check_move(next_frame(s), m, "650:-")
        s["room"]["foes"] = [actor(d.BOSS, 170, 54, 1040)]
        self.check_move(next_frame(s), m, ":!hold")
        self.assertFalse(m["deepcave"]["won"])
        loot = sample(d.C11, 170.37, 52.67, 5, won=True, rest=True)
        loot["near"].update(prompt=True, active=["170.37,51.79 Collectable Item Pickup Return|Control|Idle"])
        self.check_move(loot, m, ":u ")
        loot["bag"]["items"] = [dict(name=P.STONE, n=1)]
        self.assertEqual(d.plan(next_frame(loot), m), "DONE")

    def test_no_victory_from_actor_disappearing_or_wrong_journal(self):
        s = sample(d.C11, 177.12, 52.67, rest=True)
        self.stop(s, reason="遗体")
        s["progress"][P.CREW] = True
        self.stop(s, reason="日志")
        s = sample(d.C11, 170.37, 52.67, won=True, rest=True)
        s["room"]["foes"] = [actor(d.BOSS, 181, 55)]
        self.stop(s, reason="仍在场")

    def test_roundtrip_requires_stone_and_actual_hatch(self):
        m = {}
        s = sample(d.C1, 20.71, 33.25, stone=True)
        next(g for g in s["room"]["gates"] if g["name"] == "bot_sub")["closed"] = True
        self.check_move(s, m, ":~17:scene")
        self.assertEqual(d.plan(sample(d.SUB, 22, 8.43, 2, stone=True), m), "DONE")
        s["map"]["rows"].pop()
        self.stop(s, reason="舱盖感应区")
        s = sample(d.SUB, 22, 8.43, stone=True)
        s["room"]["gates"][0]["to"] = "Bay_Fort_01"
        self.stop(s, reason="未通往")

    def test_low_ceiling_only_confirmed_surface(self):
        s = sample(d.C2, 61.9, 11.55)
        rows = s["map"]["rows"]
        rows.extend([row("roof", [61, 14, 69, 16]), row("Hard Water Surface", [60, 2, 169, 6.7], "Water Surface")])
        self.check_move(s, {}, ":rc ")
        rows.append(row("solid", [65, 10, 66, 17]))
        self.stop(s, reason="净空")

    def test_bubble_only_in_reach_without_damage(self):
        s = sample(d.C2, 95.4, 11.43)
        s["near"]["samples"] = [dict(name="Bubble", xy="95.6,13.4", risk=0)]
        self.check_move(s, {}, "365:j")
        s["near"]["samples"][0].update(risk=1)
        self.stop(s, reason="威胁")

    def test_no_ground_no_pulse(self):
        s = sample(d.C9, 1.9, 8.55)
        s["map"]["rows"] = [row("remote", [20, 5, 40, 6])]
        self.stop(s, reason="碰撞图")
        s = sample(d.C9, 1.9, 8.55)
        s["near"]["floor"] = [-1] * 33
        self.stop(s, reason="脚下地面")

    def test_no_forward_motion_after_wrong_bench_or_gate(self):
        s = sample(d.C11, 177.12, 52.67)
        s["near"].update(prompt=True, active=["177,53 Inspect Region|Control|Idle"])
        self.stop(s, reason="长椅")
        s = sample(d.C9, 1.9, 8.55)
        s["room"]["gates"][0]["gate"] = "bot2"
        self.stop(s)

    def test_no_chase_when_gate_closed(self):
        s, m = sample(d.C11, 145.8, 52.67, rest=True), {}
        opening(s, "arena")
        self.stop(s, m, "门尚未开放")

    def test_dynamic_name_mismatch_and_nearby_enemy(self):
        s, m = sample(d.C11, 170.37, 52.67, won=True), {}
        s["near"].update(prompt=True, active=["170.37,51.7 Other NPC|Dialogue|Idle"])
        self.stop(s, m, "提示来源")
        s, m = sample(d.C1, 148.2, 33.56), {}
        s["room"]["foes"] = [actor("Bay Prawn Kelp", 147, 34)]
        self.check_move(s, m, ":!hold")
        self.assertNotIn("expect", m["deepcave"])

    def test_pickup_interact_component_without_fsm(self):
        s = sample(d.C11, 170.37, 52.67, won=True)
        s["near"]["prompt"] = True
        s["shapes"] = "Hero Detector* 169.98,51.2 171.03,53.0 Battle Return Scene/Collectable Item Pickup Return/Range"
        self.check_move(s, {}, ":u ")
        s["shapes"] = s["shapes"].replace("169.98", "69.98")
        self.stop(s, reason="提示来源")

    def test_resume_mid_corridor_uses_forward_layer(self):
        for scene,x,y,stone,i in ((d.C2,28,11.55,False,0),(d.C2,195,30.55,False,6),
                                   (d.C2,196,30.55,True,0),(d.W,37,33.55,False,1),
                                   (d.W,75,33.55,False,2),(d.C11,120,52.65,False,10),
                                   (d.C11,123,52.65,True,1),(d.C6,52,134.55,False,0),
                                   (d.C9,14,60.55,False,0),(d.C5,174,7.6,False,4)):
            mem = {}
            d.Route(sample(scene,x,y,stone=stone),mem,"roundtrip")
            self.assertEqual(mem["i"],i,(scene,x,y))
        self.stop(sample(d.C11,490,13.7),reason="中断位置")

    def test_bench_cold_start_not_unrelated_prompt(self):
        for scene,x,y in ((d.C11,77.21,13.72),(d.W,52.51,18.56)):
            s = sample(scene,x,y,rest=True)
            s["state"]["state"] = s["state"]["state"].replace(" ok "," lock ")
            self.assertNotIn("310:l",self.check_move(s,{}))
            s["near"]["active"] = [f"{x},{y-1} RestBench|Bench Control|Resting"]
            self.check_move(s,{},"310:l")
            s["room"]["player"]["respawnScene"] = d.SUB
            self.stop(s,reason="重生点")
        s = sample(d.C11,77.21,13.72)
        s["near"]["prompt"] = True
        s["near"]["active"] = ["77.21,12.67 Other NPC|Bench Control|Idle"]
        self.stop(s, reason="长椅")

    def test_bench_signal_disambiguates_overlapping_routes(self):
        for scene,x,y,first,after in ((d.W,101.8,18.56,5,7),(d.C11,48.7,12.61,2,6),
                                      (d.C11,55.86,14.57,3,5)):
            for rested,expected in ((False,first),(True,after)):
                m = {}
                d.Route(sample(scene,x,y,rest=rested),m,"roundtrip")
                self.assertEqual(m["i"],expected,(scene,x,y,rested))

    def test_all_route_anchors_relocate_and_distant_layers_are_refused(self):
        for stone,route in ((False,d.OUT),(True,d.BACK)):
            for scene,points in route.items():
                if scene == d.SUB:
                    continue
                for i,point in enumerate(points):
                    m = {}
                    rest = (scene == d.W and i >= 6 or scene == d.C11 and i >= 5) and not stone
                    d.Route(sample(scene,*point.xy,stone=stone,rest=rest),m,"roundtrip")
                    self.assertLessEqual(abs(m["i"]-i),1,(scene,i,point))
                for x,y in ((490,points[0].y),(points[0].x,490)):
                    self.stop(sample(scene,x,y,stone=stone),reason="中断位置")

    def test_second_arrival_does_not_reinspect_the_body_or_hidden_item(self):
        s = sample(d.C11,170.37,52.67,won=True,rest=True)
        s["near"].update(prompt=True,active=["170.37,51.79 Collectable Item Pickup|Control|Idle"])
        self.stop(s,reason="提示来源")
        s["near"]["active"] = ["170.37,51.79 Collectable Item Pickup Return|Control|Idle"]
        missing = copy.deepcopy(s)
        del missing["bag"]
        self.stop(missing,reason="物品栏")
        s["bag"]["items"] = [dict(name=P.STONE,n=0,AmountWhileHidden=1)]
        self.stop(s,reason="暂时隐藏")
        s["bag"]["items"] = []
        self.check_move(s,{},":u ")
        s["progress"][P.TAKEN] = True
        self.assertEqual(d.plan(s,{"goal":"stone"}),"DONE")
        s["progress"][P.ARMADA] = True
        self.stop(s,reason="舰队")

    def test_late_flags_block_earlier_goals(self):
        for key in (P.ENGINE,P.SEEN,P.UPGRADE):
            s = sample(d.W,47.6,33.56)
            s["progress"][key] = True
            self.stop(s,reason="终战")
        self.stop(sample(d.C11,77.21,13.72),{"goal":"track"},reason="早期预设")
        self.stop(sample(d.C11,170,52.67,won=True),{"goal":"wreck"},reason="早期预设")

    def test_stale_cave_flags_cannot_override_the_final_journal_or_port(self):
        s = sample(d.C11,170.37,52.67,won=True)
        s["journal"] = dict(all=258,complete=258,entries=[])
        self.stop(s,reason="终战")
        for k in (P.CREST,P.ASSAULT):
            s = sample(d.C11,170.37,52.67,won=True)
            s["progress"][k] = False
            self.stop(s,reason="港口")

    def test_off_route_swim_before_dry_relocation(self):
        s = wet_frame(x=120)
        s["state"].update(scene=d.C4,xy="120,2.1")
        s["state"]["state"] = s["state"]["state"].replace(d.C2,d.C4).replace("120,8.3","120,2.1")
        s["room"]["scene"] = s["near"]["scene"] = s["map"]["room"] = d.C4
        s["near"]["here"] = "120,2.1"
        s["waters"].update(scene=d.C4,pools=[dict(Scene=d.C4,Left=112.8,Right=185.8,Y=.5,Lava=False)])
        s["map"]["rows"] = [row("ledge",[123,0,136,2.7])]
        m = {}
        self.check_move(s,m,":rj ")
        dry = sample(d.C4,125,4.25,2)
        dry["near"]["floor"] = [1.87]*33
        self.stop(dry,m,reason="中断位置")
        self.assertEqual(m["deepcave"]["rescue_stage"],"landed")


class Anchors(unittest.TestCase):
    def test_gates_and_egress_in_both_directions(self):
        rooms = P._atlas("rooms")
        for reverse, route in ((False, d.OUT), (True, d.BACK)):
            sequence = list(route) + ([d.SUB] if reverse else [])
            for scene, target in zip(sequence, sequence[1:]):
                w = route[scene][-1]
                go, entry, x, y = d.GATES[scene, w.task]
                self.assertEqual(go, target)
                gate, = (g for g in rooms[scene]["gates"] if g["name"] == w.task)
                self.assertEqual((gate["x"], gate["y"], gate["entry"]), (x, y, entry))
                self.assertEqual(gate["target"], "" if scene == d.SUB else go)
                self.assertIn(entry, [g["name"] for g in rooms[go]["gates"]])
                actor = d.Route(sample(scene, *w.xy, stone=reverse), {}, "roundtrip")
                self.assertIn(":in=" + target, actor.gate(w.task))
                self.assertEqual(actor.m["expect"], target)

    def test_real_interaction_heights(self):
        objects = {"upper": "Bay Pirate Lever", "lower": "Bay Pirate Lever (1)",
                   "bench": "RestBench", "inspect": "Inspect Region", "track": "Tracking Object"}
        for scene, route in d.OUT.items():
            for w in route:
                if w.task not in objects:
                    continue
                x, y = w.xy
                name = objects[w.task]
                points = P._atlas("rooms")[scene]["points"]
                self.assertTrue(any(o["name"].startswith(name) and abs(o["x"] - x) < .7 and
                                    abs(o["y"] - y) < (3.7 if "Lever" in name else 1.5) for o in points),
                                (scene, w))

    @unittest.skipUnless((LAB / "Bay" / "water.jsonl").is_file(), "本地水域数据")
    def test_water_bounds(self):
        water = [json.loads(l) for l in (LAB / "Bay" / "water.jsonl").read_text("utf-8-sig").splitlines()]
        for scene, bounds in d.SURFACE.items():
            rows = [tuple(b) for w in water if w["s"] == scene and w["active"] for b in w["bounds"]]
            self.assertEqual(set(rows), set(bounds))


@unittest.skipUnless((LAB / "Atlas" / "terrain" / "Bay_Cave_01.json").is_file(), "本地 Atlas 地形")
class Terrain(unittest.TestCase):
    def test_return_11_sampled_overhangs(self):
        world = dry_world(d.C11)
        for point in d.BACK[d.C11]:
            if point.task not in ("overhang", "shaft"):
                continue
            for dx in (-.16, 0., .16):
                for delta in (-.4, 0., .25):
                    trace = d.fall_trace(world, (point.x+dx, point.y), point.task, offset=delta)
                    self.assertLess(math.dist((trace[-1][0], trace[-1][1]+d.FOOT),
                                              d.LANDINGS[point.task]), .05)
            s = sample(d.C11, *point.xy, stone=True, geometry=atlas_map(d.C11))
            m = {}
            command = d.plan(s, m)
            self.assertEqual(command.count("check="), 2, command)
            self.assertIn(":lc ", command)
            self.assertEqual(m["deepcave"]["landing"], point.task)
            s["map"]["rows"].append(row("unexpected", [point.x-4, 0, point.x-3, point.y-1]))
            self.assertIn("STOP", d.plan(s, {}))

    def test_delayed_crossing_geometry_and_landing(self):
        world = d.Field.atlas(d.C6)
        for reverse, start, goal in [(False, (25.65, 10.11), (38.5, 18.55)),
                                     (True, (38.5, 18.55), (25.6, 10.11))]:
            trace = d.dash_trace(world, start, reverse)
            self.assertFalse(d.arcs.hits(trace, world.objects, wide=.06))
            self.assertLess(math.dist((trace[-1][0], trace[-1][1]+d.FOOT), goal), .02)
            self.assertTrue(world.snap(*start))
            self.assertTrue(world.snap(*goal))
        s = sample(d.C6, 25.65, 10.11, geometry=atlas_map(d.C6))
        m = {}
        self.assertIn("380:rj", d.plan(s, m))
        self.assertEqual(m["deepcave"]["i"], 6)
        next_obs = sample(d.C6, 38.5, 18.55, 2, geometry=atlas_map(d.C6))
        self.assertIn(":ra ", d.plan(next_obs, m))
        self.assertEqual(m["deepcave"]["i"], 7)
        s["map"]["rows"].append(row("unexpected block", [30, 10, 31, 24]))
        self.assertIn("窄口轨迹", d.plan(s, {}))

    def test_real_barriers_before_and_after(self):
        for scene, task in ((d.C6, "plank"), (d.W, "upper"), (d.W, "lower"),
                            (d.C5, "wall5"), (d.C11, "arena")):
            w = d.Field.atlas(scene)
            self.assertTrue(d._blocking(w, task))
            # Hypothetical open geometry only, retaining every unrelated collider.
            x, y, label, _ = d.BARRIERS[task]
            rows = atlas_map(scene)["rows"]
            keep = [r for r in rows if not (re.search(label, r["name"], re.I) and
                    r["bounds"][0] < x + .8 and r["bounds"][2] > x - .8)]
            self.assertLess(len(keep), len(rows))
            self.assertFalse(d._blocking(d.Field.snapshot(dict(room=scene, rows=keep)), task))
        # Full polygon AABB occludes this tunnel: don't silently call it open.
        with self.assertRaises(d.Stop):
            d._blocking(d.Field.atlas(d.C11), "wall11")

    def test_four_routes_require_open_gate_geometry(self):
        for scene, forward, reverse, names in (
                (d.W, (1, 2), (0, 1), ("Battle Gate Bay (1)", "Battle Gate Bay")),
                (d.C11, (10, 11), (0, 1), ("Battle Gate Kelp", "Wall"))):
            after = d.Field.snapshot(d.guarded_map(atlas_map(scene, opened=names)))
            for route, pair in ((d.OUT, forward), (d.BACK, reverse)):
                a, b = (route[scene][n] for n in pair)
                initial = d.nav.plan(dry_world(scene), a.xy, b.xy, (), 0, limit=4)
                opened = d.nav.plan(after, a.xy, b.xy, (), 0, limit=4)
                self.assertNotEqual(initial["status"], "candidate")
                self.assertEqual(opened["status"], "candidate", (a, b))
                self.assertTrue(all(m["action"] == "walk" for m in opened["segments"]))

    def test_automatic_frontier_from_atlas(self):
        for scene, xy, reverse in ((d.SUB, (22, 8.43), False), (d.C9, (16, 31.79), False),
                                   (d.C6, (35.5, 70.61), False), (d.W, (101, 33.56), False),
                                   (d.C4, (30, 20.56), False), (d.C5, (132, 3.63), False),
                                   (d.C2, (39.45, 11.55), False), (d.C11, (145.8, 52.67), False),
                                   (d.C1, (116, 30.61), True)):
            s = sample(scene, *xy, geometry=atlas_map(scene), stone=reverse)
            answer = d.plan(s, {})
            if scene == d.C11:
                self.assertIn("门尚未开放", answer)
            else:
                self.assertTrue(answer.startswith("here="), (scene, xy, answer))
                self.assertNotIn(",,", answer)

    def test_dry_candidates_with_actual_terrain(self):
        for scene, (a, b) in dry_legs():
            world = dry_world(scene)
            result = d.nav.plan(world, a, b, {"double", "wall", "dash", "soar"}, 3, limit=32)
            self.assertEqual(result["status"], "candidate", (scene, a, b))
            self.assertLess(math.dist(result["end"], b), .42, (scene, a, b))
            for move in result["segments"]:
                self.assertTrue(world.snap(*move["end"]), move)


def dry_world(scene):
    world = d.Field.atlas(scene)
    for lo, hi, h in d.SURFACE.get(scene, ()):
        world.add((lo, h-.18, hi, h+.08), "hazard", False, "salt water")
    world.platforms.clear()
    return world.finish()


def dry_legs():
    """Hand-picked local transitions that can be checked without operating a switch."""
    yield d.C1, ((117, 30.61), (148.2, 33.56))
    yield d.C9, ((16, 31.79), (22, 30.56))
    yield d.C9, ((22, 30.56), (25.5, 12.55))
    for route, indices in ((d.OUT[d.C6], range(6)), (d.BACK[d.C6], range(1, 6))):
        for i in indices:
            yield d.C6, (route[i].xy, route[i+1].xy)
    yield d.W, ((101, 33.56), (115.66, 28.57))
    yield d.W, ((115.66, 28.57), (102, 18.56))
    yield d.W, ((102, 18.56), (52.51, 18.56))
    yield d.W, ((52.51, 18.56), (45.73, 18.56))
    yield d.C4, ((28, 20.56), (85.94, 20.56))
    yield d.C5, ((132, 3.63), (144.1, 6.62))
    yield d.C2, ((39.45, 11.55), (61.9, 11.55))
    yield d.C2, ((155.8, 30.55), (178.35, 30.55))
    yield d.C11, ((151, 52.67), (177.12, 52.67))



def audit():
    """Classify same-room neighbours. No colliders removed, no invented landings."""
    report = []
    for direction, routes in (("out", d.OUT), ("back", d.BACK)):
        for scene, route in routes.items():
            field = dry_world(scene)
            for a, b in zip(route, route[1:]):
                if a.xy == b.xy:
                    continue
                if a.task in ("launch", "reverse"):
                    d.dash_trace(field, a.xy, a.task == "reverse")
                    status = "sampled"
                elif a.task in ("overhang", "shaft"):
                    d.fall_trace(field, a.xy, a.task)
                    status = "sampled"
                elif b.task == "water":
                    status = "water"
                else:
                    plan = d.nav.plan(field, a.xy, b.xy, {"double", "wall", "dash", "soar"}, 3, limit=32)
                    status = plan["status"]
                report.append((direction, scene, a.xy, b.xy, status))
    return report


if __name__ == "__main__":
    unittest.main()
