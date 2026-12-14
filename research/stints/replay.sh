#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for pair in source/sources history/history fit/fit audit/audit score/scores market/market export/export check/check; do
    python -m "research.stints.${pair%/*}"
    cmp ".data/stints/${pair#*/}.json" "research/stints/${pair#*/}.json"
done
