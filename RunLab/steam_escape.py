"""Wait for both steam vents to finish firing before one normal dash."""
import argparse
import re
import shutil
import time
from pathlib import Path

ROOM = "Bay_Ship_08"
DASH = {
    "single": "trace check=134.52,137.39,83.22,83.96,5,1 1130:rc:x>147.56 1175:~153.78 345:-",
    "double": "trace check=153.05,155.17,83.22,83.96,1,1 1130:rc:x>168.55 930:~172.43 162:-",
}

def phase(fsms, shapes):
    controls = {}
    for row in fsms.splitlines():
        match = re.fullmatch(r"(157\.69|160\.60),82\.39 Base/steam_vent_single \(([12])\)\|Control\|(.+)", row)
        if match:
            if match[2] in controls or ((match[1] == "157.69") != (match[2] == "1")):
                return "unknown"
            controls[match[2]] = match[3]
    if len(controls) != 2 or len(set(controls.values())) != 1:
        return "unknown"
    boxes = [row for row in shapes.splitlines()
             if "Base/steam_vent_single (" in row and row.endswith("/Damager")]
    if (controls["1"] == "Attack" and len(boxes) == 2 and
            all(any(f"Base/steam_vent_single ({n})/" in row for row in boxes) for n in (1,2))):
        return "firing"
    if controls["1"] == "Re-Idle" and not boxes:
        return "cleared"
    return "unknown"

def single_phase(fsms, shapes):
    states = [row.rsplit("|", 1)[1] for row in fsms.splitlines()
              if row.startswith("142.55,82.39 Base/steam_vent_single|Control|")]
    boxes = [row for row in shapes.splitlines() if row.endswith("Base/steam_vent_single/Damager")]
    if states == ["Attack"] and len(boxes) == 1:
        return "firing"
    if states == ["Re-Idle"] and not boxes:
        return "cleared"
    return "unknown"

def dash(ledge, recovery):
    import controller as c
    epoch = c.session_epoch()
    active = None
    start = time.monotonic()
    for _ in range(55):
        if time.monotonic() - start > 5.2:
            break
        with c.request("scan room bag read=HeroCorpse,respawn,destroyedBayGalleonEngine status",
                       epoch=epoch, expect=ROOM) as (reply, stamp):
            q = c.data("status", since_ns=stamp)
            p = c.data("progress", since_ns=stamp)
            r = c.data("room", since_ns=stamp)
            tools = c.data("bag", since_ns=stamp)["tools"]
            u,v = map(float,q["xy"].split(","))
            match = re.fullmatch(r"Bay_Ship_08 PLAYING [\d.,]+ hp(\d+)/\d+ silk\d+ geo\d+ Hunter_v3 ok g[<>].*",q["state"])
            returning = (p.get("HeroCorpseScene") == "Bay_Ship_02" and p.get("HeroCorpseMoneyPool", 0) > 0)
            if (not match or int(match[1]) < (7 if recovery else 5 if ledge == "single" else 1)
                    or q["autoPaused"] is not False or q["id"] != reply.split()[0]
                    or (not returning if recovery else p.get("HeroCorpseMoneyPool") != 0)
                    or not p.get("destroyedBayGalleonEngine")
                    or p.get("respawnScene") != ROOM or p.get("respawnMarkerName") != "Death Respawn Marker Escape"
                    or q["scene"] != ROOM or abs(v-83.57) > .25
                    or not (153.1 < u < 155.15 if ledge == "double" else 134.6 < u < 137.35)
                    or q["flags"] != "G" or q["velocity"] != "0.00,0.00" or not r["player"]["hasDash"]
                    or r["movement"] != "native" or r["player"]["mode"] != "Off"
                    or (int(match[1]) < 5 and not any(t["name"] == "Fractured Mask" and t["equipped"]
                                                     and t["uses"] > 0 for t in tools))):
                raise RuntimeError("not ready on the selected steam ledge")
            read_phase = phase if ledge == "double" else single_phase
            state = read_phase(c.read("fsms.txt", since_ns=stamp),c.read("shapes.txt", since_ns=stamp))
            now = time.monotonic()
            if state == "firing":
                active = now
            if state == "cleared" and active is not None and now - active < .34:
                break
    if active is None or state != "cleared" or time.monotonic()-active >= .34:
        raise RuntimeError("no recent steam shutoff edge")
    time.sleep(.045)
    with c.request(DASH[ledge]+" room near scan snap status",observed=q,expect=ROOM,epoch=epoch) as (reply, stamp):
        print(reply.split(" _UIManager")[0])
        dest = Path(__file__).resolve().parent/"proof"/"live"
        dest.mkdir(exist_ok=True, parents=True)
        for file in ("trace.csv","room.json","shapes.txt","fsms.txt","screen.jpg"):
            shutil.copyfile(c.ROOT/file, dest/("steam-"+str(stamp)+"-"+file))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--play", action="store_true", required=True)
    parser.add_argument("ledge", choices=sorted(DASH))
    parser.add_argument("--recovery", action="store_true")
    args = parser.parse_args()
    dash(args.ledge, args.recovery)
