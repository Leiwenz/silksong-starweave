"""Offline regression tests for chaining an action after its final status.

Run with python -B -m unittest -v test_controller from RunLab. Only synthetic
frames are used. The client is loaded privately with a temporary data root.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


LAB = Path(__file__).resolve().parent
ROOM = "Test_Room"
LAST = "p0123abcd"
CONTINUE = "_UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"


def frame(number, *, mode="PLAYING", selected="", **changes):
    view = f"{ROOM} {mode} 12.50,6.25 hp8/10 silk9 geo99 Test ok g> {selected}"
    state = dict(scene=ROOM, frame=number, id=LAST, state=view, xy="12.50,6.25",
                 current="", key="", remaining=0, connected=True, autoPaused=False)
    return {**state, **changes}


def load_client(folder):
    """Import the real source without sharing a controller instance with any other test."""
    env = dict(LOCALAPPDATA=str(folder), USERPROFILE=str(folder), HOME=str(folder))
    with patch.dict(os.environ, env), patch.object(sys, "path", [str(LAB), *sys.path]), \
            patch.object(sys, "dont_write_bytecode", True), patch.dict(sys.modules):
        sys.modules.pop("Auto.guard", None)
        sys.modules.pop("Auto", None)
        spec = importlib.util.spec_from_file_location("_offline_controller", LAB / "controller.py")
        client = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(client)
        if Path(sys.modules["Auto.guard"].__file__).resolve() != LAB / "Auto" / "guard.py":
            raise AssertionError("unexpected guard module")
    if client.ROOT != folder / "SilkLab" / "session":
        raise AssertionError("controller must be isolated before the first read")
    return client


class FakePad:
    """Drive file events from the client's polling clock without real sleeps or threads."""
    def __init__(self, folder):
        self.client = load_client(folder)
        self.root = self.client.ROOT
        self.root.mkdir(parents=True)
        self.origin_ns = time.time_ns() // 1_000_000 * 1_000_000
        self.elapsed = 0.
        self.client.time = self
        self.client._FRAME_WAIT = .12
        self.client._REPLY_SLACK = .18
        self.write("session.on", "simulation", age_ms=500)
        self.epoch = self.client.session_epoch()
        self.observed = frame(40)
        self.write("status.json", self.observed, age_ms=60)
        self.write("done.txt", LAST + "  " + self.observed["state"], age_ms=50)
        self.write("state.json", frame(41), age_ms=20)
        self.updates = []
        self.published = []
        self.waits = 0
        self.reply = ""
        self.consume = True

    def time_ns(self):
        return self.origin_ns + round(self.elapsed * 1_000_000_000)

    def monotonic(self):
        return self.elapsed

    def write(self, name, value, *, age_ms=0):
        path = self.root / name
        path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf8")
        stamp = self.time_ns() - age_ms * 1_000_000
        os.utime(path, ns=(stamp, stamp))

    def sleep(self, seconds):
        self.elapsed += seconds
        if self.elapsed > 8:
            raise AssertionError("polling failed to stop")
        request = self.root / "control.txt"
        if not request.exists():
            if not self.published:
                self.waits += 1
                if self.updates:
                    event = self.updates.pop(0)
                    if callable(event):
                        event()
                    else:
                        self.write("state.json", event)
            return
        ident, payload = request.read_text(encoding="utf8").split(" ", 1)
        if self.published and self.published[-1][0] == ident:
            return
        current = self.client.data()
        self.published.append((ident, payload, current["frame"]))
        if self.consume:
            request.unlink()
            if self.reply is not None:
                self.write("done.txt", f"{ident} {self.reply} {current['state']}")

    def follow(self, **options):
        args = dict(expect=ROOM, show=False, observed=self.observed, epoch=self.epoch, follow_status=True)
        args.update(options)
        return self.client.play("20:r status", **args)


class FollowStatusTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="controller-test-")))
        self.pad = FakePad(self.base)

    def tearDown(self):
        self.assertFalse(list(self.pad.root.glob("*.part")))
        self.assertFalse((self.pad.root / "control.txt").exists())

    def assert_published_on(self, number):
        response = self.pad.follow()
        self.assertEqual(len(self.pad.published), 1)
        ident, command, actual = self.pad.published[0]
        self.assertNotEqual(ident, LAST)
        self.assertTrue(response.startswith(ident + " "))
        self.assertEqual(command, "here=" + ROOM + " 20:r status")
        self.assertEqual(actual, number)

    def assert_stopped(self, **options):
        with self.assertRaises(self.pad.client.StopInput):
            self.pad.follow(**options)
        self.assertFalse(self.pad.published)

    def test_older_held_frame_does_not_override_the_final_status(self):
        self.pad.write("state.json", frame(39, current="85:r", key="r", remaining=1), age_ms=110)
        self.pad.updates = [frame(40), frame(41)]
        self.assert_published_on(41)
        self.assertFalse(self.pad.updates)

    def test_same_frame_rewritten_before_or_after_status_still_needs_advancement(self):
        for age_ms in (90, 30):
            with self.subTest(age_ms=age_ms):
                self.pad.write("state.json", frame(40), age_ms=age_ms)
                self.pad.updates = [frame(40), frame(42)]
                self.assert_published_on(42)
                self.assertFalse(self.pad.updates)
                self.pad.published.clear()
                self.pad.write("done.txt", LAST + "  " + self.pad.observed["state"])

    def test_already_advanced_frame_does_not_wait_for_a_second_update(self):
        self.assert_published_on(41)
        self.assertEqual(self.pad.waits, 0)

    def test_without_follow_status_the_normal_preflight_still_waits(self):
        self.pad.updates = [frame(42)]
        self.pad.follow(follow_status=False)
        self.assertEqual([entry[2] for entry in self.pad.published], [42])

    def test_pre_status_packets_cannot_be_used_even_if_the_file_is_newer(self):
        self.pad.write("state.json", frame(37))
        self.pad.updates = [frame(38), frame(39), frame(40)]
        self.assert_stopped()
        self.assertGreaterEqual(self.pad.elapsed, self.pad.client._FRAME_WAIT)

    def test_other_id_in_status_or_done_is_rejected(self):
        self.pad.write("status.json", frame(40, id="pother"))
        self.assert_stopped()
        self.pad.write("status.json", self.pad.observed)
        self.pad.write("done.txt", LAST + "0  " + self.pad.observed["state"])
        self.assert_stopped()

    def test_changed_status_with_same_id_is_rejected(self):
        self.pad.write("status.json", frame(40, xy="12.51,6.25"))
        self.assert_stopped()

    def test_matching_id_is_not_a_successful_receipt(self):
        for message in ("manual menu", "safety", "error", "input timeout", "wrong room", "route stopped"):
            with self.subTest(message=message):
                self.pad.published.clear()
                self.pad.write("done.txt", f"{LAST} {message} {self.pad.observed['state']}")
                self.assert_stopped()

    def test_missing_receipt_body_is_not_success(self):
        self.pad.write("done.txt", LAST)
        self.assert_stopped()

    def test_successful_gameplay_message_can_still_follow(self):
        self.pad.write("done.txt", LAST + " pickup-left Test Item 0.00,0.00 " + self.pad.observed["state"])
        self.assert_published_on(41)

    def test_caller_must_supply_previous_epoch(self):
        self.assert_stopped(epoch=None)

    def test_receipt_changed_while_waiting_for_a_new_frame(self):
        def stop_previous():
            self.pad.write("done.txt", LAST + " safety " + self.pad.observed["state"])
            self.pad.write("state.json", frame(41))
        self.pad.write("state.json", frame(39))
        self.pad.updates = [stop_previous]
        self.assert_stopped()

    def test_status_changed_while_waiting_for_a_new_frame(self):
        def replace_status():
            self.pad.write("status.json", frame(40, key="p"))
            self.pad.write("state.json", frame(41))
        self.pad.write("state.json", frame(39))
        self.pad.updates = [replace_status]
        self.assert_stopped()

    def test_other_client_on_same_newer_or_waited_frame_stops(self):
        for number in (40, 41):
            with self.subTest(number=number):
                self.pad.write("state.json", frame(number, id="pforeign"))
                self.pad.updates = [frame(42)]
                self.assert_stopped()
        self.pad.write("state.json", frame(39))
        self.pad.updates = [frame(41, id="pforeign")]
        self.assert_stopped()

    def test_same_or_newer_residual_input_cannot_be_waited_away(self):
        for number in (40, 41):
            for field, value in (("current", "70:r"), ("key", "p"), ("remaining", 1)):
                with self.subTest(number=number, field=field):
                    self.pad.write("state.json", frame(number, **{field: value}))
                    self.pad.updates = [frame(42)]
                    self.assert_stopped()

    def test_final_status_must_itself_be_idle_and_last(self):
        for change in (dict(current="20:r"), dict(key="r"), dict(remaining=1)):
            with self.subTest(change=change):
                self.pad.observed = frame(40, **change)
                self.pad.write("status.json", self.pad.observed)
                self.assert_stopped()

    def test_while_waiting_a_new_held_key_is_not_an_idle_frame(self):
        self.pad.write("state.json", frame(40))
        self.pad.updates = [frame(41, key="j"), frame(42)]
        self.assert_stopped()

    def test_equal_frame_manual_pause_is_not_skipped_while_catching_up(self):
        self.pad.write("state.json", frame(39, current="85:r", key="r"))
        self.pad.updates = [frame(40, mode="PAUSED/pause", selected=CONTINUE), frame(41)]
        self.assert_stopped()
        self.assertEqual(self.pad.updates, [frame(41)])

    def test_equal_frame_busy_key_or_other_id_cannot_be_waited_away(self):
        for change in (dict(key="p"), dict(id="pforeign")):
            with self.subTest(change=change):
                self.pad.published.clear()
                self.pad.write("done.txt", LAST + "  " + self.pad.observed["state"])
                self.pad.write("state.json", frame(39))
                self.pad.updates = [frame(40, **change), frame(41)]
                self.assert_stopped()
                self.assertEqual(self.pad.updates, [frame(41)])

    def test_manual_pause_is_not_the_dormant_continue_focus(self):
        for number in (40, 41):
            self.pad.write("state.json", frame(number, mode="PAUSED/pause", selected=CONTINUE))
            self.pad.updates = [frame(42)]
            self.assert_stopped()
        self.pad.write("state.json", frame(40))
        self.pad.updates = [frame(41, mode="PAUSED/pause", selected=CONTINUE)]
        self.assert_stopped()
        self.pad.write("state.json", frame(41, selected=CONTINUE))
        self.assert_published_on(41)

    def test_paused_status_cannot_be_reused_after_manual_resume(self):
        self.pad.observed = frame(40, mode="PAUSED/pause", selected=CONTINUE)
        self.pad.write("status.json", self.pad.observed)
        self.pad.write("done.txt", LAST + "  " + self.pad.observed["state"])
        self.assert_stopped()

    def test_manual_menu_receipt_stops_without_retry(self):
        self.pad.reply = "manual menu"
        with self.assertRaisesRegex(self.pad.client.StopInput, "manual menu"):
            self.pad.follow()
        self.assertEqual(len(self.pad.published), 1)

    def test_room_drift_and_menu_overrides_are_rejected(self):
        for change in (dict(scene="Other_Room"), dict(xy="15.01,6.25"), dict(connected=False)):
            self.pad.write("state.json", frame(41, **change))
            self.assert_stopped()
        self.pad.write("state.json", frame(41))
        for options in (dict(observed=None), dict(scope="exit"), dict(resume_at="12.50,6.25")):
            self.assert_stopped(**options)

    def test_disconnect_while_waiting_and_old_epoch_are_rejected(self):
        self.pad.write("state.json", frame(40))
        self.pad.updates = [lambda: self.pad.write("disconnected.txt", "stop"), frame(41)]
        self.assert_stopped()
        (self.pad.root / "disconnected.txt").unlink()
        self.pad.write("session.on", "new simulation")
        self.pad.write("state.json", frame(41))
        self.assert_stopped()

    def test_follow_status_does_not_replace_pending_command(self):
        request = self.pad.root / "control.txt"
        self.pad.write("control.txt", "pother room status")
        try:
            self.assert_stopped()
            self.assertEqual(request.read_text(encoding="utf8"), "pother room status")
        finally:
            request.unlink(missing_ok=True)

    def test_frozen_frame_times_out_without_sending(self):
        self.pad.write("state.json", frame(40))
        self.assert_stopped()
        self.assertGreaterEqual(self.pad.elapsed, self.pad.client._FRAME_WAIT)
        self.assertLess(self.pad.elapsed, .2)

    def test_deadline_does_not_leave_a_request(self):
        self.assert_stopped(deadline=self.pad.monotonic() + .01)

    def test_no_acknowledgement_after_consumption_does_not_repeat_input(self):
        self.pad.reply = None
        with self.assertRaises(TimeoutError):
            self.pad.follow()
        self.assertEqual(len(self.pad.published), 1)

    def test_timeout_withdraws_unconsumed_request(self):
        self.pad.consume = False
        with self.assertRaises(TimeoutError):
            self.pad.follow()
        self.assertEqual(len(self.pad.published), 1)
        self.assertFalse((self.pad.root / "control.txt").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
