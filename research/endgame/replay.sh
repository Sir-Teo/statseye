#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in data clock pregame sampler score context soccer explorer
do
    python -m "research.endgame.${step}"
    cmp ".data/endgame/${step}.json" "research/endgame/${step}.json"
    echo "Verified ${step}"
done
