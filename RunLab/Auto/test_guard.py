"""Synthetic snapshots only. This suite does not import the controller or runner."""
import unittest
from copy import deepcopy

if __package__:
    from .guard import StopInput, check_plan, check_submission
else:
    from guard import StopInput, check_plan, check_submission


ROOM = "Test_Room"
HERE = "here=" + ROOM + " "
GO = HERE + "trace 250:rj 110:~14.25 520:-:land check=10,20,-4,14,1,1 room snap"
LOOK = HERE + "room near scan map journal bag fish read=Example,Flag snap"
RESUME = HERE + "menu 82:p 720:- normal room near scan map snap"
XY = "12.50,6.25"
OPTIONS = "_UIManager/NewPauseMenuScreen/Container/Controls/OptionsButton"
CONTINUE = OPTIONS.replace("Options", "Continue")
IDLE = "_UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ContinueButton"
EXIT = IDLE.replace("ContinueButton", "ExitButton")


def frame(n, *, scene=ROOM, mode="PLAYING", selected="", auto=False, **changes):
    view = f"{scene} {mode} {XY} hp8/10 silk9 geo99 Test ok g> {selected}"
    q = dict(id="prev", frame=n, connected=True, scene=scene, xy=XY, key="", remaining=0,
             current="", state=view, autoPaused=auto)
    q.update(changes)
    return q


def paused(n, auto=False, selected=CONTINUE, **changes):
    return frame(n, mode="PAUSED/pause", selected=selected, auto=auto, **changes)


def submit(cmd=GO, before=None, now=None, **options):
    args = dict(scene=ROOM, age_s=0.13, armed=True, disconnected=False, pending=False)
    args.update(options)
    check_submission(cmd, frame(1) if before is None else before, frame(2) if now is None else now, **args)


class GuardTests(unittest.TestCase):
    def test_title_quit_exact_paths(self):
        room = "Menu_Title"
        token = "p" + "3"*32
        for page,key in (("MainMenuScreen/MainMenuButtons/QuitGameButton","z"),
                         ("QuitGamePrompt/Controls/NoButton","u"),
                         ("QuitGamePrompt/Controls/YesButton","z")):
            view = "Menu_Title MAIN_MENU _UIManager/UICanvas/"+page
            a,b = [frame(n,scene=room,state=view,id=token,xy="") for n in (1,2)]
            opt = dict(scene=room,scope="checkpoint",at="",selected=(token,view,False))
            cmd = f"here={room} menu 73:{key} 925:- snap status"
            submit(cmd,a,b,**opt)
            with self.assertRaises(StopInput):
                submit(cmd.replace("73:"+key,"73:d"),a,b,**opt)

    def test_checkpoint_requires_one_reviewed_key_and_unchanged_frame(self):
        token = "p" + "1" * 32
        a, b = [paused(n, selected=EXIT, id=token) for n in (1, 2)]
        cmd = HERE + "menu 73:z 925:- snap status"
        opt = dict(scope="checkpoint", at=XY, selected=(token, a["state"], False))
        submit(cmd, a, b, **opt)
        for bad in (cmd+" 73:z", cmd.replace(":z", ":p"), cmd.replace("73:", "74:")):
            with self.assertRaises(StopInput):
                submit(bad, a, b, **opt)
        for bad in (dict(b, autoPaused=True), dict(b, xy="12.51,6.25"),
                    dict(b, state=b["state"].replace("ExitButton","DeleteButton"))):
            with self.assertRaises(StopInput):
                submit(cmd, a, bad, **opt)
        with self.assertRaises(StopInput):
            submit(cmd, a, b)

    def test_checkpoint_title_allows_only_reviewed_slot(self):
        room = "Menu_Title"
        token = "p" + "2" * 32
        prefix = "Menu_Title MAIN_MENU _UIManager/UICanvas/SaveProfileScreen/Content/SaveSlots/"
        cmd = "here=Menu_Title menu 73:z 925:- snap status"
        def choose(path):
            a, b = [frame(n, scene=room, state=prefix+path, id=token, xy="") for n in (1, 2)]
            submit(cmd, a, b, scene=room, scope="checkpoint", at="",
                   selected=(token, a["state"], False))
        choose("SlotOne")
        for bad in ("SlotTwo", "SlotOne/ClearSave", "SlotOne/Restore", "SlotOne "):
            with self.assertRaises(StopInput):
                choose(bad)

    def test_idle_reset_for_bobbing_deck_only(self):
        def check(room, xy):
            a, b = [frame(n, scene=room, auto=True, selected=IDLE,
                          velocity="0.00,0.00", flags="G") for n in (1, 2)]
            b.update(xy=xy, state=b["state"].replace(XY, xy))
            submit(f"here={room} menu 80:- status", a, b, scene=room)
        check("Bay_Armada", "12.50,6.65")
        for scene, xy in ((ROOM, "12.50,6.65"), ("Bay_Armada", "12.50,7.05"),
                          ("Bay_Armada", "12.51,6.65")):
            with self.assertRaises(StopInput):
                check(scene, xy)

    def test_missed_pause_accepts_one_keyless_reset_only(self):
        a,b = [frame(n,auto=True,selected=IDLE,velocity="0.00,0.00",flags="G") for n in (1,2)]
        cmd = HERE+"menu 80:- status"
        submit(cmd, a, b)
        for bad in (cmd+" 60:z", cmd.replace("80:-","80:p"), GO, HERE+"80:- status"):
            with self.assertRaises(StopInput):
                submit(bad,a,b)
        for q in (dict(b,autoPaused=False), dict(b,flags="F"),dict(b,velocity="0.00,0.01"),
                  paused(2,True,IDLE,flags="G",velocity="0.00,0.00")):
            with self.assertRaises(StopInput):
                submit(cmd,a,q)

    def test_exact_dormant_continue_is_inert_only_in_play(self):
        for old, new in ((IDLE, IDLE), ("", IDLE), (IDLE, "")):
            a, b = frame(1, selected=old), frame(2, selected=new)
            original = deepcopy((a, b))
            check_plan(a, b)
            submit(GO, a, b)
            submit(HERE + "menu 80:p 450:-", a, b, scope="exit", at=XY)
            self.assertEqual((a, b), original)
        a, b = frame(1, selected=IDLE), frame(2, selected=IDLE)
        for q in (a, b):
            q["state"] = q["state"].replace(" ok g>", " lock air>")
        submit(HERE + "menu 65:u", a, b, scope="bench", at=XY)
        with self.assertRaises(StopInput):
            submit(HERE + "menu 65:z", a, b, scope="exit", selected=IDLE)

    def test_dormant_path_is_exact_not_a_suffix_exception(self):
        for selected in (CONTINUE, IDLE.lower(), IDLE + "/Child", "Other/" + IDLE, EXIT,
                         IDLE.replace("Continue", "Options"), IDLE.replace("Continue", "ClearSave"),
                         IDLE.replace("UICanvas", "Remap"), "PAUSED " + IDLE, "Settings " + IDLE):
            a, b = frame(1, selected=selected), frame(2, selected=selected)
            with self.subTest(selected=selected), self.assertRaises(StopInput):
                submit(GO, a, b)
            with self.assertRaises(StopInput):
                check_plan(a, b)
        for changes in ({"mode": "PLAYING/pause"}, {"mode": "PAUSED/pause"}, {"mode": "LOADING"},
                        {"auto": True}, {"key": "p"}, {"remaining": 1}, {"connected": False}):
            with self.subTest(changes=changes), self.assertRaises(StopInput):
                submit(GO, frame(1, selected=IDLE, **changes), frame(2, selected=IDLE, **changes))
        with self.assertRaises(StopInput):
            submit(GO, frame(1, selected=IDLE), paused(2, selected=IDLE))
        submit(RESUME, paused(1, selected=IDLE), paused(2, selected=IDLE), resume_at=XY)
        submit(GO, paused(1, True, IDLE), paused(2, True, IDLE))

    def test_exit_button_needs_one_manual_exit_action_and_exact_path(self):
        a, b = paused(1, selected=EXIT), paused(2, selected=EXIT)
        command = HERE + "menu 65:z 144:- snap"
        submit(command, a, b, scope="exit", selected=EXIT)
        for options in ({}, {"scope": "bench", "selected": EXIT}, {"scope": "exit", "selected": IDLE},
                        {"scope": "dialogue", "selected": EXIT}, {"scope": "exit", "at": XY}):
            with self.assertRaises(StopInput):
                submit(command, a, b, **options)
        for q in (frame(2, selected=EXIT), paused(2, True, EXIT), paused(2, selected=OPTIONS)):
            with self.assertRaises(StopInput):
                submit(command, a, q, scope="exit", selected=EXIT)
        for path in ("Other/" + EXIT, EXIT.replace("/UICanvas", ""), EXIT.replace("Exit", "Options"),
                     EXIT.replace("Exit", "ClearSave"), EXIT.replace("Exit", "Delete")):
            with self.assertRaises(StopInput):
                submit(command, paused(1, selected=path), paused(2, selected=path), scope="exit", selected=path)
        with self.assertRaises(StopInput):
            submit(command + " 65:z", a, b, scope="exit", selected=EXIT)

    def test_finite_actions_and_observation(self):
        before, now = frame(1), frame(2)
        originals = deepcopy((before, now))
        for cmd in (GO, LOOK, HERE + "85:p 300:-", HERE + "45:!hold 50:*d 35:%22.5 35:@1,2,c 25:?a"):
            submit(cmd, before, now)
        self.assertEqual((before, now), originals)

    def test_manual_menu_only_allows_sensors(self):
        for target in (CONTINUE, OPTIONS, "_UIManager/OptionsScreen/RemapButton", ""):
            a, b = paused(1, selected=target), paused(2, selected=target)
            submit(LOOK, a, b)
            for cmd in (GO, RESUME, HERE + "82:p", HERE + "100:-", HERE + "menu 100:z"):
                with self.subTest(target=target, cmd=cmd), self.assertRaises(StopInput):
                    submit(cmd, a, b)

    def test_only_exact_handoff_can_resume(self):
        a, b = paused(1), paused(2)
        submit(RESUME, a, b, resume_at=XY)
        for now in (frame(2), paused(2, auto=True), paused(2, selected=OPTIONS), paused(2, xy="12.51,6.25")):
            with self.assertRaises(StopInput):
                submit(RESUME, a, now, resume_at=XY)
        for suffix in ("menu 82:p 65:z", "menu 82:p 65:p", "menu 200:p", "menu 10:- 82:p",
                       "menu 82:p 45000:-", "menu 82:p 50:*p", "menu menu 82:p", "menu 82:p 25:pr"):
            with self.subTest(suffix=suffix), self.assertRaises(StopInput):
                submit(HERE + suffix, a, b, resume_at=XY)
        with self.assertRaises(StopInput):
            submit(RESUME, resume_at=XY)

    def test_pause_changed_during_preflight(self):
        for a, b in ((frame(1), paused(2)), (frame(1), paused(2, True)), (paused(1), frame(2)),
                     (paused(1, True), paused(2)), (frame(1, auto=True), frame(2, auto=True))):
            with self.assertRaises(StopInput):
                submit(GO, a, b)

    def test_only_stable_auto_continue_is_eligible(self):
        a, b = paused(1, True), paused(2, True)
        submit(GO, a, b)
        with self.assertRaises(StopInput):
            submit(HERE + "85:p", a, b)
        for selected in (OPTIONS, "", "_UIManager/SaveProfileScreen/ClearSaveButton"):
            with self.assertRaises(StopInput):
                submit(GO, paused(1, True, selected), paused(2, True, selected))

    def test_rejects_busy_or_stale_even_for_observation(self):
        for change in (dict(current="150:r"), dict(key="p"), dict(key="j"), dict(remaining=1),
                       dict(remaining=False), dict(connected=False), dict(id="other"), dict(scene="Elsewhere")):
            for cmd in (GO, LOOK):
                with self.subTest(change=change, cmd=cmd), self.assertRaises(StopInput):
                    submit(cmd, now=frame(2, **change))
                with self.assertRaises(StopInput):
                    submit(cmd, before=frame(1, **change))
        for n in (0, 1, None, True):
            with self.assertRaises(StopInput):
                submit(LOOK, now=frame(n))

    def test_stale_connection_and_f12(self):
        for env in (dict(armed=False), dict(disconnected=True), dict(disconnected=None), dict(pending=True),
                    dict(age_s=1.5), dict(age_s=-0.01), dict(age_s=float("nan")), dict(age_s=None)):
            with self.subTest(env=env), self.assertRaises(StopInput):
                submit(LOOK, **env)

    def test_no_title_save_or_unsafe_views(self):
        for scene in ("Menu_Title", "Pre_Menu_Test", "End_Game_Demo"):
            with self.assertRaises(StopInput):
                submit(f"here={scene} 65:z", frame(1, scene=scene), frame(2, scene=scene), scene=scene)
        for selected in ("OptionsScreen", "DeleteSave", "QuitGame", "Remap", "dead", "hazard", "trans",
                         "hp0/10", "_UIManager/NewPauseMenuScreen/Container/Controls/ContinueButton"):
            with self.subTest(selected=selected), self.assertRaises(StopInput):
                submit(now=frame(2, selected=selected))
        for mode in ("CUTSCENE", "PLAYING/pause", "LOADING", "EXITING"):
            with self.assertRaises(StopInput):
                submit(now=frame(2, mode=mode))

    def test_missing_fields_are_not_idle(self):
        for key in ("key", "current", "remaining", "id", "frame", "connected", "scene", "state", "autoPaused", "xy"):
            q = frame(2)
            del q[key]
            with self.subTest(key=key), self.assertRaises(StopInput):
                submit(now=q)

    def test_present_character_and_matching_state_are_required(self):
        for state in (ROOM + " PLAYING ", "Other PLAYING 1.00,2.00 hp8/10 silk8", ROOM + " PLAYING hp0/10 silk9"):
            with self.assertRaises(StopInput):
                submit(now=frame(2, state=state))
        with self.assertRaises(StopInput):
            submit(None)

    def test_guarded_room_and_command_limits(self):
        for cmd in ("", "20:j", "20:j " + HERE, HERE + "here=Other 20:j", HERE + "halt", HERE + "menu 80:z",
                    HERE + "20:jp", HERE + "20:i", HERE + "20:*p", HERE + "20:@..", HERE + "0:r", HERE + "45001:r",
                    HERE + "45000:r 15001:-", HERE + "20:j " * 1500):
            with self.subTest(cmd=cmd[:80]), self.assertRaises(StopInput):
                submit(cmd)

    def test_same_frame_plan_is_allowed_but_requires_a_fresh_submission(self):
        check_plan(frame(2), frame(2))
        check_plan(frame(1), frame(2, xy="15.00,6.25"))
        check_plan(paused(1, True), paused(2, True))
        for new in (frame(2, xy="15.01,6.25"), frame(2, xy="NaN,1"), frame(2, xy="0,inf"), frame(2, id="foreign"),
                    frame(2, key="p"), frame(2, remaining=1), frame(0), paused(2), paused(2, True)):
            with self.assertRaises(StopInput):
                check_plan(frame(1), new)
        with self.assertRaises(StopInput):
            check_plan(paused(1), paused(2))
        with self.assertRaises(StopInput):
            check_plan(paused(1, True), paused(2, True, xy="20.01,5.25"))
        with self.assertRaises(StopInput):
            check_plan(frame(1), frame(2), max_drift=float("nan"))


if __name__ == "__main__":
    unittest.main()
