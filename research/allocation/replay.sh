#!/bin/sh
# Run in the repository root with the pinned, local archives.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in data minutes counts games roles market transfer regulars nfl snap_models
do
    python -m "research.allocation.$step"
    cmp ".data/allocation/$step.json" "research/allocation/$step.json"
    echo "verified $step"
done
python -m research.allocation.scenario > .data/allocation/scenario.json
cmp .data/allocation/scenario.json research/allocation/scenario.json
echo "verified scenario"
