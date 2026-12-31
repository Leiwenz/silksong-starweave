"""Native movement and local inventory checks with synthetic sensor data only."""
import unittest
from unittest.mock import patch
import bubble_flight as flight
import deck_fish as deck
import shore_fish as bank
import steam_escape as jets
import vent_pulse as vents
from Auto.guard import StopInput
from Auto.runner import validate


class EngineTests(unittest.TestCase):
    def test_pair_has_to_agree_with_both_damage_boxes(self):
        firing = ("157.69,82.39 Base/steam_vent_single (1)|Control|Attack\n"
                  "160.60,82.39 Base/steam_vent_single (2)|Control|Attack")
        boxes = "\n".join("Attack* 0,0 1,1 Base/steam_vent_single (%d)/Damager"%n for n in (1,2))
        cleared = firing.replace("Attack","Re-Idle")
        self.assertEqual(jets.phase(firing,boxes), "firing")
        self.assertEqual(jets.phase(cleared,""), "cleared")
        for states,shapes in ((cleared,boxes),(firing,""),(firing.replace("Attack","Re-Idle",1),""),
                              (firing,boxes.splitlines()[0]),(cleared+"\n"+cleared,"")):
            self.assertEqual(jets.phase(states,shapes),"unknown")

    def test_single_vent(self):
        tag = "142.55,82.39 Base/steam_vent_single|Control|"
        box = "Attack* 0,0 1,1 Base/steam_vent_single/Damager"
        self.assertEqual(jets.single_phase(tag+"Attack",box),"firing")
        self.assertEqual(jets.single_phase(tag+"Re-Idle",""),"cleared")
        self.assertEqual(jets.single_phase(tag+"Attack",""),"unknown")
        self.assertEqual(jets.single_phase(tag+"Re-Idle",box),"unknown")

    def test_furnace_group_and_bounds(self):
        row = "Attack* 121,10 124,14 Base/flame vent sequence mid/galleon_flame_vent (3)/hero_damager"
        self.assertEqual(vents.active(row,"mid",120,125),{121})
        self.assertFalse(vents.active(row,"mid",124,125))
        self.assertFalse(vents.active(row,"bot R",120,125))
        self.assertFalse(vents.active(row.replace("Attack*","Terrain"),"mid",120,125))

    def test_segments_are_finite(self):
        for cmd in jets.DASH.values():
            validate(cmd,jets.ROOM)
        for spec in vents.PASSES.values():
            validate(spec[-1],vents.ROOM)

    def test_furnace_requires_position_control_and_health(self):
        snap=dict(scene=vents.ROOM,autoPaused=False,id="r",flags="G",velocity="0.00,0.00",
                  connected=True,xy="144.10,51.57",
                  state=vents.ROOM+" PLAYING 144.10,51.57 hp8/10 silk8 geo0 Hunter_v3 ok g>")
        vents.check(snap,"r",144.10,51.57)
        for change in (dict(autoPaused=True),dict(flags="F"),dict(id="other"),dict(xy="144,60"),
                       dict(state=snap["state"].replace("hp8","hp4"))):
            with self.assertRaises(RuntimeError):
                vents.check(dict(snap,**change),"r",144.10,51.57)


class BubbleTests(unittest.TestCase):
    def test_launch_whitelist(self):
        for room, (x,_,line) in flight.ROUTES.items():
            label = "cave"+room[-2:]+"-flight-live"
            column = 124 if room.endswith("02") else 32
            self.assertEqual(flight.preflight(label,line,column,30.,4.8,room,x),line)
            for bad,cmd,t in (("../"+label,line,1.5),(label,line+" 55:z",1.5),
                              (label,line,float("nan")),(label,line,1200)):
                with self.assertRaises(ValueError):
                    flight.preflight(bad,cmd,column,30,t,room,x)


class DeckTests(unittest.TestCase):
    def setUp(self):
        self.room = "Bay_Mansion"
        self.s = dict(state=dict(state="Bay_Mansion PLAYING 301,10 hp10/10 silk17 geo9 Hunter_v3 ok g<",
                                 scene=self.room,xy="301,10",flags="G",autoPaused=False),
                      room={"movement":"native"},near={"samples":[]},
                      waters={"slot":"uf","pools":[{"Group":"Bay Mansion","Abundance":30}]},
                      progress={"LinecasterToolState":0,"HeroCorpseMoneyPool":0},
                      shapes="Hero Detector* 300,8 303,11 Reelbug Pickup/Hero Detector",
                      fsms="303,6 Ocean Parent/submersible_outer|Control|Fish Pickup Check\n"
                           "301.3,9.0 Reelbug Enemy(Clone)|Control|Struggle Land")

    def test_gain(self):
        old = {1:(0,False),2:(1,True)}
        self.assertEqual(deck.gain(old,dict(old)),None)
        self.assertEqual(deck.gain(old,{1:(0,False),2:(2,True)}),2)
        for bad in ({1:(0,True),2:(1,True)},{1:(0,False)},{1:(2,False),2:(1,True)},
                    {1:(1,False),2:(2,True)}):
            with self.assertRaises(StopInput):
                deck.gain(old,bad)

    def test_approach(self):
        self.assertEqual(deck.approach(self.s,self.room),"78:u 1719:-")
        self.assertEqual(deck.approach(dict(self.s,shapes=""),self.room),"112:-")
        fsm=self.s["fsms"].replace("301.3","305.3")
        self.assertIn("~305.30",deck.approach(dict(self.s,fsms=fsm),self.room))
        with self.assertRaises(StopInput):
            deck.approach(dict(self.s,fsms=fsm+"\n"+fsm),self.room)
        with self.assertRaises(StopInput):
            deck.approach(dict(self.s,fsms=fsm.replace("305.3","315.3")),self.room)

    def test_deck_rejects_unstable_state(self):
        for change in (dict(xy="310.6,10"),dict(autoPaused=True),dict(flags="F"),
                       dict(scene="Elsewhere"),dict(state=self.s["state"]["state"].replace("hp10","hp1"))):
            with self.assertRaises(StopInput):
                deck.ready(dict(self.s,state=dict(self.s["state"],**change)),self.room)
        with self.assertRaises(StopInput):
            deck.ready(dict(self.s,near={"samples":[{"risk":True,"layer":8}]}),self.room)

    def test_limit_does_not_open_session(self):
        with patch.object(deck.rt,"session_epoch",side_effect=AssertionError("live session")):
            for limit in (0,False,13):
                with self.assertRaises(ValueError):
                    deck.fish(self.room,limit,90)


class BankTests(unittest.TestCase):
    def setUp(self):
        self.s=dict(
            state=dict(scene="Bay_04",flags="G",xy="30.8,8.60",autoPaused=False,
                       state="Bay_04 PLAYING 30.8,8.60 hp10/10 silk9 geo1 Hunter_v3 ok g<"),
            room=dict(movement="native"),progress=dict(HeroCorpseMoneyPool=0,LinecasterToolState=0),
            fish={"fish":[dict(name=n,bag=0,given=False) for n in bank.DEX]},
            near=dict(prompt=True,samples=[]),waters=dict(slot="uf",pools=[
                dict(Group="Swamp Bilewater Low",Left=88,Right=107,Abundance=1),
                dict(Group="Swamp Bilewater Low",Left=14,Right=33,Abundance=5)]),
            shapes="Hero Detector* 30,7 32,9 Reelbug Enemy(Clone)/Reelbug Pickup/Hero Detector",
            fsms="113.58,11.51 Reelbug Enemy(Clone)|Control|Junk G")

    def test_kelp_and_western_pool_filters(self):
        self.assertEqual(bank.inspect(self.s,"west")[-1]["Abundance"],5)
        for bad in ("kelp","swamp"):
            with self.assertRaises(StopInput):
                bank.inspect(self.s,bad)

    def test_discarded_trash_not_a_second_fish(self):
        self.assertIsNone(bank.recover(self.s,"west"))
        self.s["fsms"]+="\n31.01,7.21 Reelbug Enemy(Clone)|Control|Struggle Land"
        self.s["shapes"]+="\nHero Detector* 29,6 32,11 Bellway Toll Machine/Music Control Bellway/Start Region"
        self.assertEqual(bank.recover(self.s,"west"),"78:u 1719:-")
        self.s["shapes"]+="\nHero Detector* 29,6 32,11 RestBench"
        with self.assertRaises(StopInput):
            bank.recover(self.s,"west")

    def test_catch_off_edge(self):
        self.s["fsms"]+="\n26.95,7.21 Reelbug Enemy(Clone)|Control|Flop Land"
        with self.assertRaises(StopInput):
            bank.recover(self.s,"west")


if __name__=="__main__":
    unittest.main()
