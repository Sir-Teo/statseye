#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in replay market; do
    python -m "research.feedback.$step"
    cmp ".data/feedback/$step.json" "research/feedback/$step.json"
    echo "matched $step"
done
