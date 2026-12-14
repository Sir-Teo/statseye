#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
verify() {
    cmp ".data/intermission/$1" "research/intermission/$1"
    echo "Verified $1"
}
for step in archive clockcheck plays model sports market execution increment opportunity football explorer
do
    python -m "research.intermission.$step"
    case "$step" in
        archive) verify sources.json; verify cuts.json; verify archive.json ;;
        explorer) verify explorer.html ;;
        *) verify "$step.json" ;;
    esac
done
