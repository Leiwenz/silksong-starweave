"""One guarded traversal after a live flame collider trailing edge."""
import argparse
import re
import shutil
import time
from pathlib import Path

ROOM = "Bay_Ship_07"
# Safe landing, watched vent group, x bounds, offset in milliseconds, game buttons.
PASSES = {
    "hatch": (144.10, 51.57, "top L", 138.00, 142, 0, "458:lc 141:r 112:~134.00 418:j 60:- 231:j 176:uja 263:r 367:lj 80:l 370:rj 86:r 357:lj 235:l"),
    "west": (128.92, 21.57, "bot L L", 109.6, 112, 0, "1860:lc:x<109.15 248:~106.13 74:- 294:j 149:lj 392:l"),
    "up": (152.09, 21.57, "mid", 120, 135, 1190, "3650:%40.45 543:- 1193:lc:x<141.55 495:~138.95 306:~138.94 129:-"),
    "east": (169.95, 21.57, "bot R", 153, 169, 0,
             "1280:lc:x<154.58 616:~152.24 297:~152.09 151:-"),
}

def active(lines, group, lo, hi):
    markers = set()
    for row in lines.splitlines():
        if (not row.startswith("Attack* ") or not row.endswith("/hero_damager")
                or f"/flame vent sequence {group}/" not in row or "/galleon_flame_vent " not in row):
            continue
        left, right = (float(v.split(",")[0]) for v in row.split()[1:3])
        if left < hi and right > lo:
            markers.add(left)
    return markers

def check(q, receipt, x, y):
    hit = re.fullmatch(r"Bay_Ship_07 PLAYING [\d.,]+ hp(\d+)/\d+ silk(\d+) geo\d+ Hunter_v3 ok g[<>].*", q["state"])
    if (not hit or int(hit[1]) < 5 or int(hit[2]) < 2 or q["autoPaused"] is not False
            or q["scene"] != ROOM or q["id"] != receipt or q["flags"] != "G"
            or q["velocity"] != "0.00,0.00" or q["connected"] is not True):
        raise RuntimeError("need healthy, stationary, grounded Hunter in the furnace")
    u, v = map(float, q["xy"].split(","))
    if not (abs(u - x) < .69 and abs(v - y) < .4):
        raise RuntimeError("wrong vent position")

def cross(name):
    import controller as c
    from Auto.runner import validate
    x, y, group, lo, hi, offset, steps = PASSES[name]
    wait = f"{offset}:- " if offset else ""
    line = validate(f"here={ROOM} trace check={x-.7:.2f},{x+.7:.2f},{y-.45:.2f},{y+.45:.2f},5,1 "+wait+steps, ROOM)
    epoch = c.session_epoch()
    started = time.monotonic()
    was_active = False
    for _ in range(70):
        if time.monotonic()-started >= 6:
            break
        with c.request("scan read=HeroCorpseMoneyPool,HasBayGalleonMap,destroyedBayGalleonEngine status",
                       expect=ROOM, epoch=epoch) as (reply, stamp):
            q = c.data("status", since_ns=stamp)
            check(q, reply.split()[0], x, y)
            p = c.data("progress", since_ns=stamp)
            if (p.get("HeroCorpseMoneyPool") != 0 or p.get("HasBayGalleonMap") is not True
                    or p.get("destroyedBayGalleonEngine") is not False):
                raise RuntimeError("invalid ship progress or missing cocoon")
            flames = active(c.read("shapes.txt", since_ns=stamp), group, lo, hi)
            if was_active and not flames:
                break
            was_active = bool(flames)
    else:
        raise RuntimeError("no trailing edge")
    if time.monotonic()-started >= 6 or flames or not was_active:
        raise RuntimeError("no fresh trailing edge")
    time.sleep(.043)
    with c.request(line+" room near scan read=HeroCorpse,respawn,Galleon snap status",
                   expect=ROOM, epoch=epoch, observed=q) as (reply, stamp):
        print(reply.split(" _UIManager")[0])
        dest = Path(__file__).resolve().parent/"proof"/"live"
        dest.mkdir(exist_ok=True, parents=True)
        for file in ("trace.csv", "near.json", "room.json", "fsms.txt", "shapes.txt", "progress.json", "screen.jpg"):
            shutil.copyfile(c.ROOT/file, dest/("vent-"+name+"-"+str(stamp)+"-"+file))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("passage", choices=sorted(PASSES))
    parser.add_argument("--play", action="store_true", required=True)
    cross(parser.parse_args().passage)
