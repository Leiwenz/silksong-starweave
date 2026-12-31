"""Synthetic feedback only. No session, Atlas terrain pack or proof files needed."""
import copy
from pathlib import Path
import sys
import unittest

LAB = str(Path(__file__).resolve().parents[1])
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from Auto import armada_live as live, guard


def box(left,bottom,right,top,name="platform",layer="Terrain",hazard=False):
    return dict(name=name,layer=layer,trigger=False,oneway=False,hazard=hazard,
                bounds=[left,bottom,right,top],paths=None)


def ground(left,right,y):
    return box(left,y-2.5,right,y-1.57)


def obs(x=613.73, y=14.02, *, frame=1, hp=8, silk=4, flags="G", right=True,
        locked=False, mode="Idle", ring=None, gun="Idle", cabin=False, rested=False):
    """A deliberately small set of test platforms, not extracted room data."""
    scene = live.CABIN if cabin else live.FLEET
    xy = f"{x},{y}"
    text = (f"{scene} PLAYING {xy} hp{hp}/10 silk{silk} geo0 Hunter_v3 "
            + ("lock " if locked else "ok ") + ("g" if flags=="G" else "air") + (">" if right else "<"))
    enabled = (["onGround"] if flags=="G" else []) + (["facingRight"] if right else [])
    if flags=="WCF":
        enabled.extend(["touchingWall","wallSliding","wallClinging"])
    fsms = [f"{xy} Hero_Hornet(Clone)|Harpoon Dash|{mode}"]
    if cabin:
        gate = dict(name="top1",to=live.FLEET,gate="bot2",door=False,closed=False,xy="348.87,130.07")
        rows = [ground(346.9,351.1,125.11),ground(340,372.8,120.63)]
        marker = "RestBench" if rested else "Death Respawn Marker Entry"
        fsms.append("366.85,119.83 Base/RestBench|Bench Control|" + ("Resting" if rested else "Idle"))
    else:
        gate = dict(name="bot2",to=live.CABIN,gate="top1",door=False,closed=False,xy="898.23,32.98")
        marker = "Death Respawn Marker Sub"
        rows = [ground(570,583,12.67),ground(611,616.5,14.02),ground(732,737.4,20.42),
                box(734.21,26.86,755.79,34.86),ground(756.6,762,32.69),
                ground(758,879,29.73),ground(801,819,32.34),ground(866.9,869.8,34.46),
                ground(869,895.7,34.46),ground(889,896.5,36.25),ground(900,909,36.17),
                box(896.4,33.5,900,34.68,"Platform"),
                box(897,35,899.4,36.2,"Lever Top","Interactive Object")]
        fsms.append(f"702.11,6.75 {live.GUN}|cannon_control|{gun}")
        if ring:
            fsms.append(f"{xy} {live.RING}|Control|{ring}")
        elif x<620:
            fsms.append(f"627.3,12.5 {live.RING}|Control|Idle")
    return {
        "state": dict(scene=scene,xy=xy,state=text,flags=flags,velocity="0.00,0.00",
                      frame=frame,connected=True,id="offline",autoPaused=False,key="",current="",remaining=0),
        "room": dict(scene=scene,state=text,timer=frame+.1,gates=[gate],movement="native",foes=[],
                     enabledStates=enabled,weave="star=Weave knots=0/3 swings=1 shots=20 hits=0",
                     player=dict(mode="Off",maxHealth=10,hasWalljump=True,hasDash=True,
                                 hasHarpoonDash=True,hasDoubleJump=True,respawnScene=scene)),
        "near": dict(scene=scene,here=xy,samples=[],prompt=False),
        "progress": dict(DiscoveredLocation_Armada=True,completedMemory_seafarer=True,
                         collectedPirateLodestone=True,BaySubmersibleLocation=11,BaySubEnteredFromScene=live.FLEET,
                         destroyedBayGalleonEngine=False,bayPirateBossFinalEncountered=False,
                         upgradedSeafarerCrest=False,HeroCorpseScene="",HeroCorpseMoneyPool=0,
                         atBench=rested,respawnMarkerName=marker,respawnScene=scene,respawnType=int(rested)),
        "map": dict(room=scene,rows=rows), "fsms":"\n".join(fsms), "shapes":"", "last":"",
    }


def hang(which, **kwargs):
    x,y = (627.59,12.47) if which==1 else (674.49,10.03)
    return obs(x,y,flags="F",locked=True,ring="Grab Idle",mode="Ring Grabbing",**kwargs)


def gun(**kwargs):
    return obs(702.11,7.94,flags="",locked=True,gun="Ready",**kwargs)


def before(x,y,frame,ready=False):
    s=obs(x,y,frame=frame,flags="" if ready else "G",locked=ready)
    s["map"]["rows"].extend([ground(449,459.7,20.04),ground(505,510,26.05),
                              ground(539,546,11.23),ground(544,556,8.29)])
    s["fsms"]+=f"\n460.07,18.81 {live.GUN_B}|cannon_control|"+("Ready" if ready else "Idle")
    s["fsms"]+="\n576.51,10.40 Post Battle Scene Group B/Bay Pirate Hookshot (9)|Control|Jump In BG Setup"
    s["room"]["foes"]=[dict(name="Bay Pirate Hookshot (9)",live=True,hp=85,xy="576.51,10.40")]
    return s


def wall(**kwargs):
    s = obs(733.95,28.58,flags="WCF",**kwargs)
    s["state"]["velocity"]="0.00,-6.79"
    return s


def seat(**kwargs):
    return obs(366.85,120.98,flags="F",locked=True,cabin=True,rested=True,hp=10,silk=20,**kwargs)


class Replay(unittest.TestCase):
    def action(self,s,m=None):
        original=copy.deepcopy(s)
        line=live.plan(s,{} if m is None else m)
        self.assertEqual(s,original)
        q=s["state"]
        self.assertTrue(line.startswith(f"here={q['scene']} normal trace check="),line)
        self.assertLessEqual(live.nav.length(line.split()),6000)
        guard.check_submission(line,q,dict(q,frame=q["frame"]+1),scene=q["scene"],
                               age_s=.01,armed=True,disconnected=False,pending=False)
        return line

    def stop(self,s,m=None,reason=""):
        line=live.plan(s,{} if m is None else m)
        self.assertTrue(line.startswith("STOP "),line)
        self.assertIn(reason,line)

    def test_second_gun_to_small_ship(self):
        m={}
        self.assertIn("~458.93",self.action(before(454.97,20.04,1),m))
        self.assertIn("x>508.05",self.action(before(460.07,20.04,2,True),m))
        self.assertIn("x>541.39",self.action(before(508.14,26.05,3),m))
        s=before(541.71,11.23,4)
        s["room"]["foes"].append(dict(name="Bay Pirate Cannon",live=True,hp=60,xy="553.56,8.65"))
        self.assertIn("1100:*",self.action(s,m))
        s=before(541.71,11.23,5)
        s["room"]["weave"]="star=Weave knots=0/3 shots=23"
        self.assertIn("x>549.76",self.action(s,m))
        self.assertIn("~554.44",self.action(before(549.83,8.29,6),m))
        self.assertIn("~581.31",self.action(before(575.2,12.67,7),m))
        self.assertTrue(self.action(obs(frame=8),m).endswith(live.FIRST))

    def test_background_listing_is_not_a_general_enemy_exception(self):
        s=before(575.2,12.67,1)
        s["fsms"]=s["fsms"].replace("Jump In BG Setup","Attack")
        self.stop(s)
        s=before(575.2,12.67,1)
        s["near"]["samples"]=[dict(name="Bay Pirate Hookshot (9)",layer="Enemies",hp=85,xy="576.51,10.40")]
        self.stop(s)
        s=before(575.2,12.67,1)
        s["map"]["rows"].append(box(575,9,577,13,"Enemy","Enemies",True))
        self.stop(s)
        s=before(575.2,12.67,1)
        s["room"]["foes"][0]["name"]="Bay Pirate Hookshot (6)"
        self.stop(s)
        s=before(460.07,20.04,1,True)
        s["fsms"]=s["fsms"].replace("Battle Scene B","Battle Scene A")
        self.stop(s)

    def test_feedback_from_small_ship_to_bench(self):
        m={}
        self.assertIn("~581.31",self.action(obs(575.2,12.67,frame=1),m))
        stages=[(obs(frame=2),live.FIRST), (hang(1,frame=3),live.PAIR),
                (hang(2,frame=4),live.MOUNT), (gun(frame=5),live.FIRE),
                (obs(736.88,20.42,right=False,frame=6),live.BOW), (wall(frame=7),live.WALL)]
        for s,keys in stages:
            self.assertTrue(self.action(s,m).endswith(keys))
        for n,(x,y) in enumerate(live.DECK,8):
            line=self.action(obs(x,y,frame=n),m)
        self.assertTrue(line.endswith(live.HATCH))
        self.assertIn("~355.35",self.action(obs(348.87,125.11,cabin=True,frame=n+1),m))
        self.assertIn("~366.69",self.action(obs(355.35,120.63,cabin=True,frame=n+2),m))
        at=obs(366.69,120.63,cabin=True,frame=n+3)
        at["near"]["prompt"]=True
        self.assertIn("100:u",self.action(at,m))
        self.assertEqual(live.plan(seat(frame=n+4),m),"DONE")
        self.assertEqual(list(m),["armada_live"])

    def test_no_blind_chain_or_wrong_arrival(self):
        m={}
        self.action(obs(),m)
        self.stop(hang(1),m,"新帧")
        self.stop(hang(2,frame=2),m,"预期")
        self.stop(obs(frame=3),m,"预期")
        self.stop(hang(1,frame=4,hp=7),m,"生命下降")
        m={}
        self.action(gun(),m)
        self.stop(obs(733.03,20.42,frame=2),m,"预期")
        m={}
        self.action(obs(895.6,36.25),m)
        self.stop(obs(895.6,36.25,frame=2),m,"预期")
        self.stop(seat(frame=3),m,"预期")

    def test_stale_counters_and_unsafe_scene(self):
        for key,v in (("connected",False),("current","a"),("key","l"),("remaining",1),
                      ("autoPaused",True),("flags","SHF"),("flags","B"),("velocity","8,0"),
                      ("id",""),("scene",live.CABIN)):
            with self.subTest(key=key):
                s=obs()
                s["state"][key]=v
                self.stop(s)
        for area,field,v in (("map","room",live.CABIN),("room","movement","mod"),("near","here","0,0"),
                             ("room","foes",None),("near","samples",None),("near","prompt",True)):
            s=obs()
            s[area][field]=v
            self.stop(s)
        s=obs()
        s["room"]["state"]=s["room"]["state"].replace("Hunter_v3","Seafarer")
        self.stop(s)
        s=obs()
        s["state"]["state"]=s["state"]["state"].replace("PLAYING","PAUSED/pause")
        self.stop(s)
        s=obs()
        s["last"]="safety triggered"
        self.stop(s)
        s=obs()
        s["state"]["state"]+=" OptionsButton"
        self.stop(s)
        s=obs()
        s["room"]["player"]["mode"]="Steel"
        self.stop(s)
        s=obs()
        s["room"]["player"]["hasHarpoonDash"]=False
        self.stop(s)

    def test_no_unrecovered_or_late_game(self):
        for key,value in (("DiscoveredLocation_Armada",False),("HeroCorpseMoneyPool",3),
                          ("HeroCorpseMoneyPool",False),("HeroCorpseScene","Bay_Armada"),
                          ("BaySubmersibleLocation",7),("collectedPirateLodestone",False),
                          ("completedMemory_seafarer",False),("destroyedBayGalleonEngine",True),
                          ("bayPirateBossFinalEncountered",True),("upgradedSeafarerCrest",True),
                          ("respawnScene",live.CABIN),("respawnMarkerName","RestBench"),("atBench",True)):
            with self.subTest(key=key):
                s=obs()
                s["progress"][key]=value
                self.stop(s)
        for key in ("HeroCorpseScene","HeroCorpseMoneyPool","atBench","respawnType"):
            s=obs()
            del s["progress"][key]
            self.stop(s)

    def test_reserves(self):
        for s in (obs(hp=5),hang(1,hp=1),hang(2,hp=2),gun(hp=5),wall(hp=5),
                  obs(747.01,36.43,hp=3),obs(895.6,36.25,hp=1),
                  obs(silk=2),hang(1,silk=1),hang(2,silk=0)):
            self.stop(s)
        self.action(obs(hp=6,silk=3))
        self.action(hang(1,silk=2))
        self.action(hang(2,silk=1))
        self.action(gun(silk=0))

    def test_ring_has_two_ends(self):
        for old,new in (("Ring Grabbing","Idle"),("Grab Idle","Idle"),
                        (live.RING,"Bay Pirate Hookshot Ring"),("627.59,12.47 H","638,15 H")):
            s=hang(1)
            s["fsms"]=s["fsms"].replace(old,new)
            self.stop(s)
        s=hang(1)
        s["fsms"]+="\n674,10 "+live.RING+"|Control|Grab Idle"
        self.stop(s)
        s=obs()
        s["fsms"]=s["fsms"].replace("627.3,12.5","629,12.5")
        self.stop(s)
        self.stop(obs(673.97,10.06,flags="F"))
        self.stop(obs(687.8,13.55,flags="F",locked=True,ring="Grab Idle",mode="Ring Grabbing"))
        self.stop(hang(1,right=False))
        s=hang(1)
        s["state"]["velocity"]="3,0"
        self.stop(s)

    def test_mount_and_wall_are_not_falls(self):
        for s in (obs(702.11,7.94,flags="F",locked=True,gun="Ready"),
                  obs(702.11,7.94,flags="",locked=True), obs(702.11,7.94,flags="",gun="Ready"),
                  obs(702.11,8.29,flags="",locked=True,gun="Ready"),
                  obs(733.95,29.49,flags="F"),obs(733.95,27.9,flags="WCF"),
                  obs(733.95,29.49,flags="WCF",right=False)):
            self.stop(s)
        s=gun()
        s["fsms"]+="\n702.11,6.75 "+live.GUN+"|cannon_control|Idle"
        self.stop(s)
        s=wall()
        s["room"]["enabledStates"].remove("wallClinging")
        self.stop(s)
        s=wall()
        s["state"]["velocity"]="0,-12"
        self.stop(s)
        s=wall()
        del s["map"]["rows"][3]
        self.stop(s)
        self.action(obs(733.95,29.49,flags="WCF"))

    def test_motion_between_read_and_key_edge(self):
        for s,x,y in ((hang(1),627.06,12.52),(hang(2),673.67,10.10),
                      (obs(733.95,29.49,flags="WCF"),733.95,28.58)):
            line=self.action(s)
            check=line.split("check=")[1].split()[0]
            left,right,bottom,top,hp,grounded=map(float,check.split(","))
            self.assertTrue(left<=x<=right and bottom<=y<=top,check)
            self.assertLessEqual(right-left,1.51)
            self.assertLessEqual(top-bottom,1.25)
            self.assertEqual((hp,grounded),(8,0))

    def test_reject_incoherent_batch(self):
        s=hang(2)
        s["room"]["state"]=s["room"]["state"].replace("674.49,10.03","687,5")
        self.stop(s)
        s=hang(1)
        s["fsms"]+="\n627.59,12.47 "+live.RING+"|Control|Idle"
        self.stop(s)
        s=hang(1)
        s["map"]["rows"]=s["map"]["rows"][:1]
        self.stop(s)
        s=wall()
        s["room"]["enabledStates"].append("onGround")
        self.stop(s)
        s=seat()
        s["progress"]["respawnType"]=True
        self.stop(s)

    def test_map_foes_and_projectiles(self):
        s=hang(1)
        s["map"]["rows"].append(box(654,17,659,24,"Spike","Hazard",True))
        self.stop(s)
        s=hang(1)
        s["room"]["foes"]=[dict(xy="672,10",name="Fly",hp=20,live=True)]
        self.stop(s,reason="远端")
        s=obs()
        s["near"]["samples"]=[dict(name="Cannonball",layer="Projectiles",risk=1,xy="623,23",vel="0,-15")]
        self.stop(s)
        s=obs()
        del s["map"]["rows"][1]
        self.stop(s)
        s=gun()
        s["map"]["rows"].append(box(729,18,731,29,"Unexpected obstacle"))
        self.stop(s)

    def test_ranged_recheck_and_limit(self):
        def enemy(n,shots):
            s=obs(766.48,29.73,frame=n)
            s["room"]["weave"]=f"star=Weave knots=0/3 shots={shots}"
            s["room"]["foes"]=[dict(name="Bay Pirate Cannon",xy="778,34",hp=60,live=True)]
            return s
        m={}
        self.assertIn("*j",self.action(enemy(1,30),m))
        self.stop(enemy(2,30),m,"射出")
        self.action(enemy(3,33),m)
        self.action(enemy(4,35),m)
        self.stop(enemy(5,36),m,"重试")
        m={}
        self.action(enemy(1,30),m)
        clear=enemy(2,33)
        clear["room"]["foes"]=[]
        self.assertIn("*r",self.action(clear,m))
        s=enemy(1,4)
        s["room"]["weave"]="star=None shots=4"
        self.stop(s)
        s=enemy(1,5)
        s["room"]["foes"][0]["xy"]="765,30"
        self.stop(s)

    def test_hatch_checks_position_facing_lid_and_gate(self):
        self.assertIn("~895.61",self.action(obs(895.07,36.25)))
        self.assertIn("80:r",self.action(obs(898.06,36.25,right=False)))
        self.assertTrue(self.action(obs(895.90,36.25)).endswith(live.HATCH))
        for key,value in (("gate","top2"),("name","bot1"),("to","Bay_Ship_02"),
                          ("closed",True),("xy","898.23,36.21")):
            s=obs(895.60,36.25)
            s["room"]["gates"][0][key]=value
            self.stop(s)
        s=obs(895.6,36.25)
        s["map"]["rows"].pop()
        self.stop(s)
        s["map"]["rows"].pop()
        self.assertNotIn("90:a",self.action(s))
        s["map"]["rows"].append(box(897,33,899,35.25,"Solid"))
        self.stop(s)

    def test_low_health_only_inside_known_clear_cabin(self):
        s=obs(348.87,125.11,cabin=True,hp=1)
        self.action(s)
        s["room"]["foes"]=[dict(name="Bay Pirate",xy="361,120",hp=50,live=True)]
        self.stop(s)
        s=obs(348.87,125.11,cabin=True,hp=1)
        s["map"]["rows"].append(box(351.8,119,354,125,"Wall"))
        self.stop(s)
        s=obs(366.69,120.63,cabin=True,hp=1)
        self.stop(s)
        s["near"]["prompt"]=True
        self.action(s)
        s["room"]["gates"][0]["gate"]="bot1"
        self.stop(s)

    def test_bench_requires_complete_confirmation(self):
        for key,v in (("atBench",False),("respawnMarkerName","Death Respawn Marker Entry"),
                      ("respawnScene",live.FLEET),("respawnType",0)):
            s=seat()
            s["progress"][key]=v
            self.stop(s)
        s=seat()
        s["fsms"]=s["fsms"].replace("Resting","Idle")
        self.stop(s)
        s=seat()
        s["state"]["velocity"]="0,4"
        self.stop(s)
        self.stop(obs(366.85,120.98,flags="F",locked=True,cabin=True,rested=True,hp=1))
        self.stop(obs(366.85,120.98,cabin=True,rested=True,hp=10))
        s=seat()
        s["fsms"]=""
        self.assertEqual(live.plan(s,{}),"DONE")


if __name__=="__main__":
    unittest.main()
