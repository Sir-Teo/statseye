#!/bin/sh
# Offline only. Requires W338–352, W3 and the frozen W353/W383 source caches.
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
check_report() {
    cmp ".data/$1" "research/$1"
    echo "Verified $1"
}
case ${1:-all} in
  all|sports)
    python -m research.replication.sports fit
    check_report replication/model.json
    python -m research.replication.sports grade
    check_report replication/sports.json
    python -m research.replication.market development
    check_report replication/development.json
    # Keep the active slate's serving directory untouched.
    python - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from research.halftime import export, check
with TemporaryDirectory(dir=".data") as scratch:
    export.ROOT = check.ROOT = Path(scratch)
    export.run()
    check.check()
    for name in ("export.json", "check.json"):
        if (export.ROOT / name).read_bytes() != (export.HERE / name).read_bytes():
            raise ValueError(f"different halftime/{name}")
        print("Verified halftime/" + name)
PY
    for step in calendar study history predict counts scenario verify
    do
        python -m "research.workload.$step"
        case "$step" in
            history) check_report workload/timing.json ;;
            scenario) check_report workload/scenario.json; check_report workload/scenario.html ;;
            *) check_report "workload/$step.json" ;;
        esac
    done
    if [ "${1:-all}" = sports ]; then exit 0; fi
    ;;
  prices) ;;
  *) echo "Usage: $0 [sports|prices|all]" >&2; exit 2 ;;
esac
python -m research.replication.archive
check_report replication/sources.json
check_report replication/archive.json
python -m research.replication.market historical
check_report replication/historical.json
for panel in recent earlier
do
    python -m research.replication.attribution "$panel"
    check_report "replication/$panel-attribution.json"
    python -m research.workload.market "$panel"
    check_report "workload/$panel-market.json"
    python -m research.halftape.archive "$panel"
    python -m research.halftape.grade "$panel"
    for report in sources archive grade
    do
        check_report "halftape/$panel/$report.json"
    done
done
