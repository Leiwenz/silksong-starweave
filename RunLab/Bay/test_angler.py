"""Deterministic fixtures only. Never import a controller client or open a session."""
from __future__ import annotations

from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
import importlib.util
import io
from pathlib import Path
import json
import re
import sys
import types
import unittest
from unittest.mock import patch

PILOT = Path(__file__).resolve().parents[1]/"Atlas"/"Pilot"
RUNNER = PILOT.parents[1]/"Auto"/"runner.py"
HERE = Path(__file__).resolve().parent
# Match the documented script entry point without leaking Bay or Pilot into
# unrelated tests run later by unittest discovery.
with patch.object(sys, "path", [str(HERE), *sys.path]):
    import angler
    import angler_review


def setUpModule():
    path=str(PILOT)
    if path not in sys.path:
        sys.path.insert(0,path)
        unittest.addModuleCleanup(sys.path.remove,path)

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


def visible_pickup(s,x):
    s["near"]["active"]=[f"{x},7.05 Reelbug Enemy(Clone)|Control|Flop Land"]
    s["near"]["prompt"]=True
    s["shapes"]=f"Hero Detector* {x-1},6.05 {x+1},8.05 Reelbug Enemy(Clone)/Reelbug Pickup/Detector"


def boss_pool():
    s=snapshot(x=11,y=10.553)
    room="Bay_Cave_10"
    s["state"]["state"]=s["state"]["state"].replace("Bay_Island_Twins",room)
    for k in ("state","near","room","waters"):
        s[k]["scene"]=room
    s["map"]={"room":room,"rows":[rect(8,12,top=9)]}
    p=pool(12.8,63.6,6.6,species=(),group="Bay Kelp Deep Boss")
    p.update(Scene=room,Direction="right",Ocean=False)
    s["waters"]["pools"]=[p]
    s["progress"].update(LinecasterToolState=2,HasLocketLure=True)
    return s


def offline_run(s,m,frames):
    """Drive the real runner loop entirely in memory. Zero client imports or I/O."""
    actions=[]
    observations=[]
    words=[]
    def session_epoch(expected=None):
        assert expected in (None,"test")
        return "test"
    def fake_data(name="state",*,since_ns=None):
        q=deepcopy(s["state" if name=="status" else name])
        if name in ("state","status"):
            q.update(id=f"p{len(observations)}",key="")
        return q
    def fake_read(name,*,since_ns=None):
        assert name in {"shapes.txt","fsms.txt"}
        return s[name[:-4]]
    @contextmanager
    def request(line,*,expect,epoch,deadline):
        assert expect==s["state"]["scene"] and epoch=="test" and deadline>1
        assert line.split()==words
        observations.append(line)
        yield f"p{len(observations)}  "+s["state"]["state"],0
    def simulate(line,*,expect,show,observed,epoch,deadline):
        assert expect==s["state"]["scene"] and not show
        assert epoch=="test" and deadline>1 and observed==fake_data("status")
        actions.append(line)
        assert len(actions)<=len(frames),f"Unexpected action {line}"
        frm=frames[len(actions)-1]
        if isinstance(frm,Exception):
            raise frm
        s.update(deepcopy(frm))
        return s["last"]
    fake=types.SimpleNamespace(data=fake_data,read=fake_read,play=simulate,expand=lambda line:line,
                               request=request,session_epoch=session_epoch)
    stream=io.StringIO()
    original=sys.path[:]
    try:
        spec=importlib.util.spec_from_file_location("offline_angler_runner",RUNNER)
        rules=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{"controller":fake, "angler":angler}), redirect_stdout(stream):
            spec.loader.exec_module(rules)
            rules.time=types.SimpleNamespace(monotonic=lambda:1.,sleep=lambda n:None)
            words.extend(rules.sensors(angler.OBSERVE))
            result=rules.run("angler",m,steps=10,seconds=100,record=False)
    finally:
        sys.path[:]=original
    return result,actions,observations,[json.loads(x) for x in stream.getvalue().splitlines()]


def step(s,m):
    before=deepcopy(s)
    result=angler.plan(s,m)
    assert s==before, "Planner changed the input snapshot"
    assert isinstance(result,str)
    assert json.loads(json.dumps(m, allow_nan=False))==m, "Memory must round-trip"
    if not result.startswith("STOP ") and result!="DONE":
        for word in result.split():
            assert re.fullmatch(r"trace|here=[A-Za-z0-9_.-]+|check=[\d,.-]+|\d{1,5}:(?:\?(?:auto,(?:mid|short|long)|watch,f)|[lrjuacsd-]+|~[-0-9.,]+)(?::[^\s]+)?",word),word
            if word[0].isdigit():
                assert 1<=int(word.split(":")[0])<=45000
    return result


class AnglerTests(unittest.TestCase):
    @unittest.skipUnless((HERE/"reelbugs.json").is_file() and (HERE/"reelbugs-by-scene.json").is_file(),
                         "Collection reference tables not present")
    def test_complete_roster_and_candidate_bait_matrix(self):
        roster=json.loads((HERE/"reelbugs.json").read_text(encoding="utf-8-sig"))
        scenes=json.loads((HERE/"reelbugs-by-scene.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(len(roster),60)
        for name,row in roster.items():
            self.assertEqual(angler._names([name,row["id"],row["zh"]]),{name})
        counts={name:0 for name in roster}
        checks=[0,0,0]
        for scene,pools in scenes.items():
            for source in pools:
                species=[angler._NAMES[str(i)] for i in source["ids"]]
                water=pool(species=species,group=source["group"],lava=source["water"]=="lava")
                water["Scene"]=scene
                for item in species:
                    # This checks candidate selection only. Bounds and hero geometry
                    # are synthetic and do not establish in-game reachability.
                    bait=1 if water["Lava"] else (2 if roster[item]["lure"]=="蓝血饵" else 0)
                    s={"state":{"scene":scene},"waters":{"lure":-1,"pools":[water]},
                       "progress":{"LinecasterToolState":bait}}
                    match=angler._pools(s,{"angler":{}},counts,set(),{item})
                    self.assertEqual(match[0][-1],{item},(scene,item,bait))
                    checks[bait]+=1
        self.assertEqual(checks,[582,192,72])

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
        visible_pickup(s,-1.8)
        self.assertIn("65:u",step(s,m))
        advance(s,"");got(s,A)
        self.assertEqual(step(s,m),"DONE")

    def test_unrelated_prompt_cannot_collect(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-check Reelbug Spindle 0.0,0.0")
        visible_pickup(s,.25)
        self.assertEqual(step(s,m),"240:-")
        self.assertEqual(m["angler"]["new"],[])

    def test_ambiguous_prompt_rejected(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-near Reelbug Spindle 0.1,-0.3")
        s["near"]["prompt"]=True
        s["shapes"]="Hero Detector* -1,5 1,8 Reelbug Enemy/Reelbug Pickup/Detector\nHero Detector* -2,5 2,9 RestBench/Interact"
        self.assertIn("其他交互",step(s,m))

    def test_passive_respawn_area_at_upper_kelp_bank(self):
        for suffix in ("", "/Interact", " Extra", "/Bench"):
            s=snapshot();m={};step(s,m)
            advance(s,"pickup-near Reelbug Spindle 0.1,-0.3")
            visible_pickup(s,.1)
            s["shapes"]+="\nHero Detector* -2,5 2,9 Hazard Respawn Trigger v2 (3)"+suffix
            self.assertIn("其他交互" if suffix else "65:u",step(s,m))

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
        visible_pickup(s,.1)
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

    @unittest.skipUnless(RUNNER.is_file(),"Runner not present")
    def test_runner_whitelist_no_controller(self):
        # No real controller is imported. Commands already use full msec:key notation.
        original=sys.path[:]
        try:
            fake=types.SimpleNamespace(data=None,read=None,play=None,expand=lambda line:line,
                                       request=None,session_epoch=None)
            spec=importlib.util.spec_from_file_location("offline_route_rules",RUNNER)
            rules=importlib.util.module_from_spec(spec)
            with patch.dict(sys.modules,{"controller":fake}):
                spec.loader.exec_module(rules)
            self.assertEqual(rules.sensors(angler.OBSERVE)[-1],"status")
            self.assertIn("angler",rules.ALLOW)
            s=snapshot();m={}
            commands=[step(s,m)]
            advance(s,"pickup-left Reelbug Spindle -1.7,0")
            s["near"]["active"]=["-1.7,7.05 Reelbug Enemy(Clone)|Control|Flop Land"]
            commands.append(step(s,m))
            advance(s,"",x=-1.2,face="<")
            visible_pickup(s,-1.7)
            commands.append(step(s,m))
            for text in commands:
                self.assertEqual(rules.validate(text,s["state"]["scene"]),text)
        finally:
            sys.path[:]=original

    def test_single_cast_credits_only_one_matching_increment(self):
        for msg,events in (
            ("pickup-event Reelbug Spindle 0,0",[(A,2)]),
            ("pickup-event Reelbug Spindle 0,0",[(B,1)]),
            ("pickup-event Reelbug Spindle 0,0",[(A,1),(B,1)]),
            ("bad-landing  0,0",[(A,1)]),
            ("",[(A,1)]),
        ):
            with self.subTest(msg=msg,events=events):
                s=snapshot();m={"single_cast":True}
                self.assertIn("?auto",step(s,m))
                advance(s,msg)
                for item,n in events:got(s,item,n)
                self.assertIn("增量",step(s,m))
                self.assertEqual(m["angler"]["new"],[])

    def test_deposits_and_roster_changes_cannot_credit_a_cast(self):
        for change in ("roster","deposit"):
            s=snapshot();m={};step(s,m)
            advance(s,"pickup-event Reelbug Spindle 0,0")
            if change=="roster":
                s["fish"]["fish"].pop()
            else:
                got(s,A,0,True)
            self.assertIn("交付",step(s,m))
            self.assertEqual(m["angler"]["new"],[])

    def test_single_cast_stops_on_duplicate_or_miss(self):
        for msg in ("pickup-event Reelbug Prawn Baby 0,0","bad-landing  0,0"):
            s=snapshot();got(s,B,1);m={"single_cast":True}
            self.assertIn("?auto",step(s,m))
            advance(s,msg)
            if msg.startswith("pickup"):got(s,B,2)
            self.assertIn("单竿结束",step(s,m))
            self.assertEqual(m["angler"]["casts"],1)
            self.assertEqual(m["angler"]["new"],[])

    def test_stopping_reasons_never_retry(self):
        for msg in ("interaction-in-range","clock-reset","prior-pickup","tick-limit",
                    "bad-position","pull-limit","cancelled","too-little-time","unknown-reason"):
            with self.subTest(msg=msg):
                s=snapshot();m={};step(s,m);advance(s,msg+"  0.00,0.00")
                self.assertIn(msg,step(s,m))
                self.assertEqual(m["angler"]["casts"],1)

    def test_response_format_is_anchored_and_accepts_junk(self):
        self.assertEqual(angler._report("p12ef pickup-event Reelbug Prawn Baby -1.20,0.00 Bay_01 PLAYING"),("pickup-event",B,-1.2,0.))
        self.assertEqual(angler._report("p12ef pickup-event Broken Shell 0,0 Bay_01 PLAYING")[1],"Broken Shell")
        self.assertEqual(angler._report("p12ef boss-hooked  0,0 Bay_01 PLAYING")[0],"boss-hooked")
        self.assertEqual(angler._report("p12ef  Bay_01 PLAYING 0,0 foo pickup-event 0,0")[0],"")

    def test_single_cast_cannot_turn_or_change_bank(self):
        s=snapshot();s["map"]["rows"].append(rect(13,19))
        for p in (pool(-20,-5),pool(24,33)):
            m={"single_cast":True};s["waters"]["pools"]=[p]
            self.assertIn("朝向",step(s,m))
            self.assertNotIn("nav",m)
            self.assertNotIn("bank",m["angler"])
        s=snapshot();s["map"]["rows"]=[]
        self.assertIn("地形",step(s,{"single_cast":True}))

    def test_single_cast_final_observation_does_not_need_a_spare_input(self):
        s=snapshot();m={"single_cast":True,"max_steps":1,"trace":True}
        self.assertIn("trace 43000:?auto,mid",step(s,m))
        advance(s,"pickup-event Reelbug Spindle 0,0");got(s,A)
        self.assertEqual(step(s,m),"DONE")
        self.assertEqual(m["angler"]["report"]["confirmed"],A)
        self.assertEqual(m["angler"]["steps"],1)

    def test_single_watch_never_starts_a_second_line(self):
        s=snapshot(silk=0);m={"single_cast":True}
        s["fsms"]="0,0 Player/Hero_Hornet|Tool Attacks|Caster Attack"
        self.assertEqual(step(s,m),"43000:?watch,f")
        advance(s,"line-ended  0,0");s["fsms"]=""
        self.assertIn("单竿结束",step(s,m))
        self.assertEqual(m["angler"]["casts"],0)

    def test_incomplete_signals_and_moving_actor(self):
        s=snapshot();s.pop("near")
        self.assertIn("near",step(s,{}))
        s=snapshot();s["state"]["velocity"]="8.25,0"
        self.assertEqual(step(s,{}),"220:-")
        s=snapshot();s["waters"]["pools"][0]["Scene"]="Bay_Mansion"
        self.assertIn("不同房间",step(s,{}))
        s=snapshot();s["waters"]["pools"][0]["Needed"]=[]
        self.assertIn("缺种",step(s,{}))
        s=snapshot();s["progress"]={};s["waters"]["lure"]=0
        self.assertIn("LinecasterToolState",step(s,{"lure":0}))
        s=snapshot();s["waters"]["pools"]=[pool(species=(C,))]
        self.assertIn("蓝血饵",step(s,{"targets":[C]}))
        s=snapshot();s["state"]["state"]+=" /OptionsScreen/Controls"
        self.assertIn("菜单",step(s,{}))

    def test_no_follow_or_interaction_without_current_evidence(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-left Reelbug Spindle -1.70,-0.50")
        self.assertEqual(step(s,m),"240:-")
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-near Reelbug Spindle 0.10,-0.50")
        s["near"]["active"]=["0.1,7.05 Reelbug Enemy(Clone)|Control|Flop Land"]
        s["near"]["prompt"]=True
        for _ in range(2):
            self.assertEqual(step(s,m),"240:-")
            advance(s,"")
        self.assertIn("拾取区域",step(s,m))

    def test_two_landing_objects_stop_the_follow(self):
        s=snapshot();m={};step(s,m)
        advance(s,"pickup-near Reelbug Spindle 0.10,-0.50")
        visible_pickup(s,.1)
        s["near"]["active"].append("-2.00,7.05 Reelbug Enemy(Clone)|Control|Flop Land")
        self.assertIn("岸上对象",step(s,m))

    def test_thin_pillar_between_old_trajectory_samples(self):
        from field import Field
        for side in (-1,1):
            world=Field("Bay_Island_Twins")
            world.add((side*4.32-.01,5.,side*4.32+.01,15.))
            self.assertIsNone(angler._arc(0,7.553,side,3.6,19.,17.5,world))

    def test_live_pool_above_target_intercepts_the_cast(self):
        s=snapshot();m={"single_cast":True,"target":A}
        s["waters"]["pools"].append(pool(2,22,6.0,species=(B,),group="upper"))
        self.assertIn("安全落点",step(s,m))

    def test_slot_alone_cannot_prove_equipment(self):
        s=snapshot();s["bag"]["tools"]=[]
        self.assertIn("装备",step(s,{}))

    def test_native_progress_fields_are_case_insensitive(self):
        s=snapshot()
        s["progress"]={"linecasterToolState":2,"hasLocketLure":True}
        s["waters"]["pools"]=[pool(species=(C,))]
        self.assertIn("?auto",step(s,{"targets":[C]}))

    def test_special_boss_pool_requires_explicit_mode(self):
        s=boss_pool()
        self.assertIn("首领水池",step(s,{}))
        self.assertIn("targets",step(s,{"boss":"plasmidia","targets":[1]}))
        for change in ("wrong-scene","normal","wrong-bait","ambiguous","unidentified"):
            with self.subTest(change=change):
                s=boss_pool();p=s["waters"]["pools"][0]
                if change=="wrong-scene":s=snapshot()
                if change=="normal":p["Group"]="Bay Kelp Deep"
                if change=="wrong-bait":s["progress"]["LinecasterToolState"]=0
                if change=="ambiguous":s["waters"]["pools"].append(deepcopy(p))
                if change=="unidentified":p["Fallback"]=True
                self.assertTrue(step(s,{"boss":"plasmidia"}).startswith("STOP "))

    def test_boss_hook_is_handoff_not_fish_or_victory(self):
        s=boss_pool();m={"boss":"plasmidia"}
        self.assertIn("?auto,mid",step(s,m))
        advance(s,"boss-hooked  0,0")
        s["state"]["flags"]="!"
        s["state"]["state"]=s["state"]["state"].replace("g>","air>")
        self.assertIn("首领战",step(s,m))
        self.assertEqual(m["angler"]["outcome"],"boss-hooked")
        self.assertEqual(m["angler"]["new"],[])
        self.assertEqual(m["angler"]["casts"],1)


class ReviewTests(unittest.TestCase):
    def test_archived_cast_and_sampled_edges(self):
        s=snapshot();before=deepcopy(s["fish"])
        got(s,A)
        record={"before":before,"after":s["fish"],
                "observed":"p012af pickup-left Reelbug Spindle -1.80,-0.50 Bay_Island_Twins PLAYING",
                "trace":"ms,key,x,y,vx,vy,hp,silk,flags\n0,,0,7,0,0,7,10,G\n"
                        "75,uf,0,7,0,0,7,10,G\n100,f,0,7,0,0,7,10,G\n"
                        "805,,0,7,0,0,7,9,G\n12550,f,0,7,0,0,7,9,G\n"}
        reviewed=angler_review.review(record)
        self.assertEqual(reviewed["status"],"new")
        self.assertEqual(reviewed["confirmed_item"],A)
        self.assertEqual(reviewed["reported_offset"],[-1.8,-.5])
        self.assertEqual(reviewed["trace"]["sampled_down_ms"]["f"],[75,12550])
        self.assertEqual(reviewed["trace"]["silk_delta"],-1)
        record["before"]=deepcopy(record["after"]);got(s,A,2)
        self.assertEqual(angler_review.review(record)["status"],"duplicate")

    def test_archived_boss_or_lost_pickup_has_no_fish_credit(self):
        fish=snapshot()["fish"]
        for result,status in (("boss-hooked","boss-hooked"),("pickup-event","unconfirmed")):
            reviewed=angler_review.review(dict(before=fish,after=fish,observed="p02 "+result+"  0,0 Bay_Cave_10"))
            self.assertIsNone(reviewed["confirmed_item"])
            self.assertEqual(reviewed["status"],status)

    def test_archived_review_rejects_mismatch_or_wrong_action(self):
        s=snapshot();before=deepcopy(s["fish"]);got(s,B)
        for receipt in ("p00  Bay_01 PLAYING 0,1","p001 pickup-left Reelbug Spindle -1.0,0 Bay_01"):
            src=json.dumps(dict(before=before,after=s["fish"],observed=receipt))
            with patch.object(sys,"stdin",io.StringIO(src)),redirect_stdout(io.StringIO()) as output:
                self.assertEqual(angler_review.main(),2)
            self.assertEqual(json.loads(output.getvalue())["status"],"rejected")

    def test_archived_trace_time_must_advance(self):
        with self.assertRaises(ValueError):
            angler_review._trace("ms,key,x,y,vx,vy,hp,silk,flags\n50,f,0,0,0,0,7,10,G\n25,,0,0,0,0,7,9,G\n")


@unittest.skipUnless(RUNNER.is_file(),"Runner not present")
class RunnerIntegration(unittest.TestCase):
    def test_runner_cast_follow_pickup_confirm(self):
        s=snapshot();m={"single_cast":True,"trace":True}
        a=deepcopy(s);advance(a,"pickup-left Reelbug Spindle -1.80,-0.50")
        a["near"]["active"]=["-1.80,7.05 Reelbug Enemy(Clone)|Control|Flop Land"]
        b=deepcopy(a);advance(b,"",x=-1.15,face="<");visible_pickup(b,-1.8)
        c=deepcopy(b);advance(c,"");got(c,A)
        c["near"].update(prompt=False,active=[]);c["shapes"]=""
        result,actions,observations,log=offline_run(s,m,[a,b,c])
        self.assertEqual(result,"DONE")
        self.assertEqual(len(actions),3)
        self.assertIn("trace 43000:?auto,mid",actions[0])
        self.assertIn(":l:danger",actions[1]);self.assertIn("65:u",actions[2])
        self.assertEqual(len(observations),4)
        self.assertTrue(all(x.endswith(" status") and " waters " in x for x in observations))
        self.assertEqual(log[-1]["action"],"DONE")
        self.assertEqual(m["angler"]["new"],[A])

    def test_runner_depleted_or_interrupted_cannot_recast(self):
        for message in ("depleted","interaction-in-range","invalid-frame","prior-pickup","safety"):
            with self.subTest(message=message):
                s=snapshot();a=deepcopy(s);advance(a,message+"  0.00,0.00")
                frame=RuntimeError(a["last"]) if message=="safety" else a
                result,actions,_,_=offline_run(s,{},[frame])
                self.assertTrue(result.startswith("STOP "))
                self.assertEqual(len(actions),1)

    def test_runner_manual_pause_disables_actions(self):
        s=snapshot();s["state"]["state"]=s["state"]["state"].replace("PLAYING","PAUSED/pause")
        result,actions,observations,_=offline_run(s,{},[])
        self.assertTrue(result.startswith("STOP "))
        self.assertFalse(actions or observations)

    def test_runner_explicit_boss_stops_after_hook(self):
        s=boss_pool();a=deepcopy(s);advance(a,"boss-hooked  0.00,0.00")
        result,actions,_,_=offline_run(s,{"boss":"plasmidia"},[a])
        self.assertIn("首领战",result)
        self.assertEqual(len(actions),1)

if __name__=="__main__":
    unittest.main()
