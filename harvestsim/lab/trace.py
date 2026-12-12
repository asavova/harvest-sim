"""Piecewise-constant input power. All intervals are half-open."""

import csv
from bisect import bisect_right
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from typing import TextIO

from harvestsim.core import integer


@dataclass(frozen=True)
class Trace:
    times: tuple[int, ...]
    powers: tuple[int, ...]
    end_ms: int
    repeat: bool = False
    _prefix: tuple[int, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        times = tuple(self.times)
        powers = tuple(self.powers)
        integer(self.end_ms, 1)
        if not times or len(times) != len(powers):
            raise ValueError("Provide one power value per timestamp")
        if times[0] != 0:
            raise ValueError("A trace must start at zero")
        if type(self.repeat) is not bool:
            raise ValueError("repeat must be boolean")
        total = 0
        prefix = [0]
        for (start, stop), power in zip(pairwise((*times, self.end_ms)), powers):
            integer(start)
            integer(power)
            if stop <= start:
                raise ValueError("Trace timestamps and end must increase strictly")
            total += (stop - start) * power
            prefix.append(total)
        object.__setattr__(self, "times", times)
        object.__setattr__(self, "powers", powers)
        object.__setattr__(self, "_prefix", tuple(prefix))

    def power_at(self, time_ms):
        integer(time_ms)
        if self.repeat:
            time_ms %= self.end_ms
        elif time_ms >= self.end_ms:
            return 0
        return self.powers[bisect_right(self.times, time_ms) - 1]

    def next_change(self, time_ms):
        integer(time_ms)
        if not self.repeat and time_ms >= self.end_ms:
            return None
        cycle, offset = divmod(time_ms, self.end_ms)
        index = bisect_right(self.times, offset)
        boundary = self.times[index] if index < len(self.times) else self.end_ms
        return cycle * self.end_ms + boundary

    def _integral(self, time_ms):
        if not self.repeat and time_ms >= self.end_ms:
            return self._prefix[-1]
        cycles, offset = divmod(time_ms, self.end_ms)
        index = bisect_right(self.times, offset) - 1
        return (
            cycles * self._prefix[-1]
            + self._prefix[index]
            + (offset - self.times[index]) * self.powers[index]
        )

    def energy(self, start_ms, end_ms):
        integer(start_ms)
        integer(end_ms, start_ms)
        return self._integral(end_ms) - self._integral(start_ms)

    def intervals(self, start_ms, end_ms):
        integer(start_ms)
        integer(end_ms, start_ms)
        cursor = start_ms
        while cursor < end_ms:
            boundary = self.next_change(cursor)
            stop = min(end_ms, boundary) if boundary is not None else end_ms
            yield cursor, stop, self.power_at(cursor)
            cursor = stop

    def bins(self, start_ms, stop_ms, width_ms):
        """Energy-preserving aggregation; keep the partial final bin."""
        integer(start_ms)
        integer(stop_ms, start_ms)
        integer(width_ms, 1)
        for start in range(start_ms, stop_ms, width_ms):
            stop = min(stop_ms, start + width_ms)
            yield start, stop, self.energy(start, stop)

    @classmethod
    def rectangular_day(cls, daylight_uw, sunrise_ms, sunset_ms):
        day = 86_400_000
        integer(sunrise_ms)
        integer(sunset_ms, sunrise_ms + 1)
        if sunset_ms > day:
            raise ValueError("Sunset must be within one day")
        points = {0: 0, sunrise_ms: daylight_uw}
        if sunset_ms < day:
            points[sunset_ms] = 0
        return cls(tuple(points), tuple(points.values()), day, True)


def exact_units(text, multiplier, name):
    """Convert decimal text without rounding away unsigned subunits."""
    try:
        value = Decimal(str(text))
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a decimal number") from exc
    if not value.is_finite() or value < 0:
        raise ValueError(f"{name} must be finite and nonnegative")
    if (
        len(value.as_tuple().digits) > 18
        or value.adjusted() > 18
        or (value and value.adjusted() < -18)
    ):
        raise ValueError(f"{name} exceeds supported precision")
    scaled = value * multiplier
    if scaled != scaled.to_integral_value():
        raise ValueError(f"{name} exceeds model resolution")
    return int(scaled)


def read_csv(stream: TextIO, end_ms: int, repeat=False):
    """Accept an explicit time column and a power column OR voltage/current."""
    reader = csv.DictReader(stream)
    names = reader.fieldnames or []
    if len(names) != len(set(names)):
        raise ValueError("Duplicate CSV column")
    time_units = {"time_ms": 1, "time_s": 1000}
    power_units = {"power_uw": 1, "power_mw": 1000, "power_w": 1_000_000}
    times = set(names) & time_units.keys()
    power = set(names) & power_units.keys()
    electrical = {"voltage_mv", "current_ma"}
    if len(times) != 1:
        raise ValueError("Provide one time_ms or time_s column")
    time_name = times.pop()
    direct = len(power) == 1 and set(names) == {time_name, *power}
    if not direct and set(names) != {time_name, *electrical}:
        raise ValueError("Provide power or voltage_mv and current_ma")
    power_name = power.pop() if direct else None
    stamps, values = [], []
    for row in reader:
        try:
            if None in row or any(v is None or not v.strip() for v in row.values()):
                raise ValueError("Incomplete or oversized row")
            stamp = exact_units(row[time_name], time_units[time_name], time_name)
            if power_name:
                reading = exact_units(
                    row[power_name], power_units[power_name], power_name
                )
            else:
                mv = exact_units(row["voltage_mv"], 1000, "voltage_mv")
                ma = exact_units(row["current_ma"], 1000, "current_ma")
                reading, remainder = divmod(mv * ma, 1_000_000)
                if remainder:
                    raise ValueError("Measured power is below microwatt resolution")
            stamps.append(stamp)
            values.append(reading)
        except ValueError as exc:
            raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    return Trace(tuple(stamps), tuple(values), end_ms, repeat)


def write_csv(trace: Trace, stream: TextIO):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(("time_ms", "power_uw"))
    writer.writerows(zip(trace.times, trace.powers))
