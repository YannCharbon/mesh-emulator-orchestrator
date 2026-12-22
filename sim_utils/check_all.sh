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
# The checks and their commands are listed in checks.json; run_checks.py runs
# them, about 16 runs at a time, the longest checks first and those with time
# limits of the clock on the wall one at a time: about 95 s on a 24-core PC.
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
# reference-runs/emu_golden_69b0adb beside the work directory); without it the
# comparison is reported as not run.
# One line per check, "PASS", "FAIL" or "NOT RUN", always in the same order
# (a check that ended is shown once those before it have), then a summary;
# exit status 1 if any check failed or did not run. INT or TERM stops the
# checks in progress.
set -u
[ $# = 3 ] || { echo "usage: check_all.sh <bindir> <workdir> <outdir>" >&2; exit 2; }
exec python3 "$(dirname "$0")/run_checks.py" "$@"
