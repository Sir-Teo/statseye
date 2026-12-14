#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export STATSEYE_OFFLINE=1
for step in archive replay validate selection followup
do
    python -m "research.edge.$step"
done
for report in results validation selection followup
do
    cmp "research/edge/$report.json" ".data/edge/$report.json"
done
