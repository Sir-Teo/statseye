#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in fit score market snaps personal games units prices robust export
do
    python -m "research.memory.${step}"
    cmp ".data/memory/${step}.json" "research/memory/${step}.json"
    echo "Verified ${step}"
done
