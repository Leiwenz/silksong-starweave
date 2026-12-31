"""Manual, one-key checkpoint control with an exact screenshot receipt."""
import re
import sys
import time
import controller as client
from Auto.guard import StopInput

def one(room, receipt, key):
    epoch=client.session_epoch()
    now=time.time_ns()
    files=["screen.jpg","screen.txt","status.json","done.txt"]
    if not all(0 <= now-(client.ROOT / f).stat().st_mtime_ns < 90_000_000_000 for f in files):
        raise StopInput("obtain a new screenshot")
    q=client.data("status")
    if (not re.fullmatch(r"p[0-9a-f]{32}",receipt) or not re.fullmatch(r"[lrudzx]",key)
            or q["scene"]!=room or q["id"]!=receipt or q["key"] or q["current"] or q["remaining"]
            or client.read("screen.txt")!=receipt or client.read("done.txt")!=receipt+"  "+q["state"].rstrip()):
        raise StopInput("invalid screenshot or current selection")
    client.play(f"menu 73:{key} 925:- snap status",expect=room,scope="checkpoint",epoch=epoch,
                selected=(receipt,q["state"],q["autoPaused"]),at=q["xy"])

if __name__=="__main__":
    try:
        one(*sys.argv[1:])
    except (OSError, RuntimeError, ValueError) as e:
        sys.exit("STOP "+str(e))
