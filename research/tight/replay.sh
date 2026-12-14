#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export STATSEYE_OFFLINE="${STATSEYE_OFFLINE:-1}"
for step in fetch features analysis movement overlap
do
    python -m "research.tight.$step"
done
for report in results movement overlap
do
    cmp "research/tight/$report.json" ".data/tight/$report.json"
done
