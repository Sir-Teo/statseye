#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in archive replay driver tennis earlier; do
    python -m "research.fixtures.$step"
    cmp ".data/fixtures/$step.json" "research/fixtures/$step.json"
    echo "matched $step"
done
