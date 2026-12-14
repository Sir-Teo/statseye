#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in archive clocks forecast market attribute adaptive football totals hockey replication changes
do
    python -m "research.crossclock.${step}"
    cmp ".data/crossclock/${step}.json" "research/crossclock/${step}.json"
    echo "Verified ${step}"
done
