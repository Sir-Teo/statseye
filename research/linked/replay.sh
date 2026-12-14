#!/bin/sh
# Run from the repository root with the research environment active.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in data:panel space corrections movement ladder history replication
do
    python -m "research.linked.${step%:*}"
    cmp ".data/linked/${step#*:}.json" "research/linked/${step#*:}.json"
done
