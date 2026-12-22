#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Stored answers that must not change by accident, in golden/ beside this file:

  wssimserver-help.txt       wssimserver --help: other programs parse it
  wssimserver-describe.json  wssimserver --describe=json: likewise

usage: test_golden.py interface <wssimserver>
       ... --update   writes the stored files instead of comparing them

"interface" compares byte for byte. Exit status 0 if everything is the same.
"""
import difflib, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
GOLDEN = os.path.join(HERE, 'golden')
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


def main():
    args = [a for a in sys.argv[1:] if a != '--update']
    update = '--update' in sys.argv
    if args[:1] == ['interface'] and len(args) == 2:
        interface(args[1], update)
    else:
        sys.exit(__doc__[__doc__.index('usage:'):__doc__.index('"interface" compares')].rstrip())
    print('test_golden:', f'FAILED ({len(FAILS)})' if FAILS else 'PASSED')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
