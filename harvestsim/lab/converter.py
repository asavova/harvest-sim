"""Static DC conversion model with input hysteresis and measured efficiency knots."""

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from itertools import pairwise
from harvestsim.core import integer
from .trace import Trace


@dataclass(frozen=True)
class EfficiencyCurve:
    input_uw: tuple[int, ...]
    efficiency_ppm: tuple[int, ...]

    def __post_init__(self):
        powers = tuple(self.input_uw)
        efficiency = tuple(self.efficiency_ppm)
        if not powers or len(powers) != len(efficiency):
            raise ValueError("Provide matching power and efficiency knots")
        for power, ppm in zip(powers, efficiency):
            integer(power)
            integer(ppm)
            if ppm > 1_000_000:
                raise ValueError("Efficiency exceeds 100 percent")
        if any(a >= b for a, b in pairwise(powers)):
            raise ValueError("Power knots must increase strictly")
        object.__setattr__(self, "input_uw", powers)
        object.__setattr__(self, "efficiency_ppm", efficiency)

    def at(self, input_uw):
        integer(input_uw)
        index = bisect_right(self.input_uw, input_uw)
        if index == 0:
            return Fraction(self.efficiency_ppm[0], 1_000_000)
        if index == len(self.input_uw):
            return Fraction(self.efficiency_ppm[-1], 1_000_000)
        lo, hi = self.input_uw[index - 1 : index + 1]
        a, b = self.efficiency_ppm[index - 1 : index + 1]
        ppm = Fraction(a) + Fraction((input_uw - lo) * (b - a), hi - lo)
        return ppm / 1_000_000


@dataclass(frozen=True)
class Converter:
    start_uw: int
    stop_uw: int
    quiescent_uw: int
    maximum_output_uw: int
    curve: EfficiencyCurve

    def __post_init__(self):
        integer(self.start_uw, 1)
        integer(self.stop_uw)
        integer(self.quiescent_uw)
        integer(self.maximum_output_uw, 1)
        if self.stop_uw >= self.start_uw:
            raise ValueError("Stop threshold must be lower than start threshold")

    def interval(self, input_uw, enabled):
        integer(input_uw)
        if input_uw >= self.start_uw:
            enabled = True
        elif input_uw <= self.stop_uw:
            enabled = False
        if not enabled:
            return (
                False,
                0,
                {"disabled": input_uw, "quiescent": 0, "conversion": 0, "clipped": 0},
            )
        idle = min(self.quiescent_uw, input_uw)
        usable = input_uw - idle
        converted = int(usable * self.curve.at(input_uw))
        output = min(converted, self.maximum_output_uw)
        return (
            True,
            output,
            {
                "disabled": 0,
                "quiescent": idle,
                "conversion": usable - converted,
                "clipped": converted - output,
            },
        )

    def transform(self, source, end_ms, initially_enabled=False):
        """Produce a finite bus trace; a hysteretic converter may differ between cycles."""
        integer(end_ms, 1)
        enabled = initially_enabled
        points = []
        values = []
        losses = {"disabled": 0, "quiescent": 0, "conversion": 0, "clipped": 0}
        starts = stops = 0
        for start, end, power in source.intervals(0, end_ms):
            previous = enabled
            enabled, output, loss = self.interval(power, enabled)
            starts += int(enabled and not previous)
            stops += int(previous and not enabled)
            if not values or values[-1] != output:
                points.append(start)
                values.append(output)
            for key, uw in loss.items():
                losses[key] += uw * (end - start)
        trace = Trace(tuple(points), tuple(values), end_ms)
        return trace, {
            "input_nj": source.energy(0, end_ms),
            "output_nj": trace.energy(0, end_ms),
            "loss_nj": losses,
            "starts": starts,
            "stops": stops,
            "final_enabled": enabled,
        }
