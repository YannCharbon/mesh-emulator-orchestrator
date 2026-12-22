# SPDX-License-Identifier: Apache-2.0
"""The interferer specifications, checked with the server's rules (docs/MEDIUM.md §13)."""
import re

from scenario_vocab import INTERFERER_KEYS

_NUM = r'-?\d+(\.\d+)?'
_TIME = r'\d+(\.\d+)?(us|ms|s)?'


def interferer_name_issue(v):
    """Why an interferer name is refused (the conductor's rule, sim_interf.c: 1 to 31 characters, no space or tab;
    no comma, which separates the SPEC's fields), or None."""
    if not isinstance(v, str) or not v or len(v) > 31 or re.search(r'[\s,]', v):
        return 'name: 1 to 31 characters, no space or comma'
    return None


def check_interferer(spec):
    """The errors of an interferer SPEC (the server's rules: docs/MEDIUM.md
    §13.1); channels beyond the PHY's plan are accepted, as by the server."""
    errs = []
    seen = set()
    kind = None
    has_level = False
    for kv in spec.split(','):
        if '=' not in kv:
            errs.append(f'"{kv}": expected KEY=VALUE')
            continue
        k, v = kv.split('=', 1)
        if k not in INTERFERER_KEYS:
            errs.append(f'"{k}": unknown key (known: {", ".join(INTERFERER_KEYS)})')
            continue
        seen.add(k)
        def num(x, lo, hi):
            try:
                f = float(x)
                return lo <= f <= hi
            except ValueError:
                return False
        if k == 'chan':
            chans = []
            for part in v.split('/'):
                m = re.fullmatch(r'(\d+)(?:-(\d+))?', part)
                if not m or int(m.group(1)) > 65535 or (m.group(2) and not int(m.group(1)) <= int(m.group(2)) <= 65535):
                    errs.append(f'chan: "{part}" is not a channel or an ascending range (0-65535)')
                    continue
                chans += list(range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1))
            if len(chans) != len(set(chans)):
                errs.append('chan: a channel given twice')
        elif k == 'level':
            has_level = v != 'off'
            if v != 'off' and not num(v, -200, 50):
                errs.append('level: dBm from -200 to 50, or off')
        elif k == 'at':
            m = re.fullmatch(r'(\d+)(?:-(\d+))?:(.+)', v)
            if not m or (m.group(3) != 'off' and not num(m.group(3), -200, 50)):
                errs.append('at: IDS:DBM (e.g. 3:-70, 10-20:-80, 5:off)')
            has_level = True
        elif k == 'pos':
            if not re.fullmatch(rf'{_NUM}/{_NUM}(/{_NUM})?', v):
                errs.append('pos: X/Y[/Z] in metres')
            has_level = True
        elif k == 'eirp' and not num(v, -100, 60):
            errs.append('eirp: dBm from -100 to 60')
        elif k == 'pattern':
            if not (v == 'const' or re.fullmatch(rf'periodic:{_TIME}:{_TIME}(:{_TIME})?', v)
                    or re.fullmatch(rf'(ge|burst):{_TIME}:{_TIME}', v)):
                errs.append('pattern: const, periodic:PERIOD:ON[:PHASE], ge:MEAN_ON:MEAN_OFF or burst:ON:MEAN_OFF '
                            '(times in us, or with us, ms, s)')
        elif k == 'hop' and v not in ('on', 'off'):
            errs.append('hop: on or off')
        elif k == 'kind':
            kind = v
            if v not in ('noise', 'fsk'):
                errs.append('kind: noise or fsk')
        elif k == 'rate' and not num(v, 1000, 10000000):
            errs.append('rate: bit/s from 1000 to 10000000')
        elif k in ('pre', 'from', 'until') and not re.fullmatch(_TIME, v):
            errs.append(f'{k}: a time (us, or with us, ms, s)')
        elif k == 'adj' and not all(x == 'off' or num(x, -100, 200) for x in v.split('/')):
            errs.append('adj: DB/DB/... (or off)')
        elif k == 'name' and interferer_name_issue(v):
            errs.append(interferer_name_issue(v))
    if 'chan' not in seen:
        errs.append('needs chan=')
    if not has_level:
        errs.append('needs level=, at= or pos=')
    if 'pre' in seen and kind != 'fsk':
        errs.append('pre= needs kind=fsk')
    return errs
