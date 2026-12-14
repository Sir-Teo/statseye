#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in panel model recent earlier costs retained freeze; do
    case "$step" in
        earlier|recent) python -m research.discovery.score "$step" ;;
        *) python -m "research.discovery.$step" ;;
    esac
    cmp ".data/discovery/$step.json" "research/discovery/$step.json"
    echo "Verified $step"
done
