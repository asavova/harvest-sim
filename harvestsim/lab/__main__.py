"""Command-line entry point for the engineering lab."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from .archive import Archive
from .bench import characterize, compare_traces, minimum_full_capacity
from .catalog import BUILDERS, example
from .config import Scenario
from .experiment import experiment
from .report import compare, export_csv, rates
from .search import Requirements, search


def scenario_arg(value):
    return example(value) if value in BUILDERS else Scenario.read(value)


def axis(text):
    try:
        values = [int(item) for item in text.split(",")]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "Use comma-separated positive millisecond values"
        ) from exc
    if not values or min(values) < 1:
        raise argparse.ArgumentTypeError("Periods must be positive")
    return values


def parser():
    cli = argparse.ArgumentParser(description="Energy harvesting engineering lab")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("examples", help="List built-in scenarios")
    describe = commands.add_parser(
        "describe", help="Print a portable scenario document"
    )
    describe.add_argument("scenario", help="Example name or JSON path")
    run = commands.add_parser("run", help="Run an experiment")
    run.add_argument("scenario")
    run.add_argument(
        "--points", type=int, default=0, help="Observation intervals per group"
    )
    run.add_argument(
        "--events",
        type=int,
        default=0,
        help="Retain this many recent transitions per group",
    )
    run.add_argument(
        "--expanded", action="store_true", help="Execute every device independently"
    )
    run.add_argument(
        "--archive", metavar="DB", help="Save inputs and results in SQLite"
    )
    run.add_argument("--label")
    run.add_argument("--tag", action="append", default=[])
    sweep = commands.add_parser(
        "search", help="Find nondominated schedules for a group"
    )
    sweep.add_argument("scenario")
    sweep.add_argument("group")
    sweep.add_argument(
        "--samples", type=axis, required=True, help="Sampling periods, ms"
    )
    sweep.add_argument("--radios", type=axis, required=True, help="Radio periods, ms")
    sweep.add_argument("--min-delivered", type=int, default=0)
    sweep.add_argument("--max-downtime", type=int, help="Fleet device-milliseconds")
    sweep.add_argument("--max-lost", type=int, help="Dropped plus expired readings")
    sweep.add_argument("--workers", type=int, default=1)
    sweep.add_argument("--limit", type=int, default=256)
    history = commands.add_parser("history", help="List archived experiments")
    history.add_argument("archive")
    history.add_argument("--tag")
    history.add_argument("--before", type=int)
    history.add_argument("--limit", type=int, default=25)
    for name in ("show", "replay", "export"):
        cmd = commands.add_parser(name)
        cmd.add_argument("archive")
        cmd.add_argument("run_id", type=int)
        if name == "export":
            cmd.add_argument(
                "kind", choices=("observations", "energy", "delivery", "events")
            )
    diff = commands.add_parser("compare", help="Compare two runs from one archive")
    diff.add_argument("archive")
    diff.add_argument("left", type=int)
    diff.add_argument("right", type=int)
    for name in ("bench", "size", "calibrate"):
        cmd = commands.add_parser(name)
        cmd.add_argument("scenario")
        cmd.add_argument(
            "first_trace", help="Supply trace, or predicted trace for calibration"
        )
        cmd.add_argument(
            "second_trace", help="Load trace, or measured trace for calibration"
        )
        if name == "bench":
            cmd.add_argument(
                "--capacity", required=True, type=int, help="Storage capacity, nJ"
            )
            cmd.add_argument(
                "--initial", required=True, type=int, help="Initial charge, nJ"
            )
    fit_cmd = commands.add_parser(
        "fit-profile", help="Fit state powers from labelled measurement windows"
    )
    fit_cmd.add_argument(
        "windows", help="CSV: energy_nj, followed by state dwell columns in ms"
    )
    fit_cmd.add_argument(
        "--holdout", help="Separate CSV used only to evaluate the rounded fit"
    )
    fit_cmd.add_argument(
        "--scenario",
        help="Print a portable scenario with a calibrated hardware profile",
    )
    fit_cmd.add_argument("--hardware", help="Name of the hardware profile to replace")
    return cli


def execute(args, stream):
    if args.command == "fit-profile":
        from .calibration import Measurements, assess, calibrated_hardware, fit

        if bool(args.scenario) != bool(args.hardware):
            raise ValueError("--scenario and --hardware must be supplied together")
        with open(args.windows, encoding="utf-8-sig", newline="") as stream:
            fitted = fit(Measurements.read(stream))
        if args.holdout:
            with open(args.holdout, encoding="utf-8-sig", newline="") as stream:
                fitted["holdout"] = assess(
                    Measurements.read(stream), fitted["integer_powers_uw"]
                )
        if args.scenario:
            scenario = scenario_arg(args.scenario)
            if args.hardware not in scenario.hardware:
                raise ValueError("Unknown hardware profile")
            scenario.hardware[args.hardware] = calibrated_hardware(
                scenario.hardware[args.hardware], fitted["integer_powers_uw"]
            )
            fitted["scenario"] = scenario.document()
        return fitted
    if args.command == "examples":
        return [{"key": key, "name": example(key).name} for key in BUILDERS]
    if args.command in ("run", "describe", "search", "bench", "size", "calibrate"):
        scenario = scenario_arg(args.scenario)
        if args.command == "describe":
            return scenario.document()
        if args.command == "run":
            report = experiment(
                scenario,
                points=args.points,
                event_limit=args.events,
                expanded=args.expanded,
            )
            report["rates"] = rates(report)
            if args.archive:
                with Archive(args.archive) as store:
                    report["run_id"] = store.save(
                        scenario, report, args.label, args.tag
                    )
            return report
        if args.command == "search":
            req = Requirements(args.min_delivered, args.max_downtime, args.max_lost)
            return search(
                scenario,
                args.group,
                args.samples,
                args.radios,
                req,
                workers=args.workers,
                limit=args.limit,
            )
        try:
            a = scenario.traces[args.first_trace]
            b = scenario.traces[args.second_trace]
        except KeyError as exc:
            raise ValueError(f"Unknown trace {exc}") from exc
        if args.command == "bench":
            return characterize(a, b, scenario.duration_ms, args.capacity, args.initial)
        if args.command == "size":
            return minimum_full_capacity(a, b, scenario.duration_ms)
        return compare_traces(a, b, 0, scenario.duration_ms)
    if not Path(args.archive).is_file():
        raise ValueError("Archive does not exist")
    with Archive(args.archive) as store:
        if args.command == "history":
            return store.list(tag=args.tag, before=args.before, limit=args.limit)
        if args.command == "compare":
            return compare(store.get(args.left), store.get(args.right))
        if args.command == "replay":
            return store.replay(args.run_id)
        record = store.get(args.run_id)
        if args.command == "show":
            return record
        export_csv(record["result"], args.kind, stream)
        return None


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        result = execute(args, sys.stdout)
        if result is not None:
            print(json.dumps(result, indent=2, allow_nan=False))
        return 1 if args.command == "replay" and not result["matched"] else 0
    except (ValueError, OSError, sqlite3.Error) as exc:
        cli.exit(2, f"harvestsim lab: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
