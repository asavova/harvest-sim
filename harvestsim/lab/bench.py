"""Open-loop bench analysis with known input and load traces.

In contrast to an autonomous Device, a bench load keeps requesting energy
after brownout. Unserved energy is reported, not silently deleted.
"""

from collections import Counter
from dataclasses import dataclass, asdict
from fractions import Fraction
from harvestsim.core import integer
from .storage import Ledger


@dataclass(frozen=True)
class Span:
    start_ms: int
    end_ms: int
    input_uw: int
    load_uw: int

    @property
    def duration(self):
        return self.end_ms - self.start_ms

    @property
    def net_power(self):
        return self.input_uw - self.load_uw


def aligned(supply, load, start_ms, end_ms):
    integer(start_ms)
    integer(end_ms, start_ms)
    cursor = start_ms
    while cursor < end_ms:
        boundaries = [end_ms]
        for trace in (supply, load):
            change = trace.next_change(cursor)
            if change is not None:
                boundaries.append(change)
        stop = min(boundaries)
        yield Span(cursor, stop, supply.power_at(cursor), load.power_at(cursor))
        cursor = stop


@dataclass(frozen=True)
class Crossing:
    kind: str
    time_numerator_ms: int
    time_denominator: int

    @classmethod
    def at(cls, kind, start, energy, rate):
        instant = Fraction(start) + Fraction(energy, rate)
        return cls(kind, instant.numerator, instant.denominator)


class PowerDistribution:
    """Time-weighted load distribution for unequal-duration measurements."""

    def __init__(self):
        self.durations = Counter()
        self.time_ms = 0
        self.energy_nj = 0
        self.square_integral = 0

    def add(self, power, duration):
        integer(power)
        integer(duration)
        if duration:
            self.durations[power] += duration
            self.time_ms += duration
            self.energy_nj += power * duration
            self.square_integral += power * power * duration

    def quantile(self, percent):
        integer(percent)
        if percent > 100:
            raise ValueError("Percentile must be between zero and one hundred")
        if not self.time_ms:
            return None
        threshold = (self.time_ms * percent + 99) // 100
        seen = 0
        for power, duration in sorted(self.durations.items()):
            seen += duration
            if seen >= threshold:
                return power

    def report(self):
        if not self.time_ms:
            return {"duration_ms": 0, "energy_nj": 0}
        mean = Fraction(self.energy_nj, self.time_ms)
        variance = Fraction(self.square_integral, self.time_ms) - mean * mean
        return {
            "duration_ms": self.time_ms,
            "energy_nj": self.energy_nj,
            "minimum_uw": min(self.durations),
            "maximum_uw": max(self.durations),
            "median_uw": self.quantile(50),
            "p95_uw": self.quantile(95),
            "mean_uw": float(mean),
            "variance_uw2": float(variance),
        }


def characterize(supply, load, end_ms, capacity_nj, initial_nj, *, crossing_limit=100):
    integer(end_ms, 1)
    integer(crossing_limit)
    storage = Ledger(capacity_nj, initial_nj)
    source_stats = PowerDistribution()
    load_stats = PowerDistribution()
    crossings = []
    total_crossings = 0
    min_charge = max_charge = initial_nj
    for span in aligned(supply, load, 0, end_ms):
        before = storage.charge_nj
        source_stats.add(span.input_uw, span.duration)
        load_stats.add(span.load_uw, span.duration)
        storage.interval(span.duration, span.input_uw, span.load_uw)
        current = storage.charge_nj
        crossing = None
        if before > 0 and current == 0:
            crossing = Crossing.at("empty", span.start_ms, before, -span.net_power)
        elif before < capacity_nj and current == capacity_nj:
            crossing = Crossing.at(
                "full", span.start_ms, capacity_nj - before, span.net_power
            )
        if crossing:
            total_crossings += 1
            if len(crossings) < crossing_limit:
                crossings.append(asdict(crossing))
        min_charge = min(min_charge, current)
        max_charge = max(max_charge, current)
    return {
        "supply": source_stats.report(),
        "load": load_stats.report(),
        "storage": asdict(storage),
        "minimum_charge_nj": min_charge,
        "maximum_charge_nj": max_charge,
        "crossing_count": total_crossings,
        "crossings": crossings,
    }


def minimum_full_capacity(supply, load, end_ms):
    """Minimum capacity starting full for a finite open-loop workload.

    The largest cumulative deficit since the last net-energy high point is
    necessary and sufficient. Recover the actual worst interval as evidence.
    """
    integer(end_ms, 1)
    deficit = worst = 0
    start = worst_start = worst_end = 0
    for span in aligned(supply, load, 0, end_ms):
        deficit -= span.net_power * span.duration
        if deficit <= 0:
            deficit = 0
            start = span.end_ms
        elif deficit > worst:
            worst = deficit
            worst_start = start
            worst_end = span.end_ms
    return {
        "minimum_capacity_nj": worst,
        "critical_start_ms": worst_start,
        "critical_end_ms": worst_end,
    }


def compare_traces(predicted, measured, start_ms, end_ms):
    """Positive bias means the model predicts more energy than measured."""
    integer(start_ms)
    integer(end_ms, start_ms + 1)
    abs_error = square_error = bias = 0
    worst = 0
    worst_at = start_ms
    for span in aligned(predicted, measured, start_ms, end_ms):
        diff = span.net_power
        bias += diff * span.duration
        abs_error += abs(diff) * span.duration
        square_error += diff * diff * span.duration
        if abs(diff) > worst:
            worst = abs(diff)
            worst_at = span.start_ms
    duration = end_ms - start_ms
    return {
        "duration_ms": duration,
        "energy_bias_nj": bias,
        "absolute_energy_error_nj": abs_error,
        "mean_error_uw": bias / duration,
        "mean_absolute_error_uw": abs_error / duration,
        "rmse_uw": (square_error / duration) ** 0.5,
        "peak_absolute_error_uw": worst,
        "first_peak_ms": worst_at,
    }
