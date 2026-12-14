#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in data links players impact opening balance export
do
    python -m "research.replacements.${step}"
    cmp ".data/replacements/${step}.json" "research/replacements/${step}.json"
    echo "Verified ${step}"
done
