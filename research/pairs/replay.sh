#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
check_report() {
    cmp ".data/pairs/$1.json" "research/pairs/$1.json"
}
python -m research.pairs.grade
check_report grade
python -m research.pairs.tilt
check_report tilt-source
python -m research.pairs.extra
check_report extra
python -m research.pairs.tilt extra
check_report tilt-extra
python -m research.pairs.market
check_report market
