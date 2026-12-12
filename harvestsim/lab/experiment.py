"""Run finite-input, data-delivery experiments using the production device engine."""

from collections import Counter, deque
from dataclasses import dataclass
from harvestsim.core import Device, Engine, State, integer
from .buffer import SampleBuffer


@dataclass(frozen=True)
class Event:
    time_ms: int
    group: str
    event: str
    state: str
    charge_nj: int
    power_uw: int


class Monitor:
    def __init__(self, group, event_limit):
        self.name = group.name
        self.buffer = SampleBuffer(group.buffer)
        self.events = deque(maxlen=event_limit)
        self.event_count = 0
        self.off_since = None
        self.downtime_ms = 0
        self.first_shutdown_ms = None
        self.longest_outage_ms = 0
        self.rejections = Counter()

    def observe(self, device, event):
        time = device.clock.now
        if event == "sample_complete":
            self.buffer.sample(time)
        elif event == "radio_complete":
            self.buffer.transmit(time)
        elif event == "shutdown":
            if self.first_shutdown_ms is None:
                self.first_shutdown_ms = time
            self.off_since = time
        elif event == "recovery":
            duration = time - self.off_since
            self.downtime_ms += duration
            self.longest_outage_ms = max(self.longest_outage_ms, duration)
            self.off_since = None
        elif event in ("radio_rejected", "sample_rejected"):
            self.rejections[event] += 1
        self.event_count += 1
        if self.events.maxlen:
            self.events.append(
                Event(
                    time,
                    self.name,
                    event,
                    device.state.value,
                    device.charge,
                    device.power,
                )
            )

    def outage(self, end):
        open_duration = end - self.off_since if self.off_since is not None else 0
        return self.downtime_ms + open_duration, max(
            self.longest_outage_ms, open_duration
        )


@dataclass
class Node:
    device: Device
    monitor: Monitor
    count: int

    def snapshot(self):
        d = self.device
        d.settle()
        return {
            "time_ms": d.clock.now,
            "state": d.state.value,
            "charge_nj": d.charge,
            "input_uw": d.input,
            "load_uw": d.power,
            "samples": d.samples,
            "transmissions": d.transmissions,
        }

    def summary(self, end):
        d = self.device
        down, longest = self.monitor.outage(end)
        data = self.monitor.buffer.report(end)
        return {
            "charge_nj": d.charge,
            "harvested_nj": d.harvested,
            "consumed_nj": d.consumed,
            "spilled_nj": d.spilled,
            "samples": d.samples,
            "transmissions": d.transmissions,
            "rejected": d.rejected,
            "shutdowns": d.shutdowns,
            "recoveries": d.recoveries,
            "sample_rejected": self.monitor.rejections["sample_rejected"],
            "radio_rejected": self.monitor.rejections["radio_rejected"],
            "downtime_ms": down,
            "longest_outage_ms": longest,
            "first_shutdown_ms": self.monitor.first_shutdown_ms,
            "energy_by_state_nj": {s.value: d.energy_by_state[s] for s in State},
            "data": data,
        }


def weighted_summary(items):
    """Sum additive metrics and retain extrema on their original scale."""
    summed = Counter()
    data = Counter()
    state_energy = Counter()
    first_shutdown = None
    longest = 0
    max_latency = 0
    for metrics, count in items:
        for key, value in metrics.items():
            if key not in (
                "longest_outage_ms",
                "first_shutdown_ms",
                "energy_by_state_nj",
                "data",
            ):
                summed[key] += count * value
        longest = max(longest, metrics["longest_outage_ms"])
        first = metrics["first_shutdown_ms"]
        if first is not None and (first_shutdown is None or first < first_shutdown):
            first_shutdown = first
        for key, value in metrics["data"].items():
            if key != "latency_max_ms":
                data[key] += value * count
        max_latency = max(max_latency, metrics["data"]["latency_max_ms"])
        for key, value in metrics["energy_by_state_nj"].items():
            state_energy[key] += count * value
    data["latency_max_ms"] = max_latency
    return dict(
        summed,
        first_shutdown_ms=first_shutdown,
        longest_outage_ms=longest,
        data=dict(data),
        energy_by_state_nj=dict(state_energy),
    )


def check_balance(scenario, totals):
    initial = sum(g.count * g.initial_nj for g in scenario.groups)
    if (
        initial + totals["harvested_nj"]
        != totals["consumed_nj"] + totals["spilled_nj"] + totals["charge_nj"]
    ):
        raise ArithmeticError("Fleet energy conservation failed")
    if sum(totals["energy_by_state_nj"].values()) != totals["consumed_nj"]:
        raise ArithmeticError("State energy ledger failed")
    delivery = totals["data"]
    if delivery["created"] != sum(
        delivery[k] for k in ("delivered", "dropped", "expired", "pending")
    ):
        raise ArithmeticError("Sample delivery conservation failed")
    if delivery["created"] != totals["samples"]:
        raise ArithmeticError("Buffer/engine sample totals disagree")


def experiment(scenario, *, points=0, event_limit=0, expanded=False):
    """Independent identical nodes can share a trajectory within a group.

    Expanded mode executes each device independently and serves as a reference.
    Histories always describe the first device per group. event_limit bounds
    retained transitions per group and never changes simulation behaviour.
    """
    from dataclasses import asdict

    scenario.validate()
    integer(points)
    integer(event_limit)
    engine = Engine()
    nodes = {}
    histories = {}
    for group in scenario.groups:
        workers = []
        for i in range(group.count if expanded else 1):
            monitor = Monitor(group, event_limit if i == 0 else 0)
            device = Device(
                engine,
                scenario.hardware[group.hardware],
                group.initial_nj,
                group.sample_ms,
                group.transmit_ms,
                trace=scenario.traces[group.trace],
                observer=monitor.observe,
            )
            workers.append(Node(device, monitor, 1 if expanded else group.count))
        nodes[group.name] = workers
        histories[group.name] = [workers[0].snapshot()] if points else []
    previous = 0
    for i in range(1, points + 1):
        instant = scenario.duration_ms * i // points
        if instant != previous:
            engine.run_until(instant)
            for name, workers in nodes.items():
                histories[name].append(workers[0].snapshot())
            previous = instant
    engine.run_until(scenario.duration_ms)
    group_results = []
    for group in scenario.groups:
        workers = nodes[group.name]
        for worker in workers:
            worker.device.settle()
        totals = weighted_summary(
            (w.summary(scenario.duration_ms), w.count) for w in workers
        )
        monitor = workers[0].monitor
        group_results.append(
            {
                "name": group.name,
                "count": group.count,
                "totals": totals,
                "observations": histories[group.name],
                "events_seen": monitor.event_count,
                "events": [asdict(e) for e in monitor.events],
            }
        )
    totals = weighted_summary((g["totals"], 1) for g in group_results)
    check_balance(scenario, totals)
    return {
        "version": 1,
        "name": scenario.name,
        "fingerprint": scenario.fingerprint(),
        "capture": {"points": points, "event_limit": event_limit},
        "duration_ms": scenario.duration_ms,
        "device_count": sum(g.count for g in scenario.groups),
        "engine_events": engine.executed,
        "expanded": expanded,
        "groups": group_results,
        "totals": totals,
    }
