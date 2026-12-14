#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for pair in features/features fit/fit score/scores market/market controls/controls export/export check/check; do
    python -m "research.redistribution.${pair%/*}"
    cmp ".data/redistribution/${pair#*/}.json" "research/redistribution/${pair#*/}.json"
done
