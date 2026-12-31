"""Pure policy tests, plus optional saved encounter checks. No controller imports."""
import csv
import json
from pathlib import Path
import statistics
import sys
import time
import unittest

if __package__:
    from . import sea_trial as trial
else:
    import sea_trial as trial

R = trial.ROOM
PROOF = Path(__file__).resolve().parents[1] / "proof" / "live"
HOOK, GUN, HULK = "Bay Pirate Hookshot", "Bay Pirate Cannon", "Bay Pirate Hulk"


def snap(*actors, x=50., y=4.57, hp=10, silk=8, facing=">", flags="G",
         v="0,0", frame=10, timer=3., crest="Seafarer"):
    pos = f"{x},{y}"
    raw = f"{R} PLAYING {pos} hp{hp}/10 silk{silk} geo0 {crest} ok "
    raw += ("g" if "G" in flags else "air") + facing
    q = dict(frame=frame, state=raw, velocity=v, scene=R, xy=pos, connected=True,
             current="", key="", remaining=0, autoPaused=False, flags=flags)
    room = dict(scene=R, state=raw, movement="native", enabledStates=[], timer=timer,
                player=dict(mode="Off", hasDash=True, hasDoubleJump=True, hasHarpoonDash=True), foes=[])
    lines = []
    for wave, name, action, ex, ey, health in actors:
        room["foes"].append(dict(name=name, xy=f"{ex},{ey}", hp=health, live=True))
        lines.append(f"{ex},{ey} Battle Scene/Wave {wave}/{name}|Control|{action}")
    return dict(state=q, room=room, near=dict(scene=R, here=pos, samples=[]), fsms="\n".join(lines),
                progress=dict(HeroCorpseMoneyPool=0, HeroCorpseScene="", bayFort08_battleCompleted=False))


def observed(name):
    path = PROOF / f"fort08-{name}-room.json"
    if not path.is_file():
        raise unittest.SkipTest("optional encounter file absent")
    room = json.loads(path.read_text(encoding="utf-8-sig"))
    raw = room["state"]
    point = raw.split()[2]
    # Infer flags from saved states. Connection, velocity and pause source are fixtures.
    s = snap()
    flags = "".join(symbol for state, symbol in (("onGround", "G"), ("falling", "F"), ("attacking", "A"),
                    ("doubleJumping", "2"), ("dashing", "D"), ("isBinding", "B"), ("recoiling", "!"))
                    if state in room["enabledStates"])
    s["state"].update(state=raw, xy=point, flags=flags,
                      autoPaused="PAUSED/pause" in raw)
    s["room"] = room
    s["near"]["here"] = point
    s["fsms"] = (PROOF / f"fort08-{name}-fsms.txt").read_text(encoding="utf-8-sig")
    details = PROOF / f"fort08-{name}-progress.json"
    if details.is_file():
        s["progress"].update(json.loads(details.read_text(encoding="utf-8-sig")))
    return s


def recorded(name):
    path = PROOF / f"fort08-{name}.csv"
    if not path.is_file():
        raise unittest.SkipTest("optional trace absent")
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class Policy(unittest.TestCase):
    def pulse(self, s, expected=None, memory=None):
        m = {} if memory is None else memory
        action = trial.plan(s, m)
        self.assertTrue(action.startswith(f"here={R} check="), action)
        tokens = action.split()
        self.assertEqual(len(tokens) % 2, 1)
        self.assertTrue(all(guard == "check=41.7,72,3.4,23,1,0" for guard in tokens[1::2]))
        for token in tokens[2::2]:
            self.assertRegex(token, r"^[1-5]\d{2}:(?:-|[lrjudafcs]+)$")
        self.assertLessEqual(sum(int(tok.split(":")[0]) for tok in tokens[2::2]), 500)
        if expected:
            self.assertIn(expected, " ".join(tokens[2::2]))
        return m["sea_trial"]["reason"]

    def stop(self, s):
        self.assertTrue(trial.plan(s, {}).startswith("STOP "))

    def test_dormant_foes_and_duplicate_names(self):
        s = snap((2, HOOK+" (1)", "Jump In Setup", 46.38, 4.65, 85),
                 (2, GUN, "Fly In Ready", 67.84, 9.97, 60),
                 (3, HULK, "Jump In Setup", 64.33, 7., 170),
                 (1, HOOK+" (1)", "Scuttle", 62., 4.61, 28))
        foes, _ = trial.recognize(s)
        self.assertEqual([(e.wave, e.hp) for e in foes], [(1, 28)])
        self.pulse(s, "135:f")
        s["room"]["foes"][-1]["live"] = False
        self.pulse(s, "100:-")

    def test_ground_spear_and_lockout(self):
        enemy = (1, HOOK, "Scuttle", 62., 4.61, 85)
        memory = {}
        self.pulse(snap(enemy, silk=4), "135:f", memory)
        self.pulse(snap(enemy, silk=4, frame=11, timer=3.25), "100:-", memory)
        self.pulse(snap(enemy, silk=4, frame=12, timer=3.75), "135:f", memory)
        self.pulse(snap(enemy, silk=4, flags="GA"), "100:-")
        self.assertNotIn(":f", trial.plan(snap(enemy, silk=3), {}))
        self.pulse(snap(enemy, facing="<"), "100:r 135:f")

    def test_double_volley_always_observes_before_second_cast(self):
        pack = [(1, HOOK, "Scuttle", 55, 4.61, 85), (1, HOOK+" (1)", "Scuttle", 61, 4.61, 85)]
        m = {}
        reason = self.pulse(snap(*pack, x=45.6, silk=10), "135:f", m)
        self.assertEqual(reason, "双目标飞针")
        self.pulse(snap(*pack, x=45, silk=6, frame=11, timer=3.91), "100:-", m)
        self.pulse(snap(*pack, x=45, silk=6, frame=12, timer=4.15), "135:f", m)

    def test_shoot_cannon_and_finish(self):
        self.pulse(snap((2, GUN, "Shoot Antic", 56, 8.5, 60)), "245:rj 140:rf")
        self.pulse(snap((2, GUN, "Shoot Antic", 55, 8.5, 6)), "230:rj 135:rja")
        self.pulse(snap((2, GUN, "Fly Aggro", 58, 8.5, 6), y=8.4, silk=1, flags="F"), "235:rs")

    def test_ground_attack_priority(self):
        self.pulse(snap((1, HOOK, "Slash Antic", 55, 4.61, 85)), "340:lj")
        self.pulse(snap((2, HOOK, "Aim Downslash", 51, 9, 85)), "230:l")
        s = snap((1, HOOK, "Scuttle", 63, 4.61, 85))
        s["near"]["samples"] = [dict(name="Cannonball", layer=22, risk=2,
                                      xy="55,4", size="1,1", vel="-22,0")]
        self.pulse(s, "340:lj")

    def test_hulk_cross_double_and_downstab(self):
        m = {}
        self.pulse(snap((3, HULK, "Run To Stomp", 60.01, 6.9, 170), x=44.46, silk=3),
                   "340:rj", m)
        self.pulse(snap((3, HULK, "Run To Stomp", 54, 6.9, 170), x=47.5, y=9.9, flags="F",
                        v="8.25,-.8", frame=11, timer=3.44), "355:rj", m)
        self.pulse(snap((3, HULK, "Stomp Leap Antic", 51, 6.9, 170), x=50.9, y=13., flags="F",
                        v="8.25,-.8", frame=12, timer=3.96), "135:da", m)
        self.pulse(snap((3, HULK, "Stomp Leap Antic", 43.63, 6.9, 170), x=44.46), "230:r")

    def test_preposition_only_when_hulk_is_last(self):
        h = (3, HULK, "Jump In Setup", 64.33, 7., 170)
        self.pulse(snap(h, x=55.4), "270:l")
        self.pulse(snap(h, x=48.67), "100:-")
        self.pulse(snap(h, (2, GUN, "Fly In Ready", 67.8, 10, 60), x=55.4), "100:-")
        m = {}
        for i in range(24):
            self.pulse(snap(frame=i+1), "100:-", m)
        self.assertTrue(trial.plan(snap(frame=25), m).startswith("STOP "))

    def test_corpse_before_foes_and_completion(self):
        s = snap((1, HOOK, "Slash", 54, 4.61, 85), x=49.76, silk=2)
        s["progress"].update(HeroCorpseMoneyPool=100, HeroCorpseScene=R, bayFort08_battleCompleted=True)
        self.stop(s)
        s["fsms"] += "\n50.15,7.81 Hornet Cocoon Corpse(Clone)|Break|Init"
        self.pulse(s, "155:j 135:jua")
        s["progress"]["HeroCorpseScene"] = "Bay_Fort_12"
        self.stop(s)

    def test_explicit_completion(self):
        s = snap()
        s["progress"]["completedMemory_seafarer"] = True
        self.pulse(s, "100:-")
        s["progress"]["bayFort08_battleCompleted"] = True
        self.assertEqual(trial.plan(s, {}), "DONE")

    def test_no_input_after_death_even_with_fresh_corpse(self):
        for kind in ("hero", "room", "state", "flags", "near"):
            s = snap(hp=0 if kind == "hero" else 8)
            s["fsms"] = "50.15,7.81 Hornet Cocoon Corpse(Clone)|Break|Init"
            s["progress"]["bayFort08_battleCompleted"] = True
            if kind == "room":
                s["room"]["enabledStates"] = ["dead"]
            if kind == "state":
                s["room"]["state"] += " dead"
            if kind == "flags":
                s["state"]["flags"] = "H"
            if kind == "near":
                s["near"]["status"] = "hp0/10 dead"
            self.stop(s)

    def test_controller_guards(self):
        for key, bad in (("connected", False), ("remaining", 3), ("key", "f"), ("current", "j"),
                         ("xy", "nan,5"), ("scene", "Bay_Fort_12")):
            s = snap()
            s["state"][key] = bad
            self.stop(s)
        self.stop(snap(crest="Hunter_v3"))
        s = snap()
        s["state"]["state"] = s["state"]["state"].replace("PLAYING", "PAUSED/pause")+" "+trial.CONTINUE
        self.stop(s)
        s["state"]["autoPaused"] = True
        self.pulse(s, "100:-")
        s["state"]["state"] = s["state"]["state"].replace("ContinueButton", "OptionsButton")
        self.stop(s)
        m = {}
        self.pulse(snap(), "100:-", m)
        self.assertTrue(trial.plan(snap(), m).startswith("STOP "))


@unittest.skipUnless((PROOF / "fort08-hulk1-room.json").is_file(), "saved local trial absent")
class Evidence(unittest.TestCase):
    def test_real_wave_states(self):
        for name, wave in (("wave1a", 1), ("wave1b", 1), ("wave1f", 2), ("airshot", 2),
                           ("canon3", 0), ("hulk1", 3), ("fin1", 0)):
            foes, _ = trial.recognize(observed(name))
            self.assertEqual(foes[0].wave if foes else 0, wave, name)
        self.assertIn("340:rj", trial.plan(observed("hulk1"), {}))

    def test_real_death_snapshots(self):
        for name in ("wave2a", "hulk2", "3sky"):
            self.assertTrue(trial.plan(observed(name), {}).startswith("STOP "))
        self.assertEqual(recorded("hulk2")[0]["hp"], "0")

    def test_real_corpse(self):
        s = observed("rec2")
        _, point = trial.recognize(s)
        self.assertEqual(point, (50.15, 7.81))
        self.assertIn("jua", trial.plan(s, {}))
        row = recorded("rec2b")
        self.assertEqual(int(row[-1]["silk"])-int(row[0]["silk"]), 9)

    def test_medium_range_retrieval_and_two_flights(self):
        s = observed("5retrieve")
        row = recorded("5retrieveb")[0]
        s["state"]["xy"] = s["near"]["here"] = f"{row['x']},{row['y']}"
        self.assertIn("105:rja", trial.plan(s, {}))
        shots = recorded("5double")
        starts = [int(r["ms"]) for i, r in enumerate(shots)
                  if r["key"] == "f" and (not i or shots[i-1]["key"] != "f")]
        self.assertEqual(starts, [0, 1162])
        self.assertEqual(int(shots[0]["silk"])-int(shots[-1]["silk"]), 8)
        self.assertEqual(len({r["hp"] for r in shots}), 1)
        self.assertEqual(trial.recognize(observed("5double"))[0], [])

    def test_hulk_entry_shot(self):
        before, after = observed("4prepare"), observed("hulkshot1")
        self.assertIn("135:f", trial.plan(before, {}))
        e1, e2 = trial.recognize(before)[0][0], trial.recognize(after)[0][0]
        self.assertEqual((e1.hp, e2.hp), (170, 107))
        self.assertEqual((e1.action, e2.action), ("Jump In", "Roar"))
        self.assertIn("100:-", trial.plan(after, {}))
        rr = recorded("hulkshot1")
        self.assertEqual(rr[0]["key"], "f")
        self.assertEqual(int(rr[0]["silk"]) - int(rr[-1]["silk"]), 4)

    def test_wave_one_crossing_timing(self):
        rr = recorded("evasion")
        self.assertTrue(all(int(row["hp"]) == 9 for row in rr))
        self.assertGreater(max(float(row["y"]) for row in rr), 13)
        self.assertGreater(float(rr[-1]["x"]) - float(rr[0]["x"]), 22)
        self.assertEqual(next(row for row in rr if row["key"] == "rc")["ms"], "843")

    def test_saved_stomp_and_stab_windows(self):
        self.assertIn("350:j", trial.plan(observed("hulkjump1"), {}))
        self.assertIn("180:lj", trial.plan(observed("hulkescape2"), {}))
        self.assertIn("340:lj", trial.plan(observed("hulkpogo"), {}))
        rows = recorded("hulkhop")
        self.assertTrue(all(r["hp"] == "1" for r in rows))
        self.assertGreater(float(rows[-1]["y"]), 12.)
        self.assertEqual(trial.recognize(observed("hulkhop"))[0][0].action, "Idle")

    def test_spear_debit_delay(self):
        for name in ("spear", "spear2", "duel2b", "airshot"):
            rr = recorded(name)
            cast = next(r for r in rr if "f" in r["key"])
            debit = next(r for r in rr if int(r["silk"]) == int(cast["silk"])-4)
            delay = int(debit["ms"])-int(cast["ms"])
            self.assertTrue(250 <= delay <= 305, (name, delay))


def replay():
    """Measure the pure Python decision only, with fresh policy memory per stored sample."""
    records = []
    for path in sorted(PROOF.glob("fort08-*-fsms.txt")):
        label = path.stem[7:-5]
        if (PROOF / f"fort08-{label}-room.json").is_file():
            s = observed(label)
            if " Seafarer " in s["state"]["state"]:
                records.append((label, s))
    if not records:
        raise SystemExit("无本地试炼记录")
    times = []
    for i in range(100):
        for label, s in records:
            m = {}
            t = time.perf_counter_ns()
            result = trial.plan(s, m)
            times.append((time.perf_counter_ns()-t)/1e6)
            if i == 0:
                print(label, m.get("sea_trial", {}).get("reason", "-"), result)
    print(f"{len(records)} snapshots, {len(times)} calls, median={statistics.median(times):.3f} ms,"
          f" P95={statistics.quantiles(times, n=100)[94]:.3f} ms")


if __name__ == "__main__":
    if sys.argv[1:] == ["--replay"]:
        replay()
    else:
        unittest.main()
