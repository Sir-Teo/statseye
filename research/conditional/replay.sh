#!/bin/sh
# Offline experiments on immutable inputs. No access to live ledgers.
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
for step in forecast score market execution movement transfer adaptive distribution sports aggregate payout
do
    python -m "research.conditional.${step}"
    cmp ".data/conditional/${step}.json" "research/conditional/${step}.json"
    echo "Verified ${step}"
done
