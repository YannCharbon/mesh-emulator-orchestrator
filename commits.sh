#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
#
# The commits a build is made from (git describe), for the records of the runs
# made with it (sim_utils/runinfo.py): one line for this repository, one for
# the Nanostack checkout; "unknown" for a directory that is not a git checkout
# (one inside another repository is not one either: that repository's commit
# would say nothing about it). The build runs it, so the file names what was
# built even when a checkout moves on later.
#
# usage: commits.sh <this repository> <Nanostack checkout> <file>
describe() {
    if prefix=$(git -C "$1" rev-parse --show-prefix 2>/dev/null) && [ -z "$prefix" ]; then
        git -C "$1" describe --always --dirty 2>/dev/null || echo unknown
    else
        echo unknown
    fi
}
unset GIT_DIR GIT_WORK_TREE
{ echo "emulator $(describe "$1")"; echo "stack $(describe "$2")"; } > "$3.tmp"
if cmp -s "$3" "$3.tmp"; then rm -f "$3.tmp"; else mv -f "$3.tmp" "$3"; fi
