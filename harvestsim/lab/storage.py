"""Exact bus/storage balance and backwards operation admission."""

from dataclasses import dataclass
from harvestsim.core import integer
from .trace import Trace


@dataclass
class Ledger:
    capacity_nj: int
    charge_nj: int
    harvested_nj: int = 0
    delivered_nj: int = 0
    spilled_nj: int = 0
    unmet_nj: int = 0

    def __post_init__(self):
        integer(self.capacity_nj, 1)
        integer(self.charge_nj)
        if self.charge_nj > self.capacity_nj:
            raise ValueError("Charge exceeds capacity")

    def interval(self, duration_ms, supply_uw, load_uw):
        integer(duration_ms)
        integer(supply_uw)
        integer(load_uw)
        supply = supply_uw * duration_ms
        request = load_uw * duration_ms
        available = self.charge_nj + supply
        delivered = min(available, request)
        remaining = available - delivered
        self.charge_nj = min(self.capacity_nj, remaining)
        self.harvested_nj += supply
        self.delivered_nj += delivered
        self.unmet_nj += request - delivered
        self.spilled_nj += remaining - self.charge_nj
        return delivered

    def advance(self, trace, start_ms, end_ms, load_uw):
        delivered = 0
        for start, end, power in trace.intervals(start_ms, end_ms):
            delivered += self.interval(end - start, power, load_uw)
        return delivered


def reserve(trace: Trace, capacity_nj, start_ms, steps):
    """Return minimum starting nJ, or None if no possible starting charge works.

    Work backwards because early surplus may spill before a later deficit.
    Splitting each operation at trace boundaries also catches a prefix deficit
    that would be invisible in the job's net energy total.
    """
    integer(start_ms)
    integer(capacity_nj, 1)
    cursor = start_ms
    segments = []
    for step in steps:
        end = cursor + step.millis
        for a, b, power in trace.intervals(cursor, end):
            segments.append((b - a) * (step.microwatts - power))
        cursor = end
    required = 0
    for deficit in reversed(segments):
        required = max(0, required + deficit)
        if required > capacity_nj:
            return None
    return required
