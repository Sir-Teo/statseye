#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in replay check dress
do
    python -m "research.courtside.${step}"
    cmp ".data/courtside/${step}.json" "research/courtside/${step}.json"
    echo "Verified ${step}"
done
