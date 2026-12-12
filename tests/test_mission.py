import unittest
from harvestsim.mission import run_mission


class MissionTests(unittest.TestCase):
    def run_schedule(self, sample, radio):
        return run_mission({"sample-s": sample, "transmit-s": radio})

    def test_scoring_uses_completed_radio_jobs(self):
        r = self.run_schedule(300, 1800)
        self.assertEqual((r["samples"], r["transmissions"]), (287, 47))
        self.assertEqual(r["mission"]["score"], 47)
        self.assertTrue(r["mission"]["qualified"])

    def test_rejections_disqualify_an_otherwise_productive_schedule(self):
        r = self.run_schedule(300, 900)
        self.assertGreaterEqual(r["samples"], r["mission"]["target_samples"])
        self.assertGreater(r["rejected"], 0)
        self.assertIsNone(r["mission"]["score"])

    def test_low_sampling_rate_fails_even_with_energy_to_spare(self):
        self.assertFalse(self.run_schedule(600, 3600)["mission"]["qualified"])

    def test_energy_budget_is_fixed(self):
        with self.assertRaises(ValueError):
            run_mission({"sample-s": 300, "transmit-s": 900, "initial-j": 10})
