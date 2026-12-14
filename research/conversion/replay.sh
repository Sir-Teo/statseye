#!/bin/sh
set -eu
export STATSEYE_OFFLINE=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
check_step() {
    report=$1
    shift
    python -m "research.conversion.$@"
    cmp ".data/conversion/$report.json" "research/conversion/$report.json"
    echo "Verified $report"
}
for step in data fit grade
do
    check_step "$step" "$step"
done
check_step tours tennis data
check_step tennis-fit tennis fit
check_step tennis tennis grade
check_step controls controls
check_step service service
check_step questions questions
check_step calibrate calibrate
