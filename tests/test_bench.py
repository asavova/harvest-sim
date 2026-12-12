import random
import unittest
from fractions import Fraction
from harvestsim.core import Operation
from harvestsim.lab.trace import Trace
from harvestsim.lab.storage import Ledger, reserve
from harvestsim.lab.bench import (
    aligned,
    characterize,
    minimum_full_capacity,
    compare_traces,
    PowerDistribution,
)
from harvestsim.lab.converter import EfficiencyCurve, Converter


class BenchTests(unittest.TestCase):
    def test_fractional_crossing(self):
        result = characterize(Trace((0,), (0,), 10), Trace((0,), (3,), 10), 10, 10, 5)
        crossing = result["crossings"][0]
        self.assertEqual(crossing["kind"], "empty")
        self.assertEqual(
            Fraction(crossing["time_numerator_ms"], crossing["time_denominator"]),
            Fraction(5, 3),
        )
        self.assertEqual(result["storage"]["unmet_nj"], 25)
        self.assertEqual(result["storage"]["delivered_nj"], 5)

    def test_crossing_log_is_bounded_without_changing_metrics(self):
        supply = Trace((0, 1), (10, 0), 2, True)
        demand = Trace((0,), (5,), 20)
        result = characterize(supply, demand, 20, 2, 0, crossing_limit=2)
        self.assertEqual(len(result["crossings"]), 2)
        self.assertEqual(result["crossing_count"], 20)
        result2 = characterize(supply, demand, 20, 2, 0, crossing_limit=0)
        self.assertEqual(result["storage"], result2["storage"])

    def test_measured_error_uses_elapsed_time(self):
        a = Trace((0, 1), (20, 10), 10)
        b = Trace((0,), (10,), 10)
        diff = compare_traces(a, b, 0, 10)
        self.assertEqual(diff["energy_bias_nj"], 10)
        self.assertEqual(diff["mean_absolute_error_uw"], 1)
        self.assertAlmostEqual(diff["rmse_uw"], 10**0.5)
        self.assertEqual(diff["first_peak_ms"], 0)

    def test_equal_error_each_direction(self):
        a = Trace((0, 2), (10, 0), 4)
        b = Trace((0,), (5,), 4)
        report = compare_traces(a, b, 0, 4)
        self.assertEqual(report["energy_bias_nj"], 0)
        self.assertEqual(report["absolute_energy_error_nj"], 20)

    def test_weighted_percentile(self):
        d = PowerDistribution()
        self.assertIsNone(d.quantile(95))
        d.add(10, 95)
        d.add(50, 5)
        d.add(0, 0)
        self.assertEqual(d.quantile(95), 10)
        self.assertEqual(d.quantile(96), 50)
        self.assertEqual(d.report()["mean_uw"], 12)

    def test_minimum_capacity_against_enumeration(self):
        rng = random.Random(92)
        for _ in range(100):
            source = Trace(
                tuple(range(6)), tuple(rng.randrange(5) for _ in range(6)), 6
            )
            load = Trace(tuple(range(6)), tuple(rng.randrange(5) for _ in range(6)), 6)
            expected = 0
            for cap in range(25):
                charge = cap
                for a, b in zip(source.powers, load.powers):
                    charge = min(cap, charge + a - b)
                    if charge < 0:
                        break
                else:
                    expected = cap
                    break
            result = minimum_full_capacity(source, load, 6)
            self.assertEqual(result["minimum_capacity_nj"], expected)
            a, b = result["critical_start_ms"], result["critical_end_ms"]
            self.assertEqual(load.energy(a, b) - source.energy(a, b), expected)

    def test_simultaneous_input_and_load_change_once(self):
        a = Trace((0, 2), (1, 2), 4, True)
        spans = list(aligned(a, a, 0, 8))
        self.assertEqual(
            [(s.start_ms, s.end_ms) for s in spans], [(0, 2), (2, 4), (4, 6), (6, 8)]
        )

    def test_reserve_matches_every_possible_initial_charge(self):
        rng = random.Random(1729)
        for _ in range(100):
            t = Trace((0, 2, 4), tuple(rng.randrange(7) for _ in range(3)), 6)
            ops = [Operation(rng.randrange(7), 3), Operation(rng.randrange(7), 3)]
            feasible = []
            for initial in range(11):
                energy = Ledger(10, initial)
                for i, op in enumerate(ops):
                    energy.advance(t, 3 * i, 3 * i + 3, op.microwatts)
                if not energy.unmet_nj:
                    feasible.append(initial)
            self.assertEqual(reserve(t, 10, 0, ops), min(feasible, default=None))


class ConverterTests(unittest.TestCase):
    def test_curve_exact_interpolation(self):
        curve = EfficiencyCurve((10, 20), (200000, 800000))
        self.assertEqual(curve.at(15), Fraction(1, 2))
        self.assertEqual(curve.at(0), Fraction(1, 5))
        self.assertEqual(curve.at(50), Fraction(4, 5))

    def test_hysteresis_and_loss_accounting(self):
        converter = Converter(100, 40, 5, 60, EfficiencyCurve((0,), (800000,)))
        source = Trace((0, 1, 2, 3, 4), (70, 100, 70, 40, 70), 5)
        bus, stats = converter.transform(source, 5)
        self.assertEqual([bus.power_at(t) for t in range(5)], [0, 60, 52, 0, 0])
        self.assertEqual(stats["starts"], 1)
        self.assertEqual(stats["stops"], 1)
        self.assertEqual(stats["loss_nj"]["clipped"], 16)
        self.assertEqual(
            stats["input_nj"], sum(stats["loss_nj"].values()) + stats["output_nj"]
        )

    def test_no_negative_output_below_quiescent(self):
        c = Converter(20, 5, 50, 100, EfficiencyCurve((0,), (1000000,)))
        enabled, power, loss = c.interval(25, False)
        self.assertTrue(enabled)
        self.assertEqual(power, 0)
        self.assertEqual(loss["quiescent"], 25)

    def test_invalid_curve_and_thresholds(self):
        for powers, eff in [
            ((), ()),
            ((1, 1), (1, 1)),
            ((1,), (-1,)),
            ((1,), (1000001,)),
        ]:
            with self.subTest(powers=powers), self.assertRaises(ValueError):
                EfficiencyCurve(powers, eff)
        with self.assertRaises(ValueError):
            Converter(5, 5, 0, 100, EfficiencyCurve((1,), (1,)))
