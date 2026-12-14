#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
export STATSEYE_OFFLINE=1
for step in longrun props checks
do
    python -m "research.walkforward.$step"
    cmp "research/walkforward/$step.json" ".data/walkforward/$step.json"
done
