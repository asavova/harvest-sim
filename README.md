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

## Field station challenge

Select **Field station challenge** in the dashboard. Tune the sampling and radio intervals to maximise completed radio jobs over one day. The station must collect at least 280 samples without shutting down or rejecting a job. Each attempt starts with the same hardware and energy budget. The browser keeps attempts and the best qualifying score until you reload the page.

The interface uses HTML and CSS in `dashboard.html`. The browser logic in `dashboard.js` draws the SVG chart and sends JSON to the local Python server in `app.py`. Free runs use `POST /run`. To develop the challenge interface independently, read the fixed settings and sample target from `GET /mission`, then send just `sample-s` and `transmit-s` to `POST /mission`. The response contains the usual simulation statistics plus `mission.qualified`, `mission.target_samples` and `mission.score` (null when disqualified). The same backend is callable directly through `harvestsim.mission.run_mission` for schedule experiments.

The workbench renders selectable 3D meshes locally with WebGL. Drag or use the arrow keys to orbit, use the wheel or zoom buttons to zoom, and click a part to inspect its simulated readings. The compiled viewer is included. To rebuild after editing its TypeScript source:

```sh
npx --package typescript@5.8.3 tsc station.ts --strict --target ES2020 --module ES2020
```

## Component reference cases

Run `python -m harvestsim.examples` to compare simulated and expected results for radio energy admission, storage saturation and cold-start recovery. Each case uses the standard simulated hardware profile. Energy values in the output are nanojoules. The command exits with a nonzero status on a mismatch. Fleet runs also return `consumed_by_state_nj`, including energy spent on unfinished operations at the simulation horizon.
