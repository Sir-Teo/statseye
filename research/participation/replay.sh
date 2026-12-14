#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for pair in data/features fit/fit score/scores spillover/spillover counts/counts updates/updates; do
    python -m "research.participation.${pair%/*}"
    cmp ".data/participation/${pair#*/}.json" "research/participation/${pair#*/}.json"
done
