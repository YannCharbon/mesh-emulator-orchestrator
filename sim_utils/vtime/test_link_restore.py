#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The control commands "link" and "unlink-change" (docs/SCENARIOS.md §8) with
fake nodes.

    python3 sim_utils/vtime/test_link_restore.py <bindir>/wssimserver <outdir>

Four nodes: every link of node 1 is changed to -95 dBm and restored. The links
are asymmetric, one has no level, and in a second run the nodes have positions
as well. Each node sends one frame, at another TX power than the model's, before
the change, during it and after the restoration: the received powers show the
two directions, and whether the level is the position model's. Exit status 0
when every test passes.
"""
import mmap
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_conductor as tc  # noqa: E402
from fake_node import Driver  # noqa: E402

BIN, OUT = os.path.realpath(sys.argv[1]), os.path.realpath(sys.argv[2])
SOCK = f"/tmp/link_restore_{os.getpid()}.sock"
MAX_NODES = 4096
PAIRS = [(0, 1), (1, 2), (1, 3)]
SEND_AT = {0: 1000, 1: 21000, 2: 41000, 3: 61000}      # one frame per node and part of 100 ms
check = tc.check


class Ctl:
    """The scenario driver's side, in a thread: the commands, the answers and
    the links as the server's map holds them ((sender, receiver) -> dBm)."""

    def __init__(self, path, steps):
        self.path, self.steps, self.answers, self.levels, self.error = path, steps, [], [], None
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s, s.makefile("r") as f:
                for _ in range(1000):
                    if os.path.exists(self.path):
                        break
                    time.sleep(0.01)
                s.connect(self.path)
                f.readline()
                for c in self.steps:
                    if c == "levels":
                        self.levels.append(links())
                        continue
                    s.sendall((c + "\n").encode())
                    self.answers.append((c, f.readline().strip()))
        except Exception as e:      # shown by the test
            self.error = e

    def of(self, word):
        return [a for c, a in self.answers if c.split()[0] == word]


def links():
    with open("/dev/shm/wssimnodesinfos." + SOCK.replace("/", "_"), "rb") as f, \
            mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ) as m:
        return {(tx, rx): struct.unpack_from("=f", m, (rx * MAX_NODES + tx) * 4)[0]
                for rx in range(4) for tx in range(4) if rx != tx}


def run(options, steps, end="0.5"):
    ctl = SOCK + ".ctl"
    srv = tc.Server(["--vtime=4", f"--vtime-end={end}", "--medium=central", f"--vtime-control={ctl}", *options])
    nodes = {n: tc.Radio(n, {t + part: [("tx", {"tx_dbm": 20})] for part in (0, 100000, 200000)})
             for n, t in SEND_AT.items()}
    c = Ctl(ctl, steps)
    d = Driver(SOCK, nodes)
    d.connect()
    d.run()
    status = srv.wait()
    c.thread.join(10)
    check(status == 0 and not c.error, f"exit status {status}, driver {c.error}: {srv.output()[-600:]}")
    heard = [{}, {}, {}]        # per part: {(sender, receiver): received power}
    for n in nodes:
        for t, kind, m in nodes[n].rx:
            if kind == "xx":
                heard[t // 100000][(m["src"], n)] = round(m["rx_dbm"], 3)
    return c, heard, srv.output()


DEGRADE = ["levels", "run_until 90000"] + [f"link {a} {b} -95" for a, b in PAIRS] + ["levels", "run_until 190000"]
RESTORE = [f"unlink-change {a} {b}" for a, b in PAIRS] + ["levels", "run_until 400000", "quit"]
TOPO = ["-g", "0,1:-50", "-g", "1,0:-62", "-g", "1,2:-55", "-g", "1,3", "-g", "0,3:-60"]


def link_lines(out):
    return [ln[ln.index("virtual time: link"):] for ln in out.splitlines() if "virtual time: link" in ln]


def verify(options, name, restored):
    c, heard, out = run(options, DEGRADE + RESTORE)
    before, during, after = c.levels
    check(c.of("unlink-change") == ["ok"] * 3, f"{name}: {c.answers}")
    changed = {(a, b) for a, b in PAIRS} | {(b, a) for a, b in PAIRS}
    check(all(during[k] == (-95 if k in changed else before[k]) for k in before), f"{name}: during {during}")
    check(after == before, f"{name}: {before} before, {after} after")
    check(heard[0] and heard[1] != heard[0] and heard[2] == heard[0], f"{name}: received {heard}")
    want = [f"virtual time: link {a}-{b} at -95.0 dBm from 0.090000 s" for a, b in PAIRS]
    # {}: the level of 1-2 in the server's map before the change
    want += [f"virtual time: link {x.format(before[(1, 2)])} from 0.190000 s" for x in restored]
    check(link_lines(out) == want, f"{name}: logged {link_lines(out)}, want {want}")
    return before, heard


def test_topology():
    """Asymmetric levels, and 1-3 without one (0 dBm, a perfect link)."""
    before, _ = verify(TOPO, "topology", ["0-1 restored: -62.0 dBm at 0, -50.0 dBm at 1", "1-2 at -55.0 dBm",
                                          "1-3 restored: no level at 1, no level at 3"])
    check([before[k] for k in ((0, 1), (1, 0), (1, 3), (3, 1))] == [-50, -62, 0, 0], f"levels {before}")


def positions():
    path = os.path.join(OUT, "four.pos")
    with open(path, "w") as f:
        f.write("0 0 0 0\n1 30 0 0\n2 60 0 0\n3 30000 0 0\n")
    return f"--positions={path}"


def test_positions():
    """The model's links follow the TX power again; 1-3, below the cutoff, is
    out of the graph again; 0-1 has -g values and stays without the model."""
    before, heard = verify([positions(), "--prop-model=logdist", "--prop-tx-dbm=14", "-g", "0,1:-50", "-g", "1,0:-62"],
                           "positions", ["0-1 restored: -62.0 dBm at 0, -50.0 dBm at 1", "1-2 at {:.1f} dBm",
                                         "1-3 restored: not heard at 1, not heard at 3"])
    want = {(1, 2): before[(1, 2)] + 6, (0, 1): -50, (1, 0): -62}       # sent at 20 dBm
    check(all(abs(heard[0].get(k, 0) - x) < 0.01 for k, x in want.items()), f"{heard[0]}, want {want}")
    check((1, 3) not in heard[0] and (1, 3) not in heard[2], f"1-3 heard: {heard}")


def test_first_state():
    """The state kept is the one before the first change, forgotten once
    restored; a scheduled --vtime-link is the network's own and stays."""
    c, _, out = run(TOPO + ["--vtime-link=1:2:0.15:-77"],
                  ["levels", "run_until 90000", "link 1 0 -80", "link 0 1 -90", "link 1 2 -95", "unlink-change 1 0", "levels",
                   "unlink-change 0 1", "link 0 1 -91", "unlink-change 0 1", "run_until 190000", "unlink-change 2 1",
                   "levels", "quit"])
    first, once, end = c.levels
    check([a.split()[0] for a in c.of("unlink-change")] == ["ok", "err", "ok", "ok"], f"{c.answers}")
    lines = [ln for ln in link_lines(out) if "restored" in ln or " 2-1 " in ln]
    check(lines == ["virtual time: link 1-0 restored: -50.0 dBm at 1, -62.0 dBm at 0 from 0.090000 s",
                    "virtual time: link 0-1 restored: -62.0 dBm at 0, -50.0 dBm at 1 from 0.090000 s",
                    "virtual time: link 2-1 at -77.0 dBm from 0.190000 s"], f"in the order of the command: {lines}")
    check((once[(0, 1)], once[(1, 0)]) == (-50, -62), f"0-1 after two changes: {once}")
    check(end == {**first, (1, 2): -77, (2, 1): -77}, f"{first} at first, {end} at the end")


def test_errors():
    """A pair never changed, a change refused, and bad arguments."""
    c, _, out = run(TOPO, ["levels", "run_until 90000", "unlink-change 0 1", "link 2 3 -95", "unlink-change 2 3",
                         "unlink-change 0", "unlink-change 0 x", "unlink-change 0 1 2", "levels", "quit"])
    check(all(a.startswith("err ") for a in c.of("unlink-change") + c.of("link")), f"{c.answers}")
    check(c.of("unlink-change")[0] == "err link 0-1 was not changed", f"{c.answers}")
    check(c.levels[0] == c.levels[1], f"{c.levels}")
    check(not link_lines(out), f"nothing logged: {link_lines(out)}")


def test_same_node():
    """A link of a node with itself is refused, with and without positions, at run time and at the start."""
    model = [positions(), "--prop-model=logdist", "--prop-tx-dbm=14"]
    for name, options in (("topology", TOPO), ("positions", model)):
        c, _, out = run(options, ["run_until 90000", "link 1 1 -50", "unlink-change 1 1", "quit"])
        check(c.of("link") == ["err no link 1-1"] and c.of("unlink-change") == ["err link 1-1 was not changed"],
              f"{name}: {c.answers}")
        check(not link_lines(out), f"{name}: {link_lines(out)}")
        srv = tc.Server(["--vtime=4", "--vtime-end=0.5", "--medium=central", "--vtime-link=1:1:0.1:-50", *options])
        nodes = {n: tc.Radio(n, {}) for n in range(4)}
        d = Driver(SOCK, nodes)
        d.connect()
        d.run()
        status = srv.wait()
        check(status == 1 and "no link 1-1 to change" in srv.output(), f"{name}: --vtime-link: {status}, {srv.output()[-300:]}")


class Args:
    bin, sock, logdir = BIN, SOCK, OUT


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    tc.ARGS = Args
    failed = 0
    for test in (test_topology, test_positions, test_first_state, test_errors, test_same_node):
        try:
            test()
            print(f"PASS {test.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL {test.__name__}: {type(e).__name__}: {e}")
    print(f"test_link_restore: {failed} failed")
    sys.exit(1 if failed else 0)
