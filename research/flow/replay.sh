#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in archive depth score value convergence; do
    python -m "research.flow.$step"
    file="$step"
    if [[ "$step" == score ]]; then file=results; fi
    cmp ".data/flow/$file.json" "research/flow/$file.json"
done
python -m research.flow.holdout
cmp .data/flow/freeze.json research/flow/freeze.json
