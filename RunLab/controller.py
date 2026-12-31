"""Bounded SilkPad file client. No native keyboard, game or save APIs."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid

from Auto.guard import StopInput, check_plan, check_submission

ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SilkLab" / "session"
_FRAME_WAIT = 0.80
_REPLY_SLACK = 5.0
_ERRORS = ("safety", "error", "wrong room", "input timeout", "manual menu", "route stopped")


if os.name == "nt":
    import ctypes
    from ctypes import wintypes as w
    import msvcrt

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _acquire = _kernel.CreateFileW
    _acquire.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
    _acquire.restype = w.HANDLE

    def _windows_fd(path, *, withdrawing=False):
        # Ordinary reads allow File.Replace to proceed. Only withdrawal requests DELETE.
        access = 0x80000000 | (0x10000 if withdrawing else 0)
        sharing = 1 if withdrawing else 7  # FILE_SHARE_READ or read/write/delete
        handle = _acquire(str(path), access, sharing, None, 3, 0, None)  # OPEN_EXISTING
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            _kernel.CloseHandle(w.HANDLE(handle))
            raise


def _open_snapshot(path):
    if os.name == "nt":
        return os.fdopen(_windows_fd(path), "r", encoding="utf-8-sig")
    return path.open(encoding="utf-8-sig")


def read(name, *, since_ns=None):
    for _ in range(25):
        try:
            with _open_snapshot(ROOT / name) as handle:
                if since_ns is not None and os.fstat(handle.fileno()).st_mtime_ns < since_ns:
                    raise StopInput("stale observation " + name)
                return handle.read().strip()
        except OSError:
            time.sleep(.008)
    raise TimeoutError(f"cannot read {name}")


def data(name="state", *, since_ns=None):
    return json.loads(read(name + ".json", since_ns=since_ns))


def expand(s):
    chunks = []
    for word in s.split():
        m = re.fullmatch(r"([0-9]*)([ulrdzjxapbsn])(?:\*([0-9]+))?", word)
        if m:
            count = int(m[3] or 1)
            if not 1 <= count <= (1500 - len(chunks)) // 2:
                raise ValueError("unbounded repetition")
            chunks.extend([f"{m[1] or 65}:{m[2]}", "144:-"] * count)
        elif word.isdecimal():
            chunks.append(word + ":-")
        else:
            chunks.append(word)
        if len(chunks) > 1500:
            raise ValueError("command exceeds SilkPad queue")
    return " ".join(chunks)


def session_epoch(expected=None):
    """Pin the arm file throughout a route, including time spent planning."""
    try:
        st = (ROOT / "session.on").stat()
    except FileNotFoundError:
        raise StopInput("SilkPad is not armed") from None
    token = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
    if expected is not None and token != expected:
        raise StopInput("session changed")
    try:
        stopped = (ROOT / "disconnected.txt").stat().st_mtime_ns
    except FileNotFoundError:
        return token
    if stopped >= st.st_mtime_ns:
        raise StopInput("SilkPad disconnected")
    return token


@contextmanager
def _lease(epoch):
    # Kernel locks are released on process exit. Never unlink another client's lock file.
    epoch = session_epoch(epoch)
    with (ROOT / "controller.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise StopInput("another controller owns this session") from error
        session_epoch(epoch)
        yield epoch


def _frame():
    for attempt in range(6):
        try:
            with _open_snapshot(ROOT / "state.json") as handle:
                stamp = os.fstat(handle.fileno()).st_mtime_ns
                state = json.load(handle)
            break
        except (PermissionError, FileNotFoundError):
            if attempt == 5:
                raise
            time.sleep(.005)
    age = (time.time_ns() - stamp) / 1e9
    if not isinstance(state, dict) or not 0 <= age <= 1:
        raise StopInput("stale or invalid state")
    return state, age


def _preflight(epoch, before, deadline, *, follow_status=False):
    until = time.monotonic() + _FRAME_WAIT
    if deadline is not None:
        until = min(until, deadline)
    while time.monotonic() < until:
        session_epoch(epoch)
        if (ROOT / "control.txt").exists():
            raise StopInput("previous command outstanding")
        now, age = _frame()
        if now.get("frame", -1) > before.get("frame", -1):
            return now, age
        # A same-frame rewrite cannot authorise input, but can revoke it.
        if follow_status and now.get("frame") == before.get("frame"):
            check_plan(before, now)
        time.sleep(.012)
    raise StopInput("no new frame before deadline")


def _publish(staged, target):
    # Windows rename fails on collision. POSIX rename would overwrite an existing request.
    if os.name == "nt":
        staged.rename(target)
    else:
        os.link(staged, target)


def _withdraw_windows(target, payload, identity):
    """Pin the file across comparison and delete, even with legacy writers."""
    fd = _windows_fd(target, withdrawing=True)
    with os.fdopen(fd, "rb") as stream:
        if not os.path.samestat(os.fstat(fd), identity) or stream.read() != payload:
            return
        disposition = ctypes.c_ubyte(1)
        mark = _kernel.SetFileInformationByHandle
        mark.argtypes = (w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD)
        mark.restype = w.BOOL
        # FileDispositionInfo = 4. The verified file is removed when this handle closes.
        if not mark(msvcrt.get_osfhandle(fd), 4, ctypes.byref(disposition), ctypes.sizeof(disposition)):
            raise ctypes.WinError(ctypes.get_last_error())


def _cancel_pending(target, payload, identity):
    """Only withdraw this exact, still unconsumed request under our client lock."""
    try:
        if os.name == "nt":
            for attempt in range(5):
                try:
                    return _withdraw_windows(target, payload, identity)
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(.005)
        with target.open("rb") as handle:
            if not os.path.samestat(os.fstat(handle.fileno()), identity) or handle.read() != payload:
                return
        if os.path.samestat(target.stat(), identity):
            target.unlink()
    except FileNotFoundError:
        pass


def _reply(ident, epoch, due, *, snap, pending_check):
    while time.monotonic() < due:
        session_epoch(epoch)
        pending_check()
        try:
            with _open_snapshot(ROOT / "done.txt") as handle:
                resp = handle.read().strip()
            if resp.startswith(ident + " "):
                body = resp[len(ident) + 1:]
                if any(body == item or body.startswith(item + " ") for item in _ERRORS):
                    raise StopInput(resp)
                matched = True
                if snap:
                    with _open_snapshot(ROOT / "screen.txt") as handle:
                        matched = handle.read().strip() == ident
                if matched:
                    session_epoch(epoch)
                    return resp
        except (FileNotFoundError, PermissionError):
            pass
        time.sleep(min(.024, max(0, due - time.monotonic())))
    raise TimeoutError("missing acknowledgement " + ident)


@contextmanager
def request(line, *, expect=None, observed=None, epoch=None, deadline=None,
            resume_at=None, scope=None, selected=None, at=None, follow_status=False):
    """Keep the lease until the caller has read this request's observation files."""
    if follow_status and (observed is None or epoch is None or scope is not None or resume_at is not None):
        raise StopInput("need an acknowledged gameplay observation")
    with _lease(epoch) as epoch:
        before, _ = _frame()
        if follow_status:
            # A same-batch status at the very end of our last action can precede
            # the next periodic frame. Never use it to cross a menu or an epoch.
            receipt = read("done.txt")
            previous_id, _, result = receipt.partition(" ")
            result = result.strip()
            if observed != data("status") or previous_id != observed["id"] or not result:
                raise StopInput("last batch changed")
            if any(result == item or result.startswith(item + " ") for item in _ERRORS):
                raise StopInput(receipt)
            if before["frame"] >= observed["frame"]:
                check_plan(observed, before)
            before = observed
        scene = before.get("scene") if expect is None else expect
        if not scene or not isinstance(scene, str) or len(scene.split()) != 1:
            raise StopInput("room unavailable")
        cmd = expand("here=" + scene + " " + line)
        if expect is None and ("menu" in cmd.split() or any(":" in w for w in cmd.split())):
            raise StopInput("specify --room for input")
        ident = "p" + uuid.uuid4().hex
        payload = (ident + " " + cmd).encode("utf-8")
        staged, target = ROOT / (ident + ".part"), ROOT / "control.txt"
        out = staged.open("xb")
        try:
            with out:
                out.write(payload)
            identity = staged.stat()
            now, age = _preflight(epoch, before, deadline, follow_status=follow_status)
            def verify(first, latest, age_s, *, pending):
                if observed is not None:
                    check_plan(observed, latest)
                session_epoch(epoch)
                check_submission(cmd, first, latest, scene=scene, age_s=age_s, armed=True,
                                 disconnected=False, pending=pending, resume_at=resume_at,
                                 scope=scope, selected=selected, at=at)

            verify(before, now, age, pending=target.exists())
            duration = sum(int(n) for n in re.findall(r"(?:^| )([0-9]+):", cmd)) / 1000
            def pending_check():
                # Recheck a changed frame only while our own request is still queued.
                if not duration or not target.exists():
                    return
                latest, elapsed = _frame()
                if latest.get("frame") == now["frame"] or latest.get("id") == ident:
                    return
                try:
                    own = os.path.samestat(target.stat(), identity)
                except FileNotFoundError:
                    return
                if own:
                    verify(now, latest, elapsed, pending=False)

            if follow_status and (read("done.txt") != receipt or data("status") != observed):
                raise StopInput("last batch changed")
            budget = _REPLY_SLACK + duration + (.80 if duration and now["autoPaused"] else 0)
            due = time.monotonic() + budget
            if deadline is not None and not due <= deadline:
                raise StopInput("insufficient time for command and acknowledgement")
            session_epoch(epoch)
            try:
                _publish(staged, target)
                resp = _reply(ident, epoch, due, snap="snap" in cmd.split(), pending_check=pending_check)
            except BaseException:
                _cancel_pending(target, payload, identity)
                raise
            yield resp, identity.st_mtime_ns
            session_epoch(epoch)
        finally:
            staged.unlink(missing_ok=True)


def play(line, *, expect=None, show=True, **options):
    with request(line, expect=expect, **options) as (resp, _):
        if show:
            print(resp.split(" _UIManager")[0], flush=True)
        return resp


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("command", nargs="*")
    cli.add_argument("--room")
    cli.add_argument("--resume-at", metavar="X,Y", help="one authorised ContinueButton handoff")
    cli.add_argument("--scope", choices=("exit", "bench", "dialogue"))
    cli.add_argument("--selected", help="exact selected object path from the current state")
    cli.add_argument("--at", metavar="X,Y", help="exact location for a native prompt with no selection")
    args = cli.parse_args()
    if not args.command:
        print(data()["state"])
        return
    play(" ".join(args.command), expect=args.room, resume_at=args.resume_at,
         scope=args.scope, selected=args.selected, at=args.at)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit("STOP " + str(error))
