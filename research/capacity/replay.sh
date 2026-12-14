#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python -m research.capacity.archive > "$tmp/archive.json"
python -m research.capacity.grade --slots 5 > "$tmp/five.json"
python -m research.capacity.transfer --slots 11 > "$tmp/diagnostic.json"
python -m research.capacity.grade --slots 22 > "$tmp/marked22.json"
python -m research.capacity.transfer --slots 22 > "$tmp/transfer22.json"
for f in archive five diagnostic marked22 transfer22; do
    cmp "$tmp/$f.json" "research/capacity/$f.json"
done
