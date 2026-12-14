#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
python -m research.impact.evaluate
for file in results market; do
    cmp ".data/impact/$file.json" "research/impact/$file.json"
done
python -m research.impact.movement
cmp .data/impact/movement.json research/impact/movement.json
python -m research.impact.latency
cmp .data/impact/latency.json research/impact/latency.json
