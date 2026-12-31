"""Portable counter regressions, plus local checks when the historical archive exists."""
import csv
from io import StringIO
import json
from pathlib import Path
import re
import unittest

if __package__:
    from . import LiveEvidence as ev
else:
    import LiveEvidence as ev


def sample(timer=1, tier="Weave", knots=0, live=0, **counts):
    stats = " ".join(f"{key}={counts.get(key, 0)}" for key in ev.CUMULATIVE)
    record = {"scene": "room", "timer": timer,
              "weave": f"star={tier} knots={knots}/3 {stats} live={live}",
              "state": "omit-me", "player": {"other": "omit-me"}}
    return ev.sample(record, "room")


def journal(*rows, total=258):
    return {"all": total, "complete": total - len(rows),
            "entries": [{"name": name, "label": "omit-me", "have": have, "want": want}
                        for name, have, want in rows]}


def trace(*rows):
    data = StringIO()
    writer = csv.writer(data)
    writer.writerow("ms,key,x,y,vx,vy,hp,silk,flags".split(","))
    for ms, key, flags in rows:
        writer.writerow([ms, key, "omit-me", 2, 3, 4, 9, 11, flags])
    data.seek(0)
    return ev.trace(data)


class CounterRegression(unittest.TestCase):
    def test_public_counter_excerpt(self):
        # Archived counter values only. Times below are relative to the first observation.
        rows = [
            (0, "Weave", 96, 288, 24, 2, 11, 1, 0, 102),
            (103.5, "Weave", 110, 330, 31, 2, 13, 1, 0, 120),
            (362.812, "Weave", 127, 385, 39, 3, 16, 1, 1, 124),
            (374.015, "None", 127, 385, 39, 3, 16, 1, 1, 124),
            (418.047, "Weave", 127, 385, 39, 3, 16, 1, 1, 124),
            (495.781, "Weave", 127, 385, 39, 3, 16, 1, 1, 124),
            (585.906, "Weave", 142, 430, 43, 4, 18, 2, 1, 151),
            (720.093, "Weave", 151, 457, 46, 4, 18, 2, 1, 162),
            (733.922, "None", 151, 457, 46, 4, 18, 2, 1, 162),
        ]
        run = ev.series([sample(t, tier, **dict(zip(ev.CUMULATIVE, values, strict=True)))
                         for t, tier, *values in rows], "Weave")
        self.assertTrue(run["consistent_with_unclipped_pattern"])
        total = run["total"]
        self.assertEqual([total[k] for k in ("swings", "shots", "needle_hp_drops", "blade_hp_drops",
                                              "mixed_lethal_events", "guards", "bursts")], [55, 169, 22, 2, 7, 1, 1])
        self.assertEqual(total["needle_lethal_event_bounds"], [5, 7])
        self.assertEqual([i for i, p in enumerate(run["segments"]) if p["guards"]], [5])
        self.assertEqual([i for i, p in enumerate(run["segments"]) if p["bursts"]], [1])

    def test_blade_only_is_never_a_needle_kill(self):
        result = ev.interval(sample(), sample(2, cuts=1, kills=1))
        self.assertEqual(result["mixed_lethal_events"], 1)
        self.assertEqual(result["needle_lethal_event_bounds"], [0, 0])

    def test_exhaustive_bounds_against_all_small_assignments(self):
        for hits in range(6):
            for cuts in range(6):
                for kills in range(hits + cuts + 1):
                    legal = [n for n in range(hits + 1) if 0 <= kills - n <= cuts]
                    change = ev.interval(sample(), sample(2, swings=hits, shots=3 * hits, hits=hits, cuts=cuts, kills=kills))
                    self.assertEqual(change["needle_lethal_event_bounds"], [min(legal), max(legal)])

    def test_per_window_bounds_tighter_than_endpoints(self):
        a, b, c = sample(), sample(2, cuts=1, kills=1), sample(3, swings=1, shots=3, hits=1, cuts=1, kills=1)
        self.assertEqual(ev.interval(a, c)["needle_lethal_event_bounds"], [0, 1])
        self.assertEqual(ev.series([a, b, c], "Weave")["total"]["needle_lethal_event_bounds"], [0, 0])

    def test_new_needle_hits_may_come_from_prior_snapshot(self):
        first = sample(swings=1, shots=3, live=2, knots=3)
        last = sample(2, swings=1, shots=3, hits=1, walls=1)
        delta = ev.interval(first, last)
        self.assertEqual((delta["shots"], delta["needle_hp_drops"], delta["live"], delta["knots"]), (0, 1, [2, 0], [3, 0]))

    def test_reject_missing_faulted_or_untrusted_counter(self):
        for text in ("", "star=error", "star=None knots=0/3", "star=Weave knots=0/3 swings=1 omit-me"):
            with self.assertRaises(ValueError):
                ev.sample({"timer": 1, "scene": "room", "weave": text}, "room")
        for kw in ({"live": 25}, {"kills": 1}, {"bursts": 2}, {"shots": 1, "hits": 2}, {"knots": 4}):
            with self.assertRaises(ValueError):
                sample(**kw)

    def test_reject_wrong_scene_or_timer_reset(self):
        with self.assertRaises(ValueError):
            ev.sample({"timer": 1, "scene": "wrong"}, "expected")
        for time in (0, 1):
            with self.assertRaises(ValueError):
                ev.interval(sample(), sample(time))
        with self.assertRaises(ValueError):
            sample(float("nan"))

    def test_reject_regression_or_hidden_reset(self):
        for before, after in (
            (sample(swings=4, shots=12), sample(2, swings=2, shots=6)),
            (sample(swings=1, shots=3, hits=1), sample(2, swings=1, shots=3, hits=1, kills=1)),
            (sample(swings=1, shots=3), sample(2, swings=1, shots=3, hits=1)),
        ):
            with self.assertRaises(ValueError):
                ev.interval(before, after)
        with self.assertRaises(ValueError):
            ev.series([sample(), sample(2, tier="Hunt")], "Weave")

    def test_pattern_disagreement_does_not_invent_bursts(self):
        run = ev.series([sample(), sample(2, swings=1, shots=2)], "Weave")
        self.assertFalse(run["consistent_with_unclipped_pattern"])
        self.assertEqual(run["total"]["bursts"], 0)

    def test_first_tier_fan_does_not_imply_any_hit(self):
        a = sample(1, "Blade", knots=3, swings=9, shots=9, hits=2, kills=1, walls=1)
        b = sample(2, "Blade", live=5, swings=10, shots=14, hits=2, kills=1, walls=1, bursts=1)
        row = ev.interval(a, b)
        self.assertEqual([row[k] for k in ("shots", "bursts", "needle_hp_drops", "mixed_lethal_events")], [5, 1, 0, 0])


class JournalAndTrace(unittest.TestCase):
    def test_only_lower_bound_when_a_completed_species_disappears(self):
        before = journal(("Pirate Hookshot", 1, 32), ("Gull Mid", 8, 10), ("Pirate Hookfly", 0, 15))
        after = journal(("Pirate Hookshot", 2, 32), ("Pirate Hookfly", 1, 15))
        change = ev.journal_delta(before, after)
        self.assertEqual(change["min_recorded_kill_increase"], 4)
        self.assertTrue(change["entries"]["Gull Mid"]["completed"])
        self.assertEqual(change["entries"]["Gull Mid"]["to_min"], 10)
        self.assertNotIn("needle", json.dumps(change))

    def test_no_inference_from_broken_or_changed_journal(self):
        before = journal(("Gull Mid", 8, 10))
        for after in (journal(("Gull Mid", 7, 10)), journal(("Gull Mid", 9, 11)), journal(total=259),
                      journal(("new", 1, 3)), {**journal(), "complete": 240}, journal(("a", 1, 2), ("a", 1, 2))):
            with self.assertRaises(ValueError):
                ev.journal_delta(before, after)

    def test_held_attack_is_not_swing_count(self):
        result = trace((-4, "ua", ""), (23, "ua", "!"), (51, "ua", "!"))
        self.assertEqual([result[k] for k in ("samples", "span_ms", "up_attack_key_samples",
                                              "attack_state_samples", "recoil_samples")], [3, 55, 3, 0, 2])
        self.assertTrue({"kills", "swings", "guards"}.isdisjoint(result))

    def test_invalid_clock_or_trace_schema_rejected(self):
        for stamps in ([], [-26, 25], [0, 0], [-2, -1, 12], [0, 25, 2]):
            with self.assertRaises(ValueError):
                trace(*[(time, "a", "GA") for time in stamps])
        with self.assertRaises(ValueError):
            ev.trace(["other,fields\n", "0,a\n"])

    def test_filtered_summary_does_not_expose_arbitrary_fields(self):
        summary = ev.journal_delta(journal(("omit-me", 0, 2)), journal(("omit-me", 1, 2)))
        self.assertEqual(summary["other_changed_species"], 1)
        self.assertNotIn("omit-me", json.dumps([summary, trace((0, "a", "A")), ev.interval(sample(), sample(2))]))


@unittest.skipUnless((ev.PROOF / "live").is_dir(), "local archived proof is not bundled")
class ArchiveRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = ev.audit()

    def test_live_series_and_reference_are_separate(self):
        groups = self.data["series"]
        self.assertEqual([len(groups[name]["ordered_samples"]) for name in ("blade", "fort", "basement")], [2, 9, 4])
        self.assertTrue(all(run["consistent_with_unclipped_pattern"] for run in groups.values()))
        self.assertEqual(groups["blade"]["total"]["live"], [0, 5])
        self.assertEqual(groups["fort"]["total"]["needle_lethal_event_bounds"], [5, 7])
        self.assertEqual(groups["fort"]["total"]["game_seconds"], 733.922)
        self.assertEqual(groups["fort"]["segments"][1]["bursts"], 1)
        self.assertEqual(groups["fort"]["segments"][5]["guards"], 1)

    def test_flykill_filename_and_recoil_are_not_proof(self):
        segment = self.data["series"]["fort"]["segments"][6]
        self.assertEqual((segment["needle_hp_drops"], segment["mixed_lethal_events"]), (3, 0))
        traces = self.data["traces"]
        self.assertEqual(len(traces), 20)
        self.assertEqual(sum(t["samples"] for t in traces.values()), 2787)
        self.assertEqual(sum(t["attack_key_samples"] for t in traces.values()), 289)
        self.assertEqual(sum(t["attack_state_samples"] for t in traces.values()), 525)
        self.assertEqual(sum(t["recoil_samples"] for t in traces.values()), 12)
        self.assertEqual(traces["fort06-flykill"]["attack_state_samples"], 18)
        self.assertEqual(traces["fort06-gull4"]["recoil_samples"], 8)
        self.assertEqual(traces["fort06-gull2"]["attack_state_samples"], 0)
        self.assertEqual(traces["fort12-rest"]["player_hp_start_min_end"], [6, 6, 10])

    def test_journal_progress_has_no_source_id(self):
        journal = self.data["journal"]
        self.assertEqual(journal["fort"]["completed"], [163, 164])
        self.assertEqual(journal["fort"]["min_recorded_kill_increase"], 4)
        self.assertEqual(journal["basement"]["completed"], [161, 162])
        self.assertTrue(journal["basement"]["entries"]["Blueblood Whale"]["completed"])
        basement = self.data["series"]["basement"]
        self.assertEqual(basement["segments"][-1]["mixed_lethal_events"], 0)
        self.assertEqual(basement["total"]["needle_lethal_event_bounds"], [0, 1])

    def test_output_schema_contains_no_raw_paths_or_identifiers(self):
        text = json.dumps(self.data)
        self.assertIsNone(re.search(r"(?i)[A-Z]:[\\/]|https?://|\d{10,}|@|SteamID|playerData|\.dat\b|UICanvas", text))

    def test_credit_has_only_the_two_audited_paths(self):
        folder = Path(__file__).resolve().parents[3] / "HornetCrest"
        core = (folder / "StarCombat.cs").read_text(encoding="utf-8-sig")
        flight = (folder / "StarCombatFlight.cs").read_text(encoding="utf-8-sig")
        self.assertRegex(core, r"_cuts\+\+;\s+Credit\(__state.Swing, __state.Recipient.hp <= 0\);")
        self.assertRegex(flight, r"_hits\+\+;\s+Credit\(swing, recipient.hp <= 0\);")
        self.assertIn("if (killed) _kills++;", core)
        shared = "\n".join(f.read_text(encoding="utf-8-sig") for f in folder.glob("StarCombat*.cs"))
        self.assertEqual(len(re.findall(r"\bCredit\(", shared)), 3)
        self.assertEqual(shared.count("_kills++"), 1)


if __name__ == "__main__":
    unittest.main()
