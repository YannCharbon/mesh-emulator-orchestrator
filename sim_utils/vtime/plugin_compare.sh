#!/bin/bash
# Baselines of the scenario driver (sim_utils/scenario.py), to show that a
# change of its structure (stacks moved into plugins) changes none of its
# answers: the catalog, the schema, the building blocks, --check and --dry of
# scenario files, and the scenario_result.json / scenario_plan.json of seeded
# virtual-time runs driven by a scenario.
#
# usage: plugin_compare.sh save    <bindir> <baseline dir>
#        plugin_compare.sh compare <bindir> <baseline dir>
#   bindir        a virtual-time build (wssimserver, wsbrd-inproc, wsnode-inproc)
#   baseline dir  holds the inputs (below) and, after "save", expected/
#
# Inputs, kept in the baseline directory (not in this repository):
#   inputs/scenarios/*.json  scenario files for --check and --dry. "save"
#                            first copies there the sim_utils/scenarios/*.json
#                            it does not hold yet, so
#                            the baseline keeps the examples even when they
#                            move out of this repository later
#   inputs/live/<name>/      one seeded run each: scenario.json, env.sh (the
#                            run.sh environment, sourced with $WORK = this
#                            repository, $BIN, $BASE = the baseline dir and
#                            $IN = this input dir; RUN_S = run.sh's seconds,
#                            "auto" by default), optional topo (also given to
#                            --check --topology)
#   bin/                     programs the env.sh files name, copied there so
#                            that a later rebuild does not change the baseline
#
# "save" writes expected/; "compare" writes the same into a scratch directory
# and diffs it with expected/ after normalisation (normalise() below: JSON
# keys sorted, the paths of the run replaced by names, the wall-clock fields
# removed). Prints "identical" and exits 0, or the differences and exits 1.
#
# Environment: everything the driver reads (e.g. WSSIM_STACKS) is passed on;
# OUT=<dir> the scratch directory of "compare" (default: <baseline dir>/compare,
# removed when identical); KEEP=1 keeps it and the run directories; JOBS=<n>
# runs at a time (default 4); EXPECTED=<name> the folder of the baseline
# directory that "save" writes and "compare" diffs with (default: expected).
# "save" refuses a folder that exists: a new baseline goes to a new name.
set -u
[ $# = 3 ] && { [ "$1" = save ] || [ "$1" = compare ]; } || {
    echo "usage: plugin_compare.sh save|compare <bindir> <baseline dir>" >&2; exit 2; }
MODE=$1
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=$(cd "$HERE/../.." && pwd)
BIN=$(realpath "$2"); BASE=$(realpath "$3")
SC="$WORK/sim_utils/scenario.py"
JOBS=${JOBS:-4}
EXP=${EXPECTED:-expected}
for p in wssimserver wsbrd-inproc wsnode-inproc; do
    [ -x "$BIN/$p" ] || { echo "plugin_compare.sh: no $BIN/$p" >&2; exit 2; }
done
mkdir -p "$BASE/inputs/scenarios" "$BASE/inputs/live"
if [ "$MODE" = save ]; then
    for f in "$WORK"/sim_utils/scenarios/*.json; do      # never replaces a saved input
        [ -e "$BASE/inputs/scenarios/$(basename "$f")" ] || cp "$f" "$BASE/inputs/scenarios/"
    done
    OUTD="$BASE/$EXP"
    [ -e "$OUTD" ] && { echo "plugin_compare.sh: $OUTD exists (save to a new EXPECTED name)" >&2; exit 2; }
else
    OUTD=${OUT:-$BASE/compare}; rm -rf "$OUTD" "$OUTD.diff"
    [ -d "$BASE/$EXP" ] || { echo "plugin_compare.sh: no $BASE/$EXP (run save first)" >&2; exit 2; }
fi
mkdir -p "$OUTD"; OUTD=$(realpath "$OUTD")
T0=$SECONDS

# Examples of this tree that the baseline does not hold: shown, not compared
for f in "$WORK"/sim_utils/scenarios/*.json; do
    [ -e "$BASE/inputs/scenarios/$(basename "$f")" ] || echo "note: $(basename "$f") is not in the baseline inputs"
done

# --- Static answers: catalog, schema, blocks, --check, --dry ---------------
# Each file is the program's standard output; its exit status goes to
# status.txt, which is compared too.
st() { local name=$1; shift; python3 "$SC" "$@" > "$OUTD/static/$name" 2> "$OUTD/static/$name.err"
       echo "$name $?" >> "$OUTD/static/status.txt"; }
mkdir -p "$OUTD/static"; : > "$OUTD/static/status.txt"
st catalog.json --catalog
st schema.json --schema
st blocks.json --blocks
for s in $(python3 -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1]))["stacks"]))' "$OUTD/static/catalog.json" 2>/dev/null); do
    st "catalog_$s.json" --catalog --stack "$s"
done
for f in "$BASE"/inputs/scenarios/*.json; do
    n=$(basename "$f" .json)
    st "check_$n.json" --check "$f"
    st "dry_$n.json" --dry "$f"
done
for d in "$BASE"/inputs/live/*/; do
    n=$(basename "$d")
    if [ -f "$d/topo" ]; then st "check_live_$n.json" --check "$d/scenario.json" --topology "$d/topo"
    else st "check_live_$n.json" --check "$d/scenario.json"; fi
    st "dry_live_$n.json" --dry "$d/scenario.json"
done

# --- Seeded runs driven by a scenario ---------------------------------------
live() {
    local IN=${1%/} n; n=$(basename "$1")
    local o="$OUTD/live/$n"; mkdir -p "$o"
    (
        cd "$o" || exit 2
        RUN_S=auto
        set -a; . "$IN/env.sh"; set +a
        export SCENARIO="$IN/scenario.json"
        "$HERE/run.sh" "$BIN" "$WORK" "$o/run" "$RUN_S" > "$o/run.out" 2>&1
        echo "run.sh $?" > "$o/status.txt"
    )
    for f in scenario_result.json scenario_plan.json; do
        if [ -f "$o/run/$f" ]; then cp "$o/run/$f" "$o/$f"; else echo "missing $f" >> "$o/status.txt"; fi
    done
    # The run directory is large and not compared: kept only with KEEP=1
    [ "${KEEP:-0}" = 1 ] || rm -rf "$o/run"
}
for d in "$BASE"/inputs/live/*/; do
    [ -d "$d" ] || continue
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n; done
    live "$d" &
done
wait

# --- Normalisation ----------------------------------------------------------
# Every .json output is rewritten with sorted keys and two filters:
# 1. Paths: the absolute paths of the run's directories (this repository, the
#    build, the baseline and the output directory) are replaced by <WORK>,
#    <BIN>, <BASE> and <OUT>, because a comparison runs from another worktree
#    and another scratch directory than the baseline; what follows the prefix
#    (the file names) is still compared.
# 2. Wall-clock fields, removed wherever they appear: they depend on the
#    machine and the moment, not on the seed and the scenario.
#      start_wall   scenario.py: time.time() when the driver starts
#    Nothing else is filtered: every other field depends only on the seed,
#    the scenario and the programs (docs/SCENARIOS.md: a run is reproducible
#    from its seed and its scenario file).
normalise() {
    python3 - "$1" "$WORK" "$BIN" "$BASE" "$OUTD" <<'EOF'
import json, os, sys
root, work, bindir, base, out = sys.argv[1:]
WALL = {'start_wall'}
subs = sorted([(out, '<OUT>'), (base, '<BASE>'), (bindir, '<BIN>'), (work, '<WORK>')], key=lambda x: -len(x[0]))
def s(x):
    for a, b in subs:
        x = x.replace(a, b)
    return x
def walk(v):
    if isinstance(v, dict):
        return {s(k): walk(x) for k, x in v.items() if k not in WALL}
    if isinstance(v, list):
        return [walk(x) for x in v]
    return s(v) if isinstance(v, str) else v
for dp, _, fs in os.walk(root):
    for f in fs:
        p = os.path.join(dp, f)
        if f.endswith('.json'):
            try:
                d = json.load(open(p))
            except ValueError:
                continue                      # not JSON (e.g. an error): compared as text
            with open(p, 'w') as fo:
                json.dump(walk(d), fo, indent=1, sort_keys=True)
                fo.write('\n')
        elif f.endswith('.err') or f == 'status.txt':
            t = open(p).read()
            open(p, 'w').write(s(t))
EOF
}
normalise "$OUTD"
# run.out (the run's console) holds wall times: not compared, kept for reading; a README.txt in the
# baseline folder is a note about it, not an answer
COMPARED=(--exclude=run.out --exclude=run --exclude=README.txt)

if [ "$MODE" = save ]; then
    echo "plugin_compare.sh: baseline saved in $OUTD ($((SECONDS - T0)) s)"
    cat "$OUTD/static/status.txt" "$OUTD"/live/*/status.txt | awk '$NF != 0 {print "note: " $0}'
    exit 0
fi
if diff -r -u "${COMPARED[@]}" "$BASE/$EXP" "$OUTD" > "$OUTD.diff"; then
    echo "plugin_compare.sh: identical ($((SECONDS - T0)) s)"
    rm -f "$OUTD.diff"; [ -n "${OUT:-}" ] || [ "${KEEP:-0}" = 1 ] || rm -rf "$OUTD"
    exit 0
fi
cat "$OUTD.diff"
echo "plugin_compare.sh: DIFFERENT ($((SECONDS - T0)) s; outputs in $OUTD, diff in $OUTD.diff)"
exit 1
