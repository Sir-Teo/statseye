#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
for report in transport seed check cadence stable; do
    python -m "research.receipt.$report"
    cmp ".data/receipt/$report.json" "research/receipt/$report.json"
done
