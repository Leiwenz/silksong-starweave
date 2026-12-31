"""Offline fixtures for storm arrival, level geometry, an encounter and the return shrine."""
import copy
import csv
import json
import math
from pathlib import Path
import sys
import unittest

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0,str(LAB))
from Auto import guard, pirates as p, ship, treasure as t
from Atlas.Pilot import navigator as nav, motion

ATLAS = LAB / "Atlas"
DATA = ATLAS / "terrain" / (t.ROOM+".json")
PROOF = LAB / "proof" / "live"
HAS_ATLAS = DATA.is_file() and (ATLAS / "rooms.json").is_file()


def slab(l,b,r,u, name="terrain", layer="Terrain"):
    return dict(bounds=[l,b,r,u],name=name,layer=layer,trigger=layer!="Terrain",hazard=layer=="Hazard",paths=None)


def tower(thick=False, return_trip=False):
    """Construct two hypotheses. Atlas does not say which top is active at runtime."""
    world=nav.Field.atlas(t.ROOM)
    rows=[]
    for l,b,r,u,k,n in world.objects:
        # Field.atlas has already expanded estimated spike bounds by .22.
        # Remove that padding here because Field.snapshot adds it back.
        if k=="hazard":
            rows.append(slab(l+.22,b+.22,r-.22,u-.22,n,"Hazard"))
        else:
            rows.append(slab(l,b,r,u,n,"Transition Gates" if k=="gate" else "Terrain"))
    selected = {1314,1347,1195,1343} if return_trip else {770,1194,1313,1346,1342,1303,1301,1302,1358}
    selected.add(1309 if thick else 1306)
    data=json.loads(DATA.read_text(encoding="utf-8-sig"))
    rows.extend(slab(*o["bounds"],o["name"]) for o in data["obstacles"] if o["id"] in selected)
    if not return_trip:
        rows.append(slab(303.62,50.75,305.62,52.75,"Spike Collider","Hazard"))
    return dict(room=t.ROOM,rows=rows)


def foe(name=t.BOSS,hp=400,x=295.,y=57.78):
    return dict(name=name, hp=hp, live=True, xy=f"{x},{y}")


def observe(x=295.,y=56.555,*,frame=1,scene=t.ROOM,seen=False,beaten=False,upgrade=False,
            geometry=None,foes=(),lock=False,auto=False,flags="G",velocity="0,0",hp=10,silk=18,
            npc="",event="Idle",prompt=False,anchor=None):
    if geometry is None:
        geometry=dict(room=scene,rows=[slab(276,53,307,55.002)])
    pos=f"{x},{y}"
    mode="PAUSED/pause" if auto else "PLAYING"
    text=f"{scene} {mode} {pos} hp{hp}/10 silk{silk} geo0 Hunter_v3 "
    text+=("lock" if lock else "ok")+(" g>" if "G" in flags else " air>")
    if auto:
        text+=" _UIManager/UICanvas"+t._CONTINUE
    world=nav.Field.snapshot(geometry)
    floor=world.snap(x,y)
    roof=world.roof(floor,x) if floor else None
    actor=anchor or ((300.126,57.845) if npc==t.RETURN else (295.,57.78))
    machine="Control" if npc in (t.RETURN,t.SHRINE) else "Dialogue"
    line=f"{actor[0]},{actor[1]} Boss Scene Control/Scene/{npc}|{machine}|{event}" if npc else ""
    missing=["Pirate Crab"]+([] if beaten else [p.CAPTAIN])
    journal=dict(all=258,complete=258-len(missing),
                 entries=[dict(name=n,have=0,want=1) for n in missing])
    progress={k:True for k in t.REQUIRED}
    progress.update({p.SEEN:seen,p.UPGRADE:upgrade,p.MAP:True,p.BATTLE:True,
                     "hasSuperJump":True,"HeroCorpseMoneyPool":0,"BayTownAssaultIsActive":False})
    return dict(
        state=dict(scene=scene,state=text,xy=pos,frame=frame,id="fixture",current="",remaining=0,
                   key="",connected=True,velocity=velocity,autoPaused=auto,flags=flags),
        room=dict(scene=scene,foes=list(foes),gates=[],movement="native",timer=frame*1.5,
                  enabledStates=["onGround"] if "G" in flags else [],
                  player=dict(mode="Off",hasWalljump=True,hasDoubleJump=True,hasBrolly=True,
                              hasHarpoonDash=True,hasDash=True,maxHealth=10)),
        near=dict(scene=scene,here=pos,up=roof-y if roof else -1,prompt=prompt,active=[],samples=[]),
        map=geometry,journal=journal,progress=progress,bag={"items":[]},fsms=line,shapes="",last="")


def checked(s,m,*,through=False):
    """Run the actual planner and the pure Pad preflight on simulated consecutive frames."""
    before=copy.deepcopy(s)
    answer=(t.through if through else t.plan)(s,m)
    if before!=s:
        raise AssertionError("Planner mutated its input")
    json.dumps(m, allow_nan=False)
    if answer!="DONE" and not answer.startswith("STOP"):
        q=s["state"]
        if not answer.startswith("here="+q["scene"]+" ") or not 0<nav.length(answer.split())<=7200:
            raise AssertionError("Missing guard or invalid time limit")
        guard.check_submission(answer,q,dict(q,frame=q["frame"]+1),scene=q["scene"],
                               age_s=.05,armed=True,disconnected=False,pending=False)
    return answer


def ship_memory():
    return {"goal":"island","ship":dict(frame=0, scene=ship.S3, expect=ship.CUT, goal="island",
                                         escape=True, timer=0)}


def summit_run(thick=False, *, emit=None):
    """Synthetic feedback around the two candidate shelf heights and native wall catch."""
    g=tower(thick)
    m=ship_memory()
    first=observe(733.5,13.5,scene=ship.CUT,frame=1,flags="F",lock=True)
    if ":in="+t.ROOM not in checked(first,m,through=True):
        raise AssertionError("Escape handoff not accepted")
    if emit:
        emit(" 1  无畏号离船过场，等待自动登陆")
    x,y=217.47,9.403
    stages=[]
    for frame in range(2,26):
        wall = 47<y<55.5
        s=observe(x,y,frame=frame,geometry=g,flags="WCF" if wall else "G",
                  auto=wall,velocity="0,-4" if wall else "0,0")
        answer=checked(s,m,through=True)
        if answer=="DONE" or answer.startswith("STOP"):
            raise AssertionError(f"{frame} ({x},{y}): {answer}")
        meta=m["treasure"]
        phase=meta["phase"]
        stages.append(phase)
        if emit:
            emit(f"{frame:2}  ({x:.2f},{y:.2f})  {phase}")
        if phase=="右檐回跳":
            # Translate the measured Fort roof endpoint and subtract .38 of slip.
            x,roof=meta["wall"]
            y=roof+1.95
        elif phase=="翻上崖顶":
            jump=motion.recommend(s,304.2,56.55,target="platform",expected_scene=t.ROOM,min_hp=5)
            if jump["status"]!="candidate" or jump["trials"]<9:
                raise AssertionError(jump)
            x,y=jump["end"]
        else:
            x,y=meta["pilot_nav"]["pending"]["end"]
        if 294.4<=x<=295.6 and 56<y<57:
            return frame,m,stages
    raise AssertionError("Did not reach the summit")


def ending(frame,m,emit=None):
    """Synthetic scripted changes are separate observations, not inferred progress."""
    stages = [
        (dict(npc=t.INTRO,prompt=True),"78:u"),
        (dict(npc=t.INTRO,event="Speaking",lock=True),"70:z"),
        (dict(seen=True,foes=[foe(),foe(t.CANNONS[0],60,288,64.4)]),"*"),
        (dict(seen=True,foes=[foe(hp=108,x=304)]),"*r"),
        (dict(seen=True),"640:-"),
        (dict(seen=True,beaten=True,npc=t.DEFEAT,prompt=True),"78:u"),
        (dict(seen=True,beaten=True,npc=t.DEFEAT,event="Speaking",lock=True),"70:z"),
        (dict(seen=True,beaten=True,npc=t.SHRINE,prompt=True),"96:u"),
        (dict(seen=True,beaten=True,npc=t.SHRINE,lock=True),"3300:b"),
        (dict(seen=True,beaten=True,npc=t.SHRINE,event="Crest Msg",lock=True),"70:z"),
        (dict(seen=True,beaten=True,upgrade=True),"DONE"),
    ]
    phases=[]
    for frame,(opts,wanted) in enumerate(stages,frame+1):
        s=observe(frame=frame,**opts)
        line=checked(s,m)
        if wanted not in line or line.startswith("STOP"):
            raise AssertionError((wanted,line))
        phase="DONE" if line=="DONE" else m["treasure"]["phase"]
        phases.append(phase)
        if emit:
            emit(f"{frame:2}  {phase}")
    result=p.next_step(s)
    if result["status"]!="complete" or result["phase"]!="epilogue" or "Pirate Crab" not in result["pending_linked"]:
        raise AssertionError(result)
    return phases


def return_run(emit=None):
    g=tower(return_trip=True)
    m={}
    x,y=268.99,58.015
    for frame in range(1,11):
        s=observe(x,y,geometry=g,frame=frame,npc=t.RETURN,seen=True,beaten=True,prompt=abs(x-300.13)<.7)
        line=checked(s,m)
        if line.startswith("STOP") or line=="DONE":
            raise AssertionError(line)
        meta=m["treasure"]
        if emit:
            emit(f"返场 {frame}  ({x:.2f},{y:.2f})  {meta['phase']}")
        if "96:u" in line:
            break
        x,y=meta["pilot_nav"]["pending"]["end"]
    s=observe(x,y,geometry=g,frame=frame+1,npc=t.RETURN,seen=True,beaten=True,event="Bind",lock=True)
    if "3300:b" not in checked(s,m):
        raise AssertionError("Return shrine bind not proposed")
    return checked(observe(x,y,geometry=g,frame=frame+2,seen=True,beaten=True,upgrade=True),m)


class Treasure(unittest.TestCase):
    def stop(self,s,m=None):
        out=checked(s,m if m is not None else {})
        self.assertTrue(out.startswith("STOP"),out)

    def test_evidence_and_pirates_epilogue(self):
        s=observe(seen=True,beaten=True,upgrade=True)
        self.assertEqual(checked(s,{}),"DONE")
        self.assertEqual(p.next_step(s)["phase"],"epilogue")
        self.assertEqual(t.evidence(s).linked,("Pirate Crab",))
        for field in (*t.REQUIRED,p.UPGRADE,p.SEEN):
            bad=copy.deepcopy(s)
            bad["progress"].pop(field)
            self.stop(bad)
        for field in t.REQUIRED:
            bad=copy.deepcopy(s)
            bad["progress"][field]=False
            self.stop(bad)
        self.stop(observe(seen=True,upgrade=True))
        self.stop(observe(beaten=True,upgrade=True))
        self.stop(observe(seen=True,beaten=True,upgrade=True,foes=[foe()]))
        self.stop(observe(seen=True,beaten=True,upgrade=True,foes=[foe(t.BOSS+" (1)(Clone)")]))

    def test_position_or_encounter_is_not_victory(self):
        s=observe(seen=True)
        s["progress"]["bayPirateBossDefeated_posX"]=295.
        self.assertIn("640:-",checked(s,{}))
        self.assertFalse(t.evidence(s).beaten)
        self.assertNotEqual(checked(s,{"treasure_goal":"defeat"}),"DONE")
        self.assertEqual(checked(observe(seen=True,beaten=True),{"treasure_goal":"defeat"}),"DONE")
        self.assertEqual(checked(observe(),{"treasure_goal":"summit"}),"DONE")
        self.assertNotEqual(checked(observe(seen=True,beaten=True),{}),"DONE")

    def test_reject_incomplete_or_contradictory_journal(self):
        for j in ({},{"all":258,"complete":0,"entries":[]},
                  {"all":257,"complete":257,"entries":[]},
                  {"all":258,"complete":257,"entries":[dict(name=p.DREAD,have=0,want=1)]},
                  {"all":258,"complete":257,"entries":[dict(name=p.CAPTAIN,have=0,want=2)]},
                  {"all":258,"complete":256,"entries":[dict(name=p.CAPTAIN,have=0,want=1)]*2}):
            self.stop(dict(observe(seen=True,beaten=True,upgrade=True),journal=j))
        s=observe(seen=True,beaten=True,upgrade=True)
        s["progress"][p.UPGRADE]="true"
        self.stop(s)

    def test_preflight_and_mixed_observations(self):
        for group,key,value in (("state","connected",False),("state","remaining",3),("state","current","150:r"),
                                ("state","key","j"),("state","flags","G!"),("state","velocity","nan,0"),
                                ("state","scene",p.RAID),("room","scene",p.TOWN),("room","movement","unknown"),
                                ("near","here","212.4,9.7"),("progress","HeroCorpseMoneyPool",100),
                                ("map","room",p.S1),("map","rows",[]),("room","timer",float("inf"))):
            s=observe()
            s[group][key]=value
            self.stop(s)
        for last in ("wrong room","manual menu","safety water","disconnect","route stopped","input timeout"):
            self.stop(dict(observe(),last=last))
        s=observe()
        s["room"]["player"]["mode"]="Steel"
        self.stop(s)
        self.stop(observe(scene=p.RAID))
        self.stop(observe(hp=2))

    def test_pause_and_other_menus(self):
        s=observe(auto=True)
        self.assertIn("640:-",checked(s,{}))
        s["state"]["autoPaused"]=False
        self.stop(s)
        for item in ("OptionsButton","Quit","Remap","Inventory","ClearSave"):
            s=observe(auto=True)
            s["state"]["state"]=s["state"]["state"].replace("ContinueButton",item)
            self.stop(s)

    def test_freshness_progress_and_limits(self):
        m={}
        s=observe(seen=True)
        self.assertIn("640:-",checked(s,m))
        self.stop(s,copy.deepcopy(m))
        self.stop(observe(frame=2),copy.deepcopy(m))
        s=observe(frame=2,seen=True)
        s["room"]["timer"]=0
        self.stop(s,copy.deepcopy(m))
        for frame in range(2,8):
            self.assertIn("640:-",checked(observe(frame=frame,seen=True),m))
        self.stop(observe(frame=8,seen=True),m)
        self.stop(observe(),{"treasure_goal":"anything"})

    def test_live_boss_and_cannons_are_distinct(self):
        self.assertIn("*u",checked(observe(seen=True,foes=[foe()]),{}))
        self.assertIn("*uj",checked(observe(seen=True,foes=[foe(t.CANNONS[0],60,294.,64.)]),{}))
        self.assertIn("*l:x<",checked(observe(seen=True,foes=[foe(x=282.)]),{}))
        self.assertIn("*r:x>",checked(observe(seen=True,foes=[foe(x=305.)]),{}))
        self.stop(observe(seen=True,foes=[foe(),foe()]))
        self.stop(observe(seen=True,foes=[foe(x=124.8)]))
        self.assertNotIn("*",checked(observe(seen=True,foes=[foe("Bay Pirate Hulk Kelp Variant")]),{}))
        self.assertNotIn("*",checked(observe(foes=[foe()]),{}))
        self.assertNotIn("*",checked(observe(seen=True,foes=[foe(hp=0)]),{}))

    def test_combat_heal_needs_distance_and_silk(self):
        self.assertIn("1420:b",checked(observe(x=281.,hp=6,seen=True,foes=[foe(x=303.)]),{}))
        self.assertNotIn(":b",checked(observe(hp=6,seen=True,foes=[foe()]),{}))
        self.assertNotIn(":b",checked(observe(hp=6,silk=8,seen=True,foes=[foe(x=306.)]),{}))
        s=observe(hp=5,seen=True,foes=[foe(x=307.)])
        s["near"]["samples"]=[dict(name="shot",layer=12,xy="297,57",vel="-10,0",size="1,1",risk=1,hp=0)]
        self.assertNotIn(":b",checked(s,{}))

    def test_introduction_requires_the_correct_active_npc(self):
        for role in ("Bay Defeat NPC",t.DEFEAT,t.SHRINE,t.RETURN):
            self.assertNotIn(":u",checked(observe(npc=role,prompt=True),{}))
        self.assertNotIn(":u",checked(observe(npc=t.INTRO,prompt=False),{}))
        self.assertNotIn(":u",checked(observe(npc=t.INTRO,prompt=True,anchor=(125,12)),{}))
        s=observe(npc=t.INTRO,prompt=True)
        self.assertIn("78:u",checked(s,{}))
        s["near"]["active"]=["291.00,57.78 Final Intro NPC|Dialogue|Idle"]
        self.stop(s)

    def test_lock_does_not_authorize_confirm_or_bind(self):
        for role in (t.INTRO,t.DEFEAT,t.SHRINE,t.RETURN):
            s=observe(lock=True,npc=role,seen=True,beaten=True,event="Speaking")
            self.assertIn("640:-",checked(s,{}))
        m={}
        self.assertIn("78:u",checked(observe(npc=t.INTRO,prompt=True),m))
        s=observe(frame=2,lock=True,npc=t.DEFEAT,seen=True,beaten=True,event="Speaking")
        self.assertNotIn(":z",checked(s,m))

    def test_bind_requires_journal_and_shrine(self):
        s=observe(seen=True,npc=t.SHRINE,prompt=True,event="Bind")
        self.assertNotIn(":b",checked(s,{}))
        s=observe(seen=True,beaten=True,npc=t.SHRINE,prompt=True,event="Bind")
        self.assertIn("3300:b",checked(s,{}))
        s["fsms"]+="\n300.13,57.85 Crest Get Shrine Return|Control|Idle"
        self.stop(s)
        m={}
        self.assertIn("96:u",checked(observe(seen=True,beaten=True,npc=t.SHRINE,prompt=True),m))
        s=observe(frame=2,seen=True,beaten=True,upgrade=True,npc=t.SHRINE,lock=True)
        self.assertNotIn(":b",checked(s,m))

    def test_scripted_ending_one_shared_memory(self):
        phases=ending(0,{})
        self.assertEqual(phases[-1],"DONE")
        self.assertLess(phases.index("交谈"+t.DEFEAT),phases.index("神龛缚丝"))

    def test_memory_exit_needs_own_interaction_and_actual_marker(self):
        m={}
        self.assertIn("96:u",checked(observe(seen=True,beaten=True,npc=t.SHRINE,prompt=True),m))
        self.assertIn("3300:b",checked(observe(frame=2,seen=True,beaten=True,npc=t.SHRINE,lock=True),m))
        s=observe(x=291.76,frame=3,seen=True,beaten=True,npc=t.SHRINE,lock=True,event="Crest Msg")
        self.stop(s,copy.deepcopy(m))
        s["room"]["gates"]=[{"name":"door_memoryEnd","xy":"291.76,55.88"}]
        self.assertNotIn(":z",checked(s,{}))
        self.assertIn("70:z",checked(s,m))

    def test_journal_may_arrive_after_post_battle_dialogue(self):
        m={}
        s=observe(seen=True,npc=t.DEFEAT,prompt=True)
        self.assertIn("78:u",checked(s,m))
        self.assertFalse(m["treasure"]["beaten"])
        s=observe(frame=2,seen=True,beaten=True,npc=t.SHRINE,prompt=True)
        s["fsms"]+="\n295.00,57.78 Final Defeat NPC|Dialogue|End"
        self.assertIn("96:u",checked(s,m))

    def test_stagnant_enemy_and_insufficient_silk(self):
        m={}
        for frame in range(1,11):
            s=observe(frame=frame,seen=True,foes=[foe()])
            self.assertIn("*",checked(s,m))
        self.stop(observe(frame=11,seen=True,foes=[foe()]),m)
        self.stop(observe(seen=True,hp=3,silk=0,foes=[foe()]))

    def test_escaper_cannot_start_a_new_ship_route(self):
        self.assertTrue(checked(observe(),{},through=True).startswith("STOP"))
        self.assertTrue(checked(observe(scene=p.S8),ship_memory(),through=True).startswith("STOP"))
        s=observe(scene=ship.CUT,flags="F",lock=True)
        self.assertIn("in="+t.ROOM,checked(s,ship_memory(),through=True))
        m=ship_memory()
        m["ship"]["escape"]=False
        self.assertTrue(checked(s,m,through=True).startswith("STOP"))


@unittest.skipUnless(HAS_ATLAS,"optional local island terrain unavailable")
class AtlasChecks(unittest.TestCase):
    def test_two_alternative_roofs(self):
        for thick in (False,True):
            frame,m,stages=summit_run(thick)
            self.assertEqual(stages.count("升至中层"),1)
            self.assertEqual(stages.count("右檐回跳"),1)
            self.assertEqual(stages.count("翻上崖顶"),1)
            self.assertEqual(m["ship"]["arrived_from"],ship.CUT)
            self.assertEqual(ending(frame,m)[-1],"DONE")

    def test_return_shrine(self):
        self.assertEqual(return_run(),"DONE")

    def test_lower_requires_clearance_and_unlock(self):
        s=observe(279.65,9.873,geometry=tower())
        self.assertIn(":%",checked(s,{}))
        for branch,key,value in (("near","up",-1),("progress","hasSuperJump",False)):
            bad=copy.deepcopy(s)
            bad[branch][key]=value
            self.assertTrue(checked(bad,{}).startswith("STOP"))
        s["map"]["rows"].append(slab(279.35,17,279.98,18,"Spike","Hazard"))
        self.assertTrue(checked(s,{}).startswith("STOP"))

    def test_upper_requires_physical_roof_and_side_clearance(self):
        for thick,roof in ((False,53.005),(True,48.206)):
            s=observe(306.349,27.571,geometry=tower(thick))
            m={}
            self.assertIn(f"%{roof-1.01:.2f}",checked(s,m))
            self.assertAlmostEqual(m["treasure"]["wall"][0],307.261,places=3)
            for row in (slab(307.5,roof-2,308.3,roof+2,"Spike","Hazard"),
                        slab(306.87,roof,307.25,55,"No_clamber_collider","Hero Detector")):
                bad=copy.deepcopy(s)
                bad["map"]["rows"].append(row)
                self.assertTrue(checked(bad,{}).startswith("STOP"))
            s["near"]["up"]-=3
            self.assertTrue(checked(s,{}).startswith("STOP"))

    def test_midair_contact_requires_recent_wall_attempt(self):
        g=tower()
        o=observe(307.261,54.955,geometry=g,auto=True,flags="WCF",frame=2)
        self.assertTrue(checked(o,{}).startswith("STOP"))
        m={}
        checked(observe(306.349,27.571,geometry=g),m)
        for k,v in (("flags","F"),("velocity","0,-21"),("autoPaused",False)):
            bad=copy.deepcopy(o)
            bad["state"][k]=v
            self.assertTrue(checked(bad,copy.deepcopy(m)).startswith("STOP"))

    def test_contact_height_variation_is_rechecked(self):
        for thick in (False,True):
            g=tower(thick)
            m={}
            checked(observe(306.349,27.571,geometry=g),m)
            edge,roof=m["treasure"]["wall"]
            for delta in (1.,1.2,1.5,1.95,2.13,2.33,2.5):
                s=observe(edge,roof+delta,frame=2,flags="WCF",auto=True,velocity="0,-4",geometry=g)
                line=checked(s,copy.deepcopy(m))
                proposal=motion.recommend(s,304.2,56.55,target="platform",expected_scene=t.ROOM,min_hp=5)
                if proposal.get("action") in ("vault","kick-turn-double"):
                    self.assertIn("check=",line)
                else:
                    self.assertTrue(line.startswith("STOP"))

    def test_guide_phase_is_not_gameplay_evidence(self):
        if not (ATLAS / "special.json").is_file():
            self.skipTest("optional local atlas landmarks unavailable")
        for seen,beaten,upgrade,expected in ((False,False,False,"final"),(True,True,False,"bind"),
                                            (True,True,True,"epilogue")):
            s=observe(seen=seen,beaten=beaten,upgrade=upgrade)
            self.assertEqual(p.next_step(s)["phase"],expected)


def trace(name):
    with (PROOF/(name+".csv")).open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def reference(emit=None):
    rows=[(float(r["x"])-11.277,float(r["y"])-46.13) for r in trace("fort02-climb")
          if 3165 <= int(r["ms"]) <= 4465]
    error=max(min(math.dist(q,r) for r in rows) for q in t.PEEL)
    durations=[int(next(r["ms"] for r in trace(f) if r["key"]!="b"))
               for f in ("fort08-bind","fort08-rebind","fort08-rebind3")]
    if emit:
        emit(f"堡垒屋檐轨迹取样最大位置差 {error:.3f}。神龛按住时长样本 {durations} ms。")
    return error,durations


class Recorded(unittest.TestCase):
    def test_existing_climb_and_shrine_samples(self):
        try:
            delta,durations=reference()
        except FileNotFoundError:
            self.skipTest("optional local Fort 02 or Fort 08 traces unavailable")
        self.assertLess(delta,.011)
        self.assertEqual(durations,[2463,2319,3113])


if __name__=="__main__":
    if sys.argv[1:]==["--audit"]:
        reference(print)
        for thick in (False,True):
            print("测试候选屋檐高度",48.206 if thick else 53.005)
            frame,m,_=summit_run(thick,emit=print)
            print("模拟首领和交互事件")
            ending(frame,m,emit=print)
        print("返场模拟",return_run(print))
        print("含合成场景、碰撞与状态变化。没有实机终战或 Steam 回执。")
    else:
        unittest.main()
