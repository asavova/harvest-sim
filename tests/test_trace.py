import io
import random
import unittest
from harvestsim.lab.trace import Trace, read_csv, write_csv, exact_units


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.trace = Trace((0, 3, 7), (2, 0, 9), 10)

    def test_exact_endpoint_convention(self):
        expected = [2, 2, 2, 0, 0, 0, 0, 9, 9, 9, 0, 0]
        self.assertEqual([self.trace.power_at(i) for i in range(12)], expected)
        self.assertEqual(self.trace.energy(3, 3), 0)

    def test_prefix_integrals_agree_with_tick_reference(self):
        rng = random.Random(44)
        for repeats in (False, True):
            for _ in range(15):
                stamps = (0, *sorted(rng.sample(range(1, 30), 7)))
                powers = tuple(rng.randrange(12) for _ in stamps)
                trace = Trace(stamps, powers, 30, repeats)
                for _ in range(12):
                    start = rng.randrange(80)
                    end = start + rng.randrange(40)
                    expected = sum(trace.power_at(i) for i in range(start, end))
                    self.assertEqual(trace.energy(start, end), expected)
                    spans = list(trace.intervals(start, end))
                    self.assertEqual(sum((b - a) * p for a, b, p in spans), expected)
                    self.assertEqual(sum(b - a for a, b, _ in spans), end - start)

    def test_large_period_count(self):
        trace = Trace((0, 1), (3, 7), 2, True)
        self.assertEqual(trace.energy(0, 2 * 10**12), 10**13)
        self.assertEqual(trace.next_change(2 * 10**12), 2 * 10**12 + 1)

    def test_aggregate_partial_last_bin(self):
        self.assertEqual(
            list(self.trace.bins(0, 10, 4)), [(0, 4, 6), (4, 8, 9), (8, 10, 18)]
        )
        self.assertEqual(list(self.trace.bins(4, 4, 10)), [])

    def test_source_has_finite_tail(self):
        self.assertIsNone(self.trace.next_change(11))
        self.assertEqual(list(self.trace.intervals(10, 15)), [(10, 15, 0)])

    def test_daylight_boundaries(self):
        day = 86_400_000
        trace = Trace.rectangular_day(100, 0, day)
        self.assertEqual(trace.energy(day, 2 * day), 100 * day)
        trace = Trace.rectangular_day(17, 100, 900)
        self.assertEqual(trace.power_at(100), 17)
        self.assertEqual(trace.power_at(900), 0)
        self.assertEqual(trace.energy(0, day), 800 * 17)

    def test_invalid_breakpoints(self):
        for args in [
            ((), (), 10),
            ((1,), (2,), 10),
            ((0, 2, 2), (1, 2, 3), 10),
            ((0, 3), (1,), 10),
            ((0,), (1,), 0),
            ((0,), (-1,), 10),
            ((0, 4), (1, 2), 4),
            ((False,), (1,), 5),
            ((0,), (True,), 5),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                Trace(*args)

    def test_input_collections_are_frozen(self):
        times = [0, 5]
        trace = Trace(times, [1, 2], 10)
        times[0] = 4
        self.assertEqual(trace.times, (0, 5))

    def test_decimal_units(self):
        self.assertEqual(exact_units("0.001", 1000, "time"), 1)
        for text in ("-1", "nan", "Infinity", "foo", "1e-999999", "0.0001"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                exact_units(text, 1000, "time")

    def test_csv_power_conversion_and_roundtrip(self):
        data = io.StringIO("time_s,power_mw\n0,0.12\n0.105,1.3\n")
        trace = read_csv(data, 500, True)
        self.assertEqual(trace.times, (0, 105))
        self.assertEqual(trace.powers, (120, 1300))
        out = io.StringIO()
        write_csv(trace, out)
        self.assertEqual(read_csv(io.StringIO(out.getvalue()), 500, True), trace)

    def test_electrical_samples(self):
        stream = io.StringIO("time_ms,voltage_mv,current_ma\n0,3300,0.01\n")
        self.assertEqual(read_csv(stream, 5).powers, (33,))
        stream = io.StringIO("time_ms,voltage_mv,current_ma\n0,0.1,0.1\n")
        with self.assertRaisesRegex(ValueError, "CSV line 2"):
            read_csv(stream, 5)

    def test_malformed_csv(self):
        documents = [
            "time_ms,power_uw,power_uw\n0,1,1",
            "time_ms,time_s,power_uw\n0,0,1",
            "time_ms,temp\n0,5",
            "time_s,power_w\n0,",
            "time_s,power_w\n0,1,2",
            "time_s,power_w\n0",
            "time_ms,power_uw\n0,1\n0,2",
        ]
        for data in documents:
            with self.subTest(data=data), self.assertRaises(ValueError):
                read_csv(io.StringIO(data), 10)
