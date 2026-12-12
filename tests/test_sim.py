import unittest
from harvestsim.core import (
    ConstantPower,
    Controller,
    Device,
    Engine,
    Hardware,
    MCU,
    Operation,
    Radio,
    State,
    Storage,
)
from harvestsim.run import simulate


class SimulationTests(unittest.TestCase):
    def hardware(self, harvest=0, sleep=2):
        op = Operation(10, 2)
        return Hardware(
            MCU(sleep, op),
            (op, op),
            Radio(op, op),
            Storage(1000),
            Controller(op, 1, 150),
            ConstantPower(harvest),
        )

    def test_fifo(self):
        clock, trace = Engine(), []

        def nested():
            trace.append(1)
            clock.at(1, lambda: trace.append(3))

        clock.at(1, nested)
        clock.at(1, lambda: trace.append(2))
        clock.run_until(1)
        self.assertEqual(trace, [1, 2, 3])

    def test_lifecycle_and_cost(self):
        clock = Engine()
        d = Device(clock, self.hardware(), 500, 20, 20)
        states = [
            State.SLEEP,
            State.STANDBY,
            State.SAMPLE,
            State.SAMPLE,
            State.PROCESS,
            State.STANDBY,
            State.TX,
            State.RX,
            State.SLEEP,
        ]
        for t, state in zip([0, 20, 22, 24, 26, 28, 30, 32, 34], states):
            clock.run_until(t)
            self.assertEqual(d.state, state)
        self.assertEqual(
            (d.samples, d.transmissions, d.charge, d.consumed), (1, 1, 320, 180)
        )

    def test_depletion_and_recovery(self):
        clock = Engine()
        d = Device(clock, self.hardware(4, 6), 10, 20, 100)
        for t, state in [(5, State.OFF), (55, State.SLEEP), (83, State.SLEEP)]:
            clock.run_until(t)
            self.assertEqual(d.state, state)
        self.assertEqual(
            (d.samples, d.shutdowns, d.recoveries, d.charge), (1, 1, 1, 62)
        )

    def test_invalid_and_rejected(self):
        clock = Engine()
        with self.assertRaises(ValueError):
            Device(clock, self.hardware(), 1001, 20, 20)
        with self.assertRaises(ValueError):
            simulate({"days": "nan"})
        d = Device(clock, self.hardware(), 51, 10, 100)
        clock.run_until(26)
        self.assertEqual((d.rejected, d.charge, d.consumed), (2, 0, 51))

    def test_independent_devices(self):
        clock, hw = Engine(), self.hardware(4)
        a, b = (Device(clock, hw, n, 20, 30) for n in (0, 500))
        clock.run_until(45)
        self.assertNotEqual(a.charge, b.charge)
        self.assertNotEqual(a.shutdowns, b.shutdowns)

    def test_observation_preserves_results_and_conservation(self):
        cfg = {"devices": "3", "days": "1", "harvest-uw": "2000"}
        a, b = simulate(cfg), simulate(cfg, 96)
        for key in a.keys() - {"elapsed", "trace"}:
            self.assertEqual(a[key], b[key])
        self.assertGreater(a["spilled"], 0)
        self.assertEqual(
            15 * 10**9 + a["harvested"], a["charge"] + a["consumed"] + a["spilled"]
        )

    def test_station_observations_share_the_fleet_clock(self):
        r = simulate({"devices": 2, "days": 1, "initial-j": 0, "harvest-uw": 0}, 4)
        readings = r["station"]["readings"]
        self.assertEqual([o["time_ms"] for o in readings], [t for t, _ in r["trace"]])
        self.assertTrue(
            all(o["state"] == "Shutdown" and o["charge_nj"] == 0 for o in readings)
        )
        r = simulate({"devices": 2, "days": 1}, 4)
        for o, (_, charge) in zip(r["station"]["readings"], r["trace"]):
            self.assertEqual(2 * o["charge_nj"], charge)
