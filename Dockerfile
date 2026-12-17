#### RVSPEC (ICRA 2026) - headless CPG construction demo for ArduPilot (CPU only).
####
#### Image: Ubuntu 22.04, Python 3.10, ArduPilot Copter-4.5.7 SITL (the version used in the
#### paper), MAVProxy/pymavlink, and the analysis stack of environment.yml (pandas, scikit-learn,
#### xgboost, lightgbm, pyvis, networkx, geopy). No GPU, Gazebo, CARLA, NOS3 or LLM API key.
####
#### Build (from the repository root, ~15-20 min, ArduPilot compiled with 3 jobs):
####   docker build --progress=plain -t osrr/kimhyungsub__rvspec:demo .
####
#### Run the demo (reduced-scale stage 2 of the paper: LHS test vectors over the 38 SIM_* factors
#### -> N SITL flights of CPG-ArduPilot/sim_task.py -> data_preprocessor.py -> Random-Forest
#### models per flight mode -> construct_cpg.py). ~3-4 min per flight; prints
#### "[demo] RESULT: PASS|FAIL":
####   docker run --rm --name osrr_rvspec --cpus=3 -e NVIDIA_VISIBLE_DEVICES=void \
####     osrr/kimhyungsub__rvspec:demo
#### Options: -e RVSPEC_NUM_SIMS=8  -e RVSPEC_SIM_TIMEOUT=600  -e RVSPEC_OUT=/out -v "$PWD/out:/out"
#### (the bind-mounted directory must be writable by uid 1000); -e RVSPEC_ANALYSIS_ONLY=1 with the
#### same RVSPEC_OUT redoes only preprocessing / RF models / CPG on the flights already there.
#### At least 6 flights are needed (the upstream RF uses min_samples_split=5); with a handful of
#### flights the R2 of the models is <= 0, so the CPG only shows that the pipeline runs.
####
#### Stage 3 (LLM specification synthesis, SpecSynthesis/) needs a paid OpenAI/Anthropic API key
#### and is not part of the demo (see CLAUDE.md).
FROM ubuntu:22.04

ARG DEBIAN_FRONTEND=noninteractive
ARG ARDUPILOT_TAG=Copter-4.5.7
ARG MAKE_JOBS=3

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates git python3 python3-dev python3-pip \
        libxml2-dev libxslt1-dev procps \
    && rm -rf /var/lib/apt/lists/*

# ArduPilot build tools + MAVProxy (pins from environment.yml where present)
RUN pip3 install --no-cache-dir \
        empy==3.3.4 pexpect future lxml pymavlink==2.4.41 MAVProxy==1.8.71 \
        numpy==1.26.4 pandas==2.2.3 scipy==1.15.1 scikit-learn==1.5.2 \
        xgboost==2.1.4 lightgbm==4.6.0 geopy==2.4.1 pyvis==0.3.2 networkx==3.4.2 \
        joblib matplotlib==3.10.0 seaborn==0.13.2 psutil

ENV ARDUPILOT_HOME=/opt/ardupilot
RUN git clone --depth 1 -b ${ARDUPILOT_TAG} https://github.com/ArduPilot/ardupilot.git ${ARDUPILOT_HOME} \
    && cd ${ARDUPILOT_HOME} \
    && git submodule update --init --recursive --depth 1 \
        modules/waf modules/mavlink modules/DroneCAN/DSDL modules/DroneCAN/dronecan_dsdlc \
        modules/DroneCAN/pydronecan modules/DroneCAN/libcanard \
    && ./waf configure --board sitl \
    && ./waf copter -j${MAKE_JOBS} \
    && rm -rf .git

# Headless sim_vehicle.py shim (drops --console/--map, adds --no-rebuild) placed first in PATH
COPY docker/sim_vehicle_headless.py /usr/local/bin/sim_vehicle.py
RUN chmod 755 /usr/local/bin/sim_vehicle.py
ENV PATH=/usr/local/bin:${PATH}:${ARDUPILOT_HOME}/Tools/autotest \
    RVSPEC_ROOT=/opt/RVSpec \
    MPLBACKEND=Agg \
    PYTHONUNBUFFERED=1

COPY . /opt/RVSpec

RUN useradd -m -u 1000 rvspec
USER rvspec
WORKDIR /home/rvspec
CMD ["python3", "/opt/RVSpec/docker/demo/run_demo.py"]
