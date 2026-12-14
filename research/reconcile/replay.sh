#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in source grade fixtures transfer outcome threes friction limits; do
    python -m "research.reconcile.$step"
    cmp ".data/reconcile/$step.json" "research/reconcile/$step.json"
    echo "Verified $step"
done
