#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in data listing activity propagate transfer check dress
do
    python -m "research.availability.${step}"
    cmp ".data/availability/${step}.json" "research/availability/${step}.json"
    if [ "$step" = transfer ]; then cmp .data/availability/model.json research/availability/model.json; fi
    echo "Verified ${step}"
done
