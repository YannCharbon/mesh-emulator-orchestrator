#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# The emulator's regression checks in one command: the FAN 1.0
# non-regression, the golden set of the server and of the central medium, the
# stored answers of wssimserver and of the report, the determinism check, the
# LFN suite, the scenario driver's tests, the run records' tests and the radio
# interface's tests, each run by its own script exactly as when it is run alone
# (sim_utils/vtime/README.md, "Classification of the scripts"). This script
# runs them and summarises; it changes none of them.
#
# The checks run in four lanes at once, one check after the other in each: the
# LFN suite (12 of its runs at a time), the runs compared with stored ones (2
# at a time), the scenario driver's live test with the mixed run, and the
# short tests, those with time limits of the clock on the wall last. That is
# about 16 runs at a time and about 85 s on a 24-core PC.
#
# usage: check_all.sh <bindir> <workdir(holds examples/)> <outdir>
#   bindir   a virtual-time build (docs/VIRTUAL_TIME.md §2), the split
#            programs not needed
#   outdir   must be empty or absent; each check writes <outdir>/<check>/
#            and its console to <outdir>/<check>.log
# Environment: REFERENCE, the permanent reference runs of the non-regression
# (sim_utils/reference-runs.md; default: reference-runs/dag_simple_d776ecb
# beside the work directory). Without them the non-regression is reported as
# not run. GOLDEN, the baseline directory of server_compare.sh (default:
# reference-runs/emu_golden_a7100f2 beside the work directory); without it the
# comparison is reported as not run.
# One line per check, "PASS", "FAIL" or "NOT RUN", always in the same order
# (a check that ended is shown once those before it have), then a summary;
# exit status 1 if any check failed or did not run. INT or TERM stops the
# checks in progress.
set -u
[ $# = 3 ] || { echo "usage: check_all.sh <bindir> <workdir> <outdir>" >&2; exit 2; }
BIN=$(realpath "$1"); WORK=$(realpath "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT" && OUT=$(realpath "$OUT")
[ -z "$(ls -A "$OUT")" ] || { echo "check_all: $OUT is not empty" >&2; exit 1; }
REFERENCE=$(realpath -m "${REFERENCE:-$(dirname "$WORK")/reference-runs/dag_simple_d776ecb}")
GOLDEN=$(realpath -m "${GOLDEN:-$(dirname "$WORK")/reference-runs/emu_golden_a7100f2}")
V=$HERE/vtime
FAILED=0; NOTRUN=0; T0=$SECONDS
RES=$OUT/.results; mkdir "$RES"      # one file per check that has ended: its line

# check <name> <command...>: runs the command from the work directory
check() {
	local name=$1 t=$SECONDS rc; shift
	( cd "$WORK" && "$@" ) > "$OUT/$name.log" 2>&1
	rc=$?
	if [ $rc = 0 ]; then echo "PASS $name ($((SECONDS - t)) s)"
	else echo "FAIL $name (exit status $rc, $OUT/$name.log)"; fi > "$RES/$name.tmp"
	mv "$RES/$name.tmp" "$RES/$name"
}
not_run() {   # not_run <name> <why>
	echo "NOT RUN $1 ($2)" > "$RES/$1"
}

lane_lfn() {
	check lfn_suite env KEEP=0 JOBS=12 "$V/lfn_suite.sh" quick "$BIN" "$WORK" "$OUT/lfn_suite"
}
lane_stored() {
	if [ -f "$GOLDEN/expected/SAVED" ]; then
		check server_compare env -u ONLY -u EXPECTED -u MASK_SOURCE_LINES JOBS=2 OUT="$OUT/server_compare" "$V/server_compare.sh" compare "$BIN" "$GOLDEN"
	else
		not_run server_compare "no baseline in $GOLDEN: set GOLDEN"
	fi
	if [ -d "$REFERENCE" ]; then
		check nonreg_dag_simple env JOBS=2 "$HERE/migration/nonreg_dag_simple.sh" "$BIN" "$WORK" "$REFERENCE" "$OUT/nonreg_dag_simple"
	else
		not_run nonreg_dag_simple "no reference runs in $REFERENCE: set REFERENCE"
	fi
	check golden_report python3 "$V/test_golden.py" report "$BIN" "$WORK" "$OUT/golden_report"
	check determinism env TUN=none "$V/determinism.sh" "$BIN" "$WORK" "$OUT/determinism" 300 1
}
lane_scenario() {
	check test_scenario "$V/test_scenario.sh" "$BIN" "$WORK" "$OUT/test_scenario"
	check test_mixed "$HERE/../radio_if/test_mixed.sh" "$BIN" "$WORK" "$OUT/test_mixed"
}
lane_short() {
	check golden_interface python3 "$V/test_golden.py" interface "$BIN/wssimserver"
	check test_report python3 "$V/test_report.py" "$OUT/test_report"
	check test_stacks python3 "$V/test_stacks.py" "$OUT/test_stacks" "$BIN"
	check test_records python3 "$V/test_records.py" "$BIN" "$WORK" "$OUT/test_records"
	check test_report_schema python3 "$V/test_report_schema.py"
	check test_retry_lockstep "$V/test_retry_lockstep.sh" "$BIN" "$WORK" "$OUT/test_retry_lockstep"
	check test_power python3 "$V/test_power.py" "$BIN/wssimserver" "$OUT/test_power"
	check test_ref_client python3 "$HERE/../radio_if/test_ref_client.py" "$BIN/wssimserver" --logdir "$OUT/test_ref_client"
	check test_conductor python3 "$V/test_conductor.py" "$BIN/wssimserver" --sock "/tmp/check_all_$$.sock" --logdir "$OUT/test_conductor"
}
mkdir -p "$OUT/test_ref_client" "$OUT/test_conductor" "$OUT/test_power"

# Each lane has a process group of its own (set -m), so that a stop reaches
# every process of its checks and no other.
LANES=()
stop() {
	local g
	trap '' INT TERM
	for g in "${LANES[@]}"; do kill -TERM -- "-$g" 2>/dev/null; done
	echo "check_all: stopped" >&2
	exit 1
}
trap stop INT TERM
set -m
for l in lfn stored scenario short; do
	"lane_$l" & LANES+=($!)
done
set +m

for c in nonreg_dag_simple server_compare golden_interface golden_report determinism lfn_suite test_report test_report_schema test_stacks \
	test_scenario test_records test_retry_lockstep test_ref_client test_mixed test_conductor test_power; do
	while [ ! -e "$RES/$c" ]; do
		# No lane left, and no line: never taken for a pass
		[ -n "$(jobs -rp)" ] || [ -e "$RES/$c" ] || echo "FAIL $c (no result: its lane ended before it)" > "$RES/$c"
		sleep 0.2
	done
	r=$(< "$RES/$c"); echo "$r"
	case $r in
	PASS*) ;;
	"NOT RUN"*) NOTRUN=$((NOTRUN + 1)) ;;
	*) FAILED=$((FAILED + 1)) ;;
	esac
done
wait
rm -rf "${RES:?}"

echo "check_all: $FAILED failed, $NOTRUN not run, $((SECONDS - T0)) s wall time"
[ $FAILED = 0 ] && [ $NOTRUN = 0 ]
