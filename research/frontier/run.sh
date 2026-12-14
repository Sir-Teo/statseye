#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
export STATSEYE_OFFLINE="${STATSEYE_OFFLINE:-1}"
for experiment in archive counts team gamebook grade robustness diagnostics verify
do
    python -m "research.frontier.$experiment"
done
