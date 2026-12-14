#!/bin/sh
# Use cached public market data only, with no live ledger writes.
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
for step in archive pricing:sports parity payout execution movement response coverage balance
do
    python -m "research.lateprops.${step%:*}"
    cmp ".data/lateprops/${step#*:}.json" "research/lateprops/${step#*:}.json"
    echo "Verified ${step#*:}"
done
