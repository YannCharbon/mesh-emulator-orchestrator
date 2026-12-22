#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The files that wssimserver makes: its sockets and its shared memory.

    python3 sim_utils/vtime/test_server_files.py <bindir>/wssimserver

- A socket path (the nodes' and that of --vtime-control) appears only when the
  server accepts connections, so that a program may connect as soon as the path
  exists. strace holds the server for 300 ms before each listen(); without
  strace these checks are reported as skipped.
- The two tables in /dev/shm go when the server exits, an error found after
  their creation included, but never those of another server that runs.

Every path is in a temporary directory of the test's own. Exit status 0 when
every check passes.
"""
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fake_node import Behaviour, Driver, shm_path  # noqa: E402

BIN = os.path.realpath(sys.argv[1])
TMP = tempfile.mkdtemp(prefix="srvf_", dir="/tmp")      # short: a socket path has at most 107 bytes
failures = 0


def ok(cond, what, detail=""):
    global failures
    print(f"{'ok  ' if cond else 'FAIL'} {what}{'' if cond else ': ' + str(detail)}")
    failures += not cond


servers = []


def start(sock, *args, delayed=False, **kw):
    cmd = [BIN, *args, sock]
    if delayed:
        cmd = ["strace", "-f", "-qq", "-o", "/dev/null", "-e", "trace=listen", "-e", "inject=listen:delay_enter=300000"] + cmd
    servers.append(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw))
    return servers[-1]


def wait_path(path, p, timeout=20):
    """Until the path exists, looking as often as possible."""
    end = time.monotonic() + timeout
    while not os.path.exists(path):
        if p.poll() is not None or time.monotonic() > end:
            return False
    return True


def stop(p):
    """SIGTERM to the server (a child of strace, if any): its output."""
    if p.stdout.closed:
        return ""
    if p.poll() is None:
        kids = open(f"/proc/{p.pid}/task/{p.pid}/children").read().split() if p.args[0] == "strace" else []
        for pid in kids or [p.pid]:
            os.kill(int(pid), 15)
    try:
        return p.communicate(timeout=20)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        return p.communicate()[0] + "\n(did not stop on SIGTERM)"


def connect(path, kind):
    try:
        with socket.socket(socket.AF_UNIX, kind) as s:
            s.connect(path)
        return None
    except OSError as e:
        return e


def strace_works():
    if not shutil.which("strace"):
        return "strace is not installed"
    r = subprocess.run(["strace", "-f", "-qq", "-o", "/dev/null", "-e", "trace=listen", "-e",
                        "inject=listen:delay_enter=1", "true"], capture_output=True, text=True)
    return None if r.returncode == 0 else f"strace cannot delay a call here: {r.stderr.strip()[:200]}"


def test_accepting():
    why = strace_works()
    if why:
        print(f"SKIP a socket path accepts connections as soon as it exists: {why}")
        return
    sock = f"{TMP}/a.sock"
    p = start(sock, delayed=True)
    seen = wait_path(sock, p)
    e = connect(sock, socket.SOCK_SEQPACKET)
    ok(seen and e is None, "the nodes' socket accepts connections as soon as its path exists", e)
    out = stop(p)
    ok(p.returncode == 0 and os.listdir(TMP) == [], "stopped by SIGTERM, it leaves no socket",
       (p.returncode, os.listdir(TMP), out[-300:]))
    ctl = f"{TMP}/a.ctl"
    p = start(sock, "--vtime=1", f"--vtime-control={ctl}", delayed=True)
    seen = wait_path(ctl, p)
    e = connect(ctl, socket.SOCK_STREAM)
    ok(seen and e is None, "the driver's socket accepts connections as soon as its path exists", e)
    stop(p)
    ok(os.listdir(TMP) == [], "both sockets are removed at the exit", os.listdir(TMP))


def test_paths():
    """What the paths were before stays: a file in the way is replaced, the
    mode follows the umask, the longest path works, an error names the path."""
    sock, ctl = f"{TMP}/b.sock", f"{TMP}/b.ctl"
    for path in (sock, ctl):
        for f in (path, path + "~"):      # "~": of a server killed while it started
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.bind(f)
    p = start(sock, "--vtime=1", f"--vtime-control={ctl}", umask=0o027)
    e, end = True, time.monotonic() + 10
    while e and time.monotonic() < end:     # the old files are there until the server replaces them
        e = connect(ctl, socket.SOCK_STREAM)
    ok(e is None and connect(sock, socket.SOCK_SEQPACKET) is None, "sockets left by an earlier server are replaced", e)
    ok(sorted(os.listdir(TMP)) == ["b.ctl", "b.sock"], "no other file beside them", os.listdir(TMP))
    modes = [oct(stat.S_IMODE(os.stat(f).st_mode)) for f in (sock, ctl)]
    ok(modes == ["0o750"] * 2, "their mode follows the umask", modes)
    stop(p)
    for f in os.listdir(TMP):
        os.unlink(f"{TMP}/{f}")
    for n in (106, 107):
        path = TMP + "/" + "x" * (n - len(TMP) - 1)
        p = start(path)
        # Direct bind at 107 bytes: connections may be refused at first
        e, end = True, time.monotonic() + 10
        while wait_path(path, p) and e and time.monotonic() < end:
            e = connect(path, socket.SOCK_SEQPACKET)
        ok(e is None and os.listdir(TMP) == [os.path.basename(path)], f"a path of {n} bytes works", (e, os.listdir(TMP)))
        stop(p)
    os.mkdir(f"{TMP}/dir")
    for path in (f"{TMP}/none/s.sock", f"{TMP}/dir"):
        p = start(path)
        out = p.communicate(timeout=20)[0]
        ok(p.returncode == 1 and f"bind: {path}: " in out and "~" not in out, f"bind error on {path[len(TMP):]}", out)
        p = start(f"{TMP}/c.sock", "--vtime=1", f"--vtime-control={path}")
        out = p.communicate(timeout=20)[0]
        ok(p.returncode == 1 and f"--vtime-control: bind {path}: " in out and "~" not in out,
           "the same for --vtime-control", out)
    os.rmdir(f"{TMP}/dir")
    ok([f for f in os.listdir(TMP) if f != "c.sock"] == [], "a refused path leaves nothing", os.listdir(TMP))


def tables(sock):
    cca = shm_path(sock)
    return [f for f in (cca, cca.replace("wssimcca", "wssimnodesinfos")) if os.path.exists(f)]


def test_shared_memory():
    sock = f"{TMP}/d.sock"
    bad = f"{TMP}/bad.ini"
    with open(bad, "w") as f:
        f.write("[radio]\nno_such_key = 1\n")
    p = start(sock)
    ok(wait_path(sock, p) and len(tables(sock)) == 2, "a running server has its two tables", tables(sock))
    inodes = [os.stat(f).st_ino for f in tables(sock)]
    second = start(sock)
    out = second.communicate(timeout=20)[0]
    ok(second.returncode == 1 and "another server uses this socket path" in out, "a second server is refused", out)
    ok([os.stat(f).st_ino for f in tables(sock)] == inodes and connect(sock, socket.SOCK_SEQPACKET) is None,
       "the refused server leaves the first one's tables and socket", tables(sock))
    stop(p)
    ok(p.returncode == 0 and not tables(sock), "SIGTERM: none left", tables(sock))
    for what, args, path in (
            ("a socket path that cannot be bound", [], f"{TMP}/none/s.sock"),
            ("no socket for the driver", ["--vtime=1", f"--vtime-control={TMP}/none/c"], sock)):
        p = start(path, *args)
        out = p.communicate(timeout=20)[0]
        ok(p.returncode == 1 and not tables(path), f"{what}: none left", (p.returncode, tables(path), out[-200:]))
    for what, option, text in (("a power profile refused", f"--power={bad}", "unknown key"),
                               ("a file that cannot be written", f"--vtime-frames={TMP}/none/frames", "none/frames")):
        if os.path.exists(sock):
            os.unlink(sock)         # an error exit leaves the socket's path
        p = start(sock, "--vtime=1", option)        # found once the node is connected
        wait_path(sock, p)
        Driver(sock, {0: Behaviour(0)}).connect()
        out = p.communicate(timeout=20)[0]
        ok(p.returncode == 1 and text in out and not tables(sock), f"{what}: none left",
           (p.returncode, tables(sock), out[-200:]))
    if os.path.exists(sock):
        os.unlink(sock)
    # Killed: the tables stay, and the next server takes them and removes them
    p = start(sock)
    wait_path(sock, p)
    p.kill()
    p.wait()
    left = len(tables(sock))
    p = start(sock, "--vtime=1", f"--vtime-control={TMP}/none/c")
    p.communicate(timeout=20)
    ok(left == 2 and not tables(sock), "tables left by a killed server are removed by the next", (left, tables(sock)))


try:
    test_accepting()
    test_paths()
    test_shared_memory()
finally:
    for srv in servers:         # after an exception: none stays
        stop(srv)
    shutil.rmtree(TMP)
print(f"test_server_files: {'all checks passed' if not failures else f'{failures} failed'}")
sys.exit(1 if failures else 0)
