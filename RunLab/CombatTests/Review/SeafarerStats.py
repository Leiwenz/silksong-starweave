"""Offline Seafarer movement and damage measurements from curated Fort 08 records.

No command or recording is sent to the game. Timestamps are local to each CSV.
Only named files are read. Descriptive statistics do not attribute a source to
an HP event, nor do they treat a sampled key state as proof of action execution.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

LIVE = Path(__file__).resolve().parents[2] / "proof/live"
BASE = (
    "trial2", "evade1", "wave1a", "wave1b", "wave1c", "wave1d", "wave1e", "wave1f", "wave2a",
    "retrieve", "spear", "spear2", "fly2", "climbhit", "airshot", "finish-cannon", "duel2", "duel2b",
    "down2", "airpull", "canon3", "hulk1", "hulk2", "rec2", "rec2b", "twinspear", "spearthird",
    "fin1", "3rush", "crossw2", "3close", "3melee", "3spear2", "cannonhunt1", "cannonhunt2",
    "3last", "3sky", "recover3", "4shoot1", "evasion", "4shoot2", "4slash",
    "4finish", "4finishb", "4finishc", "w2spawn",
    "4spear3", "4jump", "4jumphit",
)
HEAVY = ("4sky", "4prepare", "hulkshot1", "hulkprep", "hulkjump1", "hulkescape",
         "hulkescape2", "hulkhop", "hulkpogo")
FIFTH = ("5retrieve", "5retrieveb", "5turn", "5double", "5spawn", "5eliminate", "5canon1",
         "5chase1", "5evade", "5charge", "5avoid2", "5end2")
SIXTH = ("6recover", "6double", "6triple", "6f4", "6attack1", "6attack2", "6attack3", "6sky",
         "6sky2", "6skyspear", "6f", "6dash2", "6hulkstart", "6hulkopen", "6evade1", "6evade2")
ATTEMPT_STARTS = {"trial2", "retrieve", "rec2", "recover3", "5retrieve", "6recover", "7open"}
ROOM_COUNTER = re.compile(r"star=None knots=0/3 " +
                          " ".join(k + r"=[0-9]{1,8}" for k in "swings shots hits cuts kills guards bursts walls".split()) +
                          r" live=0")
HEADER = "ms,key,x,y,vx,vy,hp,silk,flags".split(",")


def require(ok: bool, note: str) -> None:
    if not ok:
        raise ValueError(note)


@dataclass(frozen=True)
class Point:
    ms: int
    key: str
    x: float
    y: float
    vx: float
    vy: float
    hp: int
    silk: int
    flags: str


def parse(rows) -> list[Point]:
    reader = csv.DictReader(rows)
    require(reader.fieldnames == HEADER, "trace schema")
    out = []
    for row in reader:
        require(None not in row and None not in row.values(), "trace row")
        point = Point(int(row["ms"]), row["key"], *[float(row[k]) for k in ("x", "y", "vx", "vy")],
                      int(row["hp"]), int(row["silk"]), row["flags"])
        require(0 <= point.hp < 100 and 0 <= point.silk < 100 and
                all(math.isfinite(x) and abs(x) < 10000 for x in (point.x, point.y, point.vx, point.vy)),
                "trace player state")
        require(-25 <= point.ms <= 600000 and (not out or point.ms > out[-1].ms), "trace clock")
        require(re.fullmatch("[a-zA-Z]*", point.key) is not None and
                re.fullmatch("[GJ2DRAWCSHB!FVP]*", point.flags) is not None, "trace flags")
        out.append(point)
    require(bool(out), "empty trace")
    return out


def load(base: Path, label: str):
    require(re.fullmatch(r"[a-z0-9-]{1,24}", label) is not None and
            not re.search(r"[0-9]{8,}", label), "invalid sample label")
    stem = f"fort08-{label}"
    with (base / f"{stem}.csv").open(encoding="utf-8-sig", newline="") as stream:
        points = parse(stream)
    room = json.loads((base / f"{stem}-room.json").read_text(encoding="utf-8-sig"))
    state = re.search(r" hp([0-9]{1,2})/[0-9]{1,2} silk([0-9]{1,2}) geo[0-9]+ Seafarer ", room["state"])
    require(room["scene"] == "Bay_Fort_08" and state is not None, "not a Seafarer snapshot")
    require(ROOM_COUNTER.fullmatch(room["weave"]) is not None, "unexpected weave state")
    return points, room, tuple(map(int, state.groups()))


def edges(rows: list[Point], symbol: str, attr: str) -> list[int]:
    return [i for i, point in enumerate(rows) if symbol in getattr(point, attr) and
            (i == 0 or symbol not in getattr(rows[i - 1], attr))]


def changes(rows, field):
    return [(i, getattr(b, field) - getattr(a, field)) for i, (a, b) in enumerate(zip(rows, rows[1:]), 1)
            if getattr(a, field) != getattr(b, field)]


def summary(values):
    return {"count": len(values), "min": min(values), "median": round(median(values), 4),
            "max": max(values)} if values else {"count": 0}


def measure(rows):
    hp = changes(rows, "hp")
    silk = changes(rows, "silk")
    # Adjacent one-point ticks without recoil in between are reported as an
    # observed pair. This grouping does not claim that a single enemy caused both.
    groups = []
    for index, amount in hp:
        if amount > 0:
            continue
        if groups and len(groups[-1]) == 1 and amount == -1 and groups[-1][0][1] == -1:
            prior = groups[-1][0][0]
            if rows[index].ms - rows[prior].ms <= 450 and all(
                    "!" not in p.flags and p.hp == rows[prior].hp for p in rows[prior:index]):
                groups[-1].append((index, amount))
                continue
        groups.append([(index, amount)])
    hurt = []
    for j, episode in enumerate(groups):
        first, last = episode[0][0], episode[-1][0]
        stop = groups[j + 1][0][0] if j + 1 < len(groups) else len(rows)
        begin = next((i for i in range(last, stop) if "!" in rows[i].flags and (not i or "!" not in rows[i - 1].flags)), None)
        end = None if begin is None else next((i for i in range(begin + 1, stop) if "!" not in rows[i].flags), None)
        hurt.append({"at_ms": rows[first].ms, "loss": -sum(d for _, d in episode),
                     "pair_ms": rows[last].ms - rows[first].ms if len(episode) > 1 else None,
                     "recoil_after_last_ms": None if begin is None else rows[begin].ms - rows[last].ms,
                     "recoil_clear_after_last_ms": None if end is None else rows[end].ms - rows[last].ms})
    attempts = []
    for key, required in (("f", -4), ("s", -1), ("b", -9)):
        presses = edges(rows, key, "key")
        for j, i in enumerate(presses):
            if rows[i].hp <= 0:
                continue
            stop = presses[j + 1] if j + 1 < len(presses) else len(rows)
            delay = next((rows[k].ms - rows[i].ms for k, d in silk if i <= k < stop and d == required
                          and rows[k].hp > 0 and rows[k].ms - rows[i].ms <= 500), None)
            attempts.append({"key": key, "at_ms": rows[i].ms, "observed_cost_after_ms": delay})
    dash = []
    for index in edges(rows, "c", "key"):
        start = rows[index]
        if start.hp == 0:
            continue
        section = [p for p in rows[index:] if p.ms - start.ms <= 370]
        launch = next((p for p in section if "D" in p.flags), None)
        sprint = next((p for p in section if "R" in p.flags), None)
        dash.append({"at_ms": start.ms, "ground": "G" in start.flags,
                     "D_after_ms": None if launch is None else launch.ms - start.ms,
                     "R_after_ms": None if sprint is None else sprint.ms - start.ms,
                     "D_max_vx": max((abs(p.vx) for p in section if "D" in p.flags), default=None),
                     "sample_ms": section[-1].ms - start.ms, "dx": round(section[-1].x - start.x, 2)})
    # A one-silk rise can occur without attacking. Keep paired rises with a
    # velocity reversal distinct from simple resource deltas.
    gains = [i for i, d in silk if d == 1]
    pairs = []
    for i, k in zip(gains, gains[1:]):
        a, b = rows[i], rows[k]
        if b.ms - a.ms > 500 or abs(b.vx) < 20 or b.vy <= 8:
            continue
        pairs.append({"at_ms": a.ms, "gap_ms": b.ms - a.ms, "vx_first": a.vx,
                      "vx_second": b.vx, "vy_second": b.vy, "reversed": a.vx * b.vx < 0})
    attacks = [rows[i].ms for i in edges(rows, "A", "flags") if i > 0]
    return {"samples": len(rows), "hurt": hurt, "action_costs": attempts, "dash": dash,
            "hp": [rows[0].hp, rows[-1].hp], "silk": [rows[0].silk, rows[-1].silk],
            "silk_events": [[rows[i].ms, d] for i, d in silk], "paired_rises": pairs,
            "attack_gaps": [b - a for a, b in zip(attacks, attacks[1:])],
            "bind_states": [rows[i].ms for i in edges(rows, "B", "flags")],
            "heals": [[rows[i].ms, d] for i, d in hp if d > 0]}


def enemy_hp(room: dict, chosen: str) -> list[int]:
    # Keep same-named reserve objects in the sorted list, never select by array order.
    values = [item["hp"] for item in room["foes"] if item["live"] and
              re.sub(r" \([0-9]+\)$", "", item["name"]) == "Bay Pirate " + chosen]
    require(all(type(hp) is int and 0 < hp < 10000 for hp in values), "invalid enemy HP")
    return sorted(values)


def run(base: Path, labels=BASE, linked=False):
    require(len(labels) == len(set(labels)), "repeated label")
    results, rooms, raw = {}, {}, {}
    mismatch = []
    duplicates = []
    previous = None
    for name in labels:
        rows, current, end = load(base, name)
        results[name] = measure(rows)
        rooms[name], raw[name] = current, rows
        if (rows[-1].hp, rows[-1].silk) != end:
            mismatch.append(name)
        if previous is not None and current["timer"] <= previous["timer"]:
            duplicates.append(name)
        previous = current
    all_hurt = [h for x in results.values() for h in x["hurt"]]
    all_paid = [x["observed_cost_after_ms"] for r in results.values() for x in r["action_costs"]
                if x["key"] == "f" and x["observed_cost_after_ms"] is not None]
    all_attacks = [gap for x in results.values() for gap in x["attack_gaps"]]
    all_pairs = [pair["gap_ms"] for x in results.values() for pair in x["paired_rises"]]
    all_dash = [d for x in results.values() for d in x["dash"]]
    stun_labels, fsm_files = [], 0
    for label, room in rooms.items():
        path = base / f"fort08-{label}-fsms.txt"
        fields = list(room["enabledStates"])
        if path.is_file():
            fsm_files += 1
            fields.extend(line.rsplit("|", 1)[-1] for line in path.read_text(encoding="utf-8-sig").splitlines()
                          if "Battle Scene/Wave" in line and "|Control|" in line)
        if any(re.search("stun|stagger", f, re.I) for f in fields):
            stun_labels.append(label)
    rollup = {
        "trace_count": len(results), "samples": sum(x["samples"] for x in results.values()),
        "all_room_weave_counters_identical": len(set(x["weave"] for x in rooms.values())) == 1,
        "room_vs_csv_end_hp_or_silk_mismatch": mismatch, "non_increasing_room_timer": duplicates,
        "single_tick_two_hp": sum(h["loss"] == 2 and h["pair_ms"] is None for h in all_hurt),
        "two_separate_one_hp_ticks_ms": summary([h["pair_ms"] for h in all_hurt if h["pair_ms"] is not None]),
        "to_recoil_after_final_hp_tick_ms": summary([h["recoil_after_last_ms"] for h in all_hurt if h["recoil_after_last_ms"] is not None]),
        "to_clear_after_final_hp_tick_ms": summary([h["recoil_clear_after_last_ms"] for h in all_hurt if h["recoil_clear_after_last_ms"] is not None]),
        "f_paid_ms": summary(all_paid),
        "attack_start_gaps_ms": summary(all_attacks),
        "silk_pair_ms": summary(all_pairs),
        "dash_start_after_key_ms": summary([x["D_after_ms"] for x in all_dash if x["D_after_ms"] is not None]),
        "dash_key_rises_alive": len(all_dash),
        "player_frozen_snapshots": [name for name, room in rooms.items() if "recoilFrozen" in room["enabledStates"]],
        "frozen_but_accepting_input": sum("recoilFrozen" in room["enabledStates"] and " Seafarer ok " in room["state"]
                                          for room in rooms.values()),
        "fsm_snapshots": fsm_files,
        "stun_or_stagger_labels": stun_labels,
        "four_silk_key_rises": sum(x["key"] == "f" for r in results.values() for x in r["action_costs"]),
        "silk_rises": {str(d): sum(step == d for r in results.values() for _, step in r["silk_events"])
                       for d in (1, 2, 9)},
        "D_max_vx": summary([d["D_max_vx"] for d in all_dash if d["D_max_vx"] is not None]),
    }
    hp_changes = {}
    for left, right, kind in (("retrieve", "spear", "Hookshot"), ("rec2b", "twinspear", "Hookshot"),
                              ("wave1a", "wave1b", "Hookshot"), ("climbhit", "airshot", "Cannon"),
                              ("fin1", "3rush", "Hookshot"), ("3close", "3melee", "Hookshot"),
                              ("4shoot2", "4slash", "Hookshot"), ("4slash", "4finish", "Hookshot"),
                              ("4finishc", "w2spawn", "Hookshot"),
                              ("4spear3", "4jump", "Cannon"), ("4jump", "4jumphit", "Cannon"),
                              ("4prepare", "hulkshot1", "Hulk"), ("hulkshot1", "hulkpogo", "Hulk"),
                              ("6recover", "6double", "Hookshot"), ("6attack3", "6sky", "Cannon"),
                              ("6sky2", "6skyspear", "Cannon"), ("6skyspear", "6f", "Hookshot"),
                              ("6f", "6dash2", "Hookshot"), ("6hulkstart", "6hulkopen", "Hulk"),
                              ("6hulkopen", "6evade1", "Hulk")):
        if left in rooms and right in rooms:
            hp_changes[right] = {"enemy": kind, "before": enemy_hp(rooms[left], kind), "after": enemy_hp(rooms[right], kind)}
    if "airpull" in raw:
        points = raw["airpull"]
        start = next(i for i, x in enumerate(points) if "s" in x.key)
        first = points[start]
        fastest = next(x for x in points[start:] if abs(x.vx) >= 60)
        follow = next(x for x in points[start:] if "J" in x.flags)
        strike = next(x for x in points[start:] if "A" in x.flags)
        rollup["airpull"] = {"vx": fastest.vx, "fast_after_ms": fastest.ms - first.ms,
                             "jump_after_ms": follow.ms - first.ms, "attack_after_ms": strike.ms - first.ms,
                             "x_delta_at_jump": round(follow.x - first.x, 2), "max_y": max(p.y for p in points[start:])}
    if all(n in rooms for n in HEAVY):
        hulk = next(x for x in rooms["4prepare"]["foes"] if x["name"] == "Bay Pirate Hulk")
        start = raw["hulkshot1"][0]
        rollup["heavy_observations"] = {
            "shot_start_abs_dx": round(abs(float(hulk["xy"].split(",")[0]) - start.x), 2),
            "prior_trace_end_hp": raw["hulkjump1"][-1].hp,
            "next_trace_start_hp": raw["hulkescape"][0].hp,
            "down_attack_key_at_ms": next(x.ms for x in raw["hulkpogo"] if "d" in x.key and "a" in x.key),
        }
    result = {"summary": rollup, "observed_enemy_hp": hp_changes, "traces": results}
    if linked:
        result["linked"], result["links"] = correlate(base, rooms, raw)
    return result


# Read the hero and enemy anchors from one snapshot. The same enemy name may
# already exist in a later wave. Require both identity and recorded coordinates.
POS = r"(-?\d+\.\d+),(-?\d+\.\d+) "
HERO = re.compile(POS + r"Hero_Hornet\(Clone\)\|Crest Attacks\|[^\n]*")
PIRATE = re.compile(POS + r"Battle Scene/Wave ([123])/(Bay Pirate (Hookshot|Cannon|Hulk)(?: \(\d+\))?)\|Control\|(.+)")
BALL = re.compile(POS + r"Bay Pirate Cannonball\(Clone\)\|Control\|(Air|Explode)")
COMBAT_STATES = {
    "Land", "Jump In", "Jump In Land", "In Air", "Scuttle", "Turn", "Jump Back Antic", "Slash Antic", "Slash",
    "Slash End", "Slash Jump Antic", "Aim Downslash", "Downslash Antic", "Downslash", "Downslash Swipe 1",
    "Downslash Swipe 2", "Retreat Antic", "Retreat End", "Shoot Antic", "Shoot", "Fly In", "Fly Aggro", "Fly To Shoot",
    "Fly To Cannon Hop", "Cannon Hop Antic", "Cannon Hop", "Roar", "Run To Stomp", "Stomp Leap Antic",
    "Stomp Antic", "Stab Antic", "Combo Mid", "Idle",
}


def read_controls(path, room):
    observed = []
    actor_xy = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if m := HERO.fullmatch(line):
            actor_xy.append(tuple(map(float, m.groups())))
        elif m := PIRATE.fullmatch(line):
            x, y, wave, name, kind, state = m.groups()
            if state in ("Jump In Setup", "Fly In Ready"):
                continue
            targets = [foe for foe in room["foes"] if foe["live"] and foe["name"] == name
                       and foe["xy"] == x + "," + y]
            require(len(targets) == 1, "ambiguous enemy state")
            hp = targets[0]["hp"]
            require(type(hp) is int and 0 < hp < 10000, "enemy hp")
            number = re.search(r" \(([0-9]{1,2})\)$", name)
            observed.append({"kind": kind, "wave": int(wave), "variant": int(number[1]) if number else 0,
                             "hp": hp, "xy": [float(x), float(y)],
                             "state": state if state in COMBAT_STATES else "other"})
        elif m := BALL.fullmatch(line):
            x, y, state = m.groups()
            observed.append({"kind": "Ball", "state": state, "xy": [float(x), float(y)]})
    require(len(actor_xy) == 1 and all(math.isfinite(a) and abs(a) < 10000
            for actor in observed for a in actor["xy"]), "invalid control anchor")
    hero_room = tuple(map(float, room["state"].split()[2].split(",")))
    require(hero_room == actor_xy[0], "room and FSM snapshots disagree")
    return hero_room, observed


def recovery_windows(rows):
    # Measure complete, grounded attack flags with no HP or silk changes.
    # These are animation observations, not claims about engine cooldowns.
    attack_ms, next_ms, cast_to_attack = [], [], []
    starts = [i for i in edges(rows, "A", "flags") if i > 0]
    for k, start in enumerate(starts):
        stop = next((i for i in range(start, len(rows)) if "A" not in rows[i].flags), None)
        if stop is None:
            continue
        p = rows[start]
        if not all("G" in s.flags and (s.hp, s.silk) == (p.hp, p.silk) for s in rows[start:stop + 1]):
            continue
        attack_ms.append(rows[stop].ms - p.ms)
        if k + 1 < len(starts):
            next_ms.append(rows[starts[k + 1]].ms - rows[stop].ms)
    for k, delta in changes(rows, "silk"):
        if delta != -4 or rows[k].hp <= 0:
            continue
        follow = next((i for i in starts if i > k), None)
        if follow is not None and all(s.hp == rows[k].hp for s in rows[k:follow + 1]):
            cast_to_attack.append(rows[follow].ms - rows[k].ms)
    return attack_ms, next_ms, cast_to_attack


def correlate(base, rooms, raw):
    """Join snapshots to a trace endpoint, never interpolate a hit frame from enemy snapshots."""
    links = {}
    states = {kind: Counter() for kind in ("Hookshot", "Cannon", "Hulk", "Ball")}
    steps, bracket_widths, spatial_error, start_error = [], [], [], []
    attacks, gaps, casts, between, hp_events = [], [], [], [], []
    actor_count = 0
    prev = None
    for name, rows in raw.items():
        room = rooms[name]
        path = base / f"fort08-{name}-fsms.txt"
        link = links[name] = {"anchor": "missing", "controls": []}
        if path.is_file():
            xy, observed = read_controls(path, room)
            actor_count += sum(c["kind"] != "Ball" for c in observed)
            resources = tuple(map(int, re.search(r" hp(\d+)/\d+ silk(\d+) ", room["state"]).groups()))
            position_gap = round(math.dist(xy, (rows[-1].x, rows[-1].y)), 3)
            if prev is not None and rooms[prev]["timer"] >= room["timer"]:
                status = "repeated"
            elif "/pause" in room["state"] or "isPaused" in room["enabledStates"]:
                status = "paused"
            elif resources != (rows[-1].hp, rows[-1].silk) or position_gap > 1:
                status = "offset"
            else:
                status = "near_end"
                spatial_error.append(position_gap)
            link.update(anchor=status, end_position_gap=position_gap, controls=observed, hero_xy=xy)
            if status != "repeated":
                for actor in observed:
                    states[actor["kind"]][actor["state"]] += 1
        if prev is not None and name not in ATTEMPT_STARTS:
            last = raw[prev][-1]
            if rows[0].hp < last.hp:
                between.append({"before": prev, "after": name, "net_loss": last.hp - rows[0].hp})
            if links[prev]["anchor"] == "near_end":
                d = round(math.dist(links[prev]["hero_xy"], (rows[0].x, rows[0].y)), 3)
                link["prior_to_start_position_gap"] = d
                start_error.append(d)
        steps.extend(b.ms - a.ms for a, b in zip(rows, rows[1:]))
        a_ms, g_ms, c_ms = recovery_windows(rows)
        attacks.extend(a_ms)
        gaps.extend(g_ms)
        casts.extend(c_ms)
        for i, change in changes(rows, "hp"):
            if change >= 0:
                continue
            p = rows[i]
            bracket_widths.append(p.ms - rows[i-1].ms)
            hp_events.append({"trace": name, "ms_bracket": [rows[i-1].ms, p.ms],
                              "to_trace_end_ms": rows[-1].ms - p.ms, "loss": -change, "xy": [p.x, p.y]})
        prev = name

    labels = list(links)
    for event in hp_events:
        index = labels.index(event["trace"])
        # For paused or duplicate pairs, examine at most the next usable
        # snapshot in the same attempt. Never silently borrow a later wave's
        # observation to fill a missing snapshot.
        source = labels[index]
        if links[source]["anchor"] in ("paused", "repeated"):
            if index + 1 >= len(labels) or labels[index + 1] in ATTEMPT_STARTS:
                continue
            source = labels[index + 1]
        if links[source]["anchor"] != "near_end":
            continue
        event["comparison_snapshot"] = source
        for actor in links[source]["controls"]:
            kind = actor["kind"]
            if kind == "Ball" and actor["state"] != "Explode":
                continue
            d = round(math.dist(event["xy"], actor["xy"]), 3)
            if d < event.get(kind, {}).get("distance", math.inf):
                event[kind] = {"distance": d, "state": actor["state"]}
    # Same-actor state observations across explicitly ordered captures.
    # Neither endpoint is the instant at which an animation began or ended.
    transitions = []
    for left, right, kind, variant in (
        ("wave1a", "wave1b", "Hookshot", 1), ("5charge", "5avoid2", "Cannon", 0),
        ("hulkescape2", "hulkhop", "Hulk", 0), ("hulkhop", "hulkpogo", "Hulk", 0),
    ):
        if left not in links or right not in links:
            continue
        pair = [[a for a in links[key]["controls"] if a["kind"] == kind and a["variant"] == variant]
                for key in (left, right)]
        require(all(len(items) == 1 for items in pair) and pair[0][0]["wave"] == pair[1][0]["wave"],
                "unmatched actor across snapshots")
        transitions.append({"actor": kind, "captures": [left, right],
                            "states": [items[0]["state"] for items in pair],
                            "snapshot_gap_game_ms": round((rooms[right]["timer"] - rooms[left]["timer"]) * 1000)})
    stats = {
        "anchors": dict(Counter(entry["anchor"] for entry in links.values())),
        "matched_active_foe_rows_including_repeats": actor_count,
        "states_excluding_repeated": states,
        "sample_steps_ms": summary(steps),
        "damage_bracket_ms": summary(bracket_widths),
        "near_end_player_position_error": summary(spatial_error),
        "previous_snapshot_to_next_trace_player_position_error": summary(start_error),
        "recorded_hp_loss": sum(e["loss"] for e in hp_events),
        "between_trace_net_losses": between,
        "ground_attack_observed_ms": summary(attacks),
        "ground_attack_end_to_next_attack_ms": summary(gaps),
        "cast_cost_to_attack_if_no_damage_ms": summary(casts),
        "state_sample_gaps": transitions,
        "direct_two_hp_events": [e for e in hp_events if e["loss"] == 2],
    }
    return stats, {"snapshots": links, "hp_events": hp_events}



def regression(data):
    """Only the archived window is asserted. Observations are not game constants."""
    summary, rows, damage = data["summary"], data["traces"], data["observed_enemy_hp"]
    checks = [
        summary["all_room_weave_counters_identical"],
        set(summary["room_vs_csv_end_hp_or_silk_mismatch"]) == {"wave1e", "down2", "cannonhunt2"},
        summary["non_increasing_room_timer"] == ["wave1e"],
        rows["wave2a"]["hp"] == [2, 0] and rows["wave2a"]["bind_states"] == [32],
        rows["evade1"]["heals"] == [[508, 1], [1220, 1]],
        rows["wave1f"]["bind_states"] == [],
        rows["hulk1"]["silk_events"] == [[774, 1]],
        rows["rec2b"]["silk_events"] == [[876, 9]],
        rows["twinspear"]["action_costs"][0]["observed_cost_after_ms"] is None,
        rows["twinspear"]["action_costs"][1]["observed_cost_after_ms"] == 287,
        rows["retrieve"]["dash"][0]["D_after_ms"] == 28,
        rows["crossw2"]["dash"][0]["D_after_ms"] == 26,
        len(rows["hulk2"]["dash"]) == 0,
        summary["airpull"]["vx"] == -70 and summary["airpull"]["fast_after_ms"] == 290,
        damage["spear"]["before"] == [85, 85, 85] and damage["spear"]["after"] == [28, 28, 85],
        damage["twinspear"]["before"] == [85, 85, 85] and damage["twinspear"]["after"] == [28, 28, 85],
        damage["airshot"]["before"] == [60] and damage["airshot"]["after"] == [6],
        damage["3rush"]["before"] == [85] and damage["3rush"]["after"] == [47],
        rows["3rush"]["paired_rises"][0]["reversed"],
        summary["two_separate_one_hp_ticks_ms"]["count"] == 5,
        rows["evasion"]["hp"] == [9, 9] and rows["evasion"]["silk"] == [6, 6],
        [d["D_max_vx"] for d in rows["evasion"]["dash"]] == [28, 28],
        damage["4slash"]["before"] == [28, 28, 85] and damage["4slash"]["after"] == [9, 9, 85],
        rows["4slash"]["silk_events"] == [[156, 2]],
        damage["4finish"]["before"] == damage["4finish"]["after"] and rows["4finish"]["silk"] == [4, 0],
        damage["w2spawn"]["before"] == [85] and damage["w2spawn"]["after"] == [47],
        damage["4jump"]["before"] == [60] and damage["4jump"]["after"] == [24],
        damage["4jumphit"]["before"] == [24] and damage["4jumphit"]["after"] == [6],
        summary["frozen_but_accepting_input"] == 5,
        summary["D_max_vx"]["count"] == 7 and summary["D_max_vx"]["min"] == summary["D_max_vx"]["max"] == 28,
    ]
    failed = [i for i, ok in enumerate(checks, 1) if not ok]
    require(not failed, "archived expectations changed")
    return len(checks)


def heavy_regression(data):
    stats = data["summary"]["heavy_observations"]
    rows, foes = data["traces"], data["observed_enemy_hp"]
    checks = [
        foes["hulkshot1"]["before"] == [170] and foes["hulkshot1"]["after"] == [107],
        stats["shot_start_abs_dx"] == 15.66 and rows["hulkshot1"]["silk_events"] == [[302, -4]],
        stats["prior_trace_end_hp"] == 3 and stats["next_trace_start_hp"] == 1,
        rows["hulkescape"]["silk_events"] == [[506, 1]],
        rows["hulkpogo"]["silk_events"] == [[266, 1]] and stats["down_attack_key_at_ms"] == 320,
        foes["hulkpogo"]["before"] == foes["hulkpogo"]["after"] == [107],
    ]
    require(all(checks), "heavy sample changed")
    return len(checks)


def linked_regression(data):
    stats = data["linked"]
    frames, damage = data["links"]["snapshots"], data["links"]["hp_events"]
    direct = stats["direct_two_hp_events"]
    at = {e["trace"]: e for e in damage}
    review = data["traces"]
    checks = [
        data["summary"]["trace_count"] == 70 and data["summary"]["samples"] == 4266,
        stats["anchors"] == {"near_end": 64, "missing": 1, "paused": 4, "repeated": 1},
        frames["wave1e"]["anchor"] == "repeated" and frames["trial2"]["anchor"] == "missing",
        frames["hulkjump1"]["anchor"] == "paused" and frames["hulkjump1"]["end_position_gap"] > 9,
        stats["matched_active_foe_rows_including_repeats"] == 95,
        stats["near_end_player_position_error"]["max"] == .515,
        stats["previous_snapshot_to_next_trace_player_position_error"]["median"] == 1.35,
        stats["damage_bracket_ms"] == {"count": 32, "min": 25, "median": 27, "max": 30},
        stats["recorded_hp_loss"] == 38 and sum(x["net_loss"] for x in stats["between_trace_net_losses"]) == 11,
        len(direct) == 6 and [e["Ball"]["distance"] for e in direct] == [1.035, .93, .362, 1.075, .434, .652],
        [e["comparison_snapshot"] for e in direct] == ["wave2a", "airpull", "3last", "5canon1", "5evade", "5end2"],
        at["3melee"]["Hookshot"]["state"] == "Downslash" and at["3melee"]["to_trace_end_ms"] == 77,
        at["4finishb"]["Hookshot"]["state"] == "Downslash Swipe 2" and at["4finishb"]["to_trace_end_ms"] == 78,
        at["5evade"]["ms_bracket"] == [867, 894] and at["5canon1"]["ms_bracket"] == [614, 642],
        all(e["trace"] != "hulkjump1" for e in damage),
        stats["ground_attack_observed_ms"]["median"] == 397 and stats["ground_attack_end_to_next_attack_ms"]["median"] == 53,
        stats["cast_cost_to_attack_if_no_damage_ms"]["median"] == 709,
        review["5double"]["silk_events"] == [[301, -4], [1432, -4]] and review["5double"]["hp"] == [7, 7],
        review["5charge"]["hp"] == [3, 3] and review["5end2"]["hp"] == [1, 1],
        frames["5end2"]["controls"] == [{"kind": "Ball", "state": "Explode", "xy": [55.22, 4.02]}],
        [r["snapshot_gap_game_ms"] for r in stats["state_sample_gaps"]] == [2812, 297, 1234, 1079],
        [r["states"] for r in stats["state_sample_gaps"]] ==
            [["Slash End", "Scuttle"], ["Shoot Antic", "Shoot"], ["Stomp Antic", "Idle"], ["Idle", "Stab Antic"]],
    ]
    require(all(checks), "linked sample changed")
    return len(checks)


def sixth_regression(data):
    observed = data["links"]["snapshots"]
    rows, foes = data["traces"], data["observed_enemy_hp"]
    checks = [
        [k["at_ms"] for k in rows["6double"]["action_costs"]] == [0, 1162],
        rows["6double"]["silk_events"] == [[1443, -4]] and rows["6double"]["hp"] == [8, 8],
        foes["6double"]["before"] == [85, 85, 85] and foes["6double"]["after"] == [28, 85, 85],
        observed["6attack2"]["anchor"] == "paused",
        foes["6sky"]["before"] == [60] and foes["6sky"]["after"] == [42],
        foes["6skyspear"]["before"] == [42] and foes["6skyspear"]["after"] == [],
        foes["6f"]["before"] == [85] and foes["6f"]["after"] == [28],
        foes["6dash2"]["before"] == [28] and foes["6dash2"]["after"] == [],
        foes["6hulkopen"]["before"] == [170] and foes["6hulkopen"]["after"] == [149],
        rows["6hulkopen"]["silk_events"] == [[153, 1]],
        all(rows[name]["hp"] == [2, 2] and not rows[name]["hurt"] for name in SIXTH[SIXTH.index("6sky"):-1]),
        observed["6evade1"]["controls"][0]["state"] == "Combo Mid" and foes["6evade1"]["after"] == [128],
        rows["6evade2"]["hp"] == [0, 0] and not rows["6evade2"]["dash"],
        {"before": "6evade1", "after": "6evade2", "net_loss": 2} in data["linked"]["between_trace_net_losses"],
    ]
    require(all(checks), "sixth sample changed")
    return len(checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", type=Path, default=LIVE, help="directory of archived fort08 traces only")
    parser.add_argument("--extra", action="append", default=[], help="additional paired fort08 label after the baseline")
    parser.add_argument("--heavy", action="store_true", help="include the separate heavy enemy sample set")
    parser.add_argument("--linked", action="store_true",
                        help="join the full 70-trace archive with its FSM snapshots (includes --heavy)")
    parser.add_argument("--sixth", action="store_true",
                        help="also compare the sixth attempt through 6evade2 (includes --linked)")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    try:
        opts.linked = opts.linked or opts.sixth
        baseline = run(opts.live)
        groups = (*BASE, *(HEAVY if opts.heavy or opts.linked else ()), *(FIFTH if opts.linked else ()))
        extra = (*(SIXTH if opts.sixth else ()), *opts.extra)
        data = run(opts.live, (*groups, *extra), linked=opts.linked) if groups != BASE or extra else baseline
        if opts.check:
            data["baseline_checks"] = regression(baseline)
            if opts.heavy or opts.linked:
                data["heavy_checks"] = heavy_regression(data)
            if opts.linked:
                fixed = run(opts.live, groups, linked=True) if extra else data
                data["linked_checks"] = linked_regression(fixed)
            if opts.sixth:
                data["sixth_checks"] = sixth_regression(data)
        if not opts.details:
            data = {key: value for key, value in data.items() if key not in ("traces", "links")}
        print(json.dumps(data, ensure_ascii=True, indent=2, allow_nan=False))
    except (ValueError, TypeError, KeyError, IndexError, OSError, csv.Error, StopIteration) as exc:
        print(f"Offline statistics rejected ({type(exc).__name__}). Check the named archive and schema.", file=sys.stderr)
        raise SystemExit(1)
