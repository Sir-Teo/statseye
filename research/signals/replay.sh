#!/bin/sh
# Run at the repository root with the research environment and pinned inputs.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in archive payout panel replay execution expanded transfer timing duration cross challenge reference increment embargo
do
    echo "Verifying $step"
    python -m "research.signals.$step"
    cmp ".data/signals/$step.json" "research/signals/$step.json"
done
