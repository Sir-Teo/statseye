#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
python -m research.execution.depth_check
cmp .data/execution/depth.json research/execution/depth.json
python -m research.execution.attribution
cmp .data/execution/attribution.json research/execution/attribution.json
