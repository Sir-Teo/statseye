#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in study efficiency; do
    python -m "research.stages.$step"
    cmp ".data/stages/$step.json" "research/stages/$step.json"
    echo "Verified $step"
done
