#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# The emulator's regression checks in one command: the FAN 1.0
# non-regression, the golden set of the server and of the central medium, the
# stored answers of wssimserver and of the report, the determinism check, the
# LFN suite, the scenario driver's tests and the radio interface's tests, each
# run by its own script exactly as when it is run alone (sim_utils/vtime/README.md, "Classification of the scripts"). This
# script runs them one after the other and summarises; it changes none of
# them.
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
# reference-runs/emu_golden_16d78a4 beside the work directory); without it the
# comparison is reported as not run.
# One line per check, "PASS", "FAIL" or "NOT RUN", then a summary; exit
# status 1 if any check failed or did not run.
set -u
[ $# = 3 ] || { echo "usage: check_all.sh <bindir> <workdir> <outdir>" >&2; exit 2; }
BIN=$(realpath "$1"); WORK=$(realpath "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT" && OUT=$(realpath "$OUT")
[ -z "$(ls -A "$OUT")" ] || { echo "check_all: $OUT is not empty" >&2; exit 1; }
REFERENCE=$(realpath -m "${REFERENCE:-$(dirname "$WORK")/reference-runs/dag_simple_d776ecb}")
GOLDEN=$(realpath -m "${GOLDEN:-$(dirname "$WORK")/reference-runs/emu_golden_16d78a4}")
V=$HERE/vtime
FAILED=0; NOTRUN=0; T0=$SECONDS

# check <name> <command...>: runs the command from the work directory
check() {
	local name=$1 t=$SECONDS; shift
	( cd "$WORK" && "$@" ) > "$OUT/$name.log" 2>&1
	local rc=$?
	if [ $rc = 0 ]; then echo "PASS $name ($((SECONDS - t)) s)"
	else echo "FAIL $name (exit status $rc, $OUT/$name.log)"; FAILED=$((FAILED + 1)); fi
}

if [ -d "$REFERENCE" ]; then
	check nonreg_dag_simple "$HERE/migration/nonreg_dag_simple.sh" "$BIN" "$WORK" "$REFERENCE" "$OUT/nonreg_dag_simple"
else
	echo "NOT RUN nonreg_dag_simple (no reference runs in $REFERENCE: set REFERENCE)"; NOTRUN=$((NOTRUN + 1))
fi
if [ -f "$GOLDEN/expected/SAVED" ]; then
	check server_compare env -u ONLY -u EXPECTED -u MASK_SOURCE_LINES OUT="$OUT/server_compare" "$V/server_compare.sh" compare "$BIN" "$GOLDEN"
else
	echo "NOT RUN server_compare (no baseline in $GOLDEN: set GOLDEN)"; NOTRUN=$((NOTRUN + 1))
fi
check golden_interface python3 "$V/test_golden.py" interface "$BIN/wssimserver"
check golden_report python3 "$V/test_golden.py" report "$BIN" "$WORK" "$OUT/golden_report"
check determinism env TUN=none "$V/determinism.sh" "$BIN" "$WORK" "$OUT/determinism" 300 1
check lfn_suite env KEEP=0 "$V/lfn_suite.sh" quick "$BIN" "$WORK" "$OUT/lfn_suite"
check test_report python3 "$V/test_report.py" "$OUT/test_report"
check test_stacks python3 "$V/test_stacks.py" "$OUT/test_stacks" "$BIN"
check test_scenario "$V/test_scenario.sh" "$BIN" "$WORK" "$OUT/test_scenario"
check test_retry_lockstep "$V/test_retry_lockstep.sh" "$BIN" "$WORK" "$OUT/test_retry_lockstep"
mkdir -p "$OUT/test_ref_client" "$OUT/test_conductor" "$OUT/test_power"
check test_ref_client python3 "$HERE/../radio_if/test_ref_client.py" "$BIN/wssimserver" --logdir "$OUT/test_ref_client"
check test_mixed "$HERE/../radio_if/test_mixed.sh" "$BIN" "$WORK" "$OUT/test_mixed"
check test_conductor python3 "$V/test_conductor.py" "$BIN/wssimserver" --sock "/tmp/check_all_$$.sock" --logdir "$OUT/test_conductor"
check test_power python3 "$V/test_power.py" "$BIN/wssimserver" "$OUT/test_power"

echo "check_all: $FAILED failed, $NOTRUN not run, $((SECONDS - T0)) s wall time"
[ $FAILED = 0 ] && [ $NOTRUN = 0 ]
