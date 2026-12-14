#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
for step in data games players market scenario sensitivity transfer status
do
    python -m "research.teamplay.${step}"
    cmp ".data/teamplay/${step}.json" "research/teamplay/${step}.json"
    echo "Verified ${step}"
done
