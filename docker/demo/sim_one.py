#!/usr/bin/env python3
"""Run one CPG-ArduPilot SITL flight (upstream SimTask.run_mission) with a .parm file.

Usage: sim_one.py <parm_file>   (run it inside an empty working directory)

The upstream SimTask is used unchanged except for store_flight_data(): the
upstream version downloads the DataFlash log over MAVLink 16 bytes per request,
which takes much longer than the flight. ArduPilot SITL already writes the same
log to ./logs/*.BIN in the working directory, so the demo driver picks it up
from there instead.
"""
import importlib.util
import logging
import os
import sys

RVSPEC_ROOT = os.environ.get("RVSPEC_ROOT", "/opt/RVSpec")
SIM_TASK = os.path.join(RVSPEC_ROOT, "CPG-ArduPilot", "sim_task.py")


def load_sim_task():
    spec = importlib.util.spec_from_file_location("sim_task", SIM_TASK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    sim_task = load_sim_task()
    task = sim_task.SimTask("udp:127.0.0.1:14550", mission="unused")
    task.parm_file = os.path.abspath(sys.argv[1])

    def store_flight_data():
        logging.getLogger("sim_task").info("DataFlash log kept on disk in ./logs (MAVLink download skipped)")

    task.store_flight_data = store_flight_data
    task.run()  # ends with sys.exit(0) from SimTask.exit_task()
    return 0


if __name__ == "__main__":
    sys.exit(main())
