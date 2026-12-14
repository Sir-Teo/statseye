#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in run market fixed nfl extension
do
    python -m "research.ripple.${step}"
    if [ "$step" = run ]; then
        for delay in 0 48; do
            cmp ".data/ripple/replay${delay}.json" "research/ripple/replay${delay}.json"
        done
    else
        cmp ".data/ripple/${step}.json" "research/ripple/${step}.json"
    fi
    echo "Verified ${step}"
done
