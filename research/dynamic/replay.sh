#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in players games market stress later
do
    python -m "research.dynamic.$step"
    cmp "research/dynamic/$step.json" ".data/dynamic/$step.json"
done
