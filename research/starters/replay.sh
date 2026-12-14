#!/bin/sh
# Execute in the research environment at the project root with the local archives.
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
for pair in audit:receipt roles:roles counts:counts market:market project:export check:check outside:outside
do
    python -m "research.starters.${pair%:*}"
    cmp ".data/starters/${pair#*:}.json" "research/starters/${pair#*:}.json"
done
