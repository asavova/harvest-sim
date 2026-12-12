import itertools
import unittest
from harvestsim.lab.catalog import example
from harvestsim.lab.experiment import experiment
from harvestsim.lab.search import (
    Candidate,
    Requirements,
    Metrics,
    Trial,
    apply_candidate,
    frontier,
    grid,
    search,
)


class SearchTests(unittest.TestCase):
    def test_grid_is_bounded_sorted_and_deduplicated(self):
        items = grid([30, 10, 10], [40, 20])
        self.assertEqual(
            items, [Candidate(a, b) for a, b in itertools.product((10, 30), (20, 40))]
        )
        for a, b, budget in [([], [1], 10), ([0], [5], 5), ([1, 2], [3, 4], 3)]:
            with self.subTest(a=a), self.assertRaises(ValueError):
                grid(a, b, budget)

    def test_only_selected_group_is_changed(self):
        s = example("mixed-fleet")
        derived = apply_candidate(s, "machine", Candidate(123, 456))
        self.assertIs(s.groups[0], derived.groups[0])
        self.assertEqual(derived.groups[1].sample_ms, 123)
        self.assertEqual(s.groups[1].sample_ms, 5000)
        with self.assertRaisesRegex(ValueError, "Unknown group"):
            apply_candidate(s, "other", Candidate(1, 1))

    def test_parallel_and_serial_results_identical(self):
        s = example("bench-radio")
        args = (s, "fixture", [300, 500], [900, 1100])
        self.assertEqual(search(*args), search(*args, workers=2))

    def test_best_candidate_can_be_replayed(self):
        s = example("queue-pressure")
        result = search(s, "logger", [1000, 2000], [5000, 15000])
        trial = result["best"]
        derived = apply_candidate(s, "logger", Candidate(**trial["candidate"]))
        report = experiment(derived)
        self.assertEqual(trial["fingerprint"], report["fingerprint"])
        self.assertEqual(
            trial["metrics"]["delivered"], report["totals"]["data"]["delivered"]
        )
        self.assertIn(trial["candidate"], result["frontier"])

    def test_infeasible_grid_has_no_winner(self):
        r = search(
            example("bench-radio"), "fixture", [1000], [2000], Requirements(10**8)
        )
        self.assertEqual(r["qualified"], 0)
        self.assertEqual(r["frontier"], [])
        self.assertIsNone(r["best"])
        self.assertIn("minimum_delivered", r["trials"][0]["failures"])

    def test_pareto_keeps_tradeoffs_and_removes_dominated_rows(self):
        def trial(n, energy, delivered):
            return Trial(
                Candidate(n, n), Metrics(delivered, energy, 0, 0, 0, 0), (), ""
            )

        a = trial(1, 10, 8)
        b = trial(2, 20, 12)
        c = trial(3, 25, 10)
        self.assertEqual(frontier([a, b, c]), [a, b])

    def test_limits_are_inclusive(self):
        m = Metrics(10, 400, 5, 2, 1, 1)
        self.assertEqual(Requirements(10, 5, 2).failures(m), ())
        self.assertEqual(len(Requirements(11, 4, 1).failures(m)), 3)
