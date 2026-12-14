#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for task in risk forecasts evaluate market stress transfer pooled audit; do
    python -m "research.dispersion.$task"
    if [[ "$task" == evaluate ]]; then task=evaluation; fi
    cmp ".data/dispersion/$task.json" "research/dispersion/$task.json"
done
