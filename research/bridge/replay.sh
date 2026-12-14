#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
compare_report() {
    cmp ".data/bridge/$1.json" "research/bridge/$1.json"
    echo "matched $1"
}
python -m research.bridge.meta
compare_report meta
for year in 2026 2027; do
    python -m research.bridge.archive "$year"
    compare_report "archive$year"
    python -m research.bridge.evaluate "$year"
    compare_report "results$year"
done
python -m research.bridge.collect
compare_report collection
python -m research.bridge.curve
compare_report curve
python -m research.bridge.freeze
compare_report frozen
python -m research.bridge.slate
compare_report extra
python -m research.bridge.later
compare_report later
for step in player_data transfer adapt; do
    python -m "research.bridge.$step"
    if [[ $step == player_data ]]; then compare_report players; else compare_report "$step"; fi
done
