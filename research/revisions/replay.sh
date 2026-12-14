#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for pair in clock/clock select/selection project/projection archive/archive evaluate/results coverage/sensitivity stress/stress_results; do
    python -m "research.revisions.${pair%/*}"
    cmp ".data/revisions/${pair#*/}.json" "research/revisions/${pair#*/}.json"
done
