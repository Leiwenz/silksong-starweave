"""Read only the named archived JSON/CSV files. Print an allowlisted aggregate.

No controller, game directory, save, account data or current input logs are used.
The small first-tier sample, the fort run and the basement encounter are separate
series. Do not sort files by name or mtime to infer in-game chronology.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sys
from typing import Iterable

PROOF = Path(__file__).resolve().parents[2] / "proof"
CUMULATIVE = ("swings", "shots", "hits", "cuts", "kills", "guards", "bursts", "walls")
COUNTER = re.compile(
    r"star=(Blade|Hunt|Weave|None) knots=([0-3])/3 "
    + " ".join(name + r"=([0-9]{1,8})" for name in CUMULATIVE) + r" live=([0-9]{1,2})"
)
# Use known scene identities, not filename guesses. The rest and return snapshots
# in particular have a different scene from the name of the surrounding route.
SERIES = {
    "blade": (("v031-battle", "Bone_East_02"), ("v031-fan", "Bone_East_02")),
    "fort": (
        ("handoff-fort02-room", "Bay_Fort_02"), ("fort06-room", "Bay_Fort_06"),
        ("fort01-short-room", "Bay_Fort_01"), ("fort06-rest-room", "Bay_Submersible"),
        ("fort01-exit-room", "Bay_Fort_01"), ("fort01-up-room", "Bay_Fort_06"),
        ("fort06-aftergulls-room", "Bay_Fort_06"), ("fort12-room", "Bay_Fort_12"),
        ("fort12-rest-room", "Bay_Fort_12"),
    ),
    "basement": tuple(("laks-" + key + "-room", "Bay_Island_Basement")
                      for key in ("bind", "roar", "finish", "dead")),
}
TRACES = (
    "fort02-fight", "fort06-bottom", "fort06-gull", "fort06-gull2", "fort06-gull3", "fort06-crane",
    "fort06-secret", "fort06-cache", "fort06-cliff", "fort06-gull4", "fort06-flykill", "fort12-rest",
    "fort12-floot", "fort12-rise", "fort12-migo", "fort12-wall1", "fort12-wall2", "fort12-upper",
    "laks-finish", "laks-dead",
)
JOURNALS = {"fort": ("handoff-fort02-journal", "fort06-164-journal"),
            "basement": ("laks-finish-journal", "laks-dead-journal")}
# Only these four known in-game identifiers may appear in the exported journal summary.
SPECIES = ("Pirate Hookshot", "Pirate Hookfly", "Gull Mid", "Blueblood Whale")


def require(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def integer(value, limit: int = 100000) -> int:
    require(type(value) is int and 0 <= value <= limit, "invalid bounded integer")
    return value


@dataclass(frozen=True)
class Sample:
    timer: float
    tier: str
    knots: int
    counts: tuple[int, ...]
    live: int


def sample(room: dict, expected_scene: str) -> Sample:
    require(room.get("scene") == expected_scene, "unexpected scene")
    time = room.get("timer")
    require(type(time) in (float, int) and math.isfinite(time) and 0 <= time < 1e8, "invalid play timer")
    match = COUNTER.fullmatch(room.get("weave") or "")
    require(match is not None, "missing or unrecognized weave counter")
    tier, knots, *tail = match.groups()
    *values, live = map(int, tail)
    swings, shots, hits, cuts, kills, guards, bursts, walls = values
    require(live <= 24 and hits + walls + live <= shots, "invalid needle accounting")
    require(kills <= hits + cuts and bursts <= swings, "invalid mixed counters")
    return Sample(time, tier, int(knots), tuple(values), live)


def interval(before: Sample, after: Sample) -> dict:
    """Conditional on a continuous counter series. Never use knots or live projectiles as totals."""
    require(after.timer > before.timer, "out-of-order or identical play timer")
    change = dict(zip(CUMULATIVE, (b - a for a, b in zip(before.counts, after.counts, strict=True)), strict=True))
    require(min(change.values()) >= 0, "counter reset, refuse to bridge recordings")
    swings, shots, hits, cuts, kills, guards, bursts, walls = change.values()
    require(kills <= hits + cuts and bursts <= swings, "inconsistent event deltas")
    require(hits + walls + after.live <= shots + before.live, "impossible contact deltas")
    # StarCombat.Credit is called from both AfterBladeHit and Strike. For a
    # continuous interval each such call credits at most one lethal event.
    # These bounds describe counted events only, never named or unique enemies.
    lower, upper = max(0, kills - cuts), min(kills, hits)
    return {
        "game_seconds": round(after.timer - before.timer, 3),
        "swings": swings, "shots": shots, "needle_hp_drops": hits, "blade_hp_drops": cuts,
        "mixed_lethal_events": kills, "needle_lethal_event_bounds": [lower, upper],
        "guards": guards, "bursts": bursts, "wall_counter": walls,
        "knots": [before.knots, after.knots], "live": [before.live, after.live],
    }


def series(rows: list[Sample], tier: str) -> dict:
    require(len(rows) >= 2 and tier in ("Blade", "Hunt", "Weave"), "invalid series")
    require(all(row.tier in (tier, "None") for row in rows), "tier changed, use separate series")
    parts = [interval(a, b) for a, b in zip(rows, rows[1:])]
    total = interval(rows[0], rows[-1])
    # Per-interval bounds may be narrower than bounds on the two endpoints.
    total["needle_lethal_event_bounds"] = [sum(part["needle_lethal_event_bounds"][i] for part in parts)
                                          for i in (0, 1)]
    normal, fan = {"Blade": (1, 5), "Hunt": (1, 6), "Weave": (3, 7)}[tier]
    expected = lambda row: (row["swings"] - row["bursts"]) * normal + row["bursts"] * fan
    return {"segments": parts, "total": total,
            "consistent_with_unclipped_pattern": all(row["shots"] == expected(row) for row in parts)}


def unfinished(journal: dict) -> dict:
    entries = journal["entries"]
    total, complete = integer(journal["all"]), integer(journal["complete"])
    require(isinstance(entries, list) and len(entries) + complete == total, "incomplete journal snapshot")
    result = {}
    for row in entries:
        name = row["name"]
        require(isinstance(name, str) and name and name not in result, "missing or duplicate species")
        have, want = integer(row["have"]), integer(row["want"])
        require(have < want, "completed row in unfinished list")
        result[name] = (have, want)
    return result


def journal_delta(before: dict, after: dict) -> dict:
    a, b = unfinished(before), unfinished(after)
    require(before["all"] == after["all"] and b.keys() <= a.keys(), "journal roster changed")
    require(after["complete"] - before["complete"] == len(a.keys() - b.keys()), "inconsistent completion delta")
    changed, hidden, lower = {}, 0, 0
    for name, (have, want) in a.items():
        current, required = b.get(name, (want, want))
        require(required == want and current >= have, "journal count reset or threshold changed")
        if current == have:
            continue
        lower += current - have
        if name in SPECIES:
            changed[name] = {"from": have, "to_min": current, "required": want, "completed": name not in b}
        else:
            hidden += 1
    return {"completed": [before["complete"], after["complete"]], "entries": changed,
            "other_changed_species": hidden, "min_recorded_kill_increase": lower}


def trace(lines: Iterable[str]) -> dict:
    """CSV rows are sampled states, not input edges or individual blows."""
    reader = csv.DictReader(lines)
    require(reader.fieldnames == "ms,key,x,y,vx,vy,hp,silk,flags".split(","), "unexpected trace layout")
    first = last = None
    hp = []
    attack_key = up_key = attack_state = recoil = 0
    for row in reader:
        require(None not in row and None not in row.values(), "malformed trace row")
        require(all(re.fullmatch(r"[0-9]{1,7}", row[k]) for k in ("hp", "silk")), "invalid trace numbers")
        # The observed frame may predate StartTrace by a few ms. Accept a
        # negative first value within one 25 ms poll. Never accept a reset.
        require(re.fullmatch(r"-?[0-9]{1,7}", row["ms"]) is not None, "invalid trace clock")
        ms = int(row["ms"])
        require((-25 if last is None else 0) <= ms <= 3600000, "invalid trace duration")
        require(last is None or ms > last, "trace clock reset")
        if first is None:
            first = ms
        last = ms
        hp.append(integer(int(row["hp"]), 100))
        key, flags = row["key"], row["flags"]
        require(re.fullmatch(r"[a-zA-Z0-9]*", key) is not None and
                re.fullmatch(r"[GJ2DRAWCSHB!FVP]*", flags) is not None, "unknown trace flags or keys")
        attack_key += "a" in key
        up_key += "a" in key and "u" in key
        attack_state += "A" in flags
        recoil += "!" in flags
    require(bool(hp), "empty trace")
    return {"samples": len(hp), "span_ms": last - first, "attack_key_samples": attack_key,
            "up_attack_key_samples": up_key, "attack_state_samples": attack_state, "recoil_samples": recoil,
            "player_hp_start_min_end": [hp[0], min(hp), hp[-1]]}


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def audit(proof: Path = PROOF) -> dict:
    live = proof / "live"
    output = {"series": {}, "journal": {}, "traces": {}}
    for key, specs in SERIES.items():
        base = proof if key == "blade" else live
        rows = [sample(read_json(base / f"{label}.json"), scene) for label, scene in specs]
        group = series(rows, "Blade" if key == "blade" else "Weave")
        group["ordered_samples"] = [name for name, _ in specs]
        group["tiers"] = [r.tier for r in rows]
        output["series"][key] = group
    for label, (a, b) in JOURNALS.items():
        output["journal"][label] = journal_delta(read_json(live / f"{a}.json"), read_json(live / f"{b}.json"))
    for name in TRACES:
        with (live / f"{name}.csv").open(encoding="utf-8-sig", newline="") as stream:
            output["traces"][name] = trace(stream)
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--proof", type=Path, default=PROOF, help="archived proof directory with a live subdirectory")
    try:
        print(json.dumps(audit(cli.parse_args().proof), indent=2, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, csv.Error) as exc:
        # Avoid echoing local paths, raw telemetry or untrusted fields in logs.
        print(f"Archive rejected ({type(exc).__name__}). Check the expected evidence files and schema.", file=sys.stderr)
        raise SystemExit(1)
