"""Event times are milliseconds, powers microwatts and energies nanojoules."""
from dataclasses import dataclass
from enum import StrEnum
from heapq import heappop, heappush
from itertools import count
from typing import Protocol


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"Expected an integer of at least {minimum}")


class Engine:
    def __init__(self):
        self.now = self.executed = 0
        self._queue = []
        self._sequence = count()

    def at(self, time, action):
        integer(time, self.now)
        heappush(self._queue, (time, next(self._sequence), action))

    def run_until(self, deadline):
        integer(deadline, self.now)
        while self._queue and self._queue[0][0] <= deadline:
            self.now, _, action = heappop(self._queue)
            action()
            self.executed += 1
        self.now = deadline


@dataclass(frozen=True)
class Operation:
    microwatts: int
    millis: int

    def __post_init__(self):
        integer(self.microwatts)
        integer(self.millis, 1)


@dataclass(frozen=True)
class MCU:
    sleep: int
    process: Operation


@dataclass(frozen=True)
class Radio:
    transmit: Operation
    receive: Operation


@dataclass(frozen=True)
class Storage:
    capacity: int


@dataclass(frozen=True)
class Controller:
    standby: Operation
    shutdown: int
    restart: int


class Harvester(Protocol):
    def constant_microwatts(self) -> int: ...


@dataclass(frozen=True)
class ConstantPower:
    microwatts: int

    def constant_microwatts(self):
        return self.microwatts


@dataclass(frozen=True)
class Hardware:
    mcu: MCU
    sensors: tuple[Operation, ...]
    radio: Radio
    storage: Storage
    controller: Controller
    harvester: Harvester

    def __post_init__(self):
        object.__setattr__(self, 'sensors', tuple(self.sensors))
        integer(self.mcu.sleep)
        integer(self.controller.shutdown)
        integer(self.controller.restart, 1)
        integer(self.storage.capacity, self.controller.restart)
        integer(self.harvester.constant_microwatts())
        ops = (*self.sensors, self.mcu.process, self.radio.transmit, self.radio.receive, self.controller.standby)
        if not self.sensors or not all(isinstance(op, Operation) for op in ops):
            raise ValueError("Provide valid operations and at least one sensor")

    @classmethod
    def standard(cls, capacity, harvest):
        return cls(MCU(15, Operation(6000, 20)), (Operation(3000, 50),),
                   Radio(Operation(40000, 50), Operation(15000, 20)), Storage(capacity),
                   Controller(Operation(500, 5), 0, 5_000_000), ConstantPower(harvest))


class State(StrEnum):
    SLEEP = 'Deep sleep'
    STANDBY = 'Standby'
    SAMPLE = 'Sensor sampling'
    PROCESS = 'Processing'
    TX = 'Transmission'
    RX = 'Reception'
    OFF = 'Shutdown'


class Device:
    def __init__(self, engine, hardware, initial, sample_ms, transmit_ms):
        integer(initial)
        integer(sample_ms, 1)
        integer(transmit_ms, 1)
        if initial > hardware.storage.capacity:
            raise ValueError("Initial charge exceeds capacity")
        self.clock, self.hw, self.charge = engine, hardware, initial
        self.input = hardware.harvester.constant_microwatts()
        self.periods = (sample_ms, transmit_ms)
        self.last = engine.now
        self.due = [self.last + p for p in self.periods]
        wake = (State.STANDBY, hardware.controller.standby)
        self.jobs = ((wake, *((State.SAMPLE, op) for op in hardware.sensors),
                      (State.PROCESS, hardware.mcu.process)),
                     (wake, (State.TX, hardware.radio.transmit), (State.RX, hardware.radio.receive)))
        self.required = tuple(self._reserve(job) for job in self.jobs)
        self.power = self.harvested = self.consumed = self.spilled = 0
        self.samples = self.transmissions = self.rejected = self.shutdowns = self.recoveries = 0
        self.energy_by_state = dict.fromkeys(State, 0)
        self._dispatch()

    def _reserve(self, job):
        needed = 0
        for _, op in reversed(job):
            needed = max(0, needed + (op.microwatts - self.input) * op.millis)
            if needed > self.hw.storage.capacity:
                break
        return needed

    def settle(self):
        dt = self.clock.now - self.last
        generated, demand = self.input * dt, self.power * dt
        self.harvested += generated
        available = self.charge + generated
        delivered = min(available, demand)
        self.consumed += delivered
        if dt:
            self.energy_by_state[self.state] += delivered
        remaining = max(0, available - demand)
        self.charge = min(self.hw.storage.capacity, remaining)
        self.spilled += remaining - self.charge
        self.last = self.clock.now

    def _dispatch(self):
        self.settle()
        if self.charge == 0:
            self.state, self.power = State.OFF, self.hw.controller.shutdown
            self.shutdowns += 1
            if (net := self.input - self.power) > 0:
                self.clock.at(self.last + (self.hw.controller.restart + net - 1) // net, self._recover)
            return
        while min(self.due) <= self.last:
            kind = int(self.due[1] < self.due[0])
            period = self.periods[kind]
            self.due[kind] += ((self.last - self.due[kind]) // period + 1) * period
            if self.required[kind] <= self.charge:
                self.kind, self.index = kind, 0
                self._start()
                return
            self.rejected += 1
        self.state, self.power = State.SLEEP, self.hw.mcu.sleep
        wake = min(self.due)
        if (drain := self.power - self.input) > 0:
            wake = min(wake, self.last + (self.charge + drain - 1) // drain)
        self.clock.at(wake, self._dispatch)

    def _recover(self):
        self.settle()
        self.recoveries += 1
        self.due = [self.last + p for p in self.periods]
        self._dispatch()

    def _start(self):
        self.state, op = self.jobs[self.kind][self.index]
        self.power = op.microwatts
        self.clock.at(self.last + op.millis, self._finish)

    def _finish(self):
        self.settle()
        self.index += 1
        if self.index < len(self.jobs[self.kind]):
            self._start()
            return
        if self.kind == 0:
            self.samples += 1
        else:
            self.transmissions += 1
        self._dispatch()
