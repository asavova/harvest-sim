import io
import unittest
from dataclasses import replace
from harvestsim.lab.calibration import (
    Measurements,
    Window,
    assess,
    calibrated_hardware,
    fit,
)
from harvestsim.lab.catalog import reference_board


class CalibrationTests(unittest.TestCase):
    def test_exact_mixed_windows_identify_individual_powers(self):
        samples = Measurements.read(
            io.StringIO(
                "energy_nj,sleep_ms,transmit_ms\n250,10,2\n2010,2,20\n550,10,5\n"
            )
        )
        result = fit(samples)
        self.assertEqual(result["integer_powers_uw"], {"sleep": 5, "transmit": 100})
        self.assertAlmostEqual(result["floating_fit"]["rmse_uw"], 0)
        self.assertEqual(result["integer_fit"]["bias_uw"], 0)

    def test_solve_after_column_pivot(self):
        windows = Measurements(
            ("sleep", "process", "transmit"),
            tuple(
                Window(row, sum(t * p for t, p in zip(row, [2, 7, 30])))
                for row in [
                    (1, 100, 0),
                    (2, 0, 20),
                    (1, 10, 200),
                    (0, 100, 1),
                    (3, 20, 50),
                ]
            ),
        )
        result = fit(windows)
        self.assertEqual(
            result["integer_powers_uw"], {"sleep": 2, "process": 7, "transmit": 30}
        )

    def test_rank_deficiency_is_reported(self):
        samples = Measurements(
            ("sleep", "receive"), (Window((1, 2), 10), Window((2, 4), 20))
        )
        with self.assertRaisesRegex(ValueError, "distinguish"):
            fit(samples)

    def test_insufficient_rows(self):
        data = Measurements(("sleep", "receive"), (Window((5, 2), 10),))
        with self.assertRaisesRegex(ValueError, "independent window"):
            fit(data)

    def test_inconsistent_negative_fit(self):
        data = Measurements(
            ("sleep", "receive"), (Window((1, 1), 2), Window((2, 1), 1))
        )
        with self.assertRaisesRegex(ValueError, "negative"):
            fit(data)

    def test_holdout_uses_named_columns_and_rounding_error(self):
        training = Measurements(("sleep",), (Window((2,), 3),))
        result = fit(training)
        self.assertAlmostEqual(result["powers_uw"]["sleep"], 1.5)
        held = Measurements(("sleep",), (Window((4,), 6),))
        metrics = assess(held, result["integer_powers_uw"])
        self.assertAlmostEqual(abs(metrics["bias_uw"]), 0.5)
        self.assertEqual(metrics["window_count"], 1)

    def test_input_validation(self):
        for text in [
            "",
            "power,sleep_ms\n0,1",
            "energy_nj,sleep_ms\n1,0",
            "energy_nj,sleep_ms\n1,1,1",
            "energy_nj,unknown_ms\n1,1",
            "energy_nj,sleep_ms,sleep_ms\n1,1,2",
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                Measurements.read(io.StringIO(text))

    def test_apply_only_measured_channels(self):
        a = reference_board()
        b = calibrated_hardware(a, {"sleep": 3, "transmit": 52000, "sample": 1200})
        self.assertEqual(a.mcu.sleep, 15)
        self.assertEqual(b.mcu.sleep, 3)
        self.assertEqual(b.radio.transmit.microwatts, 52000)
        self.assertEqual(a.radio.transmit.millis, b.radio.transmit.millis)
        self.assertEqual(b.sensors[0].microwatts, 1200)
        self.assertEqual(a.radio.receive, b.radio.receive)

    def test_refuse_ambiguous_sensor_fit(self):
        hw = reference_board()
        hw = replace(hw, sensors=hw.sensors * 2)
        with self.assertRaisesRegex(ValueError, "multiple sensors"):
            calibrated_hardware(hw, {"sample": 5})
