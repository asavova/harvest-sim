"""Finite FIFO sample storage with delivery deadlines and latency statistics."""

from collections import deque
from dataclasses import dataclass
from harvestsim.core import integer


@dataclass(frozen=True)
class Reading:
    sequence: int
    created_ms: int
    due_ms: int
    size_bytes: int


@dataclass(frozen=True)
class BufferPolicy:
    capacity_bytes: int
    reading_bytes: int
    packet_bytes: int
    deadline_ms: int
    overflow: str = "drop_newest"

    def __post_init__(self):
        integer(self.capacity_bytes)
        integer(self.reading_bytes, 1)
        integer(self.packet_bytes, 1)
        integer(self.deadline_ms)
        if self.overflow not in ("drop_newest", "drop_oldest"):
            raise ValueError("Unknown overflow policy")


class SampleBuffer:
    """A packet carries only complete readings; expiry is strictly after due_ms."""

    def __init__(self, policy):
        self.policy = policy
        self.queue = deque()
        self.bytes_used = 0
        self.peak_bytes = 0
        self.created = 0
        self.delivered = 0
        self.dropped = 0
        self.expired = 0
        self.packets = 0
        self.empty_windows = 0
        self.latency_sum_ms = 0
        self.latency_max_ms = 0
        self._time = 0

    def advance(self, now):
        integer(now, self._time)
        self._time = now
        while self.queue and self.queue[0].due_ms < now:
            self._pop()
            self.expired += 1

    def _pop(self):
        reading = self.queue.popleft()
        self.bytes_used -= reading.size_bytes
        return reading

    def sample(self, now):
        self.advance(now)
        self.created += 1
        size = self.policy.reading_bytes
        if size > self.policy.capacity_bytes:
            self.dropped += 1
            return
        if self.policy.overflow == "drop_oldest":
            while self.bytes_used + size > self.policy.capacity_bytes:
                self._pop()
                self.dropped += 1
        if self.bytes_used + size > self.policy.capacity_bytes:
            self.dropped += 1
            return
        self.queue.append(
            Reading(self.created, now, now + self.policy.deadline_ms, size)
        )
        self.bytes_used += size
        self.peak_bytes = max(self.peak_bytes, self.bytes_used)

    def transmit(self, now):
        self.advance(now)
        budget = self.policy.packet_bytes
        delivered = []
        while self.queue and self.queue[0].size_bytes <= budget:
            reading = self._pop()
            latency = now - reading.created_ms
            budget -= reading.size_bytes
            self.latency_sum_ms += latency
            self.latency_max_ms = max(self.latency_max_ms, latency)
            self.delivered += 1
            delivered.append(reading)
        if delivered:
            self.packets += 1
        else:
            self.empty_windows += 1
        return delivered

    def report(self, now):
        self.advance(now)
        return {
            "created": self.created,
            "delivered": self.delivered,
            "pending": len(self.queue),
            "dropped": self.dropped,
            "expired": self.expired,
            "bytes_used": self.bytes_used,
            "peak_bytes": self.peak_bytes,
            "packets": self.packets,
            "empty_windows": self.empty_windows,
            "latency_total_ms": self.latency_sum_ms,
            "latency_max_ms": self.latency_max_ms,
        }
