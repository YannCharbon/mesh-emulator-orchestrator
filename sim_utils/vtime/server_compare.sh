#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# Golden set of the server and of the central medium, to show that a change of
# structure (wssimserver, the node programs, run.sh, the scenario driver, the
# report) changes no output: 13 short seeded virtual-time runs, compared file
# by file, byte for byte. nonreg_dag_simple.sh does the same for the node logs
# of the legacy medium only.
#
# usage: server_compare.sh save    <bindir> <baseline dir>
#        server_compare.sh compare <bindir> <baseline dir>
#   bindir        a virtual-time build (wssimserver, wsbrd-inproc, wsnode-inproc)
#   baseline dir  after "save": expected/<case>/<file>.xz (every output file of
#                 each run, normalised as below, compressed) and expected/SAVED
#
# The runs (TUN=none, seed 1; the inputs are in this script but
# for the scenario; "dag": dag_simple,
# 15 nodes, with application load):
#   default     dag, the default (calibrated) preset, debug traces
#   basic       dag, --medium-preset=basic, debug traces, every frame logged
#   em4         dag, --medium-preset=em4
#   realistic   dag, --medium-preset=realistic
#   interferer  dag, three external interferers from a file, their log
#   positions   20 nodes on two storeys, links from positions and a floor plan
#               (walls, a slab, shadowing), RSSI errors, the link dump
#   drift       dag, --drift-random=20 and one node's own --drift
#   power       dag, the power ledger with its state log, a cell, one node
#               with another profile: power.json
#   events      dag, a node killed, one restarted, one powered up late, a cut,
#               a changed link, frames dropped by sequence number
#   lfn         a border router, an FFN router, an LFN under each, UDP both
#               ways, power.json
#   sniff       dag and three clients of the radio interface (ref_client.py)
#               that sniff or send long preambles: sniff.log
#   mixed       dag and three clients of the radio interface with a receive
#               window, sending frames, power.json
#   scenario    dag, a scenario (docs/SCENARIOS.md) that changes the load, adds
#               an interferer, degrades links, stops and restarts nodes:
#               scenario_result.json, report.json, power_snap.jsonl; the file
#               golden/scenario.json, also run by test_golden.py
#
# Each run is checked first (function checks() below: nodes joined, traffic
# delivered, LFNs operational, interferer active, sniffs that detected, ...),
# so that two runs that did nothing never count as identical: "save" then
# refuses the baseline, "compare" fails.
#
# Environment: OUT=<dir> the scratch directory of "compare" (default:
# <baseline dir>/compare, removed when identical); KEEP=1 keeps it and the run
# directories; JOBS=<n> runs at a time (default 12); ONLY=<regex> the cases whose
# name matches ("compare" only); EXPECTED=<name> the folder of the baseline
# directory (default: expected; "save" refuses one that exists);
# MASK_SOURCE_LINES=1 also masks the source line numbers in the programs'
# traces ("function():123:"), for a change that moves lines in a node
# program's source file: the result line then says so.
# Prints one line per case and "identical", exit status 0, or the first
# differences, exit status 1.
set -u
[ $# = 3 ] && { [ "$1" = save ] || [ "$1" = compare ]; } || {
    echo "usage: server_compare.sh save|compare <bindir> <baseline dir>" >&2; exit 2; }
MODE=$1
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=$(cd "$HERE/../.." && pwd)
BIN=$(realpath "$2"); mkdir -p "$3"; BASE=$(realpath "$3")
EXP=$BASE/${EXPECTED:-expected}
JOBS=${JOBS:-12}; ONLY=${ONLY:-}
for p in wssimserver wsbrd-inproc wsnode-inproc; do
    [ -x "$BIN/$p" ] || { echo "server_compare.sh: no $BIN/$p" >&2; exit 2; }
done
if [ "$MODE" = save ]; then
    [ ! -e "$EXP" ] || { echo "server_compare.sh: $EXP exists (save to a new EXPECTED name)" >&2; exit 2; }
    [ -z "$ONLY" ] || { echo "server_compare.sh: ONLY is for compare" >&2; exit 2; }
    OUTD=${BASE:?}/save.$$
else
    [ -f "$EXP/SAVED" ] || { echo "server_compare.sh: no complete baseline $EXP (run save first)" >&2; exit 2; }
    OUTD=${OUT:-${BASE:?}/compare}
    # Only a directory of an earlier compare is replaced
    [ ! -e "$OUTD" ] || [ -e "$OUTD/in/scenario.json" ] || [ -z "$(ls -A "$OUTD")" ] || {
        echo "server_compare.sh: $OUTD is not empty" >&2; exit 2; }
fi
rm -rf "${OUTD:?}"; mkdir -p "$OUTD/in" && OUTD=$(realpath "$OUTD") || exit 2
IN=$OUTD/in
T0=$SECONDS

# Nothing of the caller's environment changes a run
for v in $(compgen -v | grep -E '^(WSSIM_|LOAD|STATS|SIM_OPTS|POWER|TOPO|CONF|KILL|RESTART|CUT|LINK|DROP|SPREAD|NODE_|BR_|IF_|RUN_TAG_|SCENARIO|QUEUE_LIMIT|COMPACT|REPORT|DUMP|FRAMES|RSS|SOCK|TUN|WALL_TIMEOUT|KEEP_DBUS|SETARCH)'); do unset "$v"; done
export TUN=none WSSIM_SEED=1 SETARCH=1 PYTHONDONTWRITEBYTECODE=1

# --- Inputs -----------------------------------------------------------------
DAG_SIMPLE="0,1:-34.0 0,2:-36.0 0,3:-71.0 2,4:-21.0 2,5:-45.0 4,6:-2.0 0,7:-80.0 1,7:-39.0 4,7:-67.0 0,8:-16.0 3,8:-41.0 5,8:-80.0 7,8:-12.0 3,9:-56.0 4,9:-20.0 7,9:-33.0 8,9:-21.0 7,10:-29.0 8,11:-22.0 9,12:-30.0 9,13:-74.0 10,14:-59.0"
tr ' ' '\n' <<< "$DAG_SIMPLE 20,21:-60 20,22:-62 21,22:-64 20,8:-55 20,9:-58 21,8:-65 21,7:-60 22,9:-50 22,4:-70" > "$IN/clients.topo"
printf '0,1:-50\n1,2:-50\n0,3:-50\n' > "$IN/lfn.topo"
echo "0,19" > "$IN/positions.topo"
cat > "$IN/interferers.txt" <<'EOF'
# name, channels, level at the nodes, activity
name=wide,chan=0-34,level=-75,kind=noise,pattern=ge:30ms:300ms
name=hopper,chan=0/5/10/15/20/25/30,level=-60,at=9:-40,kind=fsk,pattern=periodic:50ms:5ms:7ms,hop=on
name=steady,chan=8,level=-85,kind=noise,pattern=const
EOF
cat > "$IN/building.fp" <<'EOF'
floorheight 3.2
material drywall-double 2.6 #d0c8b0
outline 0 0 0 40 0 40 20 0 20 brick-240
wall 0 10 0 10 20 concrete
wall 0 10 8 22 8 drywall-double
wall 0 22 8 22 9 wood
slab 0 reinforced-concrete
wall 1 20 0 20 20 drywall-double
EOF
# 10 nodes per storey, 8 m apart, node 0 in the middle of the ground floor
python3 -c '
for i in range(20):
    print(i, round(4 + 8 * ((i + 2) % 5) + 0.1 * i, 1), 5 + 10 * (i % 10 // 5), round(i // 10 * 3.2 + 2.6, 1), i // 10)' > "$IN/building.pos"
cp "$HERE/golden/scenario.json" "$IN/"

# --- The runs ---------------------------------------------------------------
PROFILE=$WORK/examples/power/efr32fg25-soc.ini
LOG=--medium-log=medium.log
dag_load() { export LOAD=up,down LOAD_START_S=240 LOAD_INTERVAL_S=10 LOAD_PAYLOAD=100; }
run_case() {     # run_case <case>: sets the environment of run.sh, D its duration
    local c=$1 D=360 udp="-o test_udp_echo=true"
    case $c in
    default)    dag_load; export SIM_OPTS="$LOG" ;;
    basic)      dag_load; export FRAMES=1 SIM_OPTS="--medium-preset=basic $LOG" ;;
    em4)        dag_load; export COMPACT=1 SIM_OPTS="--medium-preset=em4 $LOG" ;;
    realistic)  dag_load; export COMPACT=1 SIM_OPTS="--medium-preset=realistic $LOG" ;;
    interferer) dag_load; D=500; export COMPACT=1 LOAD_START_S=350
                export SIM_OPTS="--interferer-file=$IN/interferers.txt --interferer-log=interferer.log $LOG" ;;
    positions)  dag_load; export COMPACT=1 TOPO=$IN/positions.topo
                export SIM_OPTS="--positions=$IN/building.pos --prop-floorplan=$IN/building.fp --prop-shadow=3 --prop-shadow-dir=1 --rssi-offset=1 --rssi-noise=1 --prop-dump=links.txt $LOG" ;;
    drift)      dag_load; export COMPACT=1 SIM_OPTS="--drift-random=20 --drift=3:-15 $LOG" ;;
    power)      dag_load; export COMPACT=1 POWER=$PROFILE POWER_LOG=1 POWER_CELL=2000:3.0:0.9 SIM_OPTS="$LOG"
                export POWER_OPTS="--power-node=5:$WORK/examples/power/efr32fg25-soc-datasheet.ini" ;;
    events)     dag_load; export COMPACT=1 KILL="12:300" RESTART="6:280" POWER_UP="14:30" SIM_OPTS="$LOG"
                export CUT="8:11:290" LINK="0:7:100:-60" DROP="$(printf '0:8:%d:250:350 ' $(seq 0 40))" ;;
    lfn)        D=900; export CONF=lfn TOPO=$IN/lfn.topo POWER=$PROFILE SIM_OPTS="--drift-random=20 $LOG" NODE_OPTS="-o tx_power=10"
                export BR_OPTS="-o tx_power=10 $udp -o test_udp_dst=fd12:3456::302:304:506:2 -o test_udp_dst=fd12:3456::302:304:506:3 -o test_udp_period_s=37 -o test_udp_start_s=60"
                export NODE_OPTS_1="-o device_type=ffn -o enable_lfn=true" NODE_OPTS_3="$udp"
                export NODE_OPTS_2="$udp -o test_udp_dst=fd12:3456::1615:16ff:fe17:1819 -o test_udp_period_s=53 -o test_udp_start_s=70" ;;
    sniff)      dag_load; export COMPACT=1 TOPO=$IN/clients.topo IF_NODES="20 21 22" IF_CMD="python3 $WORK/radio_if/ref_client.py"
                local if2="--if-version 2 --chan 8 --rate 150000"
                export IF_OPTS_20="$if2 --sniff-period-ms 100 --sniff-us 1000 $(printf -- '--lp-tx %d ' $(seq 5250 5000 350250)) --lp-preamble-ms 110 --payload-len 100"
                export IF_OPTS_21="$if2 --sniff-period-ms 47 --sniff-us 20000 --sniff-phase-ms 37"
                export IF_OPTS_22="$if2 --sniff-period-ms 100 --sniff-us 1000 --sniff-phase-ms 63 --no-lock"
                export SIM_OPTS="--sniff-false=0.5/s --sniff-log=sniff.log $LOG" ;;
    mixed)      dag_load; export COMPACT=1 TOPO=$IN/clients.topo IF_NODES="20 21 22" IF_CMD="python3 $WORK/radio_if/ref_client.py" POWER=$PROFILE
                export IF_OPTS_20="--chan 8 --rate 150000 --period-ms 100 --window-ms 90 --tx 5 --payload-len 100 --mop-period-ms 30000"
                export IF_OPTS_21="--chan 8 --rate 150000 --period-ms 500 --window-ms 450 --tx 130 --tx 330 --payload-len 60"
                export IF_OPTS_22="--chan 8 --rate 150000 --period-ms 50 --window-ms 45 --tx 7 --payload-len 100 --no-cca"
                export SIM_OPTS="--drift=20-22:12 $LOG" ;;
    scenario)   D=auto; export COMPACT=1 SCENARIO=$IN/scenario.json POWER=$PROFILE SIM_OPTS="$LOG" ;;
    esac
    "$HERE/run.sh" "$BIN" "$WORK" "$OUTD/$c/run" "$D"
}
CASES=$(for c in default basic em4 realistic interferer positions drift power events lfn sniff mixed scenario; do
    [[ $c =~ $ONLY ]] && echo $c; done)
[ -n "$CASES" ] || { echo "server_compare.sh: no case matches ONLY=$ONLY" >&2; exit 2; }
for c in $CASES; do
    while [ "$(jobs -rp | wc -l)" -ge "$JOBS" ]; do wait -n; done
    ( mkdir -p "$OUTD/$c"; run_case $c > "$OUTD/$c/run.out" 2>&1; echo $? > "$OUTD/$c/status" ) &
done
wait
T1=$SECONDS

# --- Checks, normalisation, comparison ----------------------------------------
python3 - "$MODE" "$OUTD" "$EXP" "$WORK" "$BIN" $CASES <<'EOF'
import collections, concurrent.futures, json, lzma, multiprocessing, os, re, sys

mode, outd, exp, work, bindir = sys.argv[1:6]
cases = sys.argv[6:]
KEEP = os.environ.get('KEEP') == '1'
MASK_LINES = os.environ.get('MASK_SOURCE_LINES') == '1'


def text(c, name):
    try:
        with open(f'{outd}/{c}/run/{name}', errors='replace') as f:
            return f.read()
    except FileNotFoundError:
        return ''


# --- Did each run do what it is there for? ------------------------------------
def checks(c):
    """[(ok, what)]"""
    res = []

    def ck(ok, what):
        res.append((bool(ok), what))
    sim = text(c, 'simserver.log')
    run = f'{outd}/{c}/run'
    logs = [f for f in os.listdir(run) if re.fullmatch(r'node\d+\.log', f)] if os.path.isdir(run) else []
    with open(f'{outd}/{c}/status') as f:
        st = f.read().strip()
    ck(st == '0', f'run.sh status {st}')
    ended = 'virtual time: end (' + ('scenario' if c == 'scenario' else 'end time reached')
    ck(ended in sim, f'the end of the run: "{ended}"')
    # The network
    ready = sum('ARM_NWK_BOOTSTRAP_READY' in text(c, f) for f in logs)
    want = {'lfn': 1, 'positions': 17}.get(c, 13)
    ck(ready >= want, f'{ready} routers joined (at least {want})')
    if c not in ('lfn', 'scenario'):
        echoes = sum(text(c, f).count('LOAD1 echo ') for f in logs)
        ck(echoes >= 50, f'{echoes} load echoes at the routers (at least 50)')
    # The central medium: t_end_us src dst frame_id outcome rx_dbm sinr_min_db
    rows = [ln.split() for ln in text(c, 'medium.log').splitlines()]
    out = collections.Counter(r[4] for r in rows)
    ck(out['ok'] > 300, f'{out["ok"]} frames received in medium.log (more than 300)')
    if c != 'lfn':
        ck(out['interference'] > 0, f'{out["interference"]} frames lost to interference')
    preset = c if c in ('basic', 'em4', 'realistic') else 'calibrated'
    ck(f'medium: preset {preset}' in sim, f'preset {preset}')
    if c == 'interferer':
        by = collections.Counter(ln.split()[2] for ln in text(c, 'interferer.log').splitlines() if not ln.startswith('#'))
        ck(by['wide'] > 100 and by['hopper'] > 100, f'interferers active: {dict(by)}')
        ck('medium: interferer steady: on all the time' in sim, 'the constant interferer')
        ck(out['interference'] > 100, f'{out["interference"]} frames lost to interference (more than 100)')
    if c == 'positions':
        ck(len(text(c, 'links.txt').splitlines()) > 300, 'links from the positions')
        ck('floor plan' in sim, 'the floor plan was read')
    if c == 'drift':
        ck(re.search(r'node 3\b.*-15', sim), 'node 3 at -15 ppm')
    if c in ('power', 'lfn', 'mixed', 'scenario'):
        p = json.loads(text(c, 'power.json') or '{"nodes": []}')
        n = {'lfn': 4, 'mixed': 18}.get(c, 15)
        ck(len(p['nodes']) == n and all(x['avg_current_ma'] > 0 for x in p['nodes']),
           f'power.json: {len(p["nodes"])} nodes, each with a current ({n} nodes)')
    if c == 'power':
        ck(len(text(c, 'power_log.txt').splitlines()) > 10000, 'the state log')
    if c == 'events':
        for what in ('node 12 stopped at 300', 'node 6 started at 280', 'node 14 started at 30', 'link 0-7 at -60',
                     'not delivered to node 8'):
            ck(what in sim, what)
        ck('operation start' in text(c, 'node6.r1.log'), 'node 6 joined again')
        cut = [r for r in rows if r[1:3] == ['8', '11']]
        ck(cut and int(cut[-1][0]) <= 290.1e6, 'node 11 hears node 8 until the cut')
    if c == 'lfn':
        for i in (2, 3):
            t = text(c, f'node{i}.log')
            ck('LFN operational' in t, f'LFN {i} operational')
            ck(t.count('test-udp rx from') >= 10, f'LFN {i}: {t.count("test-udp rx from")} datagrams received (at least 10)')
    if c == 'sniff':
        # t_req node id chan t0 t1 outcome t frame_id src rssi_dbm sinr_db locked
        sn = [ln.split() for ln in text(c, 'sniff.log').splitlines() if not ln.startswith('#')]
        locked = collections.Counter(int(x[1]) for x in sn if x[12] == '1')
        ck(len(sn) > 10000 and locked[21] > 10, f'{len(sn)} sniffs, frames locked per client {dict(locked)}')
    if c in ('sniff', 'mixed'):
        rx = {i: text(c, f'if{i}.log').count(' rx_ok ') for i in (20, 21, 22)}
        ck(all(rx.values()) if c == 'mixed' else rx[21], f'frames received by the clients: {rx}')
        ck(any(int(r[1]) >= 20 and int(r[2]) < 20 for r in rows), "the clients' frames reach the Wi-SUN nodes")
    if c == 'scenario':
        r = json.loads(text(c, 'scenario_result.json') or '{"phases": [], "events": [], "status": "none"}')
        ev = ' | '.join(e['text'] for e in r['events'])
        ck(r['status'] == 'completed' and len(r['phases']) == 6, f'scenario {r["status"]}, {len(r["phases"])} phases')
        for what in ('interferer added', 'interferer j1 removed', 'degrade_links undone', 'partition undone'):
            ck(what in ev, what)
        ck('operation start' in text(c, 'node11.r1.log'), 'node 11 restarted and joined')
        rep = json.loads(text(c, 'report.json') or '{}')
        ck(rep.get('traffic') and rep['series']['windows'], 'report.json with traffic and its series')
    return res


# --- Normalisation ------------------------------------------------------------
# 1. Paths: the output directory, the build and this repository are replaced by
#    <OUT>, <BIN> and <WORK>: a comparison runs from another checkout. The
#    run's socket, a random name of run.sh's in /tmp, becomes <SOCK>.
# 2. What differs between two runs of the same programs, found by comparing
#    repeated runs without these masks, some of them on a loaded machine; every
#    other byte was the same:
#      simserver.log         "virtual time: wall ...": the run's wall time
#      simserver.log         the end of "propagation: N pairs ...; 0.00 s": the
#                            wall time of the computation of the links
#      simserver.log         the "node N connected" lines before the start: the
#                            programs connect in the order the system starts
#                            them; sorted, so a missing or changed line shows
#      run_info.txt          start_wall, end_wall: the time of day
#      scenario_result.json  start_wall: the time of day
#      report.json, .txt     wall_s and "... s wall": the run's wall time
#      run.json              start_wall, end_wall, recorded_wall: the time of day
#      run_summary.json      wall_s: the run's wall time
# 3. What names the version and not what it does:
#      run.json, run_summary.json   the commits of the build ("commit"): a
#                            comparison is made between two versions
PATHS = sorted([(outd, '<OUT>'), (bindir, '<BIN>'), (work, '<WORK>')], key=lambda x: -len(x[0]))
WALL = {'simserver.log': (rb'(?m)^(virtual time: wall |propagation: .* directions set by -g; ).*$', rb'\1<WALL>'),
        'run_info.txt': (rb'(?m)^((?:start|end)_wall=)[\d.]+$', rb'\1<WALL>'),
        'scenario_result.json': (rb'("start_wall": )[\d.]+', rb'\1<WALL>'),
        'run.json': (rb'("(?:start_wall|end_wall|recorded_wall|commit)": )(?:[\d.]+|"[^"]*")', rb'\1<WALL>'),
        'run_summary.json': (rb'("(?:wall_s|commit)": )(?:[\d.]+|"[^"]*")', rb'\1<WALL>'),
        'report.json': (rb'("wall_s": )[\d.]+', rb'\1<WALL>'),
        'report.txt': (rb'(?m)^(run .* s virtual, )[\d.]+( s wall)', rb'\1<WALL>\2')}


def sort_connections(b):
    lines = b.split(b'\n')
    start = next((i for i, x in enumerate(lines) if re.match(rb'virtual time: \d+ nodes, seed ', x)), 0)
    conn = [i for i in range(start) if re.match(rb'node \d+ connected', lines[i])]
    if conn:
        srt = sorted((lines[i] for i in conn), key=lambda x: (int(x.split()[1]), x))
        rest = [x for i, x in enumerate(lines) if i not in set(conn)]
        lines = rest[:conn[0]] + srt + rest[conn[0]:]
    return b'\n'.join(lines)


def normalise(name, b):
    for a, r in PATHS:
        b = b.replace(a.encode(), r.encode())
    b = re.sub(rb'/tmp/wssim-vt-\w{8}\b', rb'<SOCK>', b)
    if name in WALL:
        b = re.sub(*WALL[name], b)
    if name == 'simserver.log':
        b = sort_connections(b)
    if MASK_LINES:
        b = re.sub(rb'(\w+\(\)):\d+:', rb'\1:<LINE>:', b)
    return b


def outputs(c):
    root = f'{outd}/{c}/run'
    res = {}
    for dp, _, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            if not os.path.islink(p):
                rel = os.path.relpath(p, root)
                with open(p, 'rb') as fo:
                    res[rel] = normalise(rel, fo.read())
    return res


def put(path, b):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(b)


def one(c):
    """(case, failed checks, differences, files, bytes)"""
    res = checks(c)
    if KEEP:
        put(f'{outd}/{c}/checks.txt', ''.join(f'{"ok  " if ok else "FAIL"} {w}\n' for ok, w in res).encode())
    new, diffs = outputs(c), []
    if mode == 'save':
        for rel, b in new.items():
            put(f'{outd}/expected/{c}/{rel}.xz', lzma.compress(b))
    else:
        root = f'{exp}/{c}'
        old = {os.path.relpath(os.path.join(dp, f), root)[:-3] for dp, _, fn in os.walk(root) for f in fn}
        for rel in sorted(old | set(new)):
            if rel not in new or rel not in old:
                diffs.append(f'{rel}: ' + ('not in the baseline' if rel in new else 'missing'))
                continue
            with open(f'{root}/{rel}.xz', 'rb') as f:
                a, b = normalise(rel, lzma.decompress(f.read())), new[rel]
            if a != b:
                put(f'{outd}/diff/{c}/{rel}.expected', a)
                put(f'{outd}/diff/{c}/{rel}.got', b)
                la, lb = a.split(b'\n'), b.split(b'\n')
                k = next((i for i, (x, y) in enumerate(zip(la, lb)) if x != y), min(len(la), len(lb)))
                ea, eb = (x[k][:200].decode(errors='replace') if k < len(x) else '(end of file)' for x in (la, lb))
                diffs.append(f'{rel}: line {k + 1}\n      expected {ea}\n      got      {eb}')
    return c, [w for ok, w in res if not ok], diffs, len(new), sum(map(len, new.values()))


failed = 0
with concurrent.futures.ProcessPoolExecutor(mp_context=multiprocessing.get_context("fork")) as ex:
    for c, bad, diffs, n, size in ex.map(one, cases):
        verdict = 'BAD RUN' if bad else 'DIFFERENT' if diffs else 'saved' if mode == 'save' else 'identical'
        print(f'{c:<11} {verdict} ({n} files, {size / 1e6:.1f} MB)')
        for w in bad:
            print(f'    check failed: {w}')
        for d in diffs[:6]:
            print(f'    {d}')
        if len(diffs) > 6:
            print(f'    ... {len(diffs)} files differ')
        failed += bool(bad or diffs)
sys.exit(1 if failed else 0)
EOF
RC=$?
NOTE=; [ "${MASK_SOURCE_LINES:-0}" = 1 ] && NOTE=", source line numbers masked"
TIME="$((SECONDS - T0)) s, of which the runs $((T1 - T0)) s"
N=$(wc -w <<< "$CASES")
if [ "$MODE" = save ]; then
    [ $RC = 0 ] || { echo "server_compare.sh: NOT SAVED, a run did not do what it must ($TIME; outputs in $OUTD)"; exit 1; }
    { echo "saved $(date +%F), $N runs, by server_compare.sh of $(git -C "$WORK" describe --always --dirty 2>/dev/null)"
      echo "wssimserver sha256 $(sha256sum < "$BIN/wssimserver" | cut -d' ' -f1)"; } > "$OUTD/expected/SAVED"
    mv "$OUTD/expected" "$EXP" || exit 2
    [ "${KEEP:-0}" = 1 ] || rm -rf "${OUTD:?}"
    echo "server_compare.sh: baseline saved in $EXP ($(du -sh "$EXP" | cut -f1), $TIME)"
    exit 0
fi
if [ $RC = 0 ]; then
    [ "${KEEP:-0}" = 1 ] || rm -rf "${OUTD:?}"
    echo "server_compare.sh: identical, $N runs$NOTE ($TIME)"
    exit 0
fi
if [ "${KEEP:-0}" != 1 ]; then for c in $CASES; do rm -rf "${OUTD:?}/${c:?}/run"; done; fi
echo "server_compare.sh: DIFFERENT$NOTE ($TIME; the differing files in $OUTD/diff)"
exit 1
