"""Deterministic fixtures only. Never import a controller client or open a session."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import json
import re
import sys
import types
import unittest
from unittest.mock import patch

PILOT = Path(__file__).resolve().parents[1]/"Atlas"/"Pilot"
sys.path.insert(0, str(PILOT))
import angler

A = "Reelbug Spindle"
B = "Reelbug Prawn Baby"
C = "Reelbug Blue Jelly"
D = "Reelbug Bone Worm"
N = "Reelbug Sea Slug"


def pool(left=-50, right=50, y=3.6, species=(A,B), group="Bay Twins", lava=False):
    return {"Scene":"Bay_Island_Twins","Group":group,"Direction":"overlap",
            "Left":left,"Right":right,"Y":y,"Distance":4.1,"Lava":lava,"Ocean":True,
            "Fallback":False,"Abundance":-1,"Species":list(species),"Needed":list(species)}


def rect(left, right, top=6, layer="Terrain", name="floor", hazard=False):
    return {"name":name,"layer":layer,"hazard":hazard,"trigger":hazard,
            "oneway":False,"bounds":[left,top-.6,right,top],"paths":None}


def snapshot(x=0, y=7.553, side=">", hp=7, silk=10):
    room="Bay_Island_Twins"
    xy=f"{x},{y}"
    label=f"{room} PLAYING {xy} hp{hp}/9 silk{silk} geo0 Hunter ok g{side} "
    return {
        "state":{"scene":room,"xy":xy,"velocity":"0.00,0.00","flags":"G","state":label,
                 "remaining":0,"current":"","frame":1,"connected":True,"autoPaused":False},
        "room":{"scene":room,"player":{"hasDash":True, "hasDoubleJump":True},"enabledStates":["onGround"],"foes":[]},
        "near":{"scene":room,"here":xy,"status":label,"samples":[],"prompt":False,
                "floor":[-1.]*14+[1.87]*5+[-1.]*14,"left":-1,"right":-1,"up":-1,"active":[]},
        "map":{"room":room,"rows":[rect(-3,3)]},
        "bag":{"tools":[{"name":"Linecaster","owned":True,"equipped":True}]},
        "fish":{"count":0,"fish":[{"name":k,"bag":0,"given":False} for k in (A,B,C,D,N)]},
        "waters":{"scene":room,"slot":"f","lure":-1,"pools":[pool()]},
        "progress":{"LinecasterToolState":0,"hasLavaLure":False,"HasLocketLure":False},
        "switches":{},"shapes":"","fsms":"","last":""
    }


def got(s, name, bag=1, given=False):
    table=s["fish"]["fish"]
    row=next(t for t in table if t["name"]==name)
    row.update(bag=bag,given=given)
    s["fish"]["count"]=sum(bool(r["given"] or r["bag"]) for r in table)
    for p in s["waters"]["pools"]:
        p["Needed"]=[k for k in p["Species"] if not any(
            t["name"]==k and (t["bag"] or t["given"]) for t in table)]


def advance(s, msg, *, x=None, face=None):
    s["state"]["frame"]+=90
    s["last"]="p"+str(s["state"]["frame"])+" "+msg+" "+s["state"]["state"]
    if x is not None:
        s["near"]["here"]=s["state"]["xy"]=f"{x},7.553"
    if face:
        s["state"]["state"]=re.sub("g[<>]", "g"+face, s["state"]["state"])


def step(s,m):
    before=deepcopy(s)
    result=angler.plan(s,m)
    assert s==before, "Planner changed the input snapshot"
    assert isinstance(result,str)
    assert json.loads(json.dumps(m, allow_nan=False))==m, "Memory must round-trip"
    if not result.startswith("STOP ") and result!="DONE":
        for word in result.split():
            assert re.fullmatch(r"here=[A-Za-z0-9_.-]+|check=[\d,.-]+|\d{1,5}:(?:\?(?:auto,(?:mid|short|long)|watch,f)|[lrjuacsd-]+|~[-0-9.,]+)(?::[^\s]+)?",word),word
            if word[0].isdigit():
                assert 1<=int(word.split(":")[0])<=45000
    return result


class AnglerTests(unittest.TestCase):
    def test_auto_cast_and_credit(self):
        s=snapshot();m={"targets":[1]}
        cmd=step(s,m)
        self.assertTrue(cmd.startswith("here=Bay_Island_Twins check="),cmd)
        self.assertTrue(cmd.endswith("43000:?auto,mid"),cmd)
        advance(s,"pickup-event Reelbug Spindle 0.00,0.00");got(s,A)
        self.assertEqual(step(s,m),"DONE")
        self.assertEqual(m["angler"]["new"],[A])
        self.assertEqual(m["angler"]["casts"],1)

    def test_multi_species_and_memory_round_trip(self):
        s=snapshot();m={"targets":["纺鳍","03"]}
        self.assertIn("?auto",step(s,m))
        advance(s,"pickup-check Reelbug Prawn Baby 0.0,0.0");got(s,B)
        m=json.loads(json.dumps(m))
        self.assertIn("?auto",step(s,m))
        advance(s,"pickup-event Reelbug Spindle 0,0");got(s,A)
        self.assertEqual(step(s,m),"DONE")
        self.assertEqual(m["angler"]["new"],[B,A])

    def test_prior_deposits_and_zero_silk_when_finished(self):
        s=snapshot(silk=0);got(s,A,0,True);got(s,B,3,True)
        self.assertEqual(step(s,{}),"DONE")

    def test_target_not_here_or_unknown(self):
        self.assertIn("更换钓点",step(snapshot(),{"targets":[N]}))
        self.assertIn("物种",step(snapshot(),{"targets":["invalid fish"]}))
        self.assertIn("物种",step(snapshot(),{"targets":[60]}))

    def test_wrong_bait_and_locked(self):
        s=snapshot();s["waters"]["pools"]=[pool(species=(C,))]
        self.assertEqual(step(s,{}),"DONE")
        self.assertIn("蓝血饵",step(s,{"ignore_locked":False}))
        s["progress"]["HasLocketLure"]=True
        self.assertIn("长椅",step(s,{}))
        s["progress"]["LinecasterToolState"]=2
        self.assertIn("?auto",step(s,{}))
        s["waters"]["pools"]=[pool(species=(D,),lava=True)]
        s["progress"]["hasLavaLure"]=True
        self.assertIn("熔岩饵",step(s,{}))
        s["progress"]["LinecasterToolState"]=1
        self.assertIn("?auto",step(s,{}))
        s["waters"]["pools"]=[pool(species=(A,))]
        self.assertIn("普通饵",step(s,{}))

    def test_fallback_and_mismatched_filter(self):
        s=snapshot();s["waters"]["pools"][0]["Fallback"]=True
        self.assertIn("默认鱼群",step(s,{}))
        s=snapshot();s["waters"]["lure"]=1
        self.assertIn("筛选",step(s,{}))
        s=snapshot();s["waters"]["pools"]=[];self.assertIn("水域",step(s,{}))

    def test_duplicate_only_rotates_range(self):
        s=snapshot();got(s,B,1);m={"targets":[1]}
        first=step(s,m)
        got(s,B,2);advance(s,"pickup-event Reelbug Prawn Baby 0,0")
        second=step(s,m)
        self.assertIn("?auto",second)
        self.assertNotEqual(first,second)
        self.assertEqual(m["angler"]["duplicates"],1)
        self.assertEqual(m["angler"]["new"],[])

    def test_duplicate_limit(self):
        s=snapshot();got(s,B,1);m={"max_stale":2}
        step(s,m)
        for i in (2,3):
            got(s,B,i);advance(s,"pickup-event Reelbug Prawn Baby 0,0")
            result=step(s,m)
        self.assertIn("没有新增",result)
        self.assertEqual(result,step(s,m))

    def test_turn_toward_real_pool(self):
        s=snapshot();s["waters"]["pools"]=[pool(-18,-5)];m={}
        self.assertIn(":l:danger",step(s,m))
        advance(s,"",x=-.25,face="<")
        self.assertIn("?auto",step(s,m))
        self.assertLess(m["angler"]["aim"]["landing_x"],-5)

    def test_can_rotate_to_opposite_side_after_bad_landings(self):
        s=snapshot();m={}
        results=[]
        for i in range(4):
            results.append(step(s,m)); advance(s,"bad-landing  0.00,0.00")
        self.assertTrue(any(":l:danger" in x for x in results),results)

    def test_specific_splash_distances(self):
        for left,right,distance in ((4.2,7.5,"short"), (10,12.8,"mid"),(14,18,"long")):
            s=snapshot();s["waters"]["pools"]=[pool(left,right)]
            self.assertTrue(step(s,{}).endswith("?auto,"+distance))

    def test_no_blind_turn(self):
        s=snapshot();s["waters"]["pools"]=[pool(-18,-5)]
        s["map"]["rows"]=[];s["near"]["floor"][15]=-1
        self.assertTrue(step(s,{}).startswith("STOP "))

    def test_pickup_behind_player_by_observed_position(self):
        s=snapshot();m={"target":1};step(s,m)
        advance(s,"pickup-left Reelbug Spindle -1.80,-0.55")
        s["near"]["active"]=["-1.80,6.9 Reelbug Enemy(Clone)|Control|Flop Land"]
        self.assertIn(":l:danger",step(s,m))
        advance(s,"",x=-1.15,face="<")
        s["near"]["prompt"]=True
        self.assertIn("65:u",step(s,m))
        advance(s,"");got(s,A)
        self.assertEqual(step(s,m),"DONE")

    def test_unrelated_prompt_cannot_collect(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-check Reelbug Spindle 0.0,0.0")
        s["near"]["prompt"]=True
        self.assertEqual(step(s,m),"240:-")
        self.assertEqual(m["angler"]["new"],[])

    def test_ambiguous_prompt_rejected(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-near Reelbug Spindle 0.1,-0.3")
        s["near"]["prompt"]=True
        s["shapes"]="Hero Detector* -1,5 1,8 Reelbug Enemy/Reelbug Pickup/Detector\nHero Detector* -2,5 2,9 RestBench/Interact"
        self.assertIn("其他交互",step(s,m))

    def test_no_credit_for_vanished_pickup(self):
        s=snapshot();m={"target":1};step(s,m)
        for i in range(4):
            advance(s,"pickup-event Reelbug Spindle 0,0" if i==0 else "")
            out=step(s,m)
        self.assertNotEqual(out,"DONE")
        self.assertEqual(m["angler"]["new"],[])
        self.assertEqual(m["angler"]["stale"],1)

    def test_no_pickup_over_drop(self):
        s=snapshot();m={};step(s,m)
        s["map"]["rows"]=[];s["near"]["floor"][15]=-1
        advance(s,"pickup-left Reelbug Prawn Baby -3,0")
        self.assertTrue(step(s,m).startswith("STOP "))

    def test_line_already_in_water(self):
        s=snapshot(silk=0);s["fsms"]="1,2 Play/Hero_Hornet|Tool Attacks|Caster Fishing"
        self.assertEqual(step(s,{}),"43000:?watch,f")

    def test_stops_and_finite_limits(self):
        for why in ("boss-hooked", "not-ready", "invalid-frame","slot-unavailable","interrupted"):
            s=snapshot();m={};step(s,m);advance(s,why+"  0.00,0.00")
            self.assertTrue(step(s,m).startswith("STOP "),why)
        s=snapshot();m={"max_casts":1};step(s,m);advance(s,"pull-failed  0,0")
        self.assertIn("次数",step(s,m))
        s=snapshot();m={"max_steps":1};step(s,m);advance(s,"pull-failed  0,0")
        self.assertIn("步数",step(s,m))
        s=snapshot();m={};step(s,m);advance(s,"depleted  0,0")
        self.assertIn("枯竭",step(s,m))

    def test_health_silk_bag(self):
        self.assertIn("生命",step(snapshot(hp=2),{}))
        self.assertIn("灵丝",step(snapshot(silk=0),{}))
        self.assertIn("灵丝",step(snapshot(silk=2),{"reserve_silk":2}))
        s=snapshot();got(s,B,99);self.assertIn("鱼网已满",step(s,{}))
        s=snapshot();s["bag"]["tools"][0]["equipped"]=False
        self.assertIn("装备",step(s,{}))
        for slot in ("f","uf","df"):
            s=snapshot();s["waters"]["slot"]=slot;self.assertIn("?auto",step(s,{}))

    def test_safety_and_bad_observations(self):
        s=snapshot();s["near"]["samples"]=[{"xy":"3,7","size":"1,1","vel":"-8,0","risk":1}]
        self.assertIn("伤害",step(s,{}))
        s=snapshot();s["state"]["state"]+=" swim"
        self.assertTrue(step(s,{}).startswith("STOP "))
        s=snapshot();s["state"]["flags"]="G!"
        self.assertTrue(step(s,{}).startswith("STOP "))
        s=snapshot();s["map"]["room"]="WrongScene"
        self.assertIn("一致",step(s,{}))
        s=snapshot();s["state"]["state"]+=" /pause"
        self.assertIn("暂停",step(s,{}))
        s=snapshot();s["state"]["connected"]=False
        self.assertIn("断开",step(s,{}))
        s=snapshot();s["last"]="p001 safety Bay_01 PLAYING"
        self.assertIn("中断",step(s,{}))
        s=snapshot();s["state"]["xy"]="NaN,7"
        self.assertTrue(step(s,{}).startswith("STOP "))

    @unittest.skipUnless((PILOT/"field.py").is_file(),"Pilot not present")
    def test_bank_navigation_and_recheck(self):
        s=snapshot();m={}
        s["map"]["rows"].append(rect(13,19));s["waters"]["pools"]=[pool(24,33)]
        calls=[]
        def navigate(s,nav,x,y,*,tolerance,min_hp):
            calls.append((x,y));nav["test"]=1;return "150:r:danger 90:-"
        with patch.dict(sys.modules,{"navigator":types.SimpleNamespace(navigate=navigate)}):
            self.assertIn(":r:danger",step(s,m))
            self.assertEqual(len(calls),1)
            self.assertEqual(m["nav"]["test"],1)
            advance(s,"",x=calls[0][0])
            self.assertIn("?auto",step(s,m))
            self.assertEqual(len(calls),1)

    @unittest.skipUnless((PILOT/"field.py").is_file(),"Pilot not present")
    def test_navigation_done_does_not_mean_all_fish_done(self):
        s=snapshot();s["map"]["rows"].append(rect(13,19));s["waters"]["pools"]=[pool(24,33)]
        with patch.dict(sys.modules,{"navigator":types.SimpleNamespace(navigate=lambda *a,**kw:"DONE")}):
            self.assertNotEqual(step(s,{}),"DONE")


    def test_batch_runner_context(self):
        s=snapshot();s["state"]["remaining"]=2
        self.assertIn("尚未结束",step(s,{}))
        s=snapshot();s["state"]["state"]="Bay_Island_Twins PAUSED/pause 0,7.55 hp7/9 silk10 geo0 Hunter lock g> /NewPauseMenuScreen/Container/Controls/ContinueButton"
        s["state"]["autoPaused"]=True
        self.assertIn("?auto",step(s,{}))
        s["state"]["state"]=s["state"]["state"].replace("ContinueButton","QuitButton")
        self.assertTrue(step(s,{}).startswith("STOP "))

    def test_critical_switch(self):
        s=snapshot();s["waters"]["pools"][0]["Group"]="Bay Kelp Deep Boss"
        self.assertIn("首领水池",step(s,{}))

    def test_missed_hook_retry_rechecks_next_result(self):
        s=snapshot(); m={};step(s,m)
        advance(s,"timeout  0,0")
        s["fsms"]="1,2 Hero_Hornet|Tool Attacks|Caster Hook"
        self.assertIn("?watch,f",step(s,m))
        advance(s,"boss-hooked  0,0");s["fsms"]=""
        self.assertIn("首领战",step(s,m))

    def test_repeated_drop_does_not_loop(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-near Reelbug Spindle 0.1,-0.3")
        s["near"]["prompt"]=True
        s["near"]["active"]=["0.10,7.15 Reelbug Enemy(Clone)|Control|Flop Land"]
        for i in range(2):
            self.assertIn("65:u",step(s,m))
            advance(s,"")
        self.assertIn("拾取两次",step(s,m))

    def test_slot_refresh_and_missing_clue(self):
        s=snapshot();m={};s["waters"]["slot"]=None
        self.assertEqual(step(s,m),"220:-")
        advance(s,"");s["waters"]["slot"]="uf"
        self.assertIn("?auto",step(s,m))
        s=snapshot();m={};s["waters"]["slot"]=None
        step(s,m);step(s,m)
        self.assertIn("槽位",step(s,m))

    def test_approach_stops_when_water_or_damage(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-left Reelbug Spindle -2,0")
        s["near"]["samples"]=[{"xy":"-2.3,7","size":"1,1","risk":1}]
        self.assertIn("停止追赶",step(s,m))

    @unittest.skipUnless((PILOT/"field.py").is_file(),"Pilot not present")
    def test_near_floor_disagrees_with_static_walkway(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-left Reelbug Spindle -2.5,-0.7")
        s["near"]["floor"][15]=-1
        self.assertIn("停止追赶",step(s,m))

    def test_stop_at_shoreline(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-left Reelbug Spindle -2,0")
        s["waters"]["pools"].append(pool(-15,-.5,6.6,group="splash"))
        self.assertIn("停止追赶",step(s,m))

    @unittest.skipUnless((PILOT/"field.py").is_file(),"Pilot not present")
    def test_static_damage_and_blocking_wall(self):
        s=snapshot();s["map"]["rows"].append(rect(-1,1,7,"Hazard","spikes",True))
        self.assertTrue(step(s,{}).startswith("STOP "))
        s=snapshot();s["waters"]["pools"]=[pool(5,18)]
        s["map"]["rows"].append({"layer":"Terrain","trigger":False,"name":"wall","bounds":[2,5,3,26]})
        self.assertTrue(step(s,{}).startswith("STOP "))

    @unittest.skipUnless((PILOT/"navigator.py").is_file(),"Pilot not present")
    def test_offline_two_pools_with_navigator(self):
        # Only the snapshots change. The emitted instructions are never executed.
        s=snapshot();m={"targets":[1,3]}
        s["map"]["rows"]=[rect(-3,3),rect(13,19)]
        s["waters"]["pools"]=[pool(5,9,species=(A,),group="first"),pool(24,34,species=(B,),group="second")]
        self.assertIn("?auto,short",step(s,m))
        got(s,A);advance(s,"pickup-check Reelbug Spindle 0,0")
        next_command=step(s,m)
        self.assertIn("here=Bay_Island_Twins",next_command)
        self.assertNotIn("?auto",next_command)
        self.assertIn("pilot_nav",m["nav"])
        x=m["angler"]["bank"][0]
        advance(s,"",x=x,face=">")
        self.assertIn("?auto",step(s,m))
        got(s,B);advance(s,"pickup-event Reelbug Prawn Baby 0,0")
        self.assertEqual(step(s,m),"DONE")
        self.assertEqual(m["angler"]["new"],[A,B])

    @unittest.skipUnless((PILOT.parents[1]/"Auto"/"runner.py").is_file(),"Runner not present")
    def test_runner_whitelist_no_controller(self):
        # No real controller is imported. Commands already use full msec:key notation.
        import importlib.util
        path=PILOT.parents[1]/"Auto"/"runner.py"
        original=sys.path[:]
        try:
            fake=types.SimpleNamespace(ROOT=None, data=None, read=None, play=None, expand=lambda line:line)
            spec=importlib.util.spec_from_file_location("offline_route_rules",path)
            rules=importlib.util.module_from_spec(spec)
            with patch.dict(sys.modules,{"controller":fake}):
                spec.loader.exec_module(rules)
            self.assertEqual(rules.sensors(angler.OBSERVE)[-1],"status")
            self.assertIn("angler",rules.ALLOW)
            s=snapshot();m={}
            commands=[step(s,m)]
            advance(s,"pickup-left Reelbug Spindle -1.7,0")
            commands.append(step(s,m))
            advance(s,"",x=-1.2,face="<")
            s["near"]["active"]=["-1.7,7.05 Reelbug Enemy(Clone)|Control|Flop Land"]
            s["near"]["prompt"]=True
            commands.append(step(s,m))
            for text in commands:
                self.assertEqual(rules.validate(text,s["state"]["scene"]),text)
        finally:
            sys.path[:]=original

if __name__=="__main__":
    unittest.main()
