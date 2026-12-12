"""Reports use exact integer units and keep run configuration separate from outcomes."""

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Difference:
    path: str
    left: object
    right: object


def differences(left, right, path=""):
    """Recursively compare JSON objects, including missing members and list order."""
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        for key in sorted(left.keys() | right.keys()):
            prefix = f"{path}/{key}"
            if key not in left:
                yield Difference(prefix, None, right[key])
            elif key not in right:
                yield Difference(prefix, left[key], None)
            else:
                yield from differences(left[key], right[key], prefix)
    elif isinstance(left, list) and isinstance(right, list):
        for index in range(max(len(left), len(right))):
            prefix = f"{path}/{index}"
            if index >= len(left):
                yield Difference(prefix, None, right[index])
            elif index >= len(right):
                yield Difference(prefix, left[index], None)
            else:
                yield from differences(left[index], right[index], prefix)
    elif type(left) != type(right) or left != right:
        yield Difference(path or "/", left, right)


def rates(report):
    """Ratios are null when there is no denominator."""
    t = report["totals"]
    d = t["data"]
    fleet_time = report["device_count"] * report["duration_ms"]

    def ratio(a, b):
        if not b:
            return None
        r = Fraction(a, b)
        return {"numerator": r.numerator, "denominator": r.denominator}

    return {
        "availability": ratio(fleet_time - t["downtime_ms"], fleet_time),
        "delivery_fraction": ratio(d["delivered"], d["created"]),
        "mean_latency_ms": ratio(d["latency_total_ms"], d["delivered"]),
        "energy_per_delivery_nj": ratio(t["consumed_nj"], d["delivered"]),
        "spill_fraction": ratio(t["spilled_nj"], t["harvested_nj"]),
    }


def compare(left, right):
    from dataclasses import asdict

    a, b = left["result"], right["result"]
    metrics = ("device_count", "duration_ms")
    changes = {k: b[k] - a[k] for k in metrics}
    for key in (
        "harvested_nj",
        "consumed_nj",
        "spilled_nj",
        "charge_nj",
        "downtime_ms",
        "shutdowns",
        "rejected",
        "samples",
        "transmissions",
    ):
        changes[key] = b["totals"][key] - a["totals"][key]
    for key in ("delivered", "dropped", "expired", "pending", "latency_max_ms"):
        changes[key] = b["totals"]["data"][key] - a["totals"]["data"][key]
    return {
        "left": left["id"],
        "right": right["id"],
        "delta": changes,
        "changed_settings": [
            asdict(d) for d in differences(left["scenario"], right["scenario"])
        ],
        "left_rates": rates(a),
        "right_rates": rates(b),
    }


def export_csv(report, kind, stream):
    if kind == "energy":
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("group", "device_count", "state", "consumed_nj"))
        for g in report["groups"]:
            for state, energy in g["totals"]["energy_by_state_nj"].items():
                writer.writerow((g["name"], g["count"], state, energy))
    elif kind == "observations":
        columns = (
            "time_ms",
            "state",
            "charge_nj",
            "input_uw",
            "load_uw",
            "samples",
            "transmissions",
        )
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("group", *columns))
        for g in report["groups"]:
            for row in g["observations"]:
                writer.writerow((g["name"], *(row[c] for c in columns)))
    elif kind == "events":
        columns = ("time_ms", "group", "event", "state", "charge_nj", "power_uw")
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        rows = (row for g in report["groups"] for row in g["events"])
        writer.writerows(sorted(rows, key=lambda row: row["time_ms"]))
    elif kind == "delivery":
        columns = (
            "created",
            "delivered",
            "expired",
            "dropped",
            "pending",
            "peak_bytes",
            "packets",
            "empty_windows",
            "latency_total_ms",
            "latency_max_ms",
        )
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("group", *columns))
        for g in report["groups"]:
            writer.writerow((g["name"], *(g["totals"]["data"][c] for c in columns)))
    else:
        raise ValueError(f"Unknown export format: {kind}")
