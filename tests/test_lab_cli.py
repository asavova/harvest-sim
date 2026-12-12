from contextlib import redirect_stdout, redirect_stderr
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from harvestsim.lab.__main__ import main


class CliTests(unittest.TestCase):
    def run_text(self, *args):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(list(args)), 0)
        return output.getvalue()

    def run_json(self, *args):
        return json.loads(self.run_text(*args))

    def test_reference_config_is_reusable(self):
        examples = self.run_json("examples")
        self.assertIn("bench-radio", [r["key"] for r in examples])
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "scenario.json"
            file.write_text(self.run_text("describe", "bench-radio"))
            a = self.run_json("run", str(file))
            b = self.run_json("run", "bench-radio")
            self.assertEqual(a, b)

    def test_archive_workflow(self):
        with TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "archive.db")
            first = self.run_json(
                "run", "bench-radio", "--archive", db, "--points", "3", "--tag", "A"
            )
            second = self.run_json("run", "bench-radio", "--archive", db, "--expanded")
            a = str(first["run_id"])
            b = str(second["run_id"])
            history = self.run_json("history", db, "--tag", "A")
            self.assertEqual([i["id"] for i in history], [int(a)])
            self.assertEqual(
                self.run_json("show", db, a)["result"]["fingerprint"],
                first["fingerprint"],
            )
            self.assertTrue(self.run_json("replay", db, a)["matched"])
            self.assertEqual(
                self.run_json("compare", db, a, b)["delta"]["charge_nj"], 0
            )
            rows = list(
                csv.DictReader(
                    io.StringIO(self.run_text("export", db, a, "observations"))
                )
            )
            self.assertEqual(len(rows), 4)

    def test_grid_search_cli(self):
        r = self.run_json(
            "search",
            "queue-pressure",
            "logger",
            "--samples",
            "1000,2000",
            "--radios",
            "5000,9000",
        )
        self.assertEqual(r["evaluated"], 4)
        self.assertGreater(r["best"]["metrics"]["delivered"], 0)

    def test_bench_commands_share_units(self):
        args = ["mixed-fleet", "light", "machine"]
        sizing = self.run_json("size", *args)
        capacity = sizing["minimum_capacity_nj"]
        self.assertGreater(capacity, 0)
        bench = self.run_json(
            "bench", *args, "--capacity", str(capacity), "--initial", str(capacity)
        )
        self.assertEqual(bench["storage"]["unmet_nj"], 0)
        cal = self.run_json("calibrate", *args)
        self.assertEqual(
            cal["energy_bias_nj"],
            bench["supply"]["energy_nj"] - bench["load"]["energy_nj"],
        )

    def test_fit_profile_cli_with_holdout(self):
        with TemporaryDirectory() as tmp:
            training = Path(tmp) / "fit.csv"
            holdout = Path(tmp) / "check.csv"
            training.write_text("energy_nj,sleep_ms,transmit_ms\n15,5,0\n250,0,5\n")
            holdout.write_text("energy_nj,transmit_ms,sleep_ms\n265,5,5\n")
            r = self.run_json(
                "fit-profile",
                str(training),
                "--holdout",
                str(holdout),
                "--scenario",
                "winter",
                "--hardware",
                "station",
            )
            self.assertEqual(r["holdout"]["rmse_uw"], 0)
            self.assertEqual(r["scenario"]["hardware"]["station"]["sleep_uw"], 3)

    def test_cli_errors_are_actionable(self):
        for args, message in [
            (
                ["search", "bench-radio", "fixture", "--samples", "x", "--radios", "2"],
                "comma-separated",
            ),
            (["size", "winter", "absent", "winter"], "Unknown trace"),
            (["run", "bench-radio", "--points", "-1"], "integer"),
        ]:
            with self.subTest(args=args):
                err = io.StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit) as caught:
                    main(args)
                self.assertEqual(caught.exception.code, 2)
                self.assertIn(message, err.getvalue())
