#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stored answers that must not change by accident, in golden/ beside this file:

  wssimserver-help.txt       wssimserver --help: other programs parse it
  wssimserver-describe.json  wssimserver --describe=json: likewise
  report-synthetic.json      report.py --json on the synthetic run of test_report.py
  report-live.json           report.json of a seeded run of dag_simple driven by golden/scenario.json
                             (load, interferer, links degraded and cut, nodes stopped and restarted)

usage: test_golden.py interface <wssimserver>
       test_golden.py report <bindir> <workdir(holds examples/)> <scratch dir>
       ... --update   writes the stored files instead of comparing them

"interface" compares byte for byte. "report" compares after two replacements: the paths of the run's
directories by names, and "wall_s", the run's wall time, by null. The live report depends on the seed, on
the emulator and on the Nanostack version the programs were built with (the stored one: d776ecb, as
sim_utils/reference-runs.md): after an intended change of one of them, renew the files with --update and
say so in the commit. Exit status 0 if everything is the same.
"""
import difflib, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN = os.path.join(HERE, 'golden')
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
FAILS = []


def result(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok:
        FAILS.append(what)


def golden(name, text, update):
    path = os.path.join(GOLDEN, name)
    if update:
        with open(path, 'w', newline='') as f:
            f.write(text)
        print(f'written {path}')
        return
    with open(path, newline='') as f:
        old = f.read()
    result(old == text, f'{name}: {"as stored" if old == text else "DIFFERENT from the stored one"} ({len(text)} bytes)')
    if old != text:
        diff = list(difflib.unified_diff(old.splitlines(), text.splitlines(), 'stored', 'now', lineterm='', n=0))
        print('\n'.join('     ' + d[:200] for d in diff[:20]) + (f'\n     ... {len(diff)} lines' if len(diff) > 20 else ''))


def interface(server, update):
    for opt, name in (('--help', 'wssimserver-help.txt'), ('--describe=json', 'wssimserver-describe.json')):
        r = subprocess.run([server, opt], capture_output=True, timeout=20)
        result(r.returncode == 0 and r.stdout, f'{opt}: exit status {r.returncode}, {len(r.stdout)} bytes')
        golden(name, r.stdout.decode(), update)


def normalised(path, run, work):
    """report.json as text: sorted keys, one value a line."""
    def walk(v):
        if isinstance(v, dict):
            return {k: None if k == 'wall_s' else walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v.replace(run, '<RUN>').replace(work, '<WORK>') if isinstance(v, str) else v
    with open(path) as f:
        return json.dumps(walk(json.load(f)), sort_keys=True, separators=(',', ':')).replace(',"', ',\n"') + '\n'


def report(bindir, work, scratch, update):
    os.environ.pop('WSSIM_STACKS', None)
    import test_report
    work = os.path.realpath(work)
    scratch = os.path.join(os.path.realpath(scratch), 'test_golden')
    shutil.rmtree(scratch, ignore_errors=True)
    os.makedirs(scratch)
    d = os.path.join(scratch, 'synthetic')
    test_report.synthetic(d)
    out = os.path.join(d, 'report.json')
    r = subprocess.run([sys.executable, os.path.join(HERE, '..', 'report.py'), d, '--json', out], capture_output=True, text=True)
    result(r.returncode == 0, f'report.py on the synthetic run: exit status {r.returncode} {r.stderr[-300:]}')
    if r.returncode == 0:
        golden('report-synthetic.json', normalised(out, d, work), update)

    d = os.path.join(scratch, 'live')
    env = {k: v for k, v in os.environ.items() if k in ('PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'LD_LIBRARY_PATH')}
    env.update(WSSIM_SEED='1', TUN='none', SETARCH='1', COMPACT='1', SCENARIO=os.path.join(GOLDEN, 'scenario.json'),
               POWER=os.path.join(work, 'examples/power/efr32fg25-soc.ini'), PYTHONDONTWRITEBYTECODE='1')
    r = subprocess.run([os.path.join(HERE, 'run.sh'), bindir, work, d], env=env, capture_output=True, text=True)
    result(r.returncode == 0, f'the live run: exit status {r.returncode} {r.stderr[-300:]}')
    if r.returncode == 0:
        with open(os.path.join(d, 'report.json')) as f:
            rep = json.load(f)
        up = rep['traffic']['flows']['up']
        result(rep['scenario']['status'] == 'completed' and up['echoed'] > 50 and rep['power']['totals']['routers_mean_ma'] > 0,
               f'the live run: scenario {rep["scenario"]["status"]}, {up["echoed"]} of {up["sent"]} requests echoed')
        golden('report-live.json', normalised(os.path.join(d, 'report.json'), d, work), update)
    if not FAILS:
        shutil.rmtree(scratch)


def main():
    args = [a for a in sys.argv[1:] if a != '--update']
    update = '--update' in sys.argv
    if args[:1] == ['interface'] and len(args) == 2:
        interface(args[1], update)
    elif args[:1] == ['report'] and len(args) == 4:
        report(*args[1:], update)
    else:
        sys.exit(__doc__[__doc__.index('usage:'):__doc__.index('"interface" compares')].rstrip())
    print('test_golden:', f'FAILED ({len(FAILS)})' if FAILS else 'PASSED')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
