#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
for step in replay balance payout check transport
do
    python -m "research.coherent.${step}"
    cmp ".data/coherent/${step}.json" "research/coherent/${step}.json"
    echo "Verified ${step}"
done
