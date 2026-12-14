#!/bin/sh
# Run offline from the repository root in the research environment.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in replay:nba transfer:transfer market:market execution:stress attribution:attribution
do
    python -m "research.uncertainty.${step%:*}"
    cmp ".data/uncertainty/${step#*:}.json" "research/uncertainty/${step#*:}.json"
done
if test -e research/uncertainty/archive.json || test -e .data/uncertainty/archive.json
then
    python -m research.uncertainty.verify
    if test -e research/uncertainty/earlier.json
    then
        cmp .data/uncertainty/earlier.json research/uncertainty/earlier.json
        cmp .data/uncertainty/verified.json research/uncertainty/verified.json
    fi
fi
