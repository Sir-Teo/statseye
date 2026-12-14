#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
python -m research.prior.archive
python -m research.prior.select
cmp .data/prior/selection.json research/prior/selection.json
python -m research.prior.prepare
python -m research.prior.rotation
cmp .data/prior/rotation.json research/prior/rotation.json
python -m research.prior.candles
python -m research.prior.evaluate
cmp .data/prior/results.json research/prior/results.json
python -m research.prior.pooled
cmp .data/prior/pooled.json research/prior/pooled.json
