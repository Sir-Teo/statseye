#!/usr/bin/env bash
# From the project root, using the research Python environment.
set -euo pipefail
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != "--download" ) ]]; then
    echo "Usage: bash research/arena/run.sh [--download]" >&2
    exit 2
fi
python -m research.arena.data "$@"
for tag in nba older nfl; do python -m research.arena.contest games "$tag"; done
for tag in nba older; do python -m research.arena.contest players "$tag"; done
for tag in nba older nfl; do python -m research.arena.followup "$tag"; done
python -m research.arena.verify
python -m research.late_news
