#!/bin/sh
# From the repository root with the research environment and pinned inputs.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in replay:report controls overtime pairs players quoted logic export
do
    python -m "research.joint.${step%:*}"
    cmp ".data/joint/${step#*:}.json" "research/joint/${step#*:}.json"
done
