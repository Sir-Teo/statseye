#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in data fit games players market isolation team export check; do
    python -m "research.possessions.$step"
    case "$step" in
        data) files="design" ;;
        fit) files="ratings" ;;
        games) files="games winners" ;;
        *) files="$step" ;;
    esac
    for report in $files; do
        cmp ".data/possessions/$report.json" "research/possessions/$report.json"
    done
done
