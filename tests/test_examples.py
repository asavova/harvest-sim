import unittest
from harvestsim.core import State
from harvestsim.examples import CASES, run_case
from harvestsim.run import simulate


class ComponentChecks(unittest.TestCase):
    def test_reference_cases(self):
        for case in CASES:
            with self.subTest(case=case.name):
                d = run_case(case)
                for key, expected in case.expected.items():
                    self.assertEqual(getattr(d, key), expected, key)
                self.assertEqual(sum(d.energy_by_state.values()), d.consumed)
                self.assertEqual(
                    case.initial_nj + d.harvested, d.charge + d.spilled + d.consumed
                )

    def test_full_radio_cycle_breakdown(self):
        d = run_case(CASES[0])
        self.assertEqual(
            {s: n for s, n in d.energy_by_state.items() if n},
            {
                State.SLEEP: 15000,
                State.STANDBY: 2500,
                State.TX: 2000000,
                State.RX: 300000,
            },
        )

    def test_fleet_totals_include_sleep_and_partial_jobs(self):
        r = simulate(
            {"devices": 3, "days": "0.0000125", "transmit-s": "1.05", "harvest-uw": 0}
        )
        # At 1,080 ms each radio has spent 25 ms in TX after 5 ms of standby.
        self.assertEqual(r["consumed_by_state_nj"][State.TX], 3 * 25 * 40000)
        self.assertEqual(sum(r["consumed_by_state_nj"].values()), r["consumed"])
