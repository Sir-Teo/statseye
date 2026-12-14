#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
check_report() {
    cmp ".data/restart/$1.json" "research/restart/$1.json"
}
if [ "${1:-}" = "full" ]; then
    python -m research.restart.archive clocks primary rest
    check_report primary
    check_report rest
    python -m research.restart.state
    check_report state
    python -m research.restart.fit
    check_report fit
fi
python -m research.restart.sports
check_report sports
python -m research.restart.prices
for name in primary rest combined; do
    check_report "prices-$name"
done
python -m research.restart.anchors
check_report anchors
python -m research.restart.activity
check_report activity
