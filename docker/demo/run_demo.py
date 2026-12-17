#!/usr/bin/env python3
"""Headless end-to-end RVSPEC CPG demo for ArduPilot (stage 2 of the paper, reduced scale).

1. generate_param_files.py: Latin-hypercube test input vectors over the 38 ArduPilot
   SIM_* factors of Table I (parameter_range.csv reconstructed from the supplementary PDF).
2. sim_task.py (run_mission): N ArduCopter SITL flights, one per LHS vector
   (takeoff, ALT_HOLD, FLIP, CIRCLE, LOITER, DRIFT, GUIDED, BRAKE, GUIDED, RTL, LAND).
3. mavlogdump.py: DataFlash .BIN -> per-message CSVs (as in bin2csv_default.py).
4. data_preprocessor.py: per-flight-mode physical-state statistics -> filtered_data.csv.
5. model_analyzer.py: Random-Forest models physical_state ~ factors per flight mode
   (only the RF trainer used by construct_cpg.py; the MLP trainer is not run).
6. construct_cpg.py: Cyber-Physical Interplay Graph (pyvis HTML + Neo4j CSVs).

Environment: RVSPEC_NUM_SIMS (default 8), RVSPEC_SIM_TIMEOUT seconds per flight
(default 600), RVSPEC_OUT output directory (default: a new tempfile directory),
RVSPEC_ANALYSIS_ONLY=1 (redo steps 4-6 on the flights already in RVSPEC_OUT).
Prints "[demo] RESULT: PASS|FAIL" and exits 0|1.
"""
import glob
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import warnings
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import psutil

RVSPEC_ROOT = os.environ.get("RVSPEC_ROOT", "/opt/RVSpec")
CPG_DIR = os.path.join(RVSPEC_ROOT, "CPG-ArduPilot")
ANALYSIS_DIR = os.path.join(CPG_DIR, "DataAnalysis")
HERE = os.path.dirname(os.path.abspath(__file__))
PARAM_RANGE = os.environ.get("RVSPEC_PARAM_RANGE", os.path.join(HERE, "..", "parameter_range.csv"))
NUM_SIMS = int(os.environ.get("RVSPEC_NUM_SIMS", "8"))
SIM_TIMEOUT = int(os.environ.get("RVSPEC_SIM_TIMEOUT", "600"))
MAVTYPES = sorted({
    "AHR2", "ATT", "BARO", "BAT", "CTUN", "DCM", "ESC", "GPA", "GPS", "IMU", "MAG", "PM",
    "POS", "PSCD", "PSCE", "PSCN", "RATE", "SIM", "SIM2", "SRTL", "TERR", "VIBE", "XKF4",
    "MSG", "MODE", "PARM",
})


def log(msg):
    print(f"[demo] {msg}", flush=True)


def kill_sitl_leftovers():
    """Stop SITL/MAVProxy processes left by an interrupted flight (inside this container only)."""
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        cmd = " ".join(proc.info["cmdline"] or [])
        if proc.info["name"] == "arducopter" or "mavproxy.py" in cmd or "sim_vehicle.py" in cmd:
            try:
                proc.kill()
            except psutil.Error:
                pass


def generate_params(work):
    pdir = os.path.join(work, "params")
    os.makedirs(pdir, exist_ok=True)
    shutil.copy(PARAM_RANGE, os.path.join(pdir, "parameter_range.csv"))
    subprocess.run([sys.executable, os.path.join(CPG_DIR, "generate_param_files.py")], cwd=pdir, check=True)
    singles = sorted(glob.glob(os.path.join(pdir, "tmp_single_parm_files", "*.parm")))
    multis = sorted(glob.glob(os.path.join(pdir, "tmp_multi_parm_files", "*.parm")))
    log(f"generated {len(singles)} single-mutation and {len(multis)} LHS multi-mutation .parm files")
    return multis[:NUM_SIMS]


def run_flight(parm, run_dir):
    os.makedirs(run_dir, exist_ok=True)
    t0 = time.time()
    with open(os.path.join(run_dir, "sim_task.log"), "w") as out:
        proc = subprocess.Popen([sys.executable, os.path.join(HERE, "sim_one.py"), parm],
                                cwd=run_dir, stdout=out, stderr=subprocess.STDOUT)
        try:
            rc = proc.wait(timeout=SIM_TIMEOUT)
        except subprocess.TimeoutExpired:
            proc.send_signal(signal.SIGINT)  # upstream handler stops SITL and MAVProxy
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            rc = "timeout"
    kill_sitl_leftovers()
    time.sleep(2)
    with open(os.path.join(run_dir, "sim_task.log")) as f:
        completed = "Mission successfully completed" in f.read()
    bins = sorted(glob.glob(os.path.join(run_dir, "logs", "*.BIN")), key=os.path.getsize)
    return rc, completed, (bins[-1] if bins else None), time.time() - t0


def dump_one(bin_path, mtype, out_dir):
    with open(os.path.join(out_dir, f"{mtype}.csv"), "w") as f:
        subprocess.run(["mavlogdump.py", "--types", mtype, "--format", "csv", bin_path],
                       stdout=f, stderr=subprocess.DEVNULL, check=False)


def bin_to_csv(bin_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    for mtype in MAVTYPES:
        dump_one(bin_path, mtype, out_dir)


def fill_unlogged_factors(data_root):
    """Add a PARM row (default value) for each Table I factor that a flight never logged.

    ArduPilot writes a PARM record only when a value changes. LHS values below the
    float resolution of a parameter (e.g. SIM_GPS_GLITCH_Y ~5e-6 deg) are acknowledged
    as the unchanged default and never logged, so data_preprocessor.extract_env_factors
    returns NaN for them and ModelTrainer.prepare_data().dropna() discards every row.
    """
    defaults = pd.read_csv(PARAM_RANGE, encoding="latin1").set_index("Parameter")["Default"]
    filled = 0
    for parm_csv in glob.glob(os.path.join(data_root, "*", "PARM.csv")):
        df = pd.read_csv(parm_csv)
        missing = [p for p in defaults.index if p not in set(df["Name"])]
        if missing:
            extra = pd.DataFrame({"TimeUS": 0, "Name": missing,
                                  "Value": [float(defaults[p]) for p in missing]})
            pd.concat([extra, df], ignore_index=True).to_csv(parm_csv, index=False)
            filled += len(missing)
            log(f"{os.path.basename(os.path.dirname(parm_csv))}: unlogged factors set to default: "
                f"{', '.join(missing)}")
    return filled


def fly_all(work, data_root):
    """Steps 1-3: LHS .parm files, SITL flights, .BIN -> CSV."""
    parms = generate_params(work)
    flights_ok = 0
    # .BIN -> CSV conversion (one mavlogdump.py pass per message type) runs in the
    # background while the next flight is simulated
    converter = ThreadPoolExecutor(max_workers=2)
    conversions = []
    for i, parm in enumerate(parms, 1):
        name = os.path.splitext(os.path.basename(parm))[0]
        rc, completed, bin_path, dt = run_flight(parm, os.path.join(work, "sims", name))
        log(f"flight {i}/{len(parms)} {name}: rc={rc} mission_completed={completed} "
            f"log={os.path.basename(bin_path) if bin_path else None} ({dt:.0f} s)")
        if bin_path:
            conversions.append(converter.submit(bin_to_csv, bin_path, os.path.join(data_root, name)))
            flights_ok += completed
    log("waiting for .BIN -> CSV conversions ...")
    for fut in conversions:
        fut.result()
    converter.shutdown()
    return parms, flights_ok


def main():
    work = os.environ.get("RVSPEC_OUT") or tempfile.mkdtemp(prefix="rvspec_demo_")
    os.makedirs(work, exist_ok=True)
    log(f"output directory: {work}")
    data_root = os.path.join(work, "data_sitl")
    analysis = os.path.join(work, "analysis_output_sitl")
    if os.environ.get("RVSPEC_ANALYSIS_ONLY") == "1":
        # re-run steps 4-6 on the CSVs of an earlier run in the same RVSPEC_OUT
        logs = sorted(glob.glob(os.path.join(work, "sims", "*", "sim_task.log")))
        parms = logs
        flights_ok = 0
        for path in logs:
            with open(path) as f:
                flights_ok += "Mission successfully completed" in f.read()
        shutil.rmtree(analysis, ignore_errors=True)
        log(f"analysis only: reusing {len(logs)} flights in {data_root}")
    else:
        parms, flights_ok = fly_all(work, data_root)
    fill_unlogged_factors(data_root)

    # the upstream analysis emits thousands of pandas/numpy RuntimeWarnings on this tiny data set
    warnings.simplefilter("ignore")
    sys.path.insert(0, ANALYSIS_DIR)
    import data_preprocessor  # noqa: E402  (upstream module, path set above)
    import model_analyzer  # noqa: E402
    import construct_cpg  # noqa: E402

    df = data_preprocessor.main(data_root, analysis)
    if df is None or len(df) < 3:
        log("RESULT: FAIL (fewer than 3 usable flights)")
        return 1

    model_analyzer.analyze_top_correlations(
        df, output_path=os.path.join(analysis, "Top_Correlated_Factors.csv"))
    model_analyzer.process_multivariate_analysis_with_trainer(
        df, model_analyzer.RandomForestTrainer, analysis, suffix="_rf")

    cpg = construct_cpg.CPGConstructor(analysis)
    cpg.run()
    graph = cpg.G
    n_states = len(cpg.models_data)
    edges = sorted(graph.edges(data=True), key=lambda e: -e[2]["weight"])
    log(f"CPG: {len(construct_cpg.ENV_FACTORS)} factor nodes, {n_states} physical-state nodes, "
        f"{graph.number_of_edges()} weighted edges")
    modes = sorted({m["flight_mode"] for m in cpg.models_data.values()})
    log(f"flight modes with models: {', '.join(modes)}")
    summary = os.path.join(analysis, "multivariate_r2_summary_rf.csv")
    if os.path.exists(summary):
        print(pd.read_csv(summary).to_string(index=False))
    log("top-10 factor -> physical-state edges (RF importance):")
    for src, dst, attr in edges[:10]:
        print(f"    {src:<18} -> {dst:<45} {attr['weight']:.3f}")

    ok = flights_ok >= 3 and n_states > 0 and graph.number_of_edges() > 0
    log(f"{flights_ok}/{len(parms)} flights completed the full mission; outputs in {analysis}/cpg_outputs")
    log(f"RESULT: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
