import random
import unittest
from harvestsim.lab.buffer import BufferPolicy, SampleBuffer


class DeliveryTests(unittest.TestCase):
    def buffer(self, **changes):
        config = dict(
            capacity_bytes=10, reading_bytes=3, packet_bytes=7, deadline_ms=20
        )
        return SampleBuffer(BufferPolicy(**(config | changes)))

    def test_mtu_never_splits_a_reading(self):
        q = self.buffer()
        for t in [1, 2, 3]:
            q.sample(t)
        packet = q.transmit(6)
        self.assertEqual([r.sequence for r in packet], [1, 2])
        r = q.report(6)
        self.assertEqual(r["pending"], 1)
        self.assertEqual(r["bytes_used"], 3)
        self.assertEqual(r["latency_total_ms"], 9)
        self.assertEqual(r["latency_max_ms"], 5)

    def test_newest_and_oldest_drops_keep_different_data(self):
        for mode, expected in [("drop_oldest", [2, 3]), ("drop_newest", [1, 2])]:
            with self.subTest(mode=mode):
                q = self.buffer(overflow=mode, capacity_bytes=6)
                for time in [0, 1, 2]:
                    q.sample(time)
                self.assertEqual([r.sequence for r in q.transmit(2)], expected)
                self.assertEqual(q.report(2)["dropped"], 1)

    def test_expiry_boundary_is_inclusive(self):
        q = self.buffer(deadline_ms=5)
        q.sample(0)
        q.sample(1)
        packet = q.transmit(6)
        self.assertEqual([r.sequence for r in packet], [2])
        self.assertEqual(q.report(6)["expired"], 1)

    def test_expired_data_frees_space_before_overflow(self):
        q = self.buffer(capacity_bytes=3, deadline_ms=2)
        q.sample(0)
        q.sample(3)
        self.assertEqual((q.expired, q.dropped, q.bytes_used), (1, 0, 3))

    def test_oversized_reading_and_small_packet(self):
        q = self.buffer(capacity_bytes=2)
        q.sample(0)
        self.assertEqual(q.report(0)["dropped"], 1)
        q = self.buffer(packet_bytes=2)
        q.sample(0)
        self.assertEqual(q.transmit(0), [])
        self.assertEqual(q.report(0)["empty_windows"], 1)
        self.assertEqual(q.report(21)["expired"], 1)

    def test_conservation_over_random_events(self):
        rng = random.Random(101)
        for policy in ("drop_oldest", "drop_newest"):
            q = self.buffer(overflow=policy)
            for now in range(1000):
                if rng.randrange(3):
                    q.sample(now)
                else:
                    q.transmit(now)
                report = q.report(now)
                self.assertLessEqual(report["bytes_used"], 10)
                self.assertEqual(
                    report["created"],
                    sum(
                        report[k]
                        for k in ("delivered", "dropped", "expired", "pending")
                    ),
                )

    def test_time_cannot_reverse(self):
        q = self.buffer()
        q.sample(8)
        with self.assertRaises(ValueError):
            q.transmit(7)

    def test_invalid_configuration(self):
        for change in [
            dict(overflow="discard"),
            dict(reading_bytes=0),
            dict(deadline_ms=-1),
            dict(packet_bytes=0),
            dict(capacity_bytes=-1),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.buffer(**change)
