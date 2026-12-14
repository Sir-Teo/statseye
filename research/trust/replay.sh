#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export STATSEYE_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
case "${1-}" in
    --soccer) steps=(football transfer margins export) ;;
    "") steps=(games data props width football transfer margins export) ;;
    *) echo "usage: bash research/trust/replay.sh [--soccer]" >&2; exit 2 ;;
esac
for step in "${steps[@]}"; do
    python -m "research.trust.$step"
    file=$step
    if [[ $step == football ]]; then file=fixtures; fi
    if [[ $step == export ]]; then cmp .data/trust/soccer.json research/trust/soccer.json; fi
    cmp ".data/trust/$file.json" "research/trust/$file.json"
    echo "matched $file"
done
