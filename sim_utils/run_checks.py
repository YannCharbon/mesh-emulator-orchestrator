#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Runs the checks of a manifest at once, as check_all.sh describes it, and
prints one line per check in the manifest's order.

usage: run_checks.py <bindir> <workdir(holds examples/)> <outdir> [<manifest>]
       (manifest default: checks.json beside this file)

The manifest is a JSON list with one object per check:
  name     the check: its line, <outdir>/<name>/ and <outdir>/<name>.log
  command  program and arguments, run from the work directory. {BIN}, {WORK},
           {DIR} (<outdir>/<name>), {SIM} (sim_utils), {V} (sim_utils/vtime),
           {RADIO_IF}, {REFERENCE}, {GOLDEN} and {PID} are replaced
  needs    "reference" or "golden": stored runs, without which the check is
           reported as not run (check_all.sh, Environment); "dir": {DIR} made
           before the check starts
  runs     its weight: how many runs it makes at a time. At most SLOTS over
           all the checks in progress
  seconds  about how long it takes: the longest start first
  timing   true: it has time limits of the clock on the wall. One of those at
           a time, and after the others where there is a choice

Standard library only.
"""
import json, os, signal, subprocess, sys, time

SLOTS = 16
SIM = os.path.dirname(os.path.realpath(__file__))


class Check:
    def __init__(self, entry, words):
        self.__dict__.update(entry)
        words = dict(words, DIR=os.path.join(words['OUT'], self.name))
        self.log = os.path.join(words['OUT'], self.name + '.log')
        self.dir, self.cwd = words['DIR'], words['WORK']
        self.args = [replaced(a, words) for a in self.command]
        self.process = self.line = None

    def start(self):
        if 'dir' in self.needs:
            os.makedirs(self.dir, exist_ok=True)
        self.t = time.monotonic()
        with open(self.log, 'w') as log:
            try:
                # a session of its own, so that a stop reaches every process of the check and no other
                self.process = subprocess.Popen(self.args, cwd=self.cwd, stdout=log, stderr=log, start_new_session=True)
            except OSError as e:
                self.line = f'FAIL {self.name} (not started: {e})'

    def poll(self):
        """Its line once it has ended, else None."""
        if self.line is None and self.process is not None and self.process.poll() is not None:
            rc = self.process.returncode
            rc = 128 - rc if rc < 0 else rc         # ended by a signal: as a shell says it
            self.line = (f'PASS {self.name} ({time.monotonic() - self.t:.0f} s)' if rc == 0
                         else f'FAIL {self.name} (exit status {rc}, {self.log})')
        return self.line

    def running(self):
        return self.process is not None and self.line is None


def replaced(text, words):
    for k, v in words.items():
        text = text.replace('{' + k + '}', v)
    return text


def stopped(signum, frame):
    raise KeyboardInterrupt


def run(checks):
    """Starts the checks as their weights allow and prints their lines: the lines."""
    waiting = sorted((c for c in checks if c.line is None), key=lambda c: (c.timing, -c.seconds))
    shown = 0
    while shown < len(checks):
        for c in list(waiting):
            busy = [x for x in checks if x.running()]
            # a check heavier than SLOTS runs alone
            if busy and sum(x.runs for x in busy) + c.runs > SLOTS or c.timing and any(x.timing for x in busy):
                continue
            c.start()
            waiting.remove(c)
        for c in checks:
            c.poll()
        while shown < len(checks) and checks[shown].line:
            print(checks[shown].line, flush=True)
            shown += 1
        time.sleep(0.1)
    return [c.line for c in checks]


def main(argv):
    if len(argv) not in (3, 4):
        print('usage: check_all.sh <bindir> <workdir> <outdir>', file=sys.stderr)
        return 2
    t0 = time.monotonic()
    work = os.path.realpath(argv[1])
    os.makedirs(argv[2], exist_ok=True)
    out = os.path.realpath(argv[2])
    if os.listdir(out):
        print(f'check_all: {out} is not empty', file=sys.stderr)
        return 1
    stored = os.path.join(os.path.dirname(work), 'reference-runs')
    words = {'BIN': os.path.realpath(argv[0]), 'WORK': work, 'OUT': out, 'SIM': SIM, 'V': os.path.join(SIM, 'vtime'),
             'RADIO_IF': os.path.join(os.path.dirname(SIM), 'radio_if'), 'PID': str(os.getpid())}
    for name, default in (('REFERENCE', 'dag_simple_d776ecb'), ('GOLDEN', 'emu_golden_69b0adb')):
        words[name] = os.path.realpath(os.environ.get(name) or os.path.join(stored, default))
    absent = {}
    if not os.path.isdir(words['REFERENCE']):
        absent['reference'] = f'no reference runs in {words["REFERENCE"]}: set REFERENCE'
    if not os.path.isfile(os.path.join(words['GOLDEN'], 'expected', 'SAVED')):
        absent['golden'] = f'no baseline in {words["GOLDEN"]}: set GOLDEN'
    with open(argv[3] if len(argv) == 4 else os.path.join(SIM, 'checks.json')) as f:
        checks = [Check(e, words) for e in json.load(f)]
    for c in checks:
        c.line = next((f'NOT RUN {c.name} ({absent[n]})' for n in c.needs if n in absent), None)
    signal.signal(signal.SIGTERM, stopped)
    signal.signal(signal.SIGINT, stopped)
    try:
        lines = run(checks)
    except KeyboardInterrupt:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        for c in checks:
            if c.running():
                try:
                    os.killpg(c.process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        print('check_all: stopped', file=sys.stderr)
        return 1
    failed = sum(ln.startswith('FAIL') for ln in lines)
    not_run = sum(ln.startswith('NOT RUN') for ln in lines)
    print(f'check_all: {failed} failed, {not_run} not run, {time.monotonic() - t0:.0f} s wall time')
    return 1 if failed or not_run else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
