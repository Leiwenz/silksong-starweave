"""Swim replay and safety tests. No game, controller, or session access."""
from __future__ import annotations

from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

if __package__:
    from . import swimmer as sw, swimmer_audit as audit
else:
    import swimmer as sw, swimmer_audit as audit

GUARD=Path(__file__).resolve().parents[1]/"Auto"/"guard.py"
RUNNER=GUARD.with_name("runner.py")


def rect(l,r,top,base=-2,name="ledge",layer="Terrain"):
    return dict(name=name,layer=layer,bounds=[l,base,r,top],trigger=layer!="Terrain",
                hazard=layer=="Hazard",paths=None,oneway=False)


def sample(x=0,y=5.2,*,tick=1,deck=3.,height=5.8,hp=6,scene="Bay_Cave_02",auto=False):
    xy=f"{x},{y}"
    view="PAUSED/pause" if auto else "PLAYING"
    raw=f"{scene} {view} {xy} hp{hp}/10 silk9 geo0 Hunter_v3 lock air< swim _UIManager/UICanvas"+sw._CONTINUE
    q=dict(id=f"p{tick:02x}",scene=scene,frame=100*tick,state=raw,key="",current="",remaining=0,
           autoPaused=auto,connected=True,flags="SF",velocity="-1.50,0",xy=xy)
    room=dict(scene=scene,player=dict(mode="Off",hasDoubleJump=True),foes=[],timer=tick*.3,
              enabledStates=["swimming","falling","inSaltWater"],movement="native")
    near=dict(scene=scene,here=xy,prompt=False,up=-1,left=-1,right=-1,samples=[],active=[],floor=[-1.]*33)
    water=dict(scene=scene,lure=-1,pools=[dict(Scene=scene,Left=-40,Right=40,Y=3.6,Lava=False)])
    rows=[rect(deck,deck+10,height)] if deck>0 else [rect(deck-10,deck,height)]
    return dict(state=q,room=room,near=near,waters=water,map=dict(room=scene,rows=rows),
                fsms="0,0 In-game/Inventory|Inventory Control|Closed",progress={},last="")


def dry(**kwargs):
    s=sample(**kwargs)
    s["state"]["state"]=s["state"]["state"].replace("lock air< swim","ok g>")
    s["state"].update(flags="G",velocity="0,0")
    s["room"]["enabledStates"]=["onGround"]
    s["near"]["floor"][16]=1.87
    return s


def step(s,m):
    original=deepcopy(s)
    r=sw.review(s,m)
    assert s==original
    assert r["breath_remaining_s"] is None
    assert all(json.loads(json.dumps(v,allow_nan=False))==v for v in (m,r))
    if "command" in r:
        words=r["command"].split()
        assert words[0]=="here="+s["state"]["scene"]
        assert all(re.fullmatch(r"check=[\d,.-]+|\d+:(?:-|[lrj]+)(?::(?:land|x[<>][-\d.]+))?",word)
                   for word in words[1:]),words
        assert sum(int(word.split(":")[0]) for word in words if ":" in word)<=1800
    return r


class SwimmerTests(unittest.TestCase):
    def test_parent_handoff_uses_own_memory_only_and_clears_after_stable_landing(self):
        m={"steps":7,"progress":"preserve"}
        self.assertIsNone(sw.recovery(dry(),m))
        self.assertEqual(sw.recovery(sample(),m,target_x=9)["stage"],"escape")
        self.assertIn("water_rescue",m)
        s=dry(tick=2,x=5.3,y=7.353)
        s["state"]["velocity"]="8.25,0"
        self.assertEqual(sw.recovery(s,m)["stage"],"air")
        self.assertIn("water_rescue",m)
        stable=dry(tick=3,x=5.5,y=7.353)
        self.assertEqual(sw.recovery(stable,m)["stage"],"landed")
        self.assertIsNone(sw.recovery(stable,m))
        self.assertEqual(m,{"steps":7,"progress":"preserve"})

    def test_partial_signal_preempts_dry_route_without_inventing_water(self):
        for change in ("enabled","text","flag"):
            s=dry(x=5.5,y=7.353)
            if change=="enabled":s["room"]["enabledStates"]=["swimming"]
            if change=="flag":s["state"]["flags"]="SF"
            if change=="text":s["state"]["state"]=s["state"]["state"].replace("ok g>","lock air< swim")
            self.assertTrue(sw.swimming(s))
            self.assertEqual(sw.recovery(s,{})["stage"],"stop")

    def test_missing_fishable_group_needs_two_live_colliders_and_saltwater(self):
        for change in ("missing","inactive","shape","salt","hazard","ok"):
            s=sample()
            s["waters"]["pools"]=[]
            region=rect(-20,20,3.6,name="Surface Water Region",layer="Hero Detector")
            surface=rect(-20,20,4.8,name="Hard Water Surface",layer="Water Surface")
            s["map"]["rows"].extend([region,surface])
            if change=="missing":s["map"]["rows"].pop()
            if change=="inactive":surface["active"]=False
            if change=="shape":surface["bounds"][3]=3.7
            if change=="salt":s["room"]["enabledStates"].remove("inSaltWater")
            if change=="hazard":s["map"]["rows"].append(rect(-2,2,6,name="No Water Interaction Region",layer="Hero Detector"))
            r=sw.recovery(s,{})
            if change=="ok":
                self.assertEqual(r["surface_source"],"paired_colliders")
                self.assertEqual(r["stage"],"escape")
            else:
                self.assertNotIn("command",r)

    def test_no_auto_resume_for_nonstandard_pause_selection(self):
        for view in ("Other"+sw._CONTINUE,"_UIManager/UICanvas/ToolMenu/ContinueButton",
                     "_UIManager/UICanvas/BenchMenu/ContinueButton","_UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ExitButton"):
            s=sample()
            s["state"]["state"]=s["state"]["state"].split(" _UIManager")[0]+" "+view
            self.assertEqual(sw.recovery(s,{})["stage"],"stop")

    @unittest.skipUnless(all((audit.ARCHIVE/("fort01-short-"+tail)).exists() for tail in
                             ("room.json","map.json","fsms.txt")),"Optional archived bench-side sample")
    def test_real_swimming_lock_record_with_synthetic_near_and_empty_waters(self):
        # Keep known synthetic fields explicit. No status or near file accompanied
        # this room export and the room archive is not a controller session.
        s=sample(317.66,4.92,scene="Bay_Fort_01")
        for item in ("room","map"):
            s[item]=json.loads((audit.ARCHIVE/("fort01-short-"+item+".json")).read_text(encoding="utf-8-sig"))
        s["fsms"]=(audit.ARCHIVE/"fort01-short-fsms.txt").read_text(encoding="utf-8-sig")
        s["state"]["state"]=s["room"]["state"]
        s["waters"]["pools"]=[]
        result=sw.recovery(s,{})
        self.assertEqual(result["stage"],"escape",result)
        self.assertTrue(result["salt_flag"])
        self.assertEqual(result["salted_icons"],3)
        self.assertEqual(result["surface_source"],"paired_colliders")
        self.assertEqual(result["trial"]["side"],1)
        self.assertTrue(result["trial"]["double"])

    @unittest.skipUnless(GUARD.is_file(),"Optional host guard not present")
    def test_candidate_commands_pass_pure_guard_with_known_controls(self):
        spec=importlib.util.spec_from_file_location("swim_offline_guard",GUARD)
        guard=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        for sample0 in (sample(auto=True),sample(deck=-6,height=8.4),sample(deck=11)):
            q=sample0["state"]
            result=step(sample0,{})
            now=dict(q,frame=q["frame"]+1)
            guard.check_plan(q,now)
            guard.check_submission(result["command"],q,now,scene=q["scene"],age_s=.1,armed=True,
                                   disconnected=False,pending=False)

    @unittest.skipUnless(RUNNER.is_file() and GUARD.is_file() and GUARD.with_name("deepcave.py").is_file(),
                         "Optional route sources not present")
    def test_four_planners_share_runner_sensors_and_validate_real_lock_format(self):
        def forbidden(*args,**kwargs):
            raise AssertionError("No controller functions allowed")
        blocked=types.SimpleNamespace(request=forbidden,session_epoch=forbidden,data=forbidden,
                                     play=forbidden,read=forbidden,expand=lambda t:t)
        original=sys.path[:]
        try:
            with patch.dict(sys.modules,{"controller":blocked}):
                spec=importlib.util.spec_from_file_location("offline_swim_rules",RUNNER)
                rules=importlib.util.module_from_spec(spec)
                spec.loader.exec_module(rules)
                from Auto import deepcave as cave
                import plasmidia
                import angler
                for module in (sw,cave,plasmidia,angler):
                    words=rules.sensors(module.OBSERVE)
                    self.assertTrue({"room","near","scan","map","waters"}<=set(words))
                    self.assertEqual(sum(w.startswith("read=") for w in words),1)
                    self.assertEqual(words[-1],"status")
                combined=rules.sensors(sw.ANGLER_OBSERVE)
                self.assertTrue({"bag","fish","waters","room","near","map","scan"}<=set(combined))
                kernel,=[w[5:].split(",") for w in combined if w.startswith("read=")]
                self.assertTrue(set(angler.OBSERVE.split("read=",1)[1].split(","))<=set(kernel))
                for auto in (True,False):
                    # The two cave routes overlap in 04. Keep the water extent
                    # real but use a synthetic shore for the shared decision.
                    s=sample(x=120,y=2.1,scene=cave.C4,auto=auto)
                    s["waters"]["pools"][0].update(Left=112.8,Right=185.8,Y=.5)
                    s["map"]["rows"]=[rect(124.3,136,3.7)]
                    s["room"]["player"]["respawnScene"]=cave.SUB
                    s["bag"]={"items":[]}
                    pirate=cave.pirates
                    s["progress"].update({pirate.SUB_OK:True,pirate.DEPTHS:True,pirate.CREW:False,
                        pirate.TAKEN:False,pirate.ARMADA:False,"HeroCorpseMoneyPool":0,
                        "hasSuperJump":True,"respawnScene":cave.SUB,"respawnMarkerName":"RestBench"})
                    s["journal"]=dict(all=258,complete=256,entries=[
                        dict(name=n,have=0,want=1) for n in (pirate.CAPTAIN,pirate.DREAD)])
                    self.assertTrue(rules.in_play(s["state"]))
                    plain=sw.plan(s,{})
                    self.assertIn(":rj",plain)
                    self.assertEqual(cave.plan(s,{}),plain)
                    self.assertEqual(sw.angler_plan(s,{}),plain)
                    self.assertEqual(plasmidia.plan(s,{}),plain)
                    self.assertEqual(rules.validate(plain,cave.C4),plain)
                    # The direct rod policy rejects swimming. Only its recovery
                    # wrapper can supply an emergency segment.
                    self.assertTrue(angler.plan(s,{}).startswith("STOP "))
        finally:
            sys.path[:]=original

    def test_recovery_is_not_a_clock_or_current_sensor(self):
        m={}
        s=sample(deck=11);s["room"].pop("timer")
        self.assertIsNone(step(s,m)["since_first_seen_s"])
        s=sample(x=.4,deck=11,tick=2);s["room"].pop("timer")
        r=step(s,m)
        self.assertIsNone(r["change"]["mean_vx"])
        self.assertIsNone(r["since_first_seen_s"])
        m={};step(sample(deck=11),m)
        s=sample(x=.4,deck=11,tick=2);s["room"]["timer"]=.1
        self.assertEqual(step(s,m)["stage"],"stop")

    def test_locked_air_swim_accepts_short_jump_and_verifies_shore(self):
        m={}
        r=step(sample(),m)
        self.assertEqual(r["stage"],"escape",r)
        self.assertFalse(r["trial"]["double"])
        self.assertIn("390:rj",r["command"])
        self.assertIn(":land",r["command"])
        self.assertEqual(step(dry(x=5.5,y=7.353,tick=2),m)["stage"],"landed")

    def test_left_and_right_high_decks_need_verified_double_jump(self):
        for sign in (-1,1):
            s=sample(deck=6*sign,height=8.4)
            r=step(s,{})
            self.assertEqual(r["stage"],"escape",r)
            self.assertTrue(r["trial"]["double"])
            self.assertEqual(r["trial"]["side"],sign)
            self.assertEqual(r["command"].count("check="),2)
            s["room"]["player"]["hasDoubleJump"]=False
            self.assertNotIn("command",step(s,{}))

    def test_limited_approach_never_swims_toward_unmapped_goal(self):
        m={"target_x":19}
        s=sample(deck=11)
        first=step(s,m)
        self.assertEqual(first["stage"],"approach",first)
        self.assertIn("310:r:x>",first["command"])
        second=step(sample(x=1.2,deck=11,tick=2),m)
        self.assertEqual(second["stage"],"approach")
        self.assertEqual(second["change"],dict(dx=1.2,dy=0,hp=0,seconds=.3,mean_vx=4.))
        final=step(sample(x=2.55,deck=11,tick=3),m)
        self.assertEqual(final["stage"],"escape")
        self.assertEqual(final["since_first_seen_s"],.6)
        self.assertNotIn("command",step(sample(deck=30),{"target_x":30}))

    def test_swim_budget_stall_and_lost_health(self):
        for x,hp in ((-.7,6),(.05,6),(.35,5)):
            m={};step(sample(deck=11),m)
            r=step(sample(x=x,hp=hp,deck=11,tick=2),m)
            self.assertEqual(r["stage"],"urgent",r)
            self.assertNotIn("command",step(sample(x=4,tick=3),m))
        m={}
        for tick in (1,2):
            self.assertEqual(step(sample(x=(tick-1)*.3,tick=tick,deck=11),m)["stage"],"approach")
        self.assertIn("两段",step(sample(x=.6,deck=11,tick=3),m)["reason"])

    def test_one_jump_only_and_no_airborne_recast(self):
        m={};step(sample(),m)
        s=sample(tick=2)
        s["state"]["flags"]="J"
        s["state"]["state"]=s["state"]["state"].replace("lock air< swim","ok air>")
        s["room"]["enabledStates"]=["jumping"]
        self.assertEqual(step(s,m)["stage"],"air")
        self.assertNotIn("command",step(sample(tick=3),m))

    def test_low_hp_direct_escape_only_no_bind_or_delay(self):
        self.assertEqual(step(sample(hp=1),{})["stage"],"escape")
        self.assertEqual(step(sample(hp=1,deck=11),{})["stage"],"urgent")
        self.assertNotIn("command",step(sample(hp=0),{}))

    def test_ceiling_and_moving_threat(self):
        s=sample();s["map"]["rows"].append(rect(-20,20,9,6.5,"roof"));s["near"]["up"]=1.3
        self.assertNotIn("command",step(s,{}))
        s=sample();s["near"]["samples"]=[dict(name="Jelly",xy="4,5",size="1,1",risk=1,vel="-22,0")]
        self.assertNotIn("command",step(s,{}))
        s=sample();s["near"]["right"]=.4
        self.assertIn("测距",step(s,{})["reason"])

    def test_unusable_and_submerged_platforms(self):
        for kind in ("Hazard","Transition Gates","Terrain"):
            s=sample();s["map"]["rows"]=[rect(3,12,3.1,layer=kind)]
            self.assertNotIn("command",step(s,{}))
        s=sample();s["map"]["rows"].append(rect(.1,12,15,6,"spikes","Hazard"))
        self.assertNotIn("command",step(s,{}))

    def test_handling_pause_controls_and_stale_frames(self):
        self.assertEqual(step(sample(auto=True),{})["stage"],"escape")
        s=sample(auto=True);s["state"]["autoPaused"]=False
        self.assertNotIn("command",step(s,{}))
        s=sample(auto=True);s["state"]["state"]=s["state"]["state"].replace("ContinueButton","OptionsButton")
        self.assertNotIn("command",step(s,{}))
        for k,v in (("remaining",1),("current","85:l"),("key","p"),("flags","SG"),("connected",False)):
            s=sample();s["state"][k]=v
            self.assertNotIn("command",step(s,{}))
        m={};s=sample(deck=11);step(s,m)
        self.assertIn("重复",step(s,m)["reason"])
        m={};step(sample(deck=11),m)
        self.assertNotIn("command",step(sample(tick=2,scene="Bay_Cave_11"),m))
        for why in ("safety","input timeout","manual menu","wrong room","route stopped"):
            s=sample();s["last"]="p02 "+why+" Bay_Cave_02 PLAYING"
            self.assertNotIn("command",step(s,{}))

    def test_wrong_water_map_acid_or_steel(self):
        for change in ("acid","lava","room","height","duplicate","steel","prompt","open"):
            with self.subTest(change=change):
                s=sample()
                if change=="acid":s["room"]["enabledStates"].append("inAcid")
                if change=="lava":s["waters"]["pools"][0]["Lava"]=True
                if change=="room":s["waters"]["scene"]="Other"
                if change=="height":s["map"]["rows"].append(rect(-4,6,4.9,name="Surface Water Region",layer="Hero Detector"))
                if change=="duplicate":s["waters"]["pools"]*=2
                if change=="steel":s["room"]["player"]["mode"]="Steel"
                if change=="prompt":s["near"]["prompt"]=True
                if change=="open":s["fsms"]=s["fsms"].replace("Closed","Open")
                self.assertEqual(step(s,{})["stage"],"stop")

    def test_salted_icons_and_numerical_guess_are_not_an_oxygen_timer(self):
        s=sample()
        s["progress"].update(breath=9,drowningTimer=1)
        s["fsms"]+="\n0,0 Health 1|health_display|Salted Idle\n0,0 Health 2|health_display|Salted Idle"
        r=step(s,{})
        self.assertEqual(r["salted_icons"],2)
        self.assertTrue(r["salt_flag"])
        self.assertIsNone(r["breath_remaining_s"])

    def test_hostile_bubble_never_inferred_as_recovery(self):
        for name,hp,risk in (("Blue Angel Bubble",0,0),("Bubble",100,0),("Bubble",0,1)):
            s=sample();s["near"]["samples"]=[dict(name=name,hp=hp,risk=risk,xy="0,5.8")]
            r=step(s,{})
            self.assertEqual(r["bubbles"][0]["kind"],"avoid")
            self.assertNotIn("command",r)

    def test_unique_rising_bubble_is_observation_only(self):
        m={}
        for i in (1,2):
            s=dry(tick=i,x=5.4,y=7.353)
            s["near"]["samples"]=[dict(name="Bubble",hp=0,risk=0,xy=f"5.6,{8+i*.4}"),
                                   dict(name="Sea Anemone",hp=0,risk=0,xy="4.0,7.4")]
            s["fsms"]+="\n9.2,8.7 Bubble Object|Control|Float"
            r=step(s,m)
            self.assertEqual([v["kind"] for v in r["bubbles"]],
                             ["unverified" if i==1 else "rising_candidate","anemone","fsm_only"])
            self.assertNotIn("command",r)
        s=dry(tick=3,x=5.4,y=7.353)
        s["near"]["samples"]=[dict(name="Bubble",hp=0,risk=0,xy="5.5,9.4")]*2
        self.assertFalse(any(v["kind"]=="rising_candidate" for v in step(s,m)["bubbles"]))

    def test_no_landing_credit_from_ground_flag_alone(self):
        for bad in ("floor","support","hazard","slide"):
            s=dry(x=5.5,y=7.353)
            if bad=="floor":s["near"]["floor"][16]=-1
            if bad=="support":s["map"]["rows"]=[rect(30,40,5.8)]
            if bad=="hazard":s["room"]["foes"]=[dict(name="Jelly",hp=2,live=True,xy="5.6,7")]
            if bad=="slide":s["state"]["velocity"]="8.25,0"
            self.assertNotEqual(step(s,{})["stage"],"landed")

    def test_reference_outcomes_and_open_intervals(self):
        r=sw._REFERENCE
        self.assertEqual(r["summary"]["swim_files"],14)
        self.assertEqual(r["summary"]["swim_rows"],765)
        self.assertEqual(sum(r["outcomes"].values()),25)
        self.assertEqual(r["outcomes"]["ground"],3)
        self.assertEqual(len(sw._CURVES),2)
        self.assertEqual(r["intervals"]["reef-water.csv"][-1]["hp_change"],-1)
        self.assertTrue(r["intervals"]["fort01-cannon3.csv"][0]["contact"])

    @unittest.skipUnless(all((audit.ARCHIVE/name).is_file() for name in sw._REFERENCE["intervals"]),
                         "Complete local historic swim archive not present")
    def test_archive_reproduces_frozen_water_intervals(self):
        fresh=audit.collect()
        for name,rows in sw._REFERENCE["intervals"].items():
            self.assertEqual(rows,fresh["intervals"][name])

    @unittest.skipUnless((audit.ARCHIVE/"fort01-short-map.json").exists(),"Local geometry not present")
    def test_archived_geometry_and_separately_modelled_side_approach(self):
        # Modelled y from a different sample. No simultaneous live snapshot is claimed.
        geometry=json.loads((audit.ARCHIVE/"fort01-short-map.json").read_text(encoding="utf-8-sig"))
        s=sample(317.68,4.92,scene="Bay_Fort_01")
        s["map"]=geometry
        s["waters"]["pools"][0].update(Left=-2416.999,Right=2834.974,Y=3.520763)
        r=step(s,{})
        self.assertEqual(r["stage"],"escape",r)
        self.assertTrue(r["trial"]["double"])
        self.assertEqual(r["trial"]["side"],1)


if __name__=="__main__":
    unittest.main()
