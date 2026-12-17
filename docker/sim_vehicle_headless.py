#!/usr/bin/env python3
"""Headless shim for ArduPilot's sim_vehicle.py (installed as /usr/local/bin/sim_vehicle.py).

CPG-ArduPilot/sim_task.py launches
    sim_vehicle.py -f quad -v ArduCopter --console --map --debug --speedup 2 ...
The MAVProxy console and map need wxPython and an X display, and sim_vehicle.py
would rebuild the firmware on every launch. This shim drops --console/--map and
adds --no-rebuild and MAVProxy --non-interactive (no TTY in the
container), then replaces itself with the real script so that the
process-group handling in sim_task.py keeps working.
"""
import os
import sys

REAL = os.environ.get(
    "SIM_VEHICLE_REAL",
    os.path.join(os.environ.get("ARDUPILOT_HOME", "/opt/ardupilot"),
                 "Tools", "autotest", "sim_vehicle.py"),
)
DROP = {"--console", "--map"}


def main():
    args = [a for a in sys.argv[1:] if a not in DROP]
    if "--no-rebuild" not in args and "-N" not in args:
        args.append("--no-rebuild")
    # without a TTY on stdin, MAVProxy's interactive shell reads EOF and exits
    args.append("--mavproxy-args=--non-interactive")
    os.execv(sys.executable, [sys.executable, REAL] + args)  # nosec B606 - fixed interpreter and script


if __name__ == "__main__":
    main()
