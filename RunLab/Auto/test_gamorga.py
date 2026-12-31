"""Offline observations only. Does not import the controller, runner or a game client."""

import copy
import json
import re
import unittest

if __package__:
    from . import gamorga as g
else:
    import gamorga as g


def sample(scene=g.ISLAND, x=203.59, y=7.56, *, hp=10, silk=21, flags="G",
           locked=False, paused=False, wheels="", key=False, bench=False,
           prompt=True, head=None, defeated=False, unlocked=False, sailed=False):
    xy = f"{x},{y}"
    control = "lock" if locked or paused else "ok"
    mode = "PAUSED/pause" if paused else "PLAYING"
    pose = "g>" if "G" in flags else "air<"
    path = " _UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"
    raw = f"{scene} {mode} {xy} hp{hp}/10 silk{silk} geo0 Hunter_v3 {control} {pose}" + path
    player = dict(mode="Off", hasDash=True, hasDoubleJump=True, hasBrolly=True,
                  hasWalljump=True, hasHarpoonDash=True, respawnScene=g.BASE if bench else "")
    foes = [] if head is None else [dict(name="Head", xy=f"{head[0]},{head[1]}", hp=head[2], live=True)]
    positions = {"1":"352.68,68.23", "2":"495.24,18.57", "3":"260.31,88.57"}
    machines = {"1":1, "2":3, "3":2}
    lines = [f"{positions[n]} door_control/door_machine_{machines[n]}/cog_lever_{n}|Control|" +
             ("Open Mechanism" if n in wheels else "Idle") for n in positions]
    return dict(state=dict(scene=scene, state=raw, autoPaused=paused, xy=xy, flags=flags, connected=True),
                room=dict(scene=scene, player=player, foes=foes, state=raw),
                near=dict(scene=scene, here=xy, samples=[], prompt=prompt, active=[]),
                fsms="\n".join(lines), shapes="", map=dict(room=scene, rows=[]),
                bag=dict(items=[dict(name=g.KEY if key else "Simple Key", n=1)]),
                journal=dict(all=2, complete=2 if defeated else 1,
                             entries=[] if defeated else [dict(name="Blueblood Whale", have=0, want=1)]),
                progress=dict(BaySubmersibleDidFirstTravel=sailed, UnlockedBaySubmersible=unlocked,
                              blueWhale_encountered=defeated or head is not None,
                              hasSuperJump=True, respawnScene=player["respawnScene"]), last="")


class Gamorga(unittest.TestCase):
    def setUp(self):
        self.mem = {}

    def segment(self, s, contains=None):
        original = copy.deepcopy(s)
        action = g.plan(s, self.mem)
        self.assertEqual(s, original)
        self.assertFalse(action.startswith(("DONE", "STOP")), (action, self.mem))
        self.mem = json.loads(json.dumps(self.mem))
        if contains:
            self.assertIn(contains, action, self.mem)
        total = 0
        for token in action.split():
            if token.startswith("check="):
                parts = list(map(float, token[6:].split(",")))
                self.assertEqual(len(parts),6)
                self.assertLess(parts[0],parts[1])
                self.assertLess(parts[2],parts[3])
                self.assertGreaterEqual(parts[4],3)
                self.assertIn(parts[5],(0,1))
                continue
            self.assertRegex(token, r"^[1-9]\d*:(?:-|[lrudjacbsz]+|[*][lrudja]*|[%~][\d.]+)(?::(?:x[<>][\d.]+|y[<>][\d.]+|in=Bay_\w+|control|wall|scene|land))?$")
            ms = int(token.split(":")[0])
            self.assertLessEqual(ms, 45000)
            total += ms
        self.assertTrue(0 < total <= 60000)
        return action

    def stop(self, s):
        self.assertTrue(g.plan(s,self.mem).startswith("STOP "))

    def test_route_from_landing_to_sailing(self):
        # The positions are observations, never inferred outcomes of a button string.
        def island(x,y,wheels="",**kwargs):
            return self.segment(sample(x=x,y=y,wheels=wheels,**kwargs))
        island(203.59,7.56)
        island(284.74,10.57)
        self.assertIn("%42.72",island(323.41,10.57))
        self.assertIn("%71.37",island(335.28,41.57))
        self.assertIn("1830:*",island(348.59,67.64))
        island(348.59,67.64,"1")
        self.assertIn("%83.54",island(328.75,66.57,"1"))
        island(310.42,87.65,"1")
        island(265.27,87.91,"1")
        self.assertIn("1830:*",island(264.05,87.91,"1"))
        island(260.56,87.91,"13",hp=4,silk=6)
        island(299.84,87.65,"13",hp=4,silk=5)
        island(323.52,66.57,"13",hp=4,silk=5)
        island(322.06,10.57,"13",hp=4,silk=5)
        island(260.09,13.57,"13",hp=4,silk=5)
        island(201.56,6.73,"13",hp=4,silk=5)
        island(203.63,7.2,"13",flags="",locked=True)
        island(207.35,7.57,"13")
        island(281.73,10.57,"13")
        island(323.41,10.57,"13")
        island(335.28,41.57,"13")
        island(351.46,67.64,"13")
        island(363.31,79.57,"13")
        self.assertIn("10200:rj:x>482.2",island(391.51,85.56,"13"))
        island(486.13,18.08,"13")
        island(490.87,18.08,"13")
        island(490.87,18.08,"123")
        island(392.27,5.33,"123",flags="S",locked=True,paused=True)
        island(323.52,10.57,"123")
        island(335.28,41.57,"123")
        island(322.04,66.57,"123")
        self.assertIn("290:r:wall",island(310.24,87.65,"123"))
        island(327.74,102.36,"123",flags="WCF",paused=True)
        island(327.74,106.36,"123",flags="WCF",paused=True)
        island(335.63,126.66,"123")
        island(323.06,132.05,"123")
        island(323.06,132.05,"123",locked=True)
        island(324.16,132.05,"123")
        self.segment(sample(g.LAB,13.64,13.05))
        self.segment(sample(g.LAB,30.66,7.57),"65:u")
        self.segment(sample(g.LAB,30.66,7.57,key=True),"382:rj")
        self.segment(sample(g.LAB,26.24,18.95,key=True),"in=Bay_Island")
        island(323.01,132.05,key=True)
        island(203.54,7.54,key=True)
        island(284.74,10.57,key=True)
        island(325.78,10.57,key=True)
        island(325.78,10.57,key=True,locked=True)
        island(325.78,10.57,key=True,locked=True)
        self.assertIn("in=Bay_Island_Basement",island(325.78,10.57))
        for x,y in ((305,257.58),(306,242.57),(305.53,200.6),(265.94,148.57),(287.91,120.57),(336.86,127.88)):
            self.segment(sample(g.BASE,x,y))
        self.segment(sample(g.BASE,336.86,127.88,bench=True,locked=True,flags=""))
        self.segment(sample(g.BASE,333.3,127.9,bench=True))
        self.segment(sample(g.BASE,310.14,99.56,bench=True),"65:u")
        self.segment(sample(g.BASE,309.7,99.56,bench=True,locked=True),"65:z")
        self.segment(sample(g.BASE,309.5,73.38,flags="F",locked=True),"y<15")
        self.segment(sample(g.BASE,309,5.58,flags="S",locked=True,head=(316,14,950)),"*")
        self.segment(sample(g.BASE,334,7,flags="F",hp=5,head=(316,-6,672)),":b")
        self.segment(sample(g.BASE,325,13,flags="F",hp=8,head=(317,16,370)),"*")
        self.segment(sample(g.BASE,310,6.6,flags="F",defeated=True),"x<268.4")
        self.segment(sample(g.BASE,274.34,5.58,flags="S",locked=True,defeated=True),"lc:scene")
        self.segment(sample(g.ESCAPE,296,11.58))
        self.segment(sample(g.ESCAPE,191.36,14.05,flags="F",paused=True))
        self.segment(sample(g.ESCAPE,177.40,22.57),"%39.82")
        self.segment(sample(g.ESCAPE,165,62.57),"466:ls")
        self.segment(sample(g.ESCAPE,150.35,22.57))
        self.segment(sample(g.ESCAPE,97.44,5.58,flags="S",locked=True))
        self.segment(sample(g.ESCAPE,53.99,10.04),"71:la")
        self.segment(sample(g.ESCAPE,55.11,10.04,unlocked=True),"39.85")
        self.segment(sample(g.ESCAPE,40.47,10.76,unlocked=True),"in=Bay_Submersible")
        self.segment(sample(g.SUB,22,8.43,unlocked=True,hp=7),"23.95")
        self.segment(sample(g.SUB,23.94,8.73,unlocked=True,locked=True,flags=""),"27.05")
        self.segment(sample(g.SUB,26.49,8.43,unlocked=True),"65:u")
        panel = sample(g.SUB,26.49,8.43,unlocked=True,locked=True)
        self.segment(panel,"65:z")
        self.assertNotIn(":z",self.segment(panel))
        self.assertEqual(g.plan(sample("Bay_Island_Test",248,10.28,unlocked=True,sailed=True),self.mem),"DONE")

    def test_sub_unlock_or_fsm_label_is_not_completion(self):
        s=sample(g.SUB,26.49,8.43,unlocked=True)
        s["fsms"]="Machine|Control|Travel"
        self.segment(s)
        for value in ("true",1,None):
            s["progress"]["BaySubmersibleDidFirstTravel"]=value
            self.stop(s)
        self.stop(sample(unlocked=False,sailed=True))
        self.assertEqual(g.plan({"progress":{"BaySubmersibleDidFirstTravel":True}},{}),"DONE")

    def test_reject_manual_views_and_stale_data(self):
        for scene in ("Menu_Title","Pre_Menu_Intro","Bay_01","Bay_Island_Clam",""):
            self.stop(sample(scene))
        for view in ("GameOptionsMenuScreen", "ClearSaveButton", "QuitToMenu", "SaveProfileScreen"):
            s=sample()
            s["state"]["state"]+=" /"+view
            self.stop(s)
        s=sample(paused=True)
        s["state"]["autoPaused"]=False
        self.stop(s)
        for key,value in (("connected",False),("current","400:r"),("remaining",1),("xy","nan,3")):
            s=sample()
            s["state"][key]=value
            self.stop(s)
        s=sample()
        s["room"]["scene"]=g.SUB
        self.stop(s)
        s=sample()
        s["near"]["here"]="235,99"
        self.stop(s)
        s=sample()
        s["room"]["player"]["mode"]="SteelSoul"
        self.stop(s)

    def test_key_requires_exact_bag_and_own_prompt(self):
        self.segment(sample(x=325.78,y=10.57),"%42.72")
        self.assertNotIn(":z",self.segment(sample(x=325.78,y=10.57,key=True,locked=True)))
        self.assertNotIn(":z",self.segment(sample(g.SUB,26.49,8.43,unlocked=True,locked=True)))
        self.assertNotIn(":u",self.segment(sample(g.LAB,30.66,7.57,prompt=False)))
        self.stop(sample(g.BASE,310.14,99.56,bench=False))

    def test_retry_floor_only_after_consumption(self):
        self.segment(sample(x=325.78,y=10.57,key=True),"65:u")
        self.segment(sample(x=325.78,y=10.57,key=True,locked=True),"65:z")
        self.segment(sample(x=325.78,y=10.57),"322.61")
        self.segment(sample(x=322.48,y=10.57),"~322.52")
        self.mem={}
        self.segment(sample(x=322.48,y=10.57),"%42.72")

    def test_input_confirmation_cannot_outlive_guard_or_room(self):
        self.segment(sample(g.SUB,26.49,8.43,unlocked=True),"65:u")
        s=sample(g.SUB,26.49,8.43,unlocked=True,locked=True)
        s["last"]="q1 route stopped Bay_Submersible PLAYING"
        self.assertNotIn(":z",self.segment(s))
        self.segment(sample(x=325.78,y=10.57,key=True),"65:u")
        s["last"]=""
        self.assertNotIn(":z",self.segment(s))

    def test_wheel_numbers_not_room_machine_numbers(self):
        self.assertEqual(g._open_wheels(sample(wheels="13")["fsms"]),{1,3})
        s=sample(x=323,y=132,wheels="13")
        self.stop(s)
        self.assertNotIn(":z",self.segment(sample(x=323,y=132,wheels="123",locked=True)))
        self.assertIn("~349.32",self.segment(sample(x=349,y=67.64,wheels="13")))

    def test_death_pause_and_retry_boundaries(self):
        for word in ("manual menu","input timeout","safety hp2","wrong room","error action"):
            s=sample()
            s["last"]="q7 "+word
            self.stop(s)
        self.stop(sample(hp=2))
        self.stop(sample(flags="H"))
        money=sample()
        money["progress"]["HeroCorpseMoneyPool"]=50
        self.stop(money)
        s=sample(x=349,y=67.64)
        s["last"]="q8 route stopped Bay_Island"
        self.segment(s)
        self.segment(s)
        self.stop(s)
        self.mem={}
        s["last"]=""
        for _ in range(3):
            self.segment(s)
        self.stop(s)

    def test_boss_submerged_missing_and_stalled(self):
        s=sample(g.BASE,325,6,flags="S",locked=True,head=(316,-6.1,672),silk=4)
        self.segment(s,"330:j")
        s["room"]["foes"]=[]
        s["progress"]["blueWhale_encountered"]=True
        self.assertEqual(self.segment(s),"520:-")
        s["journal"]={}
        self.assertEqual(self.segment(s),"520:-")
        s["journal"]=dict(all=258,complete=162,entries=[])
        self.assertEqual(self.segment(s),"520:-")
        s=sample(g.BASE,325,6,flags="S",locked=True,head=(316,14,672),silk=4)
        for _ in range(8):
            self.segment(s)
        self.stop(s)

    def test_laks_intro_never_treated_as_a_kill(self):
        s=sample(g.BASE,309.30,5.58,flags="S",locked=True)
        self.segment(s,"505:rj")
        self.segment(sample(g.BASE,332.89,5.58,flags="S",paused=True),"392:lj")
        s["progress"]["blueWhale_encountered"]=True
        self.segment(s,"505:rj")
        self.stop(s)
        s["journal"]=dict(all=3,complete=3,entries=[])
        self.segment(s,"268.4")

    def test_recover_water_no_title_or_low_health_rise(self):
        self.segment(sample(x=481,y=5,flags="S",locked=True),"371:lj")
        self.segment(sample(x=433,y=5,flags="S",locked=True),"295:lj")
        self.segment(sample(x=441,y=8.57),"394:lj")
        self.segment(sample(x=427.84,y=10.57),"295:lj")
        self.segment(sample(g.ESCAPE,217,5.5,flags="S",locked=True),"855:l")
        self.stop(sample(g.ESCAPE,177.4,22.57,hp=4,silk=5))
        self.stop(sample(g.ESCAPE,177.4,22.57,hp=1,silk=5))
        s=sample(g.ESCAPE,177.4,22.57)
        s["near"]["samples"]=[dict(xy="177.45,24.9",risk=2)]
        self.assertEqual(self.segment(s),"520:-")
        s=sample(x=391.5,y=85.56)
        s["room"]["player"]["hasBrolly"]=False
        self.stop(s)


if __name__ == "__main__":
    unittest.main()
