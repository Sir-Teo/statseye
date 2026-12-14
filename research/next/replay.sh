#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export STATSEYE_OFFLINE=1
python -m research.next.history
python -m research.next.experiment
for name in model experiment historical
do
    cmp "research/next/$name.json" ".data/next/$name.json"
done
