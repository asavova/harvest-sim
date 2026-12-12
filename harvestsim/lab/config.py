"""Versioned, strict input contracts for reproducible fleet experiments."""

import json
from dataclasses import asdict, dataclass, fields
from hashlib import sha256
from pathlib import Path
from harvestsim.core import (
    Hardware,
    Operation,
    MCU,
    Radio,
    Storage,
    Controller,
    ConstantPower,
    integer,
)
from .buffer import BufferPolicy
from .trace import Trace, read_csv


def mapping(value, keys, context, optional=()):
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be an object")
    missing = set(keys) - value.keys()
    extra = value.keys() - set(keys) - set(optional)
    if missing or extra:
        raise ValueError(
            f"{context}: missing {sorted(missing)}, unexpected {sorted(extra)}"
        )
    return value


def label(value, context):
    if not isinstance(value, str) or not value.strip() or len(value) > 120:
        raise ValueError(f"{context} must be a nonempty name of at most 120 characters")
    return value


def operation(value):
    mapping(value, ("microwatts", "millis"), "operation")
    return Operation(**value)


def load_hardware(values):
    keys = (
        "sleep_uw",
        "processing",
        "sensors",
        "transmit",
        "receive",
        "capacity_nj",
        "standby",
        "shutdown_uw",
        "restart_nj",
    )
    mapping(values, keys, "hardware")
    if not isinstance(values["sensors"], list):
        raise ValueError("sensors must be an array")
    return Hardware(
        MCU(values["sleep_uw"], operation(values["processing"])),
        tuple(map(operation, values["sensors"])),
        Radio(operation(values["transmit"]), operation(values["receive"])),
        Storage(values["capacity_nj"]),
        Controller(
            operation(values["standby"]), values["shutdown_uw"], values["restart_nj"]
        ),
        ConstantPower(0),
    )


def dump_hardware(hw):
    return {
        "sleep_uw": hw.mcu.sleep,
        "processing": asdict(hw.mcu.process),
        "sensors": [asdict(op) for op in hw.sensors],
        "transmit": asdict(hw.radio.transmit),
        "receive": asdict(hw.radio.receive),
        "capacity_nj": hw.storage.capacity,
        "standby": asdict(hw.controller.standby),
        "shutdown_uw": hw.controller.shutdown,
        "restart_nj": hw.controller.restart,
    }


def load_trace(values, directory=None):
    if isinstance(values, dict) and "converter" in values:
        from .converter import Converter, EfficiencyCurve

        mapping(values, ("source", "converter", "end_ms"), "converted trace")
        spec = values["converter"]
        mapping(
            spec,
            (
                "start_uw",
                "stop_uw",
                "quiescent_uw",
                "maximum_output_uw",
                "input_uw",
                "efficiency_ppm",
            ),
            "converter",
        )
        curve = EfficiencyCurve(spec["input_uw"], spec["efficiency_ppm"])
        converter = Converter(
            spec["start_uw"],
            spec["stop_uw"],
            spec["quiescent_uw"],
            spec["maximum_output_uw"],
            curve,
        )
        source = load_trace(values["source"], directory)
        result, _ = converter.transform(source, values["end_ms"])
        return result
    if isinstance(values, dict) and "csv" in values:
        mapping(values, ("csv", "end_ms"), "CSV trace", ("repeat",))
        if directory is None:
            raise ValueError("CSV paths require a local scenario file")
        base = Path(directory).resolve()
        target = (base / values["csv"]).resolve()
        if not target.is_relative_to(base):
            raise ValueError("CSV file must be inside the scenario directory")
        with target.open(encoding="utf-8-sig", newline="") as stream:
            return read_csv(stream, values["end_ms"], values.get("repeat", False))
    mapping(values, ("times_ms", "powers_uw", "end_ms"), "trace", ("repeat",))
    return Trace(
        values["times_ms"],
        values["powers_uw"],
        values["end_ms"],
        values.get("repeat", False),
    )


@dataclass(frozen=True)
class Group:
    name: str
    count: int
    hardware: str
    trace: str
    initial_nj: int
    sample_ms: int
    transmit_ms: int
    buffer: BufferPolicy

    def __post_init__(self):
        for key in ("name", "hardware", "trace"):
            label(getattr(self, key), key)
        integer(self.count, 1)
        integer(self.initial_nj)
        integer(self.sample_ms, 1)
        integer(self.transmit_ms, 1)


@dataclass
class Scenario:
    name: str
    duration_ms: int
    hardware: dict[str, Hardware]
    traces: dict[str, Trace]
    groups: tuple[Group, ...]

    def validate(self):
        label(self.name, "scenario name")
        integer(self.duration_ms, 1)
        if not self.groups:
            raise ValueError("Specify at least one group")
        if len(set(g.name for g in self.groups)) != len(self.groups):
            raise ValueError("Duplicate group name")
        for group in self.groups:
            if group.hardware not in self.hardware or group.trace not in self.traces:
                raise ValueError(f"Unknown hardware or trace in {group.name}")
            if group.initial_nj > self.hardware[group.hardware].storage.capacity:
                raise ValueError(f"Initial charge exceeds capacity in {group.name}")

    def document(self):
        self.validate()
        return {
            "version": 1,
            "name": self.name,
            "duration_ms": self.duration_ms,
            "hardware": {name: dump_hardware(hw) for name, hw in self.hardware.items()},
            "traces": {
                name: {
                    "times_ms": list(t.times),
                    "powers_uw": list(t.powers),
                    "end_ms": t.end_ms,
                    "repeat": t.repeat,
                }
                for name, t in self.traces.items()
            },
            "groups": [asdict(group) for group in self.groups],
        }

    def fingerprint(self):
        encoded = json.dumps(
            self.document(), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return sha256(encoded.encode()).hexdigest()

    @classmethod
    def from_document(cls, doc, directory=None):
        mapping(
            doc,
            ("version", "name", "duration_ms", "hardware", "traces", "groups"),
            "scenario",
        )
        if type(doc["version"]) is not int or doc["version"] != 1:
            raise ValueError("Unsupported scenario version")
        for field in ("hardware", "traces"):
            if not isinstance(doc[field], dict):
                raise ValueError(f"{field} must be an object")
        hardware = {
            label(k, "profile name"): load_hardware(v)
            for k, v in doc["hardware"].items()
        }
        traces = {
            label(k, "trace name"): load_trace(v, directory)
            for k, v in doc["traces"].items()
        }
        groups = []
        if not isinstance(doc["groups"], list):
            raise ValueError("groups must be an array")
        for group in doc["groups"]:
            mapping(group, [f.name for f in fields(Group)], "group")
            policy = group["buffer"]
            mapping(
                policy,
                ("capacity_bytes", "reading_bytes", "packet_bytes", "deadline_ms"),
                "buffer policy",
                ("overflow",),
            )
            groups.append(Group(**(group | {"buffer": BufferPolicy(**policy)})))
        result = cls(doc["name"], doc["duration_ms"], hardware, traces, tuple(groups))
        result.validate()
        return result

    @classmethod
    def read(cls, path):
        path = Path(path)
        with path.open(encoding="utf-8") as stream:
            return cls.from_document(json.load(stream), path.parent)
