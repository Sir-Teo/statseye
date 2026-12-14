#!/bin/sh
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in teams props market soccer:goals transfer
do
    python -m "research.calibration.${step%:*}"
    cmp ".data/calibration/${step#*:}.json" "research/calibration/${step#*:}.json"
done
