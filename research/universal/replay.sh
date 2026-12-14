#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
steps=(bench adaptive tennis)
case "${1-}" in
    --props) steps+=(props tails lines) ;;
    "") ;;
    *) echo "usage: bash research/universal/replay.sh [--props]" >&2; exit 2 ;;
esac
for step in "${steps[@]}"; do
    python -m "research.universal.$step"
    cmp ".data/universal/$step.json" "research/universal/$step.json"
    echo "matched $step"
done
