"""One reproducible workload for comparing sampling and radio schedules."""

from .run import simulate

FIXED = {
    "devices": "1",
    "days": "1",
    "capacity-j": "0.12",
    "initial-j": "0.12",
    "harvest-uw": "16",
}
MIN_SAMPLES = 280
INTERVALS = {"sample-s", "transmit-s"}


def run_mission(intervals, points=0):
    if set(intervals) != INTERVALS:
        raise ValueError("Specify only the sampling and transmission intervals")
    result = simulate(FIXED | intervals, points=points)
    qualified = (
        result["samples"] >= MIN_SAMPLES
        and result["shutdowns"] == 0
        and result["rejected"] == 0
    )
    result["mission"] = {
        "qualified": qualified,
        "target_samples": MIN_SAMPLES,
        "score": result["transmissions"] if qualified else None,
    }
    return result
