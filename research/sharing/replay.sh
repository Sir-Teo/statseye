#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
for step in walk archive evaluate sensitivity support settlement
do
    python -m "research.sharing.${step}"
    case "$step" in
        walk) output=freeze ;;
        *) output=$step ;;
    esac
    cmp ".data/sharing/${output}.json" "research/sharing/${output}.json"
    if [ "$step" = walk ]; then cmp .data/sharing/coefficients.json research/sharing/coefficients.json; fi
    echo "Verified ${output}"
done
