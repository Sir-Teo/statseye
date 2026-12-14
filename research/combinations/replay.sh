#!/bin/sh
# From the repository root with the research environment active.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in source:archive sample:selection extend:extended grade graph transfer later receipt
do
    python -m "research.combinations.${step%:*}"
    cmp ".data/combinations/${step#*:}.json" "research/combinations/${step#*:}.json"
done
