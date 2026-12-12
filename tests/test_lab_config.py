import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from harvestsim.lab.config import Scenario, load_trace
from harvestsim.lab.catalog import example


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.document = example("bench-radio").document()

    def test_reject_unknown_fields_at_each_level(self):
        for route in [
            (),
            ("hardware", "bench"),
            ("groups", 0),
            ("groups", 0, "buffer"),
            ("traces", "supply"),
            ("hardware", "bench", "transmit"),
        ]:
            doc = copy.deepcopy(self.document)
            target = doc
            for key in route:
                target = target[key]
            target["typo"] = 123
            with self.subTest(route=route), self.assertRaises(ValueError):
                Scenario.from_document(doc)

    def test_invalid_group_reference(self):
        for key in ("trace", "hardware"):
            doc = copy.deepcopy(self.document)
            doc["groups"][0][key] = "missing"
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Unknown"):
                Scenario.from_document(doc)

    def test_invalid_identity_and_versions(self):
        for field, value in [
            ("version", True),
            ("version", 2),
            ("duration_ms", 0),
            ("groups", []),
            ("name", " "),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                Scenario.from_document(self.document | {field: value})
        self.document["groups"] *= 2
        with self.assertRaisesRegex(ValueError, "Duplicate group"):
            Scenario.from_document(self.document)

    def test_fingerprint_changes_with_scenario_inputs(self):
        before = Scenario.from_document(self.document).fingerprint()
        self.document["groups"][0]["sample_ms"] += 1
        after = Scenario.from_document(self.document).fingerprint()
        self.assertNotEqual(before, after)

    def test_csv_snapshot_replays_without_source_file(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            csvpath = root / "power.csv"
            csvpath.write_text("time_ms,power_uw\n0,15\n500,0\n")
            self.document["traces"]["supply"] = {"csv": "power.csv", "end_ms": 600}
            configpath = root / "scenario.json"
            configpath.write_text(json.dumps(self.document))
            snapshot = Scenario.read(configpath)
            csvpath.unlink()
            recreated = Scenario.from_document(snapshot.document())
            self.assertEqual(recreated.fingerprint(), snapshot.fingerprint())

    def test_csv_reference_requires_directory(self):
        with self.assertRaisesRegex(ValueError, "local scenario file"):
            load_trace({"csv": "example.csv", "end_ms": 1})

    def test_csv_path_stays_within_scenario_directory(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "inside"):
                load_trace({"csv": "../elsewhere", "end_ms": 1}, tmp)

    def test_converter_trace_contract(self):
        doc = {
            "source": {"times_ms": [0, 3], "powers_uw": [80, 10], "end_ms": 10},
            "end_ms": 10,
            "converter": {
                "start_uw": 50,
                "stop_uw": 20,
                "quiescent_uw": 5,
                "maximum_output_uw": 100,
                "input_uw": [0],
                "efficiency_ppm": [800000],
            },
        }
        trace = load_trace(doc)
        self.assertEqual(trace.powers, (60, 0))
        self.assertEqual(trace.energy(0, 10), 180)
