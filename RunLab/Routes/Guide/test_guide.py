"""仅模拟 Pad 格式。测试不遍历目录，不连接游戏，不消耗会话文件。"""
import contextlib
import copy
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import guide as g
from rules import BATTLES, BELL, FIELDS, SONGS, SKIPS

HERE = Path(__file__).resolve().parent


def sample():
    return json.loads((HERE / "example.json").read_text(encoding="utf8"))


def fake(n):
    """刚从标准入口来到第 n 步的模拟快照。当前房的目标尚未处理。"""
    scene = g.ROUTE[n]["scene"]
    where = g.entered_at(n) or [0, 0]
    doors = [dict(name=a["name"], gate=a["gate"], to=a["to"], door=a["door"],
                  xy=",".join(map(str, a["xy"])), closed=False) for a in g.ROOMS[scene]["gates"]]
    flags = dict(hasDash=n > 30, hasBrolly=n > 44, hasWalljump=n > 82, hasNeedolin=n > 86,
                 hasHarpoonDash=n > 143, hasDoubleJump=False)
    room = dict(scene=scene, timer=90*n, state=f"{scene} PLAYING {where[0]},{where[1]} hp5/5 silk3 geo150 Hunter ok g>",
                player=dict(**flags, mode="On", playTime=0), enabledStates=["onGround"], gates=doors, foes=[])
    prog = dict(**flags, nailUpgrades=int(n>89), hitCrowCourtSwitch=n>54, blackThreadWorld=False,
                bellShrineEnclave=n>121, **{v[0]: n > j for table in (BELL, SONGS, BATTLES)
                                              for j,v in table.items()})
    bag = dict(CurrentCrestID="Hunter", items=[dict(name="Common Spine", n=25)] if n in (43,44) else [],
               tools=[dict(name="Silk Spear", owned=n>15)], nailUpgrades=int(n>89))
    return dict(room=room, progress=prog, bag=bag)


class OfflineGuide(unittest.TestCase):
    def test_route_contract(self):
        self.assertEqual((g.COUNT, len(g.ROOMS)), (184, 131))
        self.assertEqual(len(BELL), 5)
        self.assertTrue(all(g.ROUTE[a]["scene"] == g.ROUTE[b]["scene"] for a,(b,_) in SKIPS.items()))
        self.assertEqual(sum(r["exit"] == "variable" for r in g.ROUTE[1:]), 2)
        for n in range(1, g.COUNT+1):
            r = g.route_info(n)
            self.assertEqual(r["step"], n, (n, r))
            self.assertTrue(g.render(r))
            if n != g.COUNT:
                self.assertEqual(r["nextRoom"], g.ROUTE[n+1]["scene"])
            if r["gate"]:
                self.assertIn("arrival", r["gate"])
                self.assertEqual(r["gate"]["to"], r["nextRoom"])
                self.assertEqual(r["gate"]["status"], "unknown")

    def test_full_pass(self):
        for n in range(1, 185):
            data = fake(n)
            for cursor in ({"step": n-1}, {"through": n-1}, {"step": n}):
                with self.subTest(n=n, cursor=cursor):
                    r = g.plan(**data, **cursor)
                    self.assertEqual(r["step"], n)
                    self.assertEqual(r["nextRoom"], g.ROUTE[n]["to"])
                    if r["gate"]:
                        self.assertEqual(r["gate"]["status"], "listed")
                        self.assertEqual(r["gate"]["name"], g.ROUTE[n]["exit"])
                    self.assertTrue(g.render(r))
                    json.dumps(r, ensure_ascii=False, allow_nan=False)

    def test_tutorial_layers_and_previous(self):
        for y, target in [(4.55,1),(32.55,3),(88.55,5)]:
            r=g.plan({"scene":"Tut_01","xy":[40,y]}, step=1)
            self.assertEqual(r["step"], target)
        self.assertEqual(g.plan({"scene":"Tut_01"}, previous="Tut_02")["step"], 3)
        self.assertEqual(g.plan({"scene":"Tut_01"}, entry="right1")["step"], 5)
        self.assertEqual(g.plan({"scene":"Tut_01"})["status"], "待定位")
        self.assertEqual(g.plan({"scene":"Cog_Dancers"})["candidates"], [124,155,158,162,179])

    def test_partial_snapshots_and_freshness(self):
        self.assertEqual(g.plan({"scene":"Bone_East_05"})["fields"], ["hasDash"])
        self.assertEqual(g.plan({"scene":"Bone_East_05","player":{"hasDash":False}}, {"hasDash":True})["status"], "重读")
        self.assertEqual(g.plan({"scene":"Bonetown", "state":"Other PLAYING 1,1"})["status"], "重读")
        self.assertEqual(g.plan({"scene":"Bonetown"}, {"nailUpgrades":1}, {"nailUpgrades":2})["status"], "重读")
        self.assertEqual(g.plan({"scene":"Bonetown"}, {"blackThreadWorld":True})["status"], "超出路线")

    def test_cursor_honours_same_room_shortcuts(self):
        for n,want,flag in [(13,17,"spear"),(26,32,"hasDash"),(50,59,"bellShrineGreymoor"),
                            (88,90,"sharpened"),(98,100,"bellShrineShellwood"),(120,122,"bellShrineEnclave"),
                            (155,162,"HasMelodyArchitect"),(173,177,"HasMelodyConductor")]:
            data=fake(n)
            if flag=="spear":
                data["bag"]["tools"][0]["owned"]=True
            elif flag=="sharpened":
                data["bag"]["nailUpgrades"]=data["progress"]["nailUpgrades"]=1
            else:
                data["progress"][flag]=True
                if flag in g.ROOM_FIELDS:
                    data["room"]["player"][flag]=True
            self.assertEqual(g.plan(**data,step=n)["step"],want,n)

    def test_required_capabilities(self):
        for n,flag in [(35,"hasDash"), (47,"hasBrolly"), (84,"hasWalljump"), (169,"hasHarpoonDash")]:
            data=fake(n)
            data["room"]["player"][flag]=data["progress"][flag]=False
            r=g.plan(**data, step=n)
            self.assertEqual(r["status"],"能力门")
            self.assertEqual(r["todo"][0]["field"],flag)
            self.assertEqual(r["todo"][0]["status"],"未完成")
            self.assertIsNone(r["focus"])

    def test_bell_gate(self):
        data=fake(106)
        data["progress"]["bellShrineWilds"]=False
        self.assertEqual(g.plan(**data,step=105)["todo"][0]["field"],"bellShrineWilds")
        data["progress"]["bellShrineWilds"]=True
        self.assertFalse(g.plan(**data)["todo"])
        data["progress"].pop("bellShrineShellwood")
        self.assertEqual(g.plan(**data)["fields"],["bellShrineShellwood"])
        data=fake(86)
        self.assertEqual([t["field"] for t in g.plan(**data)["todo"]],
                         ["spinnerDefeated","hasNeedolin","bellShrineBellhart"])

    def test_gate_conflicts_and_branch(self):
        for variant,status in [("closed","closed"),("mismatch","mismatch"),("absent","absent"),("repeat","ambiguous")]:
            data=fake(1)
            gates=data["room"]["gates"]
            gate=next(q for q in gates if q["name"]=="left3")
            if variant=="closed": gate["closed"]=True
            if variant=="mismatch": gate["to"]="Other"
            if variant=="absent": gates.remove(gate)
            if variant=="repeat": gates.append(copy.copy(gate))
            r=g.plan(**data)
            self.assertEqual(r["gate"]["status"],status)
            self.assertEqual(r["status"],"核门")
            self.assertNotIn("focus",r)
        data=fake(6)
        data["progress"]["defeatedMossMother"]=True
        data["room"]["gates"]=[v for v in data["room"]["gates"] if v["name"]=="door1"]
        self.assertEqual(g.plan(**data)["gate"]["name"],"door1")

    def test_changed_gate_xy(self):
        data=fake(1)
        x=next(v for v in data["room"]["gates"] if v["name"]=="left3")
        x["xy"]="8.50,18.00"
        r=g.plan(**data)
        self.assertEqual(r["gate"]["xy"],[8.5,18])
        self.assertNotIn("approach",r["gate"])

    def test_cloak_turns_and_inventory(self):
        data=fake(42)
        data["progress"]["CollectedCommonSpine"]=True
        self.assertIsNone(g.plan(**data)["spines"])
        data["bag"]["items"]=[{"name":"Common Spine","n":14}]
        self.assertEqual(g.plan(**data,confirmed={42})["status"],"采集")
        self.assertFalse(g.plan(**data,spines=25)["todo"])
        self.assertEqual(g.plan(**fake(43),step=42)["step"],43)
        self.assertEqual(g.plan(**fake(45),step=44)["step"],45)
        self.assertEqual(g.plan(**fake(40),step=39)["status"],"接单")
        self.assertFalse(g.plan(**fake(40),step=39,confirmed={40})["todo"])

    def test_three_melodies_and_end(self):
        for n in (151,160,175):
            self.assertEqual(g.plan(**fake(n),step=n)["todo"][0]["field"],SONGS[n][0])
        data=fake(179)
        r=g.plan(**data,step=178)
        self.assertIsNone(r["gate"])
        self.assertEqual(r["status"],"剧情升降机")
        data["progress"]["HasMelodyConductor"]=False
        r=g.plan(**data,step=179)
        self.assertEqual(r["todo"][0]["field"],"HasMelodyConductor")
        r=g.plan(**fake(184))
        self.assertEqual(r["nextRoom"],"Cinematic_Ending_A")
        self.assertIn("Bind",r["action"])
        r=g.plan({"scene":"End_Game_Completion","player":None,"timer":17999})
        self.assertEqual(r["status"],"结算")
        self.assertIn("不能证明",r["action"])

    def test_boss_safety_and_stale_input(self):
        data=fake(124)
        data["room"]["foes"]=[{"name":"Dancer A","hp":160,"xy":"30,7","live":True},
                              {"name":"Dancer B","hp":0,"xy":"40,7","live":True}]
        self.assertEqual(g.plan(**data,step=124)["focus"],[30,7])
        data["room"]["state"]="Cog_Dancers PLAYING 41.25,3.25 hp1/5 silk2 geo20 Hunter ok g>"
        self.assertEqual(g.plan(**data,step=124)["status"],"低血")
        data["room"]["enabledStates"]=["transitioning"]
        self.assertEqual(g.plan(**data)["status"],"转场")
        data["room"]["enabledStates"]=["dead"]
        self.assertEqual(g.plan(**data)["status"],"停止")
        self.assertEqual(g.plan({"scene":"Cog_Dancers_boss"},step=124)["status"],"附加场景")

    def test_external_room_never_guesses_path(self):
        r=g.plan({"scene":"Optional", "gates":[{"name":"right1","to":"Bonetown","closed":False,"xy":"12,4"},
                                               {"name":"left1","to":"Tut_03","closed":True}]},step=7)
        self.assertEqual(r["status"],"偏离路线")
        self.assertIsNone(r["step"])
        self.assertEqual([v["to"] for v in r["options"]],["Bonetown"])

    def test_no_io_during_planning(self):
        data=sample()
        with patch("builtins.open", side_effect=AssertionError("不能读文件")), patch.object(Path,"read_bytes",side_effect=AssertionError("不能读文件")):
            r=g.plan(**data)
        self.assertTrue(r["paused"])
        self.assertEqual(r["remainingSeconds"],18000-65.25)
        self.assertEqual(r["storedTime"],20.5)
        self.assertEqual(r["layer"]["support"],[.285,46.715,32.553])

    def test_platforms_if_atlas_present(self):
        data=sample()
        r=g.plan(**data)
        g.platform_hints(r,data["room"],data["progress"],3)
        atlas=HERE.parent.parent / "Atlas"
        scene=data["room"]["scene"] + ".json"
        self.assertEqual(r["step"],3)
        self.assertEqual(r["gate"]["arrival"],[58,38])
        if not all(p.is_file() for p in (atlas/"platforms.py",atlas/"rooms.json",atlas/"terrain"/scene)):
            self.assertNotIn("platforms",r)
            self.assertTrue(any("Atlas" in w for w in r["warnings"]))
        elif (atlas/"clearance"/scene).is_file():
            self.assertEqual(r["platforms"]["status"],"candidate")
            self.assertEqual(len(r["platforms"]["steps"]),3)
            self.assertFalse(r["platforms"]["skills"])
            self.assertTrue(r["platforms"]["precision"])
        else:
            self.assertFalse(r.get("platforms",{}).get("precision",False))

    def test_no_terrain_preserves_route_and_gate(self):
        data=sample()
        r=g.plan(**data)
        original=copy.deepcopy(r)
        # 精简发布版仍有平台模块与房间索引，只有当前房间的地形缺失。
        with patch.object(Path,"is_file",autospec=True,side_effect=lambda p:p.parent.name!="terrain"):
            g.platform_hints(r,data["room"],data["progress"],3)
        self.assertNotIn("platforms",r)
        self.assertIn("地形",r["warnings"][-1])
        self.assertIn("right2",g.render(r))
        self.assertEqual({**r,"warnings":[]},{**original,"warnings":[]})

    def test_no_atlas_keeps_directions(self):
        data=sample()
        r=g.plan(**data)
        with patch.object(Path,"is_file",return_value=False):
            g.platform_hints(r,data["room"],data["progress"],3)
        self.assertNotIn("platforms",r)
        self.assertEqual(r["gate"]["xy"],[80.5,38])
        self.assertEqual(r["gate"]["to"],"Tut_01b")
        self.assertIn("Atlas/platforms.py",r["warnings"][-1])

    def test_cli(self):
        for args in (["--bundle",str(HERE/"example.json")],["--show","179"],["--fields"]):
            out=io.StringIO()
            with contextlib.redirect_stdout(out):
                code=g.main(args+["--json"])
            self.assertEqual(code,0)
            obj=json.loads(out.getvalue())
            self.assertTrue(obj)
            if args==["--fields"]:
                self.assertEqual(obj["request"],"room bag read="+",".join(FIELDS))
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            code=g.main(["--show","185","--json"])
        self.assertEqual(code,2)
        self.assertEqual(json.loads(out.getvalue())["status"],"输入错误")

    def test_three_explicit_files(self):
        # 公开版只需携带 example.json，三份显式输入在内存内模拟，不搜索外部目录。
        data = sample()
        args = []
        inputs = {}
        for key in ("room", "progress", "bag"):
            name = "mock-" + key + ".json"
            args.extend(["--"+key, name])
            inputs[name] = json.dumps(data[key],ensure_ascii=False).encode("utf-8-sig")
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf), patch.object(Path,"read_bytes",autospec=True,
                    side_effect=lambda p:inputs[str(p)]) as reader:
            code=g.main(args+["--through", "2", "--json"])
        self.assertEqual(reader.call_count,3)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(buf.getvalue()), g.plan(**data))

    def test_missing_count_cannot_be_inferred(self):
        data=fake(43)
        data["bag"]["items"]=[]
        data["progress"]["CollectedCommonSpine"]=True
        self.assertEqual(g.plan(**data,step=42)["status"],"材料核对")
        self.assertEqual(g.plan(**data,step=42,spines=5)["step"],41)
        self.assertFalse(g.plan(**data,step=42,spines=25)["todo"])

    def test_active_boss_has_priority_over_unread_progress(self):
        room={"scene":"Coral_Judge_Arena","foes":[{"name":"Last Judge","hp":224,"live":True,"xy":"43,26"}]}
        out=g.plan(room)
        self.assertEqual(out["status"],"战斗")
        self.assertEqual(out["focus"],[43,26])

    def test_errors_do_not_guess(self):
        for raw in [{}, {"scene":"Tut_01","gates":42}, {"scene":"Tut_01","timer":-2}]:
            with self.assertRaises(ValueError):
                g.plan(raw)
        for kw in (dict(step=185),dict(step=1,through=3),dict(spines=-3)):
            with self.assertRaises(ValueError):
                g.plan({"scene":"Tut_01"},**kw)


if __name__ == "__main__":
    unittest.main()
