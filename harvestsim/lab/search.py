"""Bounded deterministic schedule search and Pareto selection."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace, asdict
from itertools import product
from .experiment import experiment
from harvestsim.core import integer


@dataclass(frozen=True, order=True)
class Candidate:
    sample_ms: int
    transmit_ms: int

    def __post_init__(self):
        integer(self.sample_ms, 1)
        integer(self.transmit_ms, 1)


@dataclass(frozen=True)
class Requirements:
    minimum_delivered: int = 0
    maximum_downtime_ms: int | None = None
    maximum_dropped: int | None = None

    def __post_init__(self):
        integer(self.minimum_delivered)
        for limit in (self.maximum_downtime_ms, self.maximum_dropped):
            if limit is not None:
                integer(limit)

    def failures(self, metrics):
        failures = []
        if metrics.delivered < self.minimum_delivered:
            failures.append("minimum_delivered")
        if (
            self.maximum_downtime_ms is not None
            and metrics.downtime_ms > self.maximum_downtime_ms
        ):
            failures.append("maximum_downtime_ms")
        if self.maximum_dropped is not None and metrics.lost > self.maximum_dropped:
            failures.append("maximum_dropped")
        return tuple(failures)


@dataclass(frozen=True)
class Metrics:
    delivered: int
    consumed_nj: int
    downtime_ms: int
    lost: int
    pending: int
    worst_latency_ms: int

    @classmethod
    def from_report(cls, report):
        totals = report["totals"]
        data = totals["data"]
        return cls(
            data["delivered"],
            totals["consumed_nj"],
            totals["downtime_ms"],
            data["dropped"] + data["expired"],
            data["pending"],
            data["latency_max_ms"],
        )

    def objectives(self):
        return (-self.delivered, self.consumed_nj, self.downtime_ms, self.lost)

    def dominates(self, other):
        a, b = self.objectives(), other.objectives()
        return a != b and all(x <= y for x, y in zip(a, b))


@dataclass(frozen=True)
class Trial:
    candidate: Candidate
    metrics: Metrics
    failures: tuple[str, ...]
    fingerprint: str

    def document(self):
        return asdict(self)


def grid(samples, radios, limit=256):
    integer(limit, 1)
    sample_values = sorted(set(samples))
    radio_values = sorted(set(radios))
    if not sample_values or not radio_values:
        raise ValueError("Both search axes need at least one value")
    if len(sample_values) * len(radio_values) > limit:
        raise ValueError(f"Search exceeds the {limit}-candidate budget")
    return [Candidate(s, r) for s, r in product(sample_values, radio_values)]


def apply_candidate(scenario, target, candidate):
    if target not in {g.name for g in scenario.groups}:
        raise ValueError(f"Unknown group: {target}")
    groups = tuple(
        replace(g, sample_ms=candidate.sample_ms, transmit_ms=candidate.transmit_ms)
        if g.name == target
        else g
        for g in scenario.groups
    )
    return replace(scenario, groups=groups)


def evaluate(args):
    scenario, target, candidate, requirements = args
    variant = apply_candidate(scenario, target, candidate)
    report = experiment(variant)
    metrics = Metrics.from_report(report)
    return Trial(
        candidate, metrics, requirements.failures(metrics), report["fingerprint"]
    )


def frontier(trials):
    qualified = [trial for trial in trials if not trial.failures]
    return [
        a
        for a in qualified
        if not any(b.metrics.dominates(a.metrics) for b in qualified)
    ]


def search(
    scenario, target, samples, radios, requirements=None, *, limit=256, workers=1
):
    integer(workers, 1)
    requirements = requirements or Requirements()
    candidates = grid(samples, radios, limit)
    jobs = [(scenario, target, c, requirements) for c in candidates]
    if workers == 1:
        trials = list(map(evaluate, jobs))
    else:
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as pool:
            trials = list(pool.map(evaluate, jobs))
    pareto = frontier(trials)
    best = min(
        pareto, key=lambda t: (t.metrics.objectives(), t.candidate), default=None
    )
    return {
        "base_fingerprint": scenario.fingerprint(),
        "target": target,
        "requirements": asdict(requirements),
        "evaluated": len(trials),
        "qualified": sum(not t.failures for t in trials),
        "trials": [t.document() for t in trials],
        "frontier": [asdict(t.candidate) for t in pareto],
        "best": best.document() if best else None,
    }
