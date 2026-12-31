"""Controller client for an already running local SilkPad session. No keyboard or save APIs."""
from pathlib import Path
import argparse, os, sys, time, json, re
ROOT=Path(os.environ.get("LOCALAPPDATA",Path.home()))/"SilkLab"/"session"
def read(name):
    for _ in range(25):
        try:
            return (ROOT/name).read_text("utf-8-sig").strip()
        except OSError:
            time.sleep(.008)
    raise TimeoutError(f"cannot read {name}")
def data(name="state"):
    return json.loads(read(name+".json"))
def expand(s):
    chunks=[]
    for w in s.split():
        m=re.fullmatch(r'(\d*)([ulrdzjxapbsn])(?:\*(\d+))?',w)
        if m:
            chunks += [f"{m[1] or 65}:{m[2]} 144:-"]*int(m[3] or 1)
        elif w.isdecimal():
            chunks.append(w+":-")
        else:
            chunks.append(w)
    return " ".join(chunks)
def protect_menu(cmd,now):
    if "menu" in cmd.split() or not re.search(r"(?:^| )\d+:",cmd):
        return cmd
    view=now["state"]
    if "PAUSED" in view or "/pause" in view:
        if not now.get("autoPaused") or not re.search(r"/NewPauseMenuScreen/Container/Controls/(?:Options|Continue)Button$",view):
            raise RuntimeError("Manual menu, no input sent")
        if view.endswith("/OptionsButton"):
            return "menu 77:p 660:-:ready 57:- "+cmd
    return cmd
def play(line, *,expect=None,show=True):
    if not (ROOT/"session.on").exists():raise RuntimeError('SilkPad is not armed')
    if expect:
        now=data()
        if now["scene"]!=expect:raise RuntimeError('unexpected room '+now['state'])
        line=f"here={expect} "+line
    cmd=protect_menu(expand(line),data())
    ident=f"p{time.time_ns()%100000000000000:x}"
    tmp=ROOT/(ident+".part")
    tmp.write_text(ident+" "+cmd,"utf-8")
    ctrl=ROOT/"control.txt"
    if ctrl.exists():raise RuntimeError('previous command outstanding')
    tmp.rename(ctrl)
    due=time.monotonic()+5+sum(int(n)/1000 for n in re.findall(r'(?:^| )(\d+):',cmd))
    while time.monotonic()<due:
        time.sleep(.024)
        try:
            resp=(ROOT/'done.txt').read_text(encoding='utf-8-sig').strip()
            if not resp.startswith(ident+" "):continue
            if any(ident+" "+word in resp for word in ["safety","error","wrong room","input timeout","manual menu"]):
                raise RuntimeError(resp)
            if 'snap' in cmd.split() and (ROOT/'screen.txt').read_text(encoding='utf-8-sig').strip()!=ident:continue
            if show:print(resp.split(" _UIManager")[0],flush=True)
            return resp
        except OSError:
            continue
    raise TimeoutError(ident)
if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('command',nargs='*')
    cli.add_argument('--room')
    args=cli.parse_args()
    if args.command: play(' '.join(args.command),expect=args.room)
    else: print(data()['state'])
