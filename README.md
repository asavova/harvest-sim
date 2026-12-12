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

## Engineering lab

Open **Engineering lab** from the workbench, or run these examples from the terminal. The lab uses the same discrete-event device engine. Its additional inputs are hardware profiles, piecewise-constant power traces and a finite reading buffer for each device.

```sh
python -m harvestsim.lab examples
python -m harvestsim.lab run winter --points 96 --events 40
python -m harvestsim.lab describe mixed-fleet > deployment.json
python -m harvestsim.lab run deployment.json --archive runs.db --tag baseline
python -m harvestsim.lab replay runs.db 1
python -m harvestsim.lab export runs.db 1 energy
python -m harvestsim.lab search mixed-fleet outside --samples 15000,30000 --radios 30000,90000 --min-delivered 100 --workers 2
```

A group has independent devices with identical starting conditions. By default, the lab executes one trajectory per group and multiplies additive results by the group count. Use `--expanded` to execute every device separately. This equivalence relies on deterministic, independent devices with no shared radio contention. Event logs and observations describe one representative device per group. Fleet downtime is a sum of device-milliseconds.

Sampling completion creates one reading. A completed radio cycle can deliver whole readings up to the configured packet size. Readings expire strictly after their deadline. The buffer survives shutdown. The current model assumes successful radio delivery and a fixed energy cost per completed radio cycle. Search evaluates a bounded grid and reports feasible, nondominated schedules for the supplied scenario.

### Power traces and bench measurements

A trace is constant on each half-open interval. A finite trace supplies zero power after its end. Repeating traces restart at the first timestamp. Job admission uses the known trace over the complete job, including capacity limits at supply boundaries. This is a deterministic replay model with known future input.

Use `describe` to obtain an editable JSON scenario. Its trace entries accept inline timestamps and powers, or an object such as `{"csv":"supply.csv","end_ms":60000,"repeat":false}`. CSV files are resolved relative to the scenario. Give one time column (`time_ms` or `time_s`) and either a power column (`power_uw`, `power_mw`, `power_w`) or the pair `voltage_mv,current_ma`. Measurements must resolve to integer milliseconds and microwatts. A trace can also wrap a source in a converter with start/stop thresholds, quiescent draw, output limit and an efficiency curve in parts per million.

The bench commands take two named traces from a scenario. For `bench` and `size`, the first is supply and the second is externally imposed load. For `calibrate`, they are predicted and measured power. The built-in traces are synthetic engineering fixtures. To estimate hardware powers from recorded data, provide windows of measured energy and time spent in each state:

```sh
python -m harvestsim.lab fit-profile windows.csv --holdout validation.csv
python -m harvestsim.lab size mixed-fleet light machine
```

For example, the header `energy_nj,sleep_ms,transmit_ms` fits sleep and transmit power. Windows must independently identify the selected states. The output includes rounded values suitable for a hardware profile and residual error. Mixed-sensor sampling requires sensor-specific calibration.

### Implementation boundaries

| Area | Entry points | Regression coverage |
| --- | --- | --- |
| Electrical inputs and storage | `trace.py`, `converter.py`, `storage.py`, `bench.py` in `harvestsim/lab` | CSV units, boundary crossings, energy conservation, storage sizing |
| Device and fleet behaviour | `harvestsim/core.py`, `lab/experiment.py`, `lab/buffer.py` | Brownout/restart, job admission, cohort equivalence, delivery deadlines |
| Measurement and experiment analysis | `lab/calibration.py`, `lab/search.py`, `lab/archive.py`, `lab/report.py` under `harvestsim` | Fit identifiability, parallel reproducibility, atomic database writes, replay |
| Browser interface | `lab.html`, `lab.js`, `harvestsim/lab/web.py` | `GET /lab/catalog`, `POST /lab/run`, existing workbench and mission APIs |
