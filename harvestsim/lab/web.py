"""Browser API for the bounded built-in engineering experiments."""

from dataclasses import replace
from .catalog import BUILDERS, example
from .experiment import experiment
from .report import rates
from harvestsim.core import integer


def catalog():
    scenarios = []
    for key in BUILDERS:
        s = example(key)
        scenarios.append(
            {
                "key": key,
                "name": s.name,
                "duration_ms": s.duration_ms,
                "groups": [
                    {
                        "name": g.name,
                        "count": g.count,
                        "sample_ms": g.sample_ms,
                        "transmit_ms": g.transmit_ms,
                        "hardware": g.hardware,
                        "trace": g.trace,
                    }
                    for g in s.groups
                ],
            }
        )
    return scenarios


def web_run(request):
    if not isinstance(request, dict) or set(request) != {
        "scenario",
        "group",
        "sample_ms",
        "transmit_ms",
    }:
        raise ValueError("Specify scenario, group, sample_ms and transmit_ms")
    if not isinstance(request["scenario"], str):
        raise ValueError("Expected scenario name")
    scenario = example(request["scenario"])
    if request["group"] not in [g.name for g in scenario.groups]:
        raise ValueError("Unknown group")
    for key in ("sample_ms", "transmit_ms"):
        integer(request[key], 1)
        if scenario.duration_ms // request[key] > 100_000:
            raise ValueError(
                "Interactive runs support 100,000 scheduled periods per group and operation"
            )
    scenario = replace(
        scenario,
        groups=tuple(
            replace(
                group,
                sample_ms=request["sample_ms"],
                transmit_ms=request["transmit_ms"],
            )
            if group.name == request["group"]
            else group
            for group in scenario.groups
        ),
    )
    result = experiment(scenario, points=96, event_limit=32)
    result["rates"] = rates(result)
    return result
