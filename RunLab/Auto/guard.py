"""Pure preflight checks for SilkPad 1.2.1. No files, timers, or controller imports."""
import math
import re
from collections.abc import Mapping


class StopInput(RuntimeError):
    """Stop the route and obtain a new observation before deciding what to do."""


_CONTINUE = "/NewPauseMenuScreen/Container/Controls/ContinueButton"
_IDLE_CONTINUE = "_UIManager/UICanvas" + _CONTINUE
_PAUSE_EXIT = "_UIManager/UICanvas/NewPauseMenuScreen/Container/Controls/ExitButton"
_FORBIDDEN = re.compile(
    r"ClearSave|Delete|Erase|SaveProfile|SaveSlot|SlotSelect|ProfileSelect|SelectProfile|LoadGame|NewGame|"
    r"TitleScreen|MainMenu|TitleMenu|Menu_Title|Settings|Remap|Options(?:Menu|Screen)|KeyBind",
    re.I,
)
_BLOCKED = re.compile(_FORBIDDEN.pattern + r"|Options|Quit|ExitTo|ExitButton|Inventory", re.I)
_SENSOR = re.compile(r"room|near|map|scan|journal|fish|bag|switches|status|snap|waters(?:=[012])?|read=[A-Za-z0-9_,]+")
_N = r"-?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
_CHECK = re.compile(rf"check={_N}(?:,{_N}){{3,5}}")
_STEP = re.compile(r"([0-9]{1,5}):([^:]+)(?::[A-Za-z0-9_=<>.-]+)?")
_ACTION = re.compile(
    rf"-|[lrudjacbsnfvzx]+|\*[lrudjcas]*|![a-z]*|%(?:{_N})?|[~@]{_N}(?:,{_N}(?:,[rcalv]+)?)?|\?[a-z,]+"
)


def _finite(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _idle(q, scene):
    if not isinstance(q, Mapping) or q.get("connected") is not True:
        raise StopInput("not connected")
    if not isinstance(scene, str) or not scene or q.get("scene") != scene:
        raise StopInput("unexpected room")
    if q.get("current") != "" or q.get("key") != "" or type(q.get("remaining")) is not int or q["remaining"]:
        raise StopInput("pending or held input")
    if type(q.get("frame")) is not int or q["frame"] < 0 or not isinstance(q.get("id"), str):
        raise StopInput("incomplete frame")


def _pair(a, b, scene):
    _idle(a, scene)
    _idle(b, scene)
    if b["id"] != a["id"] or b["frame"] < a["frame"]:
        raise StopInput("another request or session intervened")


def _position(q):
    xy = q.get("xy")
    if not isinstance(xy, str) or not re.fullmatch(rf"{_N},{_N}", xy):
        raise StopInput("missing position")
    pos = tuple(map(float, xy.split(",")))
    if not all(map(math.isfinite, pos)):
        raise StopInput("invalid position")
    return pos


def _selection(view):
    match = re.search(r" (?:ok|lock) (?:g|air)[<>](?: (?:atk|swim|sprint))* (.*)$", view)
    return match[1].strip() if match else ""


def _active_view(q):
    """Unity can retain exactly this old selection after returning to play."""
    view = q.get("state")
    if (isinstance(view, str) and q.get("autoPaused") is False
            and view.startswith(q["scene"] + " PLAYING ") and view.endswith(" " + _IDLE_CONTINUE)
            and _selection(view) == _IDLE_CONTINUE
            and not re.search(r"\bPAUSED\b|/pause\b", view, re.I)):
        return view[:-len(_IDLE_CONTINUE)]
    return view


def _mode(q):
    scene, view = q["scene"], _active_view(q)
    if scene.startswith(("Pre_Menu", "Menu_", "End_Game")) or not isinstance(view, str):
        raise StopInput("not a gameplay room")
    if _BLOCKED.search(view) or re.search(r"\b(?:dead|hazard|trans|hp0/)", view):
        raise StopInput("unsafe screen or character state")
    if not re.search(r" hp[1-9][0-9]*/[1-9][0-9]* ", view):
        raise StopInput("no active character")
    _position(q)
    if (view.startswith(scene + " PLAYING ") and not re.search(
            r"\bPAUSED\b|/pause|PauseMenu|ContinueButton|/(?:BenchMenu|ToolMenu|CrestMenu)", view, re.I)):
        if q.get("autoPaused") is False:
            return "playing"
    if view.startswith(scene + " PAUSED/pause ") and view.endswith(_CONTINUE):
        if type(q.get("autoPaused")) is bool:
            return "auto" if q["autoPaused"] else "manual"
    raise StopInput("unresolved pause or game transition")


def check_plan(observed, now, *, max_drift=2.5):
    """Compare the last status sensor (must be last in its batch) to live state."""
    if not isinstance(observed, Mapping):
        raise StopInput("missing observation")
    _pair(observed, now, observed.get("scene"))
    mode = _mode(observed)
    if mode == "manual" or mode != _mode(now):
        raise StopInput("manual pause or changed controls")
    if _selection(_active_view(observed)) != _selection(_active_view(now)):
        raise StopInput("changed selection during planning")
    if not _finite(max_drift) or max_drift < 0 or math.dist(_position(observed), _position(now)) > max_drift:
        raise StopInput("position changed")


def _kind(expanded, scene):
    if not isinstance(expanded, str):
        raise StopInput("missing command")
    words = expanded.split()
    if not words or len(words) > 1500:
        raise StopInput("empty or truncated request")
    here = "here=" + scene
    menu = total = 0
    pressed = []
    for word in words:
        if word == here or _SENSOR.fullmatch(word):
            continue
        if word == "menu":
            menu += 1
            continue
        if word in ("normal", "safe", "trace", "endtrace") or _CHECK.fullmatch(word):
            continue
        step = _STEP.fullmatch(word)
        if not step or not 1 <= int(step[1]) <= 45000:
            raise StopInput("unknown or unbounded action")
        if step[2] == "p":
            if total or int(step[1]) > 120 or word.count(":") != 1:
                raise StopInput("pause must be a short first action")
        elif not _ACTION.fullmatch(step[2]):
            raise StopInput("not a gameplay action")
        if step[2] != "-":
            pressed.append(step[2])
        total += int(step[1])
    if all(w == here or _SENSOR.fullmatch(w) for w in words):
        return "observe"
    if words[0] != here or not total or total > 60000:
        raise StopInput("need a leading room check and finite input")
    if menu or "p" in pressed:
        if menu > 1 or pressed != ["p"] or total > 2120 or "safe" in words:
            raise StopInput("pause and gameplay must be separate")
        return "resume" if menu else "pause"
    return "action"


_PAUSE_BUTTON = re.compile(
    r"(?:[^/]+/)*NewPauseMenuScreen/Container/Controls/"
    r"(Continue|Options|Quit|QuitToMenu|QuitToTitle|SaveQuit|SaveAndQuit)Button"
)
_EXIT_DIALOG = re.compile(
    r"(?:[^/]+/)*(?:Confirm)?(?:Quit|SaveQuit|SaveAndQuit)(?:ToMenu|ToTitle|Game)?"
    r"(?:Confirm|Prompt|Dialog|Menu|Screen)+(?:/[^/]+)*/(Yes|No|Cancel|Confirm|Quit|SaveAndQuit)Button"
)
_SCOPES = {
    "bench": re.compile(r"(?:^|/)[^/]*(?:Bench|CrestMenu|ToolMenu)[^/]*(?:/|$)", re.I),
    "dialogue": re.compile(r"(?:^|/)[^/]*(?:Dialogue|DialogBox|Conversation|TalkMenu)[^/]*(?:/|$)", re.I),
}


def _explicit_menu(expanded, before, now, scene, scope, selected, at):
    """One human-selected menu action. Never accepted by the route planner."""
    words = expanded.split()
    if (scope not in ("exit", "bench", "dialogue", "equipment") or len(words) < 3 or len(words) > 1500
            or words[:2] != ["here=" + scene, "menu"]):
        raise StopInput("need explicit menu scope and room")
    step = re.fullmatch(r"([1-9][0-9]{0,2}):([lrudzxp])" if scope != "equipment" else
                        r"([1-9][0-9]{0,2}):([lrudzxjiTayw\[\]])", words[2])
    if not step or int(step[1]) > 120:
        raise StopInput("need one short menu action")
    key, wait = step[2], 0
    for word in words[3:]:
        if _SENSOR.fullmatch(word) or word == "normal":
            continue
        match = re.fullmatch(r"([1-9][0-9]{0,3}):-", word)
        if not match:
            raise StopInput("no follow-up key in a menu")
        wait += int(match[1])
    if wait > 2000:
        raise StopInput("menu wait too long")
    view = _active_view(now)
    if _active_view(before) != view or before.get("xy") != now.get("xy"):
        raise StopInput("menu or position changed")
    if any(q.get("autoPaused") is not False for q in (before, now)):
        raise StopInput("unresolved automatic pause")
    if (not isinstance(view, str) or scene.startswith(("Pre_Menu", "Menu_", "End_Game"))
            or _FORBIDDEN.search(view) or re.search(r"\b(?:dead|hazard|trans|hp0/)", view)
            or not re.search(r" hp[1-9][0-9]*/[1-9][0-9]* ", view)):
        raise StopInput("protected screen")
    _position(now)
    playing = view.startswith(scene + " PLAYING ")
    paused = view.startswith(scene + " PAUSED/pause ")
    if scope == "equipment":
        # Only the separate one-key bench client supplies this receipt. Never a route.
        if (not isinstance(selected, tuple) or len(selected) != 3 or at != now["xy"]
                or selected[:2] != (now["id"], now["state"]) or not re.fullmatch(r"p[0-9a-f]{32}", now["id"])
                or not re.search(r" lock air[<>]", view)
                or any(q.get("velocity") != "0.00,0.00" for q in (before, now))
                or re.search(r"Options|Settings|Exit|Quit|Shop|Sell|Buy|Destroy|Discard", view, re.I)):
            raise StopInput("unverified bench frame")
        if (playing and not _selection(view) and selected[2] == "Closed" and key in "iT"):
            return
        if playing and not _selection(view) and selected[2] == "Tools" and key in "lrudzxjiTayw":
            return
        raise StopInput("unexpected equipment screen")
    if not selected:
        # Native prompts may have no EventSystem selection. Require an exact location.
        if (at == now["xy"] and playing and re.search(r" (?:ok|lock) (?:g|air)[<>](?: (?:atk|swim|sprint))* *$", view)
                and not _BLOCKED.search(view) and (key == "p" if scope == "exit" else key in "uzx")):
            return
        raise StopInput("no matching prompt")
    if _selection(view) != selected or (at is not None and at != now["xy"]):
        raise StopInput("unexpected menu selection")
    if scope == "exit" and paused:
        if selected == _PAUSE_EXIT and key in "lrudz":
            return
        button = _PAUSE_BUTTON.fullmatch(selected)
        dialog = _EXIT_DIALOG.fullmatch(selected)
        if button and (key in "lrud" or key == "z" and button[1] not in ("Continue", "Options")):
            return
        if dialog and (key in "lrudx" or key == "z" and dialog[1] in ("Yes", "Confirm", "Quit", "SaveAndQuit")):
            return
    if (scope in _SCOPES and (playing or paused) and key in "lrudzx"
            and not _BLOCKED.search(view) and "PauseMenu" not in view and _SCOPES[scope].search(selected)):
        return
    raise StopInput("menu action outside selected scope")


def check_submission(expanded, before, now, *, scene, age_s, armed, disconnected, pending,
                     resume_at=None, scope=None, selected=None, at=None):
    """Check two fresh idle frames inside the caller's exclusive transaction.

    Pass the exact expanded payload without a request id. age_s is the elapsed
    time since the latest state file was written, not the scene's age. Only an
    explicitly authorised handoff can supply a nonempty exact resume_at string.
    """
    if armed is not True or disconnected is not False or pending is not False:
        raise StopInput("not armed, disconnected, or outstanding request")
    if not _finite(age_s) or not 0 <= age_s <= 1:
        raise StopInput("stale state")
    _pair(before, now, scene)
    if before["frame"] == now["frame"]:
        raise StopInput("no new frame")
    if scope is not None or selected is not None or at is not None:
        if resume_at is not None:
            raise StopInput("separate resume from other menu actions")
        return _explicit_menu(expanded, before, now, scene, scope, selected, at)
    kind = _kind(expanded, scene)
    if kind == "observe" and resume_at is None:
        return
    mode = _mode(before)
    if mode != _mode(now) or _selection(_active_view(before)) != _selection(_active_view(now)):
        raise StopInput("controls changed during preflight")
    if kind == "resume" and mode == "manual" and before["xy"] == now["xy"] == resume_at:
        return
    if kind == "resume" or resume_at is not None or mode == "manual" or (mode == "auto" and kind == "pause"):
        raise StopInput("manual menu or unexpected resume")
