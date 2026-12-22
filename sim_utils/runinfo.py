#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The record of a run: run.json (format "wssim-run 1"), written by sim_utils/vtime/run.sh beside
run_info.txt, and the one reader of both. The keys: sim_utils/vtime/README.md, "The run's record".

  load(dir)      the record of a run directory: run.json, or the same record made from run_info.txt for a run
                 without one (an older run, a run recorded by another program); None without either

usage:
  runinfo.py show DIR [KEY]     the record as JSON, or one of its values
  runinfo.py begin DIR [NAME=VALUE ...]     (run.sh) writes run.json before the programs start
  runinfo.py end DIR STATUS     (run.sh) completes it when the run has ended, with run.sh's exit status

A run in progress has "end": {"state": "running"}. So has one whose launcher was killed outright (SIGKILL): it could
not write its end. The file is always replaced as a whole, never seen half written.

A key given twice in run_info.txt: the first one counts here, as it always has for the Python tools (the
controller's reader takes the last). run.json holds each value once, and its lists of options hold them all, in order.

Standard library only.
"""
import json, os, re, sys, time

FORMAT = 'wssim-run 1'
FILE = 'run.json'
TEXT = 'run_info.txt'


def _read(path):
    try:
        with open(path, errors='replace') as f:
            return f.read()
    except OSError:
        return None


def _num(s):
    """A number as written, an integer when it is one; None when it is no number."""
    for t in (int, float):
        try:
            return t(s)
        except (TypeError, ValueError):
            pass
    return None


def _end_of(txt):
    """What run_info.txt says about the end of the run."""
    end = {'end_wall': None, 'driver_status': None, 'stopped': {}, 'reasons': []}
    for line in txt.splitlines():
        if m := re.fullmatch(r'end_wall=([\d.]+)', line):
            end['end_wall'] = float(m[1])
        elif m := re.fullmatch(r'scenario driver status (\d+)', line):
            end['driver_status'] = int(m[1])
        elif m := re.fullmatch(r'(\w[\w.]*) stopped by the (scenario|conductor)', line):
            end['stopped'][m[1]] = m[2]
        elif m := re.match(r'(aborted|failed): (.*)', line):
            end['reasons'].append((m[1], m[2].strip()))
    return end


def from_text(txt, anywhere=False):
    """The record as run_info.txt gives it; what it does not say is None. anywhere: a power= that does not start its
    line counts too (a run recorded by another program has all its values on one line)."""
    info, lines = {}, {}
    for line in txt.splitlines():
        for m in re.finditer(r'(\w+)=(\S*)', line):
            info.setdefault(m[1], m[2])
        k, eq, v = line.partition('=')
        if eq and re.fullmatch(r'\w+', k):
            lines.setdefault(k, v)
    m = re.search(r'if_nodes=([\d ]*?)(?: \w+=|\n|$)', txt)
    power = re.fullmatch(r'(.*?)(?: log=(\S*) cell=(\S*) power_opts=(.*))?', lines['power']) if 'power' in lines else None
    if not power and anywhere and info.get('power'):
        power = [None, info['power'], None, None, None]
    scen = re.fullmatch(r'(.*?)(?: ctl=(\S*))?', lines['scenario']) if 'scenario' in lines else None
    end = _end_of(txt)
    state = 'completed' if end['end_wall'] is not None else None      # the text has no word for a run in progress
    if end['reasons']:
        state = 'interrupted' if end['reasons'][0] == ('aborted', 'interrupted') else 'failed'
    return {
        'format': None,
        'emulator': {'commit': 'unknown'}, 'stack': {'commit': 'unknown'},
        'seed': _num(info.get('seed')), 'nodes': _num(info.get('nodes')),
        'client_nodes': [int(x) for x in m[1].split()] if m else [],
        'vtime_end_s': _num(info.get('vtime_end')), 'conf': info.get('conf'), 'tun': info.get('tun'),
        'socket': info.get('sock'), 'control_socket': scen[2] if scen else None,
        'setarch': info['setarch'] == '1' if 'setarch' in info else None,
        'build_dir': info.get('bin'), 'work_dir': info.get('work'),
        'phy_env': dict(x.split('=', 1) for x in lines.get('phy_env', '').split() if '=' in x),
        'tags': {k[4:]: v for k, v in lines.items() if k.startswith('tag_')},
        'power': {'profile': power[1], 'log': power[2] == '1', 'cell': power[3] or None,
                  'options': (power[4] or '').split()} if power else None,
        'events': lines.get('events', '').split(), 'server_options': lines.get('sim_opts', '').split(),
        'app_options': lines.get('app_opts', '').split(),
        'inputs': {'scenario': scen[1] if scen else None},
        'programs': None,
        'start_wall': _num(info.get('start_wall')),
        'end': {'state': state, 'reason': '; '.join(r for _, r in end['reasons']) or None, 'status': None,
                'end_wall': end['end_wall'], 'driver_status': end['driver_status'], 'stopped': end['stopped']},
    }


def load(d):
    """The record of run directory d (see above), or None."""
    try:
        with open(os.path.join(d, FILE)) as f:
            rec = json.load(f)
        if isinstance(rec, dict) and rec.get('format') == FORMAT:
            return rec
    except (OSError, ValueError):
        pass
    txt = _read(os.path.join(d, TEXT))
    return None if txt is None else from_text(txt, anywhere=True)


def server_options(rec):
    """Every option given to the server beyond run.sh's own, in the order of its command line."""
    return ((rec.get('power') or {}).get('options') or []) + (rec.get('server_options') or [])


def option(words, name):
    """The value of the first --name=VALUE or --name VALUE among the words, or None."""
    for i, w in enumerate(words):
        if w.startswith(name + '='):
            return w[len(name) + 1:]
        if w == name and i + 1 < len(words):
            return words[i + 1]
    return None


# ------------------------------------------------------------ writing (run.sh)


def _commits(build):
    """{'emulator': ..., 'stack': ...} from the build's commits.txt (commits.sh)."""
    out = {'emulator': 'unknown', 'stack': 'unknown'}
    for line in (_read(os.path.join(build or '', 'commits.txt')) or '').splitlines():
        k, _, v = line.partition(' ')
        if k in out and v:
            out[k] = v
    return out


def _write(d, rec):
    tmp = os.path.join(d, FILE + '.tmp')
    with open(tmp, 'w') as f:
        json.dump(rec, f, indent=1)
        f.write('\n')
    os.replace(tmp, os.path.join(d, FILE))


def begin(d, given):
    """run.json before the programs start: run_info.txt's values, and what run.sh gives (NAME=VALUE), which the
    text does not hold or not without ambiguity."""
    rec = from_text(_read(os.path.join(d, TEXT)) or '')
    commits = _commits(given.get('build_dir'))
    rec.update(format=FORMAT, emulator={'commit': commits['emulator']}, stack={'commit': commits['stack']},
               build_dir=given.get('build_dir'), work_dir=given.get('work_dir'),
               phy_env={k: v for k, v in sorted(os.environ.items()) if k.startswith('WSSIM_PHY_')},
               programs={'server': given.get('server', '').strip()})
    if rec['power']:
        rec['power']['profile'] = given.get('power_profile')
    copies = os.path.join(d, 'input')
    rec['inputs'] = {k: given.get(k) or None for k in ('topology', 'scenario', 'br_conf', 'node_conf')}
    rec['inputs']['copies'] = sorted('input/' + f for f in os.listdir(copies)) if os.path.isdir(copies) else []
    rec['end'] = {'state': 'running'}
    _write(d, rec)


def end(d, status):
    """run.json when run.sh ends, however it ends. Without a run.json (the run ended before its programs started),
    the record is made from run_info.txt."""
    txt = _read(os.path.join(d, TEXT))
    if txt is None:
        return
    rec = load(d)
    if rec['format'] is None:
        rec = from_text(txt)
        rec['format'] = FORMAT
        commits = _commits(rec['build_dir'])
        rec['emulator'], rec['stack'] = {'commit': commits['emulator']}, {'commit': commits['stack']}
    codes = {}
    for line in (_read(os.path.join(d, 'exit_codes.txt')) or '').splitlines():
        name, _, rc = line.rpartition(' ')
        if name:
            codes[name] = _num(rc)
    progs = rec['programs'] or {}
    for line in (_read(os.path.join(d, 'programs.txt')) or '').splitlines():
        node, _, cmd = line.partition(' ')
        progs[node] = cmd.strip()
    rec['programs'] = progs
    e = _end_of(txt)
    reasons = [r for _, r in e['reasons']]
    timeout = os.path.exists(os.path.join(d, 'wall_timeout'))
    state = 'completed' if status == 0 else 'interrupted' if ('aborted', 'interrupted') in e['reasons'] else 'failed'
    if status and not reasons:
        reasons = ['stopped by WALL_TIMEOUT before its end' if timeout else
                   f'wssimserver failed (status {codes["simserver"]})' if codes.get('simserver') else
                   f'run.sh ended with status {status}']
    rec['end'] = {'state': state, 'reason': '; '.join(reasons) or None, 'status': status, 'end_wall': e['end_wall'],
                  'recorded_wall': round(time.time(), 3), 'wall_timeout': timeout, 'driver_status': e['driver_status'],
                  'stopped': e['stopped'], 'exit_codes': codes}
    _write(d, rec)


def main(argv):
    if len(argv) >= 2 and argv[0] == 'begin':
        begin(argv[1], dict(a.split('=', 1) for a in argv[2:]))
        return 0
    if len(argv) == 3 and argv[0] == 'end':
        end(argv[1], int(argv[2]))
        return 0
    if len(argv) in (2, 3) and argv[0] == 'show':
        rec = load(argv[1])
        if rec is None:
            print(f'runinfo.py: no {FILE} and no {TEXT} in {argv[1]}', file=sys.stderr)
            return 1
        v = rec if len(argv) == 2 else rec.get(argv[2])
        print(v if isinstance(v, str) else json.dumps(v, indent=1))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
