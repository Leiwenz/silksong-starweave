"""Synthetic equipment and route checks only. No access to the live session."""
import importlib
import inspect
import unittest
from unittest.mock import patch
from Auto.test_guard import frame, IDLE, HERE, XY, ROOM, submit
from Auto.guard import StopInput
import seated
from Auto import runner

IDENT = "p" + "a"*32
NODE = "RestBench|Bench Control|Resting"
INV = "Inventory|Inventory Control|Opened\nInventory/Tools|UI Tools|Activate"
P = {"atBench": True, "respawnScene": ROOM, "respawnMarkerName":"RestBench"}
B = {"CurrentCrestID":"Test"}


def fixed(no):
    q = frame(no, selected=IDLE, velocity="0.00,0.00", id=IDENT)
    q["state"] = q["state"].replace(" ok g>", " lock air>")
    return q


def bench(no=1, scene=ROOM, screen=IDENT, fsms=NODE+"\n"+INV, p=P, b=B):
    q = fixed(no)
    return seated.checked(q, IDENT, scene, IDENT+"  "+q["state"], screen, p, fsms, b)


class SeatedTests(unittest.TestCase):
    def test_tools_receipt_required(self):
        for key in "wrlzx":
            submit(HERE+"menu 79:"+key+" 880:- snap status", fixed(1), fixed(2), scope="equipment",
                   at=XY, selected=bench())
        for key in ("z 80:r", "p", "u 2001:-", "zz", "["):
            with self.assertRaises(StopInput):
                submit(HERE+"menu 79:"+key, fixed(1), fixed(2), scope="equipment", at=XY, selected=bench())
        with self.assertRaises(StopInput):
            submit(HERE+"menu 79:z 880:- snap status", fixed(1), fixed(2))

    def test_closed_can_only_open(self):
        ticket = bench(fsms=NODE+"\nInventory|Inventory Control|Closed")
        for key in "iT":
            submit(HERE+"menu 65:"+key, fixed(1), fixed(2), scope="equipment", at=XY, selected=ticket)
        for key in "pzxjl":
            with self.assertRaises(StopInput):
                submit(HERE+"menu 65:"+key, fixed(1), fixed(2), scope="equipment", at=XY, selected=ticket)

    def test_reject_unrelated_or_ambiguous_state(self):
        for kwargs in ({"p":dict(P,atBench=False)}, {"b":{}}, {"scene":"Other"}, {"screen":"old"},
                       {"fsms":INV}, {"fsms":NODE}, {"fsms":NODE+"\n"+INV+"\n"+INV},
                       {"fsms":NODE+"\nInventory|Inventory Control|Opened"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(StopInput):
                bench(**kwargs)

    def test_reject_drift_and_pauses(self):
        for kwargs in ({"xy":"0.00,0.00"},{"id":"old"},{"autoPaused":True},{"velocity":"0.00,0.01"},
                       {"state":fixed(1)["state"].replace("PLAYING","PAUSED/pause")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(StopInput):
                submit(HERE+"menu 79:z", fixed(1), dict(fixed(2),**kwargs), scope="equipment",
                       at=XY, selected=bench())


class RunnerTests(unittest.TestCase):
    def test_routes(self):
        for name in sorted(runner.ALLOW):
            mode = importlib.import_module(name)
            self.assertEqual("status", runner.sensors(mode.OBSERVE)[-1])
            inspect.signature(mode.plan).bind({}, {})
        self.assertNotIn("seated",runner.ALLOW)

    def test_wait_for_periodic_sample(self):
        a, b = frame(5), frame(7,id=IDENT)
        with patch.object(runner,"read_state",side_effect=[frame(6),b]):
            runner.settle(a,b)

    def test_new_request_or_manual_state_cannot_be_skipped(self):
        a, b = frame(5), frame(7,id=IDENT)
        for q in (frame(6,id="other"),frame(6,mode="PAUSED/pause", selected=IDLE),
                  frame(7,id=IDENT, mode="PAUSED/pause",selected=IDLE),frame(6,key="j")):
            with patch.object(runner,"read_state",side_effect=[q,b]), self.assertRaises(StopInput):
                runner.settle(a,b)

    def test_no_unbounded_run(self):
        for steps, seconds in ((0,10),(501,1),(3,-1),(2,3601),(1,0)):
            self.assertTrue(runner.run("voyage", {}, steps, seconds).startswith("STOP"))
