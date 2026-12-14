#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for step in forecast score market export check
do
    python -m "research.rotation.$step"
    case "$step" in
        forecast) report=fit ;;
        score) report=scores ;;
        check) continue ;;
        *) report="$step" ;;
    esac
    cmp "research/rotation/$report.json" ".data/rotation/$report.json"
done
