#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in data engine score pairs market overtime transfer sports
do
    python -m "research.paths.${step}"
    cmp ".data/paths/${step}.json" "research/paths/${step}.json"
    echo "Verified ${step}"
done
