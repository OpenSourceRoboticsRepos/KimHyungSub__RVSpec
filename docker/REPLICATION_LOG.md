---
venue: ICRA
year: 2026
repo: KimHyungSub__RVSpec
url: https://github.com/KimHyungSub/RVSpec
commit: 22d21d7
paper: "RVSPEC: Cyber-Physical Interplay Graphs for Formal Specification of Robotic Vehicle Control Software"
languages: Python
ros: none
upstream_docker: none
replication_files: CLAUDE.md, Dockerfile, docker/parameter_range.csv, docker/sim_vehicle_headless.py, docker/demo/run_demo.py, docker/demo/sim_one.py
base_image: ubuntu:22.04
gpu_required: "no"
data: synthetic (generated in the container by ArduPilot Copter-4.5.7 SITL flights, about 25 MB .BIN per flight)
demo: "reduced-scale CPG construction for ArduPilot: LHS test vectors over the 38 SIM_* factors, 6 SITL flights of the upstream sim_task.py mission, data_preprocessor.py, Random-Forest models per flight mode, construct_cpg.py"
run_command: docker build -t osrr/kimhyungsub__rvspec:demo . && docker run --rm --cpus=3 -e NVIDIA_VISIBLE_DEVICES=void -e RVSPEC_NUM_SIMS=6 osrr/kimhyungsub__rvspec:demo
result: partial
result_detail: "6/6 SITL flights completed the full 11-mode mission (about 240 s each); preprocessing gave 1353 physical-state features; 1029 RF models over 10 flight modes; CPG with 38 factor nodes, 1029 state nodes and 12512 weighted edges. With 6 flights all CV R2 are <= 0, so the graph shows only that the pipeline runs. The LLM MTL synthesis (80.7% accuracy, 964 FPs, 156/156 bugs) was not run: it needs paid API keys"
fixes: parameter_range.csv (git-ignored, absent) rebuilt from supplementary Table I, step sizes assumed; headless sim_vehicle.py shim (drop --console/--map, add --no-rebuild and MAVProxy --non-interactive, else MAVProxy exits on stdin EOF); DataFlash log taken from SITL ./logs instead of the 16-byte MAVLink download; factors never logged in PARM (SIM_GPS_GLITCH_Y below float resolution) filled with the Table I default, else dropna removes every row; only the RF trainer run (MLP trainer skipped, no NN training)
image_size: 2.3 GB
build_minutes: 12
work_minutes: 120
date: "2026-12-17"
---

## Summary

RVSPEC builds Cyber-Physical Interplay Graphs (CPGs). For each flight mode it fits Random-Forest models of every logged physical state as a function of 38 simulator "factors" (sensor noise, glitches, drift, wind, temperature). The feature importances become weighted factor -> state edges. LLM agents (OpenAI or Anthropic) then use the CPG to write MTL specifications.

The repo is a set of research scripts. It has no Dockerfile, no data and no tests, and its input table `parameter_range.csv` is git-ignored. I containerized the ArduPilot branch, which is the most complete one: Ubuntu 22.04, ArduPilot Copter-4.5.7 SITL (the paper's version), MAVProxy and the analysis stack. The demo runs stage 2 of the paper end to end at a reduced scale, using the upstream scripts:

- `generate_param_files.py`
- `sim_task.py` (the paper's mission)
- `data_preprocessor.py`
- the Random-Forest part of `model_analyzer.py`
- `construct_cpg.py`

All 6 flights completed and a CPG was produced. With 6 flights, however, the models have no predictive power, so the graph shows only that the pipeline runs. None of the paper's numbers were reproduced: the stage-3 accuracy, false-positive and bug-detection results come from the LLM agents, which need paid API keys. The other platforms (PX4/Gazebo, openpilot/CARLA, cFS/NOS3) were not attempted. Result: partial.

## Repository

- `CPG-ArduPilot/`:
  - `generate_param_files.py`: 400 single-mutation and Latin-hypercube multi-mutation `.parm` files.
  - `sim_task.py` / `sim_schedule.py`: SITL flights through pymavlink.
  - `DataAnalysis/`: `bin2csv*.py`, `data_preprocessor.py`, `model_analyzer.py` (7 regressor families, including an MLP), `construct_cpg.py` (networkx, pyvis HTML, Neo4j import).
  - `fuzzing.py`, `baseline.py`: PGFuzz-style evaluation of the MTL formulas.
- `CPG-PX4/`, `CPG-openpilot/`, `CPG-cFS/`: the same idea for the other platforms (Gazebo, CARLA 0.9.13, NOS3 + COSMOS).
- `SpecSynthesis/`: the LLM agents (`query_logic_policies*`, `extract_logic_policies*`, `query_cpg_mtl_formulas*`, ablations). They need `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`.
- `Supplementary-Materials/`: PDFs. Table I lists the 38 ArduPilot factors with their ranges and defaults.
- Paths use the placeholders `<RVSPEC_ROOT>`, `<DATA_DIR>` and `<HOME_DIR>`. `environment.yml` is a conda export with Python 3.10.

## Steps

1. Read the README and the scripts. The LLM stage is out of scope (paid APIs). Simulating PX4, openpilot or cFS needs Gazebo, CARLA or NOS3, so I chose ArduPilot SITL, which needs no GPU and no Gazebo when it uses the built-in `quad` model (as `sim_task.py` does).
2. `parameter_range.csv` is missing (`*.csv` is in `.gitignore`). I rebuilt it as `docker/parameter_range.csv` from Table I of the supplementary PDF: ranges and defaults as published. The `Step` / `Num Steps` columns are my assumption (range/10; 45 deg for wind direction; 1 for the wind-type enum). They only affect the single-mutation files and the budget printout, not the LHS vectors used here.
3. Wrote the `Dockerfile`:
   - ArduPilot `Copter-4.5.7`, cloned with only the waf/mavlink/DroneCAN submodules, then `./waf configure --board sitl && ./waf copter -j3`.
   - pymavlink 2.4.41 and MAVProxy 1.8.71.
   - The pandas, scikit-learn, xgboost, lightgbm, pyvis and networkx pins from `environment.yml`.

   The first build passed in about 12 min.
4. `sim_task.py` starts `sim_vehicle.py ... --console --map`, which needs wx and X11, and sim_vehicle would also try to rebuild. I added `docker/sim_vehicle_headless.py`, installed as `/usr/local/bin/sim_vehicle.py`. It drops `--console`/`--map`, adds `--no-rebuild`, and `exec`s the real script, so the process-group kill in `sim_task.py` still works.
   - First run: `SIM_VEHICLE: MAVProxy exited`. Without a TTY, MAVProxy's shell reads EOF and quits. Fixed by adding `--mavproxy-args=--non-interactive` in the shim.
5. `SimTask.store_flight_data()` downloads the DataFlash log over MAVLink at 16 bytes per request, which is far slower than the flight. ArduPilot SITL already writes the same log to `./logs/*.BIN`. `docker/demo/sim_one.py` therefore loads the upstream `SimTask` unchanged and only replaces that method with a no-op. The driver then picks up the BIN file from disk.
6. `docker/demo/run_demo.py`:
   1. Runs `generate_param_files.py`: 151 single-mutation and 400 LHS files.
   2. Flies the first N LHS vectors, with a timeout and SITL cleanup.
   3. Converts each BIN to per-type CSVs with `mavlogdump.py --format csv`, as `bin2csv_default.py` does. With 26 types, that takes about 4 min per flight, so the conversion overlaps the next flight.
   4. Calls `data_preprocessor.main`, `model_analyzer.analyze_top_correlations` and `process_multivariate_analysis_with_trainer(RandomForestTrainer)`, then `construct_cpg.CPGConstructor`.

   The upstream `model_analyzer` main also trains an MLP regressor, so I call only the RF trainer, which is the one `construct_cpg.py` reads.
7. Test with 3 flights: all 3 completed (240-258 s each), and the preprocessing and RF training ran (973 models in the CPG flight modes). The CPG, however, had **0 edges**. The upstream RF has `min_samples_split=5`, so with 3 samples every tree is a single leaf and every importance is 0 (NaN after normalization).
8. Final run with 6 flights (`RVSPEC_NUM_SIMS=6`): all 6 completed the mission. RF training then printed "No models generated" for every phase, and the result was FAIL. Cause:
   - ArduPilot writes a PARM record only when a value changes.
   - `SIM_GPS_GLITCH_Y` (LHS values around 5e-6 deg after the SCALE_FACTOR=2 shrink) was acknowledged as `0.0` (`Parameter SIM_GPS_GLITCH_Y acknowledged with value 0.0`) and never logged.
   - `extract_env_factors` therefore returns NaN, and `ModelTrainer.prepare_data()` calls `dropna()` over all factors, which removes every row.

   Fix in the driver: `fill_unlogged_factors()` adds a PARM row with the Table I default for each factor that a flight never logged. No log entry means the value was never changed.
9. Added `RVSPEC_ANALYSIS_ONLY=1`, which redoes preprocessing, RF and CPG on the flights already in `RVSPEC_OUT`. I reran the analysis on the 6 flights of step 8 and got PASS. I also silenced the thousands of pandas/numpy RuntimeWarnings that the upstream code emits on this tiny data set.

## Result

Flights (final run, `run3.log`):

```
[demo] generated 151 single-mutation and 400 LHS multi-mutation .parm files
[demo] flight 1/6 20261217_035337-multi-000001: rc=0 mission_completed=True log=00000001.BIN (240 s)
[demo] flight 2/6 20261217_035337-multi-000002: rc=0 mission_completed=True log=00000001.BIN (241 s)
[demo] flight 3/6 20261217_035337-multi-000003: rc=0 mission_completed=True log=00000001.BIN (243 s)
[demo] flight 4/6 20261217_035337-multi-000004: rc=0 mission_completed=True log=00000001.BIN (241 s)
[demo] flight 5/6 20261217_035337-multi-000005: rc=0 mission_completed=True log=00000001.BIN (247 s)
[demo] flight 6/6 ... mission_completed=True
 Merged data saved (6 rows, 14255 columns)
Filtered data shape: (6, 1391)   Environmental factors: 38   Physical states: 1353
```

Analysis on those flights (`RVSPEC_ANALYSIS_ONLY=1`, after the PARM fix):

```
[demo] 20261217_035337-multi-000001: unlogged factors set to default: SIM_GPS_GLITCH_Y, SIM_GPS2_GLTCH_Y
...
 TAKEOFF (Phase 1): 107 models loaded ... LAND (Phase 12): 102 models loaded
Total: 1029 models processed
- Factor nodes: 38
- Physical state nodes: 1029
- Total weighted edges: 12512
[demo] CPG: 38 factor nodes, 1029 physical-state nodes, 12512 weighted edges
 Phase  Num_Models  Num_R2_GTE_0.9 ... Median_R2_CV  Max_R2_CV
     1         107               0 ...   -11.855169  -0.176741
     2         101               0 ...   -11.347294   0.000000
   ...
    12         102               0 ...    -9.548966  -0.045760
[demo] top-10 factor -> physical-state edges (RF importance):
    SIM_BARO_WCF_DN    -> BRAKE_IMU_GyrY_mean     0.536
    SIM_TEMP_BFACTOR   -> RTL_RPY_Error           0.536
    SIM_BARO_GLITCH    -> BRAKE_Roll_Error        0.500
    ...
[demo] 6/6 flights completed the full mission; outputs in /out/analysis_output_sitl/cpg_outputs
[demo] RESULT: PASS
```

Outputs: `cpg_outputs/cpg_combined.html` (pyvis), `importance_all_phases.csv`, `neo4j_imports/{all_nodes,all_edges}.csv` and `import_all.cypher`.

## How to reproduce

```bash
git clone -b osrr-replication https://github.com/OpenSourceRoboticsRepos/KimHyungSub__RVSpec.git
cd KimHyungSub__RVSpec
docker build --progress=plain -t osrr/kimhyungsub__rvspec:demo .
mkdir -p out && chmod 777 out
docker run --rm --name osrr_rvspec --cpus=3 -e NVIDIA_VISIBLE_DEVICES=void \
  -e RVSPEC_NUM_SIMS=6 -e RVSPEC_OUT=/out -v "$PWD/out:/out" osrr/kimhyungsub__rvspec:demo
# redo only preprocessing / RF / CPG on the same flights:
docker run --rm --cpus=3 -e NVIDIA_VISIBLE_DEVICES=void -e RVSPEC_ANALYSIS_ONLY=1 \
  -e RVSPEC_OUT=/out -v "$PWD/out:/out" osrr/kimhyungsub__rvspec:demo
```

The run takes about 4 min per flight, plus about 5 min of conversion and analysis. Every container ran with `--cpus=3`, and ArduPilot was built with `./waf copter -j3`. No GPU is used. The image ends with `USER rvspec` (uid 1000).

## Limitations / notes

- **Not end to end in one container with the final code.** The 6 flights ran with the driver before `fill_unlogged_factors()` was added. The PASS comes from the analysis-only rerun on the CSVs of those flights. The flight part of the code was not changed afterwards.
- **The CPG has no statistical meaning at this scale.** There are 6 flights for 38 factors, every CV R2 is <= 0, and the top edges are artifacts. The paper used hundreds of LHS flights plus single-mutation flights, and its RF accuracy table (supplementary "Cyber-physical Modeling Accuracy") was not reproduced. The upstream RF needs at least about 6 flights (`min_samples_split=5`).
- Not run:
  - the LLM specification synthesis (`SpecSynthesis/`): paid OpenAI/Anthropic APIs.
  - the fuzzing / false-positive evaluation, which needs the generated MTLs.
  - the PX4 (Gazebo), openpilot (CARLA 0.9.13) and cFS (NOS3) branches.
  - the MLP regressor in `model_analyzer.py` (no NN training). The other regressor families were also skipped, because the CPG uses only RF.
- `parameter_range.csv` and the `00-default.parm` that `sim_task.py` loads first are absent upstream. Without `00-default.parm` (skipped with a log message) the SITL starts from ArduPilot's built-in parameter defaults.
- The upstream ArduPilot pipeline cannot handle factors that ArduPilot does not log. Values below a parameter's float resolution (GPS glitch in degrees) are silently set to 0, and the resulting NaN wipes out every training row. This is worth reporting upstream.
- Upstream code smells, left untouched: hard-coded `<RVSPEC_ROOT>` paths; `exit_task()` calls `sys.exit` from library code; `model_analyzer` swallows every trainer exception (`process_one_state_with_trainer` returns None), which hid the NaN problem; and the MAVLink log download is very slow.

## Reviewer note (main session, 2026-12-17)

Partial is correct: only the ArduPilot branch of the Cyber-Physical Interplay Graph stage was run, at 6 flights instead of hundreds, and with 6 flights every cross-validated R2 is <= 0, so the graph shows the pipeline runs, not the paper's dependencies. None of the paper's headline numbers (80.7% accuracy, 964 FPs, 156/156 bugs) were compared: the SpecSynthesis scripts (e.g. query_logic_policies1_with_claude.py) query a paid LLM API, which was not used. Verified in the source: the repo's .gitignore excludes `*.csv`, so `parameter_range.csv` is absent and was rebuilt from Table I of the supplementary PDF (step sizes assumed); CPG-ArduPilot/DataAnalysis/model_analyzer.py fits RF with `min_samples_split=5`; CPG-ArduPilot/sim_task.py downloads the DataFlash log with LOG_REQUEST_DATA. The final PASS re-ran only the analysis (RVSPEC_ANALYSIS_ONLY=1) on the 6 flights flown before the unlogged-factor fill was added; flight code was unchanged. The MLP in model_analyzer.py was not trained (no NN training).
