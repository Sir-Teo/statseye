#!/bin/sh
# Run from the repository root using the local observations and pinned caches.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in local archive transport limits transfer model:seed check
do
    python -m "research.retention.${step%:*}"
    cmp ".data/retention/${step#*:}.json" "research/retention/${step#*:}.json"
done
python -m research.retention.pilot
if test -f .data/retention/depth-results.json
then
    python -m research.retention.depth
fi
