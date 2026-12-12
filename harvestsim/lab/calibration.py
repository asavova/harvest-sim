"""Estimate state powers from measured energy windows and exact state dwell times.

Each row represents one independent measurement window. The linear model is
energy_nJ = sum(dwell_ms[state] * power_uw[state]). Normalising each row by
its duration fits mean-power error; long windows do not dominate short ones.
"""

import csv
import math
from dataclasses import dataclass, replace
from .trace import exact_units
from harvestsim.core import State, integer

CHANNELS = {
    "sleep": State.SLEEP,
    "standby": State.STANDBY,
    "sample": State.SAMPLE,
    "process": State.PROCESS,
    "transmit": State.TX,
    "receive": State.RX,
    "shutdown": State.OFF,
}


@dataclass(frozen=True)
class Window:
    dwell_ms: tuple[int, ...]
    energy_nj: int

    def __post_init__(self):
        integer(self.energy_nj)
        for t in self.dwell_ms:
            integer(t)
        if not sum(self.dwell_ms):
            raise ValueError("A calibration window must have positive duration")
        object.__setattr__(self, "dwell_ms", tuple(self.dwell_ms))

    @property
    def duration(self):
        return sum(self.dwell_ms)


@dataclass(frozen=True)
class Measurements:
    channels: tuple[str, ...]
    windows: tuple[Window, ...]

    def __post_init__(self):
        if not self.channels or len(self.channels) != len(set(self.channels)):
            raise ValueError("Provide unique calibration channels")
        if not set(self.channels) <= CHANNELS.keys():
            raise ValueError("Unknown operating state channel")
        if any(len(w.dwell_ms) != len(self.channels) for w in self.windows):
            raise ValueError("Window column count differs from channel count")
        object.__setattr__(self, "channels", tuple(self.channels))
        object.__setattr__(self, "windows", tuple(self.windows))

    @classmethod
    def read(cls, stream):
        reader = csv.reader(stream)
        header = next(reader, None)
        if not header or header[0] != "energy_nj":
            raise ValueError("First CSV column must be energy_nj")
        if any(not col.endswith("_ms") for col in header[1:]):
            raise ValueError("Dwell columns must end with _ms")
        channels = tuple(col[:-3] for col in header[1:])
        windows = []
        for row in reader:
            if len(row) != len(header):
                raise ValueError(f"CSV line {reader.line_num}: wrong column count")
            try:
                values = [exact_units(text, 1, name) for text, name in zip(row, header)]
                windows.append(Window(tuple(values[1:]), values[0]))
            except ValueError as exc:
                raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
        return cls(channels, tuple(windows))


def solve(matrix, vector, tolerance=1e-10):
    """Householder QR with column pivoting; reject unidentifiable powers."""
    rows = len(matrix)
    cols = len(matrix[0]) if rows else 0
    if not cols or rows < cols:
        raise ValueError("Need at least one independent window per channel")
    a = [row.copy() for row in matrix]
    b = vector.copy()
    order = list(range(cols))
    diagonals = []
    for k in range(cols):

        def norm_sq(column):
            return sum(a[i][column] ** 2 for i in range(k, rows))

        pivot = max(range(k, cols), key=norm_sq)
        norm = math.sqrt(norm_sq(pivot))
        if norm <= tolerance * (diagonals[0] if diagonals else 1):
            raise ValueError(
                "Calibration windows cannot distinguish the requested state powers"
            )
        for row in a:
            row[k], row[pivot] = row[pivot], row[k]
        order[k], order[pivot] = order[pivot], order[k]
        direction = [a[i][k] for i in range(k, rows)]
        direction[0] += math.copysign(norm, direction[0])
        scale = 2 / sum(v * v for v in direction)
        for j in range(k, cols):
            projection = scale * sum(v * a[i][j] for i, v in enumerate(direction, k))
            for i, v in enumerate(direction, k):
                a[i][j] -= projection * v
        projection = scale * sum(v * b[i] for i, v in enumerate(direction, k))
        for i, v in enumerate(direction, k):
            b[i] -= projection * v
        diagonals.append(abs(a[k][k]))
    fitted = [0.0] * cols
    for i in range(cols - 1, -1, -1):
        contribution = sum(a[i][j] * fitted[order[j]] for j in range(i + 1, cols))
        fitted[order[i]] = (b[i] - contribution) / a[i][i]
    return fitted


def assess(measurements, powers):
    if set(measurements.channels) != set(powers):
        raise ValueError("Model channels must match the measurement columns")
    results = []
    for w in measurements.windows:
        estimate = sum(
            powers[k] * time for k, time in zip(measurements.channels, w.dwell_ms)
        )
        err = estimate - w.energy_nj
        results.append(
            {
                "measured_nj": w.energy_nj,
                "predicted_nj": estimate,
                "mean_error_uw": err / w.duration,
            }
        )
    if not results:
        raise ValueError("No measurement windows")
    errors = [r["mean_error_uw"] for r in results]
    return {
        "window_count": len(results),
        "bias_uw": sum(errors) / len(errors),
        "rmse_uw": math.sqrt(sum(e * e for e in errors) / len(errors)),
        "maximum_error_uw": max(abs(e) for e in errors),
        "windows": results,
    }


def fit(measurements):
    matrix = []
    vector = []
    for w in measurements.windows:
        matrix.append([time / w.duration for time in w.dwell_ms])
        vector.append(w.energy_nj / w.duration)
    fitted = solve(matrix, vector)
    if any(v < -1e-8 for v in fitted):
        raise ValueError("Inconsistent measurements produce negative state power")
    powers = dict(zip(measurements.channels, [max(0.0, v) for v in fitted]))
    rounded = {key: round(value) for key, value in powers.items()}
    return {
        "powers_uw": powers,
        "integer_powers_uw": rounded,
        "floating_fit": assess(measurements, powers),
        "integer_fit": assess(measurements, rounded),
    }


def calibrated_hardware(hw, powers):
    """Return a new profile, preserving operation durations and unmeasured channels."""
    if not powers.keys() <= CHANNELS.keys():
        raise ValueError("Unknown hardware channel")
    for value in powers.values():
        integer(value)

    def updated(op, key):
        return replace(op, microwatts=powers.get(key, op.microwatts))

    if "sample" in powers and len(hw.sensors) != 1:
        raise ValueError("A single sampling estimate cannot identify multiple sensors")
    return replace(
        hw,
        mcu=replace(
            hw.mcu,
            sleep=powers.get("sleep", hw.mcu.sleep),
            process=updated(hw.mcu.process, "process"),
        ),
        radio=replace(
            hw.radio,
            transmit=updated(hw.radio.transmit, "transmit"),
            receive=updated(hw.radio.receive, "receive"),
        ),
        controller=replace(
            hw.controller,
            shutdown=powers.get("shutdown", hw.controller.shutdown),
            standby=updated(hw.controller.standby, "standby"),
        ),
        sensors=tuple(updated(op, "sample") for op in hw.sensors),
    )
