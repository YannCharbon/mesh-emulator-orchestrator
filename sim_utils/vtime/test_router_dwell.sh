#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
#
# The hopping settings of a router (unicast_dwell_interval,
# broadcast_interval, broadcast_dwell_interval): a line of a border router
# and two FAN 1.0 routers, 0-1-2, each with settings of its own.
#
# Checks: each node announces its own unicast dwell interval (US-IE of the
# frames it sends); the routers announce the border router's broadcast
# interval and dwell (BS-IE), not their own settings, as the broadcast
# schedule is the PAN's; both routers' UDP requests, echoed by the border
# router, are all answered: neighbours with different dwell intervals follow
# each other. The announced values are read from frames.txt.
#
# usage: test_router_dwell.sh <bindir> <workdir(holds examples/)> <outdir>
# Environment: KEEP=1 keeps the run directory. A few seconds, no TUN device.
set -u
[ $# = 3 ] || { echo "usage: test_router_dwell.sh <bindir> <workdir> <outdir>" >&2; exit 2; }
BIN=$(realpath "$1"); WORK=$(realpath "$2"); OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/test_common.sh" || exit 1; test_outdir
printf '0,1:-55\n1,2:-55\n' > "$OUT/line3.topo"
UDP="-o test_udp_dst=fd12:3456::1615:16ff:fe17:1819 -o test_udp_period_s=5"
if ! TUN=none TOPO="$OUT/line3.topo" FRAMES=1 \
	BR_OPTS="-o test_udp_echo=true -o unicast_dwell_interval=200 -o broadcast_interval=2000 -o broadcast_dwell_interval=150" \
	NODE_OPTS_1="$UDP -o test_udp_start_s=400 -o unicast_dwell_interval=100" \
	NODE_OPTS_2="$UDP -o test_udp_start_s=402 -o broadcast_interval=3000 -o broadcast_dwell_interval=120" \
	"$HERE/run.sh" "$BIN" "$WORK" "$OUT/run" 700 > "$OUT/run.txt" 2>&1; then
	echo "FAIL the run ($OUT/run.txt)"; tail -5 "$OUT/run.txt"; exit 1
fi
python3 - "$OUT/run" <<'PY'
import collections, re, sys
run = sys.argv[1]


def nested(ie):
    """The Wi-SUN elements of a WP-IE's content ({id: content}), None if it is not one."""
    out, p = {}, 0
    while p < len(ie):
        if p + 2 > len(ie):
            return None
        h = ie[p] | ie[p + 1] << 8
        n, key = (h & 0x7ff, ("long", h >> 11 & 15)) if h & 0x8000 else (h & 0xff, ("short", h >> 8 & 0x7f))
        out[key] = ie[p + 2:p + 2 + n]
        p += 2 + n
    return out if p == len(ie) else None


uc, bc = collections.defaultdict(set), collections.defaultdict(set)
for ln in open(run + "/frames.txt"):
    if ln.startswith("#"):
        continue
    _, src, _, psdu = ln.split()
    f = bytes.fromhex(psdu)
    for p in range(len(f) - 2):         # payload IE of group 4 (WP-IE) with a US-IE, in the clear
        h = f[p] | f[p + 1] << 8
        if h >> 11 == 0x14 and p + 2 + (h & 0x7ff) <= len(f):
            e = nested(f[p + 2:p + 2 + (h & 0x7ff)])
            if e and ("long", 1) in e:
                uc[int(src)].add(e["long", 1][0])
                b = e.get(("long", 2))
                if b:
                    bc[int(src)].add((int.from_bytes(b[:4], "little"), b[6]))
                break
failed = 0


def ok(cond, what, detail):
    global failed
    print(f"{'ok  ' if cond else 'FAIL'} {what}: {detail}")
    failed += not cond


ok(dict(uc) == {0: {200}, 1: {100}, 2: {255}}, "unicast dwell announced, ms (0: 200, 1: 100, 2: the default 255)", dict(uc))
# Before a router has a parent, its broadcast interval is 0 (none)
seen = {n: {x for x in v if x[0]} for n, v in bc.items()}
ok(seen.get(0) == {(2000, 150)} and seen.get(1) == {(2000, 150)} and seen.get(2, {(2000, 150)}) <= {(2000, 150)},
   "broadcast interval and dwell announced, ms: the border router's", dict(bc))
for n in (1, 2):
    log = open(f"{run}/node{n}.log", errors="replace").read()
    asked = re.findall(r"test-udp tx to \S+: Q (\d+)", log)
    got = set(re.findall(r"test-udp rx from \S+: R (\d+)", log))
    lost = [q for q in asked[:-1] if q not in got]      # the last may be on its way
    ok(len(asked) >= 50 and not lost, f"router {n}: requests answered", f"{len(asked)} sent, not answered: {lost}")
sys.exit(1 if failed else 0)
PY
RC=$?
[ $RC != 0 ] || [ "${KEEP:-0}" = 1 ] || rm -rf "${OUT:?}/run"
exit $RC
