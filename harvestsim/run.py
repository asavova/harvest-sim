import argparse
import json
from decimal import Decimal, InvalidOperation
from time import perf_counter
from .core import Device, Engine, Hardware, State, integer

DEFAULTS = {
    "devices": "1000",
    "days": "30",
    "capacity-j": "10",
    "initial-j": "5",
    "harvest-uw": "20",
    "sample-s": "300",
    "transmit-s": "900",
}
FIELDS = (
    "charge",
    "harvested",
    "consumed",
    "spilled",
    "samples",
    "transmissions",
    "rejected",
    "shutdowns",
    "recoveries",
)


def scaled(raw, factor):
    try:
        value = Decimal(str(raw))
        if (
            not value.is_finite()
            or abs(value) > 10**12
            or len(value.as_tuple().digits) > 16
        ):
            raise ValueError("Value outside supported range")
        result = value * factor
        if result != result.to_integral_value():
            raise ValueError("Value exceeds model resolution")
        return int(result)
    except InvalidOperation as exc:
        raise ValueError("Expected a decimal number") from exc


def simulate(options, points=0):
    start = perf_counter()
    cfg = DEFAULTS | options
    count = scaled(cfg["devices"], 1)
    integer(count, 1)
    end = scaled(cfg["days"], 86_400_000)
    integer(end)
    hw = Hardware.standard(
        scaled(cfg["capacity-j"], 10**9), scaled(cfg["harvest-uw"], 1)
    )
    initial = scaled(cfg["initial-j"], 10**9)
    periods = [scaled(cfg[key], 1000) for key in ("sample-s", "transmit-s")]
    clock = Engine()
    devices = [Device(clock, hw, initial, *periods) for _ in range(count)]
    trace = [(0, initial * count)]
    station = devices[0]

    def read_station():
        return {
            "time_ms": clock.now,
            "charge_nj": station.charge,
            "state": station.state.value,
            "load_uw": station.power,
            "input_uw": station.input,
        }

    if points:
        readings = [read_station()]
        for i in range(1, points + 1):
            t = end * i // points
            if t == trace[-1][0]:
                continue
            clock.run_until(t)
            for device in devices:
                device.settle()
            trace.append((t, sum(d.charge for d in devices)))
            readings.append(read_station())
    clock.run_until(end)
    for d in devices:
        d.settle()
    totals = {key: sum(getattr(d, key) for d in devices) for key in FIELDS}
    totals["consumed_by_state_nj"] = {
        state.value: sum(device.energy_by_state[state] for device in devices)
        for state in State
    }
    if points:
        totals["station"] = {
            "id": 1,
            "capacity_nj": hw.storage.capacity,
            "readings": readings,
        }
    return dict(
        totals,
        events=clock.executed,
        devices=count,
        duration_ms=end,
        trace=trace,
        elapsed=perf_counter() - start,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Simulate an energy-harvesting IoT fleet"
    )
    for key, default in DEFAULTS.items():
        parser.add_argument("--" + key, dest=key, default=default)
    try:
        result = simulate(vars(parser.parse_args()))
    except ValueError as exc:
        parser.error(str(exc))
    del result["trace"]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
