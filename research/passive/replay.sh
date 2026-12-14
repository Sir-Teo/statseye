#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in archive tape evaluate exit patience depth; do
    python -m "research.passive.$step"
    file="$step"
    if [[ "$step" == evaluate ]]; then file=evaluation; fi
    cmp ".data/passive/$file.json" "research/passive/$file.json"
done
