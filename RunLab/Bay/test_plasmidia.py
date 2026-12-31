"""Synthetic route decisions and optional checks against the local offline Atlas."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

if __package__:
    from . import plasmidia as p
else:
    import plasmidia as p

W,A,S,B,D=p.ROOMS
F=p.fishroute
ATLAS=Path(__file__).resolve().parents[1]/"Atlas"


def rect(left,right,top,bottom=None,name="deck"):
    return dict(name=name,layer="Terrain",bounds=[left,top-.55 if bottom is None else bottom,right,top],
                paths=None,hazard=False,trigger=False,oneway=False)


def sample(scene,x,y,i=1,*,lure=2,side="<",missing=(1,),last="",hp=10):
    pos=f"{x:.3f},{y:.3f}"
    raw=f"{scene} PLAYING {pos} hp{hp}/10 silk8 geo0 Hunter_v3 ok g{side}"
    state=dict(scene=scene,xy=pos,current="",key="",remaining=0,connected=True,autoPaused=False,
               state=raw,flags="G",velocity="0,0",id=f"p{i:02x}",frame=100*i)
    gates=[]
    for (src,dest),(name,entry,gx,gy,*_) in p.GATES.items():
        if src==scene:
            gates.append(dict(name=name,gate=entry,to=dest,xy=f"{gx},{gy}",door=False,closed=False))
    player=dict(hasDoubleJump=True,hasDash=True,hasWalljump=True,mode="Off")
    fish=[dict(name=name,bag=0,given=n not in missing) for n,name in F.NAMES.items()]
    pools=[]
    for row in F.POOLS[scene]:
        for l,r,level in row["bounds"]:
            boss=scene==D and lure==2
            species=[] if boss else [F.NAMES[n] for n in row["ids"]]
            needed=[] if boss else [F.NAMES[n] for n in row["ids"] if n in missing]
            pools.append(dict(Scene=scene,Group=p.BOSS if boss else row["group"],
                              Left=l,Right=r,Y=level,Lava=False,Fallback=False,Abundance=-1,
                              Species=species,Needed=needed))
    return dict(state=state,room=dict(scene=scene,gates=gates,player=player,foes=[],enabledStates=["onGround"]),
                near=dict(scene=scene,here=pos,samples=[],prompt=False,left=-1,right=-1,up=-1,
                          floor=[1.87]*33,active=[]),
                map=dict(room=scene,rows=[rect(x-3.5,x+3.5,y-1.553)]),
                bag=dict(tools=[dict(name="Linecaster",owned=True,equipped=True)]),
                fish=dict(count=60-len(missing),fish=fish),waters=dict(scene=scene,lure=-1,slot="uf",pools=pools),
                progress=dict(LinecasterToolState=lure,HasLocketLure=True,hasLavaLure=True,hasSuperJump=True,
                              defeatedBlueAngel=False,DiscoveredLocation_DeepCave=True,
                              BayMansionAttendantGaveKey=True,BayMansionAttendantGaveMemento=False),
                fsms="",shapes="",last=last)


def step(s,m):
    original=deepcopy(s)
    result=p.review(s,m)
    assert original==s
    for doc in (m,result):
        assert json.loads(json.dumps(doc,allow_nan=False))==doc
    if "command" in result:
        cmd=result["command"]
        assert not any(t in cmd.split() for t in ("menu","safe","halt","snap"))
        assert "here="+s["state"]["scene"] in cmd or cmd.startswith(("43000:?watch","220:-","230:-","240:-"))
    return result


def wall(s):
    l,b,r,t=p.WALL
    s["map"]["rows"].append(rect(l,r,t,b,"Breakable Wall"))
    s["fsms"]="3.99,13.07 Breakable Wall|breakable_wall_v2|Idle"
    s["near"]["left"]=1.1


def submerged(scene,x,level,tick,*,auto=False,ledge=3.,**kw):
    """Match the observed lock + air + swim text and the two independent flags."""
    s=sample(scene,x,level+1.6,tick,**kw)
    q=s["state"]
    text=q["state"].replace("ok g<","lock air< swim")
    if auto:
        text=text.replace("PLAYING","PAUSED/pause")
    text+=" _UIManager/UICanvas"+p.swimmer._CONTINUE
    q.update(state=text,autoPaused=auto,velocity="-1.50,0.00",flags="SF")
    s["room"].update(state=text,enabledStates=["swimming","falling","inSaltWater"])
    s["near"].update(status=text,floor=[-1.]*33)
    s["map"]["rows"]=[rect(x+ledge,x+ledge+10,level+2.2,level-1)]
    return s


def shore(scene,x,level,tick,**kw):
    s=sample(scene,x,level+2.2+1.553,tick,**kw)
    s["map"]["rows"]=[rect(x-3,x+7,level+2.2,level-1)]
    return s


class WaterHandoff(unittest.TestCase):
    def test_preempts_lure_bench_and_progress_checks_on_both_swim_states(self):
        for auto in (True,False):
            s=submerged(S,38,55.5,1,auto=auto)
            for key in ("fish","progress","bag"):
                s.pop(key)
            m={"goal":"boss","plasmidia":{"nav":{"stale":1},"turns":2}}
            r=step(s,m)
            self.assertEqual(r["stage"],"escape",r)
            self.assertIn("390:rj",r["command"])
            self.assertNotIn("nav",m["plasmidia"])
            self.assertNotIn("turns",m["plasmidia"])
            self.assertIn("water_rescue",m["plasmidia"])
            self.assertNotIn("command",step(s,m))

    def test_swim_pulse_jump_and_verified_landing_rebuilds_route(self):
        s=submerged(S,38,55.5,1,ledge=11)
        m={"goal":"boss","plasmidia":{"water_hint":60}}
        self.assertEqual(step(s,m)["stage"],"approach")
        self.assertEqual(m["plasmidia"]["water_rescue"]["target_x"],60)
        s=submerged(S,40.5,55.5,2,ledge=8.5)
        self.assertEqual(step(s,m)["stage"],"escape")
        self.assertNotIn("command",step(shore(S,50.7,55.5,3),m))
        self.assertNotIn("water_rescue",m["plasmidia"])
        self.assertEqual(m["plasmidia"]["water_hint"],61.5)
        self.assertEqual(m["plasmidia"]["nav"]["pilot_nav"]["objective"][:3],[S,61.5,62.55])

    def test_partial_cue_never_routes_to_a_cast_or_lock_response(self):
        for cue in ("flags","state","enabledStates"):
            s=sample(D,46,12.565)
            if cue=="flags":s["state"]["flags"]="SF"
            if cue=="state":s["state"]["state"]=s["state"]["state"].replace("ok g<","lock air< swim")
            if cue=="enabledStates":s["room"]["enabledStates"]=["swimming"]
            r=step(s,{"goal":"boss"})
            self.assertEqual(r["stage"],"water",r)
            self.assertEqual(r["recovery"]["stage"],"stop")
            self.assertNotIn("command",r)

    def test_automatic_pause_does_not_authorize_manual_or_dry_resumes(self):
        s=submerged(S,38,55.5,1,auto=True)
        s["state"]["autoPaused"]=False
        self.assertEqual(step(s,{})["stage"],"stop")
        s=sample(S,2,12.55);q=s["state"]
        q.update(autoPaused=True,state=q["state"].replace("PLAYING","PAUSED/pause")+" _UIManager/UICanvas"+p.swimmer._CONTINUE)
        self.assertNotIn("command",step(s,{"goal":"boss","via_bench":False}))
        low=submerged(S,38,55.5,1,hp=3)
        self.assertNotIn("command",step(low,{"goal":"boss"}))

    def test_failed_gate_pauses_after_rescue_in_old_room(self):
        m={"goal":"boss"}
        self.assertEqual(step(sample(W,59,38.56),m)["stage"],"gate")
        self.assertEqual(step(submerged(W,25,7.6,2),m)["stage"],"escape")
        r=step(shore(W,30.2,7.6,3),m)
        self.assertEqual(r["stage"],"survey")
        self.assertNotIn("command",r)
        self.assertNotIn("crossing",m["plasmidia"])

    def test_interrupted_pickup_preserves_receipt_no_second_cast_or_chase(self):
        for gained in (21,22,None):
            m={"goal":"deep"}
            kw=dict(lure=0,missing=(1,21,22))
            self.assertEqual(step(sample(D,46,12.565,**kw),m)["stage"],"cast")
            wet=submerged(D,33,6.6,2,last="p01 pickup-left Reelbug Grand Jelly -1.80,-0.30",**kw)
            r=step(wet,m)
            self.assertEqual(r["stage"],"escape",r)
            self.assertNotIn("65:u",r["command"])
            landed=shore(D,38.5,6.6,3,last="p02  Bay_Cave_10 PLAYING",**kw)
            if gained:
                next(v for v in landed["fish"]["fish"] if v["name"]==F.NAMES[gained])["bag"]=1
                landed["fish"]["count"]+=1
            r=step(landed,m)
            self.assertEqual(r["stage"],"check_cast",r)
            self.assertNotIn("command",r)
            self.assertEqual(r["report"]["item"],F.NAMES[21])
            self.assertEqual(r["report"].get("confirmed"),F.NAMES[21] if gained==21 else None)
            data=m["plasmidia"]["cast"]["angler"]
            self.assertEqual(data["new"],[F.NAMES[21]] if gained==21 else [])
            self.assertNotIn("pending",data)
            self.assertNotIn("command",step(sample(D,46,12.565,4,**kw),m))

    def test_boss_hook_preserved_after_rescue(self):
        m={"goal":"boss"}
        self.assertEqual(step(sample(D,46,12.565),m)["stage"],"cast")
        r=step(submerged(D,33,6.6,2,last="p01 boss-hooked  0.00,0.00"),m)
        self.assertEqual(r["stage"],"escape",r)
        r=step(shore(D,38.5,6.6,3),m)
        self.assertEqual(r["stage"],"battle")
        self.assertNotIn("command",r)
        self.assertTrue(m["plasmidia"]["hooked"])

    def test_standalone_angler_wrapper_uses_same_rescue_and_does_not_restart(self):
        m={"boss":"plasmidia"}
        self.assertIn("?auto",p.swimmer.angler_plan(sample(D,46,12.565),m))
        r=p.swimmer.angler_plan(submerged(D,33,6.6,2,last="p01 interrupted  0,0"),m)
        self.assertIn(":rj",r)
        self.assertNotIn("?",r)
        self.assertTrue(p.swimmer.angler_plan(shore(D,38.5,6.6,3),m).startswith("STOP "))
        self.assertTrue(p.swimmer.angler_plan(sample(D,46,12.565,4),m).startswith("STOP "))
        self.assertEqual(m["angler"]["casts"],1)


class Route(unittest.TestCase):
    def test_gate_chain_and_boss_receipt(self):
        # Only the gate approaches are supplied. This does not model intervening movement.
        m={"goal":"boss"}
        for i,(here,dest) in enumerate(((W,A),(A,S),(S,B)),1):
            name,_,_,_,x,y=p.GATES[here,dest]
            result=step(sample(here,x,y,i),m)
            self.assertEqual((result.get("stage"),result.get("gate"),result.get("to")),("gate",name,dest),result)
            self.assertIn(":scene",result["command"])
        step(sample(B,*p.BENCH,4),m)
        self.assertTrue(m["plasmidia"]["bench_checked"])
        for i,(here,dest) in enumerate(((B,S),(S,D)),5):
            name,_,_,_,x,y=p.GATES[here,dest]
            r=step(sample(here,x,y,i),m)
            self.assertEqual((r.get("stage"),r.get("gate")),("gate",name),r)
        r=step(sample(D,46,12.565,7),m)
        self.assertEqual(r["stage"],"cast",r)
        self.assertIn("?auto,mid",r["command"])
        self.assertLess(r["aim"]["landing_x"],40)
        r=step(sample(D,46,12.565,8,last="p7 boss-hooked  0,0 Bay_Cave_10 PLAYING"),m)
        self.assertEqual(r["stage"],"battle")
        self.assertNotIn("command",r)
        s=sample(D,46,12.565,9);s["progress"]["defeatedBlueAngel"]=True
        self.assertEqual(step(s,m)["stage"],"defeated")

    def test_gate_guard_and_no_retries(self):
        for field,value in (("closed",True),("door",True),("to",D),("gate","left2"),("xy","1,2")):
            s=sample(A,188,5.55)
            s["room"]["gates"][0][field]=value
            self.assertEqual(step(s,{"goal":"boss"})["stage"],"stop")
        for here in (W,S):
            m={"goal":"boss"}
            self.assertEqual(step(sample(W,59,38.56),m)["stage"],"gate")
            self.assertEqual(step(sample(here,59,38.56,2),m)["stage"],"stop")

    def test_gate_obstructed(self):
        for scene,x,y,r in ((W,59,38.56,rect(57,61,41.6)),(A,188,5.55,rect(189,190,8.,3.))):
            s=sample(scene,x,y);s["map"]["rows"].append(r)
            self.assertEqual(step(s,{"goal":"boss"})["stage"],"stop")

    def test_wreck_levers_are_not_auto_attacked(self):
        for y,l,expected in ((33.55,50.7,[47.62,37.03]),(18.55,42.95,[45.69,22.12])):
            s=sample(W,l-3,y)
            s["map"]["rows"].append(rect(l,l+1,y+3,y-2,"Battle Gate Bay (2)"))
            r=step(s,{"goal":"boss"})
            self.assertEqual(r["stage"],"lever")
            self.assertEqual(r["marker"],expected)
            self.assertNotIn("command",r)

    def test_stop_for_bench_and_check_real_binding_after_standing(self):
        m={"goal":"bench"}
        s=sample(B,*p.BENCH,lure=0)
        self.assertEqual(step(s,m)["tackle"],{"lure":2})
        s=sample(B,*p.BENCH,2);s["waters"]["slot"]=None
        self.assertEqual(step(s,m)["stage"],"bench")
        self.assertEqual(step(sample(B,*p.BENCH,3),m)["stage"],"bench_ready")
        self.assertNotIn("command",step(sample(B,*p.BENCH,4),m))

    def test_return_does_not_revisit_bench_or_ignore_unexpected_bait_change(self):
        m={"goal":"boss"}
        step(sample(B,*p.BENCH),m)
        self.assertEqual(step(sample(B,2.5,4.55,2),m)["to"],S)
        self.assertEqual(step(sample(S,61.5,62.55,3,lure=0),m)["stage"],"stop")

    def test_swimming_is_survey_only_and_depth_is_measured(self):
        s=sample(S,8,7.1)
        s["state"]["flags"]="S";s["map"]["rows"]=[rect(4,25,4)]
        r=step(s,{"goal":"boss","via_bench":False})
        self.assertEqual(r["stage"],"water")
        self.assertNotIn("command",r)
        self.assertEqual(r["columns"][0]["depth"],3)
        s["map"]["rows"]=[]
        self.assertEqual(step(s,{"goal":"boss"})["stage"],"stop")

    def test_hidden_wall_single_idle_contact_and_no_blind_swing(self):
        m={"goal":"boss","via_bench":False}
        s=sample(S,6.2,12.55);wall(s)
        r=step(s,m)
        self.assertEqual(r["stage"],"strike",r)
        self.assertIn("80:a",r["command"])
        s=sample(S,6.2,12.55,2);wall(s)
        self.assertEqual(step(s,m)["stage"],"wall")
        self.assertEqual(step(sample(S,2,12.55,3),m)["gate"],"left2")
        for bad in ("prompt","direction","state","far","noCollider"):
            s=sample(S,6.2,12.55,side=">" if bad=="direction" else "<");wall(s)
            if bad=="prompt":s["near"]["prompt"]=True
            if bad=="state":s["fsms"]=s["fsms"].replace("Idle","Breaking")
            if bad=="far":s["near"]["left"]=5
            if bad=="noCollider":s["map"]["rows"].pop()
            self.assertNotIn("command",step(s,{"goal":"boss","via_bench":False}))

    def test_covered_basin_rejected_and_stable_bank_calibration(self):
        s=sample(D,46,12.565);pool=s["waters"]["pools"][0]
        s["map"]["rows"]=[rect(41.514,71.73,11.012,9.679),rect(11.012,57.782,8.193,3.831)]
        r=step(s,{"goal":"boss"})
        self.assertEqual(r["stage"],"align")
        self.assertEqual(r["banks"],[])
        s["map"]["rows"].pop()
        world=p._pilot()[0].snapshot(s["map"])
        candidates=p.banks(world,pool,(46,12.565))
        self.assertTrue(candidates)
        self.assertEqual(candidates[0]["side"],-1)
        self.assertTrue(all(pool["Left"]<arc["landing_x"]<pool["Right"] for c in candidates for arc in c["angles"]))
        self.assertEqual(step(s,{"goal":"boss"})["stage"],"cast")

    def test_only_one_facing_correction_then_reobserve(self):
        m={"goal":"boss"}
        for i in (1,2):
            s=sample(D,46,12.565,i,side=">")
            s["map"]["rows"]=[rect(41.514,71.73,11.012,9.679)]
            result=step(s,m)
            if i==1:
                self.assertEqual(result["stage"],"turn",result)
                self.assertIn(":l:danger",result["command"])
            else:
                self.assertEqual(result["stage"],"align")
                self.assertNotIn("command",result)

    def test_calibrated_walk_stays_on_the_same_bank(self):
        s=sample(D,65,12.565)
        s["map"]["rows"]=[rect(41.514,71.73,11.012,9.679)]
        r=step(s,{"goal":"boss"})
        self.assertEqual(r["stage"],"move",r)
        self.assertLess(r["bank"]["xy"][0],56)
        self.assertNotIn("?",r["command"])

    def test_return_gate_above_basin_avoids_below_map_loop(self):
        s=sample(D,117,103.55,lure=0)
        result=step(s,{"goal":"boss"})
        self.assertEqual((result["stage"],result["gate"],result["to"]),("gate","right1",S))
        s=sample(D,2,-98,lure=0)
        self.assertNotIn("command",step(s,{"goal":"boss"}))

    def test_cave_shaft_not_a_blind_drop(self):
        s=sample(D,107.6,101.793)
        r=step(s,{"goal":"boss"})
        self.assertEqual(r["stage"],"shaft",r)
        self.assertNotIn("command",r)

    def test_fishroute_goal_and_angler_one_cast(self):
        self.assertEqual(step(sample(D,46,12.565),{})["stage"],"cast")
        s=sample(D,46,12.565,lure=0,missing=(1,21,22))
        m={}
        r=step(s,m)
        self.assertEqual(r["stage"],"cast",r)
        self.assertEqual(m["plasmidia"]["cast"]["targets"],[21,22])
        self.assertNotIn("boss",m["plasmidia"]["cast"])
        s=sample(D,46,12.565,2,lure=0,missing=(1,22),last="p01 pickup-event Reelbug Grand Jelly 0,0")
        row=next(v for v in s["fish"]["fish"] if v["name"]==F.NAMES[21])
        row.update(given=False,bag=1)
        r=step(s,m)
        self.assertEqual(r["stage"],"check_cast",r)
        self.assertEqual(r["report"]["confirmed"],F.NAMES[21])
        self.assertNotIn("command",r)

    def test_unrelated_goal_missing_bait_or_wrong_group_never_casts(self):
        s=sample(D,46,12.565);s["progress"]["HasLocketLure"]=False
        self.assertEqual(step(s,{"goal":"boss"})["stage"],"stop")
        s=sample(D,46,12.565);s["waters"]["pools"][0]["Group"]=p.NORMAL
        self.assertEqual(step(s,{"goal":"boss"})["stage"],"verify_pool")
        s=sample(D,46,12.565,lure=0)
        self.assertEqual(step(s,{"goal":"boss"})["stage"],"verify_pool")
        s=sample(W,59,38.56);s["bag"]["tools"][0].update(owned=False,equipped=False)
        self.assertEqual(step(s,{})["stage"],"fishroute")

    def test_no_second_cast_after_bad_landing(self):
        m={"goal":"boss"}
        self.assertEqual(step(sample(D,46,12.565),m)["stage"],"cast")
        self.assertEqual(step(sample(D,46,12.565,2,last="p01 bad-landing  0,0 Bay_Cave_10 PLAYING"),m)["stage"],"check_cast")
        self.assertNotIn("command",step(sample(D,46,12.565,3),m))

    def test_dry_pilot_segment_uses_actual_map(self):
        s=sample(A,97,4.637)
        s["map"]["rows"]=[rect(92,115,3.084)]
        s["shapes"]="Terrain 123,16 128,17 barnacle_kelp_floor_short_plat_float_tall"
        r=step(s,{"goal":"boss"})
        self.assertEqual(r["stage"],"move",r)
        self.assertIn("here="+A,r["command"])
        self.assertEqual(r["waypoint"],[113.25,4.637])
        s=sample(A,113.25,4.637)
        s["shapes"]="Terrain 123,16 128,17 barnacle_kelp_floor_short_plat_float_tall"
        r=step(s,{"goal":"boss"})
        self.assertEqual(r["stage"],"survey")
        self.assertTrue(r["objects"])

    def test_stale_menu_unavailable_water_or_damage(self):
        for key,value in (("autoPaused",True),("key","r"),("remaining",2),("connected",False),
                          ("state","Bay_Cave_04 PAUSED/pause"),("flags","G!")):
            s=sample(A,188,5.55);s["state"][key]=value
            self.assertNotIn("command",step(s,{"goal":"boss"}))
        s=sample(A,188,5.55);s["waters"]["pools"]=[]
        self.assertEqual(step(s,{"goal":"boss"})["stage"],"stop")
        s=sample(A,188,5.55);s["waters"]["lure"]=2
        self.assertEqual(step(s,{"goal":"boss"})["stage"],"stop")
        s=sample(A,188,5.55);s["near"]["samples"]=[dict(xy="188,6",risk=1,size="1,1")]
        self.assertNotIn("command",step(s,{"goal":"boss"}))


@unittest.skipUnless((ATLAS/"rooms.json").is_file() and all(
    (ATLAS/"terrain"/(scene+".json")).is_file() for scene in (S,B,D)),
    "Complete local cave geometry not present")
class AtlasEvidence(unittest.TestCase):
    def test_actual_gates_markers_water_groups_and_wall(self):
        rooms=json.loads((ATLAS/"rooms.json").read_text(encoding="utf-8-sig"))
        for (src,dest),(gate,entry,gx,gy,*_) in p.GATES.items():
            rows=[g for g in rooms[src]["gates"] if g["name"]==gate]
            self.assertEqual(len(rows),1)
            g=rows[0]
            self.assertEqual((g["target"],g["entry"],g["x"],g["y"]),(dest,entry,gx,gy))
            self.assertTrue(g["active"] and g["enabled"] and not g["inactive"])
            other,=[k for k in rooms[dest]["gates"] if k["name"]==entry]
            self.assertEqual((other["target"],other["entry"]),(src,gate))
        seat,=[r for r in rooms[B]["points"] if r["kind"]=="bench"]
        self.assertEqual([seat["x"],seat["y"]],F.BENCH[B])
        floor=json.loads((ATLAS/"terrain"/(S+".json")).read_text(encoding="utf-8-sig"))
        o,=[r for r in floor["obstacles"] if r["name"]=="Breakable Wall"]
        self.assertEqual(tuple(o["bounds"]),p.WALL)
        self.assertEqual(F.POOLS[D][0]["group"],p.NORMAL)

    def test_atlas_basin_and_drowned_decks(self):
        Field,_=p._pilot()
        deep=Field.atlas(D)
        self.assertEqual(p.banks(deep,dict(Left=12.8,Right=63.6,Y=6.6),(46,12.565)),[])
        shaft=Field.atlas(S)
        dry=p._water(sample(S,43,66.1))
        columns=[info for w in dry if (info:=p.depth(shaft,w,45))]
        self.assertTrue(any(row["surface"]==55.5 and row["depth"]>2 for row in columns))
        self.assertIsNotNone(Field.atlas(B).snap(*p.BENCH,max_dx=.1,max_dy=.05))

    def test_atlas_shaft_width_and_drop_are_not_permission_to_fall(self):
        world=p._pilot()[0].atlas(D)
        probe=p.shaft_probe(world)
        self.assertEqual(probe["sides_at_60"],[102.315,106.585])
        self.assertAlmostEqual(probe["vertical_span"],84.198)
        self.assertFalse(probe["blocked"])
        self.assertNotIn("command",probe)

    def test_atlas_dry_shaft_and_bench_initial_decisions(self):
        layers={"solid":"Terrain","gate":"Transition Gates","hazard":"Hazard","oneway":"Soft Terrain"}
        for scene,x,y,expected in ((S,40.82,66.135,"survey"),(B,67.75,7.573,"move")):
            s=sample(scene,x,y)
            world=p._pilot()[0].atlas(scene)
            s["map"]["rows"]=[dict(layer=layers[k],name=name,bounds=[a,b,c,d],paths=None,
                oneway=k=="oneway",trigger=k in ("gate","hazard"),hazard=k=="hazard")
                for a,b,c,d,k,name in world.objects]
            s["near"]["floor"]=[]
            result=step(s,{"goal":"boss"})
            self.assertEqual(result["stage"],expected,result)
            if scene==B:
                self.assertIn("%39.16",result["command"])
                self.assertGreater(result["command"].count("check="),1)


if __name__=="__main__":
    unittest.main()
