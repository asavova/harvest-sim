import unittest
from dataclasses import replace
from harvestsim.core import Device, Engine, State, ConstantPower
from harvestsim.lab.catalog import example, reference_board, BUILDERS
from harvestsim.lab.trace import Trace
from harvestsim.lab.experiment import experiment, check_balance
from harvestsim.lab.config import Scenario


class TraceDeviceTests(unittest.TestCase):
    def radio(self, initial, trace):
        clock = Engine()
        device = Device(clock, reference_board(), initial, 60000, 1000, trace=trace)
        return clock, device

    def test_sunset_mid_transmission_rejects_underfunded_job(self):
        # No net charge during sleep. Input drops to zero 20 ms into TX.
        trace = Trace((0, 1000, 1025), (15, 40000, 0), 2000)
        # Standby produces 197,500 nJ. Remaining TX and RX cost 1,500,000 nJ.
        # Concurrent harvest balances load for the first 20 ms of TX.
        clock, d = self.radio(1_302_499, trace)
        clock.run_until(1075)
        self.assertEqual(d.rejected, 1)
        self.assertEqual(d.transmissions, 0)
        clock, d = self.radio(1_302_500, trace)
        clock.run_until(1075)
        self.assertEqual(d.transmissions, 1)
        self.assertEqual(d.charge, 0)
        self.assertEqual(d.shutdowns, 1)

    def test_cold_start_across_dark_period(self):
        trace = Trace((0, 100, 200, 1000), (0, 10000, 0, 20000), 1500)
        clock, d = self.radio(0, trace)
        clock.run_until(1199)
        d.settle()
        self.assertEqual(d.state, State.OFF)
        self.assertEqual(d.charge, 4_980_000)
        clock.run_until(1200)
        self.assertEqual((d.recoveries, d.charge, d.state), (1, 5_000_000, State.SLEEP))

    def test_shutdown_leakage_can_discharge_partial_recovery(self):
        hw = reference_board()
        hw = replace(hw, controller=replace(hw.controller, shutdown=500, restart=10000))
        trace = Trace((0, 6, 16), (1500, 0, 1500), 40)
        clock = Engine()
        d = Device(clock, hw, 0, 1000, 1000, trace=trace)
        clock.run_until(24)
        d.settle()
        self.assertEqual(d.charge, 9000)
        clock.run_until(25)
        self.assertEqual(d.recoveries, 1)

    def test_trace_runs_on_the_same_clock_as_constant_source(self):
        hw = reference_board()
        hw = replace(hw, harvester=ConstantPower(26))
        a, b = Engine(), Engine()
        original = Device(a, hw, 90_000_000, 1350, 2999)
        projected = Device(
            b, hw, 90_000_000, 1350, 2999, trace=Trace((0,), (26,), 200_000)
        )
        for instant in [1, 1350, 1405, 2999, 65000, 81000]:
            a.run_until(instant)
            b.run_until(instant)
            original.settle()
            projected.settle()
            for field in (
                "state",
                "charge",
                "consumed",
                "spilled",
                "samples",
                "transmissions",
                "energy_by_state",
            ):
                self.assertEqual(
                    getattr(original, field), getattr(projected, field), field
                )

    def test_idle_depletion_rescheduled_at_source_boundary(self):
        clk, d = self.radio(100, Trace((0, 5), (15, 0), 50))
        clk.run_until(11)
        d.settle()
        self.assertEqual(d.charge, 10)
        clk.run_until(12)
        self.assertEqual(d.state, State.OFF)
        self.assertEqual(d.consumed, 175)

    def test_observer_marks_operation_starts_and_completions(self):
        seen = []
        clock = Engine()
        d = Device(
            clock,
            reference_board(),
            8_000_000,
            100,
            1000,
            observer=lambda device, event: seen.append(
                (device.last, device.state, event)
            ),
        )
        clock.run_until(175)
        self.assertIn((100, State.STANDBY, "operation"), seen)
        self.assertIn((105, State.SAMPLE, "operation"), seen)
        self.assertIn((155, State.PROCESS, "operation"), seen)
        self.assertIn((175, State.PROCESS, "sample_complete"), seen)
        self.assertEqual(d.samples, 1)


class ExperimentTests(unittest.TestCase):
    def test_cohorts_match_expanded_fleet(self):
        scenario = example("mixed-fleet")
        a = experiment(scenario, points=13, event_limit=3)
        b = experiment(scenario, points=13, event_limit=3, expanded=True)
        self.assertEqual(a["totals"], b["totals"])
        self.assertEqual(a["groups"], b["groups"])
        self.assertLess(a["engine_events"], b["engine_events"])

    def test_observations_do_not_change_results(self):
        s = example("bench-radio")
        a = experiment(s)
        b = experiment(s, points=501, event_limit=100)
        self.assertEqual(a["totals"], b["totals"])
        self.assertEqual(a["engine_events"], b["engine_events"])
        self.assertEqual(b["groups"][0]["observations"][-1]["time_ms"], s.duration_ms)

    def test_event_tail_does_not_change_event_count(self):
        s = example("queue-pressure")
        a = experiment(s, event_limit=8)["groups"][0]
        b = experiment(s, event_limit=2)["groups"][0]
        self.assertEqual(a["events_seen"], b["events_seen"])
        self.assertEqual(b["events"], a["events"][-2:])
        self.assertEqual(b["totals"]["data"]["dropped"] > 0, True)

    def test_open_outage_counted_to_horizon(self):
        s = example("bench-radio")
        s.traces["supply"] = Trace((0,), (0,), s.duration_ms)
        s.groups = (replace(s.groups[0], initial_nj=0, count=3),)
        t = experiment(s)["totals"]
        self.assertEqual(t["downtime_ms"], 3 * s.duration_ms)
        self.assertEqual(t["longest_outage_ms"], s.duration_ms)
        self.assertEqual(t["first_shutdown_ms"], 0)
        self.assertEqual(t["recoveries"], 0)

    def test_all_reference_cases_are_portable(self):
        for key in BUILDERS:
            with self.subTest(key=key):
                a = example(key)
                b = Scenario.from_document(a.document())
                self.assertEqual(a.fingerprint(), b.fingerprint())
                self.assertEqual(experiment(a)["totals"], experiment(b)["totals"])

    def test_data_conservation_detects_corruption(self):
        s = example("queue-pressure")
        totals = experiment(s)["totals"]
        totals["data"]["pending"] += 1
        with self.assertRaisesRegex(ArithmeticError, "delivery conservation"):
            check_balance(s, totals)

    def test_source_has_shifted_again_after_repeating_darkness(self):
        s = example("winter")
        t = experiment(s)["totals"]
        self.assertGreater(t["shutdowns"], 0)
        self.assertGreater(t["recoveries"], 0)
        self.assertEqual(t["harvested_nj"], 20 * 2 * 8 * 3_600_000 * 140)
