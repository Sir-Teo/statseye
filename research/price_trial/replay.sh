#!/bin/sh
# Offline validation only. Never start the writer or insert historical decisions.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in export check
do
    python -m "research.price_trial.$step"
    cmp ".data/price_trial/$step.json" "research/price_trial/$step.json"
done
python -m research.price_trial.pilot
