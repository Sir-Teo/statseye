#!/bin/sh
# Run from the repository root using the research environment and pinned caches.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for study in market transfer condition lines anchor
do
    python -m "research.margins.$study"
    cmp ".data/margins/$study.json" "research/margins/$study.json"
done
