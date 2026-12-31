"""One reviewed key on a resting bench. No route support or guessed confirmations."""
import argparse
import re
import time

import controller as client
from Auto.guard import StopInput


OBSERVE = "room scan bag read=atBench,respawn,HeroCorpse,Seafarer snap status"


def checked(q, ident, scene, done, screen, progress, fsms, bag):
    if (not re.fullmatch(r"p[0-9a-f]{32}", ident) or q.get("id") != ident or screen != ident
            or q.get("scene") != scene or done != ident + "  " + q["state"].rstrip()
            or progress.get("atBench") is not True or progress.get("respawnScene") != scene
            or not progress.get("respawnMarkerName")
            or progress["respawnMarkerName"] + "|Bench Control|Resting" not in fsms
            or not bag.get("CurrentCrestID") or (" " + bag["CurrentCrestID"] + " lock air") not in q["state"]):
        raise StopInput("need a current screenshot of a resting bench")
    inventory = re.findall(r"Inventory\|Inventory Control\|([^\r\n]+)", fsms)
    if len(inventory) != 1:
        raise StopInput("ambiguous inventory")
    panel = inventory[0].strip()
    if panel == "Opened" and "Inventory/Tools|UI Tools|" in fsms:
        panel = "Tools"
    elif (panel == "Opened" and "Inventory/Inv|UI Inventory|Activate" in fsms
          and "Inventory/Inv|Inventory Proxy|Accept Input" in fsms):
        panel = "Items"
    elif panel != "Closed":
        raise StopInput("unexpected inventory panel")
    return ident, q["state"], panel


def one(scene, ident, key):
    if not re.fullmatch(r"[lrudzxjiTayw\[\]]", key):
        raise StopInput("one equipment key only")
    epoch = client.session_epoch()
    stamp = time.time_ns()
    for name in ("status.json", "screen.jpg", "screen.txt", "done.txt", "progress.json", "fsms.txt", "bag.json"):
        if not 0 <= stamp - (client.ROOT / name).stat().st_mtime_ns <= 90_000_000_000:
            raise StopInput("refresh the bench observation")
    q = client.data("status")
    selected = checked(q, ident, scene, client.read("done.txt"), client.read("screen.txt"),
                       client.data("progress"), client.read("fsms.txt"), client.data("bag"))
    client.play(f"menu 79:{key} 880:- {OBSERVE}", expect=scene, epoch=epoch,
                scope="equipment", selected=selected, at=q["xy"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("scene")
    parser.add_argument("screenshot")
    parser.add_argument("key")
    args = parser.parse_args()
    try:
        one(args.scene, args.screenshot, args.key)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, "STOP " + str(error) + "\n")
