#!/bin/sh
# Run from the root with source caches and pinned upstream replays available.
set -eu
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 STATSEYE_OFFLINE=1
for step in hurdle source tape resting exit sequence calibration drift books availability choose overlap tight risk
do
    echo "Verifying $step"
    python -m "research.liquidity.$step"
    cmp ".data/liquidity/$step.json" "research/liquidity/$step.json"
done
python -m research.liquidity.transfer
cmp .data/liquidity/current.json research/liquidity/current.json
python -m research.liquidity.transfer --earlier
cmp .data/liquidity/prior.json research/liquidity/prior.json
python -m research.liquidity.warm
cmp .data/liquidity/warm.json research/liquidity/warm.json
