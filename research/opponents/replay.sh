#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
check_report() {
    cmp ".data/opponents/$1.json" "research/opponents/$1.json"
}
python -m research.opponents.grade
check_report grade
python -m research.opponents.winner
check_report winner
python -m research.opponents.four
check_report four
if [ "${1:-}" = "history" ]; then
    python -m research.opponents.history
    check_report history
    for name in atp wta; do
        python -m research.opponents.replication "$name"
        check_report "$name"
    done
fi
python -m research.opponents.breaks
check_report breaks
python -m research.opponents.nba
check_report nba
