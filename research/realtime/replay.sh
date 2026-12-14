#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
verify() {
    cmp ".data/realtime/$1.json" "research/realtime/$1.json"
    echo "Verified $1"
}
python -m research.realtime.lag
verify lag
for season in current previous
do
    if [ "$season" = current ]; then
        prefix=""
        source=acquire
        set --
    else
        prefix=previous_
        source=previous
        set -- previous
    fi
    for kind in games bars
    do
        python -m "research.realtime.$source" "$kind"
        verify "$prefix$kind"
    done
    for step in archive model grade timing
    do
        python -m "research.realtime.$step" "$@"
        verify "$prefix$step"
    done
done
python -m research.realtime.stress
verify stress
python -m research.realtime.explorer
cmp .data/realtime/explorer.html research/realtime/explorer.html
echo "Verified explorer"
