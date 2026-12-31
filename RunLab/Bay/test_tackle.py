"""Synthetic observations only. No SilkPad client, session, UI or game imports."""
from copy import deepcopy
import json
import unittest

if __package__:
    from . import tackle
else:
    import tackle


ROOM = "Bay_Submersible"
OLD_FOCUS = "_UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"
ROD = tackle.ROD


def sample(i=1, page="seated", *, attached=False, lure=0, slot=None, **view):
    # The seated position, lock air>, F and stale selection follow an archived
    # bench example. Open-menu names and labelled slots below are solely fixtures.
    standing = page=="standing"
    xy = "23.94,8.43" if standing else "23.94,8.73"
    pose = "ok g>" if standing else "lock air>"
    state = f"{ROOM} PLAYING {xy} hp10/10 silk8 geo0 Hunter_v3 {pose} {OLD_FOCUS}"
    task = f"p{i:04x}"
    q = dict(id=task,frame=30*i,scene=ROOM,state=state,xy=xy,current="",key="",remaining=0,
             velocity="0.00,0.00",flags="G" if standing else "F",connected=True,autoPaused=False)
    p = dict(respawnScene=ROOM,respawnMarkerName="RestBench",LinecasterToolState=lure,
             HasLocketLure=True,hasLavaLure=True)
    rows = [dict(name=ROD,owned=True,equipped=attached,type="attack"),
            dict(name="First",owned=True,equipped=True,type="attack"),
            dict(name="Passive",owned=True,equipped=True,type="defense"),
            dict(name="Unused",owned=True,equipped=False,type="attack")]
    inv = "Closed"
    if page in ("tools","bait"):
        inv = "Synthetic inventory page"
        view.setdefault("stable",True)
        view.setdefault("red",{"left":"First","right":ROD if attached else None})
        view.setdefault("complete_red",True)
        if page=="bait":
            view.setdefault("slot","right")
    return dict(state=q,receipt_id=task,view=dict(id=task,page=page,**view),progress=p,
                bag=dict(CurrentCrestID="Hunter_v3",tools=rows),waters=dict(scene=ROOM,slot=slot,lure=-1),
                room=dict(scene=ROOM,state=state),near=dict(scene=ROOM,status=state,here=xy),
                fsms="-4.05,7.37 _GameCameras/HudCamera/In-game/Inventory|Inventory Control|"+inv)


def read(s,m):
    original=deepcopy(s)
    r=tackle.review(s,m)
    assert s==original
    assert not ({"command","actions","keys","key"} & r.keys())
    assert json.loads(json.dumps(m,allow_nan=False))==m
    return r["stage"]


class TackleTests(unittest.TestCase):
    def test_sole_observation_is_read_only_and_status_is_last(self):
        self.assertEqual(tackle.OBSERVE.split()[-2:],["snap","status"])
        for word in tackle.OBSERVE.split():
            self.assertTrue(word in {"room","near","scan","bag","waters","snap","status"} or word.startswith("read="))

    def test_bench_is_not_inferred_from_falling_or_continue(self):
        self.assertEqual(read(sample(),{}),"OPEN_TOOLS")
        s=sample();s["view"]["page"]="standing"
        self.assertEqual(read(s,{}),"STOP")
        s=sample();s["progress"]["respawnScene"]="Other"
        self.assertEqual(read(s,{}),"STOP")
        s=sample();s["progress"]["atBench"]=False
        self.assertEqual(read(s,{}),"STOP")

    def test_minimal_already_equipped_no_menu(self):
        for slot in tackle.SLOTS:
            for lure in range(3):
                s=sample(page="standing",attached=True,slot=slot,lure=lure)
                self.assertEqual(read(s,{"lure":lure}),"READY")
        self.assertEqual(read(sample(attached=True),{}),"STAND")

    def test_standing_first_then_seated_then_equip_bait_and_verify(self):
        m={"lure":2}
        series = [
            ("NEED_BENCH",sample(1,"standing",slot="none")),
            ("OPEN_TOOLS",sample(2)),
            ("INSPECT_SLOT",sample(3,"tools")),
            ("CHECK_EQUIP",sample(4,"tools",intent="equip",tool=ROD,slot=None)),
            ("INSPECT_BAIT",sample(5,"tools",attached=True)),
            ("CHECK_BAIT",sample(6,"bait",attached=True,tool=ROD,focus_lure=2,intent="bait")),
            ("LEAVE_TOOLS",sample(7,"tools",attached=True,lure=2)),
            ("STAND",sample(8,"seated",attached=True,lure=2)),
            ("REFRESH",sample(9,"standing",attached=True,lure=2)),
            ("READY",sample(10,"standing",attached=True,lure=2,slot="uf")),
        ]
        series[3][1]["view"]["slot"]="right"
        for expected,s in series:
            with self.subTest(expected=expected):
                self.assertEqual(read(s,m),expected)
                m=json.loads(json.dumps(m))

    def test_slot_may_not_be_an_occupied_slot(self):
        for selected in ("left","not-shown",None):
            m={};read(sample(),m)
            s=sample(2,"tools",tool=ROD,intent="equip")
            s["view"]["slot"]=selected
            self.assertEqual(read(s,m),"INSPECT_SLOT")
        m={};read(sample(),m)
        self.assertEqual(read(sample(2,"tools",red={"left":"First"}),m),"STOP")

    def test_unknown_red_layout_ambiguous_cannot_confirm(self):
        for red,complete in (({},True),({"left":None},False),({"left":"unknown"},True),
                             ({"left":"First","right":"First"},True),({"right":ROD},True)):
            m={};read(sample(),m)
            self.assertEqual(read(sample(2,"tools",red=red,complete_red=complete),m),"STOP")

    def test_no_repeated_confirmation(self):
        m={};s=sample();read(s,m)
        self.assertEqual(read(sample(2),m),"STOP")
        m={};read(sample(),m)
        s=sample(2,"tools",tool=ROD,intent="equip");s["view"]["slot"]="right"
        self.assertEqual(read(s,m),"CHECK_EQUIP")
        self.assertEqual(read(sample(3,"tools"),m),"STOP")
        m={"lure":1};read(sample(attached=True),m)
        self.assertEqual(read(sample(2,"bait",tool=ROD,attached=True,intent="bait",focus_lure=1),m),"CHECK_BAIT")
        self.assertEqual(read(sample(3,"bait",tool=ROD,attached=True,intent="bait",focus_lure=1),m),"STOP")

    def test_only_requested_bait_can_be_considered(self):
        for focus in (None,0,1,True,"2"):
            m={"lure":2};read(sample(attached=True),m)
            self.assertEqual(read(sample(2,"bait",attached=True,tool=ROD,intent="bait",focus_lure=focus),m),"INSPECT_BAIT")
        m={"lure":2};read(sample(attached=True),m)
        self.assertEqual(read(sample(2,"bait",attached=True,tool="First",intent="bait",focus_lure=2),m),"INSPECT_BAIT")

    def test_owned_lure_and_query_filter_do_not_prove_active_lure(self):
        s=sample(page="standing",attached=True,slot="f")
        s["waters"]["lure"]=2
        self.assertEqual(read(s,{"lure":2}),"NEED_BENCH")
        for k in ("LinecasterToolState","HasLocketLure"):
            s=sample(page="standing",attached=True,slot="f",lure=2);s["progress"].pop(k)
            self.assertEqual(read(s,{"lure":2}),"STOP")
        s=sample(page="standing",attached=True,slot="f",lure=1);s["progress"]["hasLavaLure"]=False
        self.assertEqual(read(s,{"lure":1}),"STOP")

    def test_same_binding_and_residual_slot_cache(self):
        m={"lure":1}
        self.assertEqual(read(sample(1,"standing",attached=True,slot="f"),m),"NEED_BENCH")
        self.assertEqual(read(sample(2,"standing",attached=True,slot="df"),m),"STOP")
        m={};self.assertEqual(read(sample(1,"standing",attached=True),m),"REFRESH")
        self.assertEqual(read(sample(2,"standing",attached=True),m),"STOP")
        self.assertEqual(read(sample(page="standing",attached=True,slot="none"),{}),"STOP")
        self.assertEqual(read(sample(page="standing",slot="f"),{}),"STOP")

    def test_other_tools_crest_and_rearrangement(self):
        for change in ("unequip","unexpected","missing","crest","layout","reordered","used"):
            m={"lure":1};read(sample(attached=True),m)
            read(sample(2,"tools",attached=True),m)
            s=sample(3,"tools",attached=True)
            rows=s["bag"]["tools"]
            if change=="unequip":rows[2]["equipped"]=False
            if change=="unexpected":rows[3]["equipped"]=True
            if change=="missing":rows.pop()
            if change=="crest":s["bag"]["CurrentCrestID"]="Different"
            if change=="layout":s["view"]["red"]={"left":ROD,"right":"First"}
            if change=="reordered":rows.reverse()
            if change=="used":rows[1]["uses"]=3
            with self.subTest(change=change):
                self.assertEqual(read(s,m),"INSPECT_BAIT" if change in ("reordered","used") else "STOP")

    def test_incomplete_inventory_or_unowned_rod(self):
        for change in ("missing","owned","duplicate","type"):
            s=sample();rows=s["bag"]["tools"]
            if change=="missing":rows.pop(0)
            if change=="owned":rows[0]["owned"]=False
            if change=="duplicate":rows.append(deepcopy(rows[0]))
            if change=="type":rows[0]["equipped"]=1
            self.assertEqual(read(s,{}),"STOP")

    def test_manual_pause_settings_and_nonidle(self):
        for token in ("PAUSED/pause","OptionsScreen","Remap","SaveProfileScreen","QuitToMenu","SettingsMenu","ClearSaveButton"):
            s=sample();q=s["state"];q["state"]=q["state"].replace("PLAYING",token)
            s["room"]["state"]=s["near"]["status"]=q["state"]
            self.assertEqual(read(s,{}),"STOP")
        for key,value in (("key","p"),("remaining",1),("autoPaused",True),("connected",False),("current","65:u"),("velocity","0,1")):
            s=sample();s["state"][key]=value
            self.assertEqual(read(s,{}),"STOP")

    def test_mixed_batch_wrong_image_or_unknown_page(self):
        for k in ("view","room","near","waters"):
            s=sample();s[k]["id" if k=="view" else "scene"]="other"
            self.assertEqual(read(s,{}),"STOP")
        s=sample();s["receipt_id"]="different"
        self.assertEqual(read(s,{}),"STOP")
        s=sample();s["view"]["page"]="unknown"
        self.assertEqual(read(s,{}),"STOP")
        s=sample();s["fsms"]=""
        self.assertEqual(read(s,{}),"STOP")
        s=sample();s["fsms"]+="\n"+s["fsms"]
        self.assertEqual(read(s,{}),"STOP")
        s=sample();s["fsms"]=s["fsms"].replace("Closed","Unknown")
        self.assertEqual(read(s,{}),"STOP")

    def test_sticky_stop_no_prompt_without_baseline(self):
        m={};self.assertEqual(read(sample(1,"tools"),m),"STOP")
        self.assertEqual(read(sample(2,"standing",attached=True,slot="uf"),m),"STOP")
        m={};read(sample(1),m);self.assertEqual(read(sample(1),m),"STOP")

    def test_transitions_and_unexpected_menu_cannot_be_confirmed(self):
        m={};read(sample(1,"standing"),m)
        self.assertEqual(read(sample(2,"tools"),m),"STOP")
        for key in ("opening","closing","transition","unstable"):
            m={};read(sample(),m)
            s=sample(2,"tools",stable=key!="unstable")
            s["fsms"]=s["fsms"].replace("Synthetic inventory page",key)
            self.assertEqual(read(s,m),"STOP")
        m={"lure":2};read(sample(attached=True),m)
        s=sample(2,"bait",attached=True,tool=ROD,focus_lure=2,intent="bait")
        s["view"]["slot"]="left"
        self.assertEqual(read(s,m),"INSPECT_BAIT")


if __name__ == "__main__":
    unittest.main()
