"""Reproducible component checks. Run with python -m harvestsim.examples."""

from dataclasses import dataclass
from .core import Device, Engine, Hardware, State


@dataclass(frozen=True)
class Case:
    name: str
    initial_nj: int
    harvest_uw: int
    radio_ms: int
    end_ms: int
    expected: dict


# Standard profile: standby 500 µW × 5 ms, TX 40,000 × 50, RX 15,000 × 20.
# The job costs 2,302,500 nJ, plus 15,000 nJ for its preceding second of sleep.
RADIO_BUDGET = 15 * 1000 + 500 * 5 + 40000 * 50 + 15000 * 20
CAPACITY = 10_000_000
CASES = (
    Case(
        "Radio with exact reserve",
        RADIO_BUDGET,
        0,
        1000,
        1075,
        dict(charge=0, transmissions=1, rejected=0, shutdowns=1),
    ),
    Case(
        "Radio one nanojoule short",
        RADIO_BUDGET - 1,
        0,
        1000,
        1075,
        dict(transmissions=0, rejected=1, consumed=15 * 1075, shutdowns=0),
    ),
    # Net 25 µW for 1,000 ms; only 10,000 nJ of free storage.
    Case(
        "Storage saturation",
        CAPACITY - 10_000,
        40,
        2000,
        1000,
        dict(charge=CAPACITY, harvested=40_000, consumed=15_000, spilled=15_000),
    ),
    # Off at startup, 1,000 µW for 5,000 ms reaches the 5,000,000 nJ restart threshold.
    Case(
        "Cold start before threshold",
        0,
        1000,
        2000,
        4999,
        dict(charge=4_999_000, recoveries=0, state=State.OFF),
    ),
    Case(
        "Cold start at threshold",
        0,
        1000,
        2000,
        5000,
        dict(charge=5_000_000, recoveries=1, state=State.SLEEP),
    ),
)


def run_case(case):
    clock = Engine()
    device = Device(
        clock,
        Hardware.standard(CAPACITY, case.harvest_uw),
        case.initial_nj,
        60_000,
        case.radio_ms,
    )
    clock.run_until(case.end_ms)
    device.settle()
    return device


def main():
    failed = False
    for case in CASES:
        device = run_case(case)
        print(case.name)
        for key, expected in case.expected.items():
            actual = getattr(device, key)
            print(f"  {key}: {actual} (expected {expected})")
            failed |= actual != expected
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
