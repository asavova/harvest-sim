"""Small synthetic reference experiments with explicit component ratings."""

from .config import Scenario, Group
from .trace import Trace
from .buffer import BufferPolicy
from harvestsim.core import (
    Hardware,
)


def reference_board(capacity_nj=100_000_000):
    return Hardware.standard(capacity_nj, 0)


def winter_station():
    day = 86_400_000
    hour = 3_600_000
    return Scenario(
        "Two winter nights",
        2 * day,
        {"station": reference_board(600_000_000)},
        {"winter": Trace.rectangular_day(140, 8 * hour, 16 * hour)},
        (
            Group(
                "ridge",
                20,
                "station",
                "winter",
                300_000_000,
                300_000,
                1_800_000,
                BufferPolicy(256, 16, 128, 6 * hour),
            ),
        ),
    )


def bench_radio():
    # A finite source disappears 25 ms into the first scheduled radio window.
    trace = Trace((0, 1025, 2000), (1000, 0, 4000), 4000)
    return Scenario(
        "Radio supply interruption",
        5000,
        {"bench": reference_board(8_000_000)},
        {"supply": trace},
        (
            Group(
                "fixture",
                1,
                "bench",
                "supply",
                1_500_000,
                400,
                1000,
                BufferPolicy(128, 16, 64, 2000),
            ),
        ),
    )


def mixed_fleet():
    light = Trace((0, 240_000, 600_000), (80, 20, 0), 900_000, True)
    vibration = Trace((0, 60_000, 100_000, 280_000), (0, 600, 0, 55), 300_000, True)
    return Scenario(
        "Mixed harvester deployment",
        3_600_000,
        {"low-power": reference_board(), "buffered": reference_board(300_000_000)},
        {"light": light, "machine": vibration},
        (
            Group(
                "outside",
                12,
                "buffered",
                "light",
                20_000_000,
                15_000,
                90_000,
                BufferPolicy(512, 32, 128, 180_000),
            ),
            Group(
                "machine",
                4,
                "low-power",
                "machine",
                5_000_000,
                5_000,
                30_000,
                BufferPolicy(256, 12, 96, 60_000, "drop_oldest"),
            ),
        ),
    )


def queue_pressure():
    return Scenario(
        "Telemetry backlog",
        300_000,
        {"powered": reference_board()},
        {"supply": Trace((0,), (2000,), 300_000)},
        (
            Group(
                "logger",
                1,
                "powered",
                "supply",
                50_000_000,
                1000,
                15_000,
                BufferPolicy(128, 16, 48, 20_000, "drop_oldest"),
            ),
        ),
    )


BUILDERS = {
    "winter": winter_station,
    "bench-radio": bench_radio,
    "mixed-fleet": mixed_fleet,
    "queue-pressure": queue_pressure,
}


def example(key):
    try:
        builder = BUILDERS[key]
    except KeyError as exc:
        raise ValueError(f"Unknown example: {key}") from exc
    return builder()
