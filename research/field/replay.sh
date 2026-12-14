#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
verify() {
    cmp ".data/field/$1.json" "research/field/$1.json"
    echo "Verified $1"
}
for step in data states prices model delayed grade market campus college transport resources budget
do
    if [ "$step" = delayed ]; then
        python -m research.field.model 60
    else
        python -m "research.field.$step"
    fi
    verify "$step"
done
verify frozen
python -m research.field.scenario
verify scenario
cmp .data/field/scenario.html research/field/scenario.html
echo "Verified offline football scenarios"
