#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
for step in roles scores blend peers market gamebook aggregate control transfer locked stress
do
    python -m "research.teammates.${step}"
    cmp ".data/teammates/${step}.json" "research/teammates/${step}.json"
    echo "Verified ${step}"
done
