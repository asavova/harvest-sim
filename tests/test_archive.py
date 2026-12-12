import csv
import io
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from harvestsim.lab.archive import Archive
from harvestsim.lab.catalog import example
from harvestsim.lab.experiment import experiment
from harvestsim.lab.report import compare, differences, export_csv, rates


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "runs.db"
        self.s = example("bench-radio")
        self.r = experiment(self.s, points=4, event_limit=20)

    def test_roundtrip_reopen_and_replay(self):
        with Archive(self.path) as a:
            run = a.save(self.s, self.r, tags=["fixture", "test", "test"])
        with Archive(self.path) as a:
            item = a.get(run)
            self.assertEqual(item["scenario"], self.s.document())
            self.assertEqual(item["result"], self.r)
            self.assertEqual(item["tags"], ["fixture", "test"])
            self.assertTrue(a.replay(run)["matched"])

    def test_replay_detects_changed_history_even_if_totals_match(self):
        with Archive(self.path) as archive:
            self.r["groups"][0]["observations"][0]["charge_nj"] += 1
            run_id = archive.save(self.s, self.r)
            replay = archive.replay(run_id)
            self.assertFalse(replay["matched"])
            self.assertEqual(replay["mismatches"], ["groups"])

    def test_parallel_writers_do_not_overwrite(self):
        barrier = threading.Barrier(3)

        def save(index):
            barrier.wait(timeout=10)
            with Archive(self.path) as a:
                return a.save(self.s, self.r, f"run {index}")

        with ThreadPoolExecutor(max_workers=3) as pool:
            ids = list(pool.map(save, range(3)))
        self.assertEqual(len(set(ids)), 3)
        with Archive(self.path) as a:
            self.assertEqual(len(a.list()), 3)
            self.assertEqual(
                a.db.execute("SELECT COUNT(*) FROM scenarios").fetchone()[0], 1
            )

    def test_failed_tag_insert_rolls_back_entire_save(self):
        with Archive(self.path) as a:
            a.db.execute("""CREATE TRIGGER reject_tag BEFORE INSERT ON tags
                BEGIN SELECT RAISE(FAIL, 'test rejection'); END""")
            with self.assertRaises(sqlite3.IntegrityError):
                a.save(self.s, self.r, tags=["trigger"])
            self.assertEqual(a.list(), [])
            self.assertEqual(
                a.db.execute("SELECT COUNT(*) FROM scenarios").fetchone()[0], 0
            )

    def test_mismatch_refused_before_writing(self):
        with Archive(self.path) as a:
            with self.assertRaisesRegex(ValueError, "fingerprints"):
                a.save(self.s, self.r | {"fingerprint": "unknown"})
            self.assertEqual(a.list(), [])

    def test_filter_and_pagination(self):
        with Archive(self.path) as a:
            one = a.save(self.s, self.r, tags=["fixture"])
            a.save(self.s, self.r, tags=["other"])
            three = a.save(self.s, self.r, tags=["fixture"])
            self.assertEqual([r["id"] for r in a.list(tag="fixture")], [three, one])
            self.assertEqual(
                [r["id"] for r in a.list(tag="fixture", before=three, limit=1)], [one]
            )

    def test_unknown_run_and_schema(self):
        with Archive(self.path) as a:
            with self.assertRaisesRegex(ValueError, "Unknown run"):
                a.get(99)
            a.db.execute("PRAGMA user_version=9")
        with self.assertRaisesRegex(ValueError, "schema"):
            Archive(self.path)

    def test_comparison_points_to_changed_period(self):
        changed = replace(self.s, groups=(replace(self.s.groups[0], sample_ms=900),))
        with Archive(self.path) as a:
            left = a.get(a.save(self.s, self.r))
            right = a.get(a.save(changed, experiment(changed)))
        report = compare(left, right)
        self.assertEqual(
            report["changed_settings"],
            [{"path": "/groups/0/sample_ms", "left": 400, "right": 900}],
        )
        self.assertLess(report["delta"]["samples"], 0)

    def test_rates_report_undefined_delivery_cost(self):
        s = self.s
        s.groups = (replace(s.groups[0], sample_ms=s.duration_ms * 2),)
        stats = rates(experiment(s))
        self.assertIsNone(stats["energy_per_delivery_nj"])
        self.assertIsNone(stats["delivery_fraction"])

    def test_csv_rows_preserve_exact_units(self):
        for kind, count in [
            ("energy", 7),
            ("observations", 5),
            ("delivery", 1),
            ("events", len(self.r["groups"][0]["events"])),
        ]:
            out = io.StringIO()
            export_csv(self.r, kind, out)
            rows = list(csv.DictReader(io.StringIO(out.getvalue())))
            self.assertEqual(len(rows), count)
            if kind == "energy":
                self.assertEqual(
                    sum(int(r["consumed_nj"]) for r in rows),
                    self.r["totals"]["consumed_nj"],
                )
            if kind == "events":
                times = [int(r["time_ms"]) for r in rows]
                self.assertEqual(times, sorted(times))

    def test_config_comparison_preserves_type_and_array_order(self):
        diffs = list(differences({"a": [1, 2], "b": True}, {"a": [2], "b": 1, "c": 3}))
        self.assertEqual([d.path for d in diffs], ["/a/0", "/a/1", "/b", "/c"])
