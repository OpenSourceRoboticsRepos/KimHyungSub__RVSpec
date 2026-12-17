# CLAUDE.md

## What this is

RVSPEC (ICRA 2026): automatic generation of formal specifications (Metric Temporal Logic) for
robotic-vehicle control software, guided by **Cyber-Physical Interplay Graphs (CPGs)**. A CPG links
internal/external factors (sensor noise, glitches, wind, temperature, ...) to physical states per
flight mode; the edge weights are feature importances of Random-Forest models fitted on simulation
data. LLM agents then use the CPG to write CPG-aware MTL formulas. Four targets: ArduPilot, PX4,
openpilot, cFS. The repository is a collection of research scripts (no package, no tests, no data;
`*.csv`, `*.bin`, `*.txt` are git-ignored, so input tables such as `parameter_range.csv` are absent).

## Pipeline (ArduPilot, the most complete part)

1. `CPG-ArduPilot/IdentifyFactors/identify_factors.py` - factor identification from docs/source
   (needs an ArduPilot checkout; result is Table I of `Supplementary-Materials/... Identified Internal and External Factors.pdf`).
2. `CPG-ArduPilot/generate_param_files.py` - reads `parameter_range.csv` (cwd), writes single-mutation
   and 400 Latin-hypercube multi-mutation `.parm` files.
3. `CPG-ArduPilot/sim_schedule.py` -> `sim_task.py` - per `.parm` file: start `sim_vehicle.py -f quad
   -v ArduCopter --speedup 2`, connect pymavlink on udp:14550, fly `run_mission()` (takeoff 50 m,
   ALT_HOLD, FLIP, CIRCLE, LOITER, DRIFT, GUIDED 400 m, BRAKE, GUIDED, RTL, LAND), apply the
   `.parm` values after takeoff, then download the DataFlash log.
4. `DataAnalysis/bin2csv_default.py` - `mavlogdump.py --format csv` per message type.
5. `DataAnalysis/data_preprocessor.py <data_root> <out>` - per-flight and per-mode-phase statistics
   -> `merged_data.csv`, `filtered_data.csv`.
6. `DataAnalysis/model_analyzer.py <data_root> <out>` - correlation analysis and seven regressor
   families per phase (poly-ridge, GP, XGBoost, LightGBM, MLP, RF, SVR).
7. `DataAnalysis/construct_cpg.py <out>` - loads `models_phase*_rf/*.joblib`, builds the CPG
   (networkx), writes `cpg_outputs/cpg_combined.html` (pyvis) and Neo4j import CSVs/Cypher.
8. `SpecSynthesis/*.py` - LLM agents (OpenAI / Anthropic APIs) extract logic policies from docs
   and synthesize CPG-enhanced MTL formulas; `CPG-ArduPilot/fuzzing.py`/`baseline.py` evaluate
   them with PGFuzz-style fuzzing.

PX4 (`CPG-PX4/`, Gazebo), openpilot (`CPG-openpilot/`, CARLA 0.9.13) and cFS (`CPG-cFS/`, NOS3 +
COSMOS) follow the same idea with their own simulators. Paths in the scripts use the placeholders
`<RVSPEC_ROOT>`, `<DATA_DIR>`, `<HOME_DIR>`.

## Docker (replication)

Added files (untracked): `Dockerfile`, `docker/parameter_range.csv`, `docker/sim_vehicle_headless.py`,
`docker/demo/run_demo.py`, `docker/demo/sim_one.py`.

```bash
docker build --progress=plain -t osrr/kimhyungsub__rvspec:demo .
docker run --rm --name osrr_rvspec --cpus=3 -e NVIDIA_VISIBLE_DEVICES=void osrr/kimhyungsub__rvspec:demo
```

- Ubuntu 22.04 + ArduPilot Copter-4.5.7 SITL (built with `./waf copter -j3`) + MAVProxy.
- `docker/sim_vehicle_headless.py` is installed as `/usr/local/bin/sim_vehicle.py`: drops
  `--console --map` (wx/X11) and adds `--no-rebuild` and MAVProxy `--non-interactive` (no TTY), then execs the real script.
- `docker/parameter_range.csv` is reconstructed from Table I of the supplementary PDF (range,
  default); the step size (range/10, 45 deg for wind direction, 1 for the wind-type enum) is our
  assumption, it only matters for single-mutation files and the budget printout.
- `docker/demo/sim_one.py` runs the upstream `SimTask` unchanged except that the slow MAVLink log
  download is replaced by using the SITL log already on disk (`./logs/*.BIN`).
- `docker/demo/run_demo.py` runs steps 2-7 at reduced scale (default 8 LHS flights,
  `RVSPEC_NUM_SIMS`, about 4 min each; .BIN->CSV conversion overlaps the next flight), with only
  the Random-Forest trainer (the one the CPG uses; the MLP trainer is skipped), and prints
  `[demo] RESULT: PASS|FAIL`. `RVSPEC_ANALYSIS_ONLY=1` redoes steps 5-7 on an existing `RVSPEC_OUT`.
- ArduPilot logs a PARM record only when a value changes; LHS values below a parameter's float
  resolution (e.g. `SIM_GPS_GLITCH_Y` ~5e-6 deg) are acknowledged as 0 and never logged, so
  `extract_env_factors` yields NaN and `prepare_data().dropna()` drops every row. The driver adds a
  PARM row with the Table I default for such factors before preprocessing.
- The upstream RF uses `min_samples_split=5`: with fewer than ~6 flights every tree is a single
  leaf and the CPG has no edges. With 6 flights the CV R2 is <= 0 (38 factors); the paper used
  hundreds of flights.
- Not covered: the LLM stage (paid API keys), PX4/Gazebo, openpilot/CARLA, cFS/NOS3, fuzzing.
