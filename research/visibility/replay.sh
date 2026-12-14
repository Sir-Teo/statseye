#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for task in archive export check; do
    python -m "research.visibility.$task"
    cmp ".data/visibility/$task.json" "research/visibility/$task.json"
done
