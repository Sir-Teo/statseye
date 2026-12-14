#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in state replay market control isolation export check selection; do
    python -m "research.matchups.$step"
    report="$step"
    if [ "$step" = control ]; then report=league; fi
    cmp ".data/matchups/$report.json" "research/matchups/$report.json"
    echo "matched $step"
done
