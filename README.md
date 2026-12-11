# HarvestSim

A discrete-event simulator for energy-harvesting IoT devices. Requires Python 3.11 or newer. Uses only the standard library. Distributed under the MIT licence.

## Run locally

Extract the archive, open a terminal in the project folder and run:

```sh
python app.py
```

The dashboard opens in your browser. The default preview simulates 10 devices for one day. Edit the settings and select **Run simulation** to start a new fleet. The chart samples total stored energy at up to 97 points. The headline values count completed sampling and radio jobs. Stop the local server with Ctrl+C.

## Command line and tests

```sh
python -m harvestsim.run --devices 1000 --days 30 --initial-j 5 --harvest-uw 20 --sample-s 300 --transmit-s 900
python -m unittest discover -s tests -v
```

The engine uses integer milliseconds, microwatts and nanojoules. CLI energy totals are in nanojoules. Each device owns its runtime state. Immutable hardware profiles configure the MCU, sensors, radio, storage, power controller and constant harvesting source.

The oldest deadline runs first, with sampling first on a tie. A busy device coalesces missed periods. Each job requires enough starting charge to complete every step with concurrent harvest. Shutdown occurs on depletion and recovery restarts the schedules at the configured charge threshold. The standard profile restarts at 0.005 J.
