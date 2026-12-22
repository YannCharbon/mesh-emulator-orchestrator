# SPDX-License-Identifier: Apache-2.0
"""What a line of a Nanostack program's log means: the epoch of its times and the traces taken as join milestones.

The milestones are trace texts of the stack, not an interface of it: when the stack changes one, change it here, for
runlog.py, migration/analyze.py and vtime/medium_stats.py. Standard library only.
"""
import re

EPOCH_S = 1700000000.0      # virtual time 0 in the logs of a virtual-time run (vtime/run.sh NSIM_EPOCH_S)
ANSI = re.compile(r'\x1b\[[0-9;]*m')
# (name, text of the trace), in the order of a join
MILESTONES = [
    ('parent', 'selected parent:'),
    ('auth_start', 'authentication start'),
    ('auth_ok', 'authentication success'),
    ('config', 'learn network configuration'),
    ('operational', 'operation start'),
    ('routing', 'Routing ready'),
    ('ready', 'ARM_NWK_BOOTSTRAP_READY'),
]
# Those that the report, the scenario driver and the medium's statistics keep
JOIN_MILESTONES = [m for m in MILESTONES if m[0] in ('parent', 'auth_ok', 'operational', 'ready')]


def stamped_lines(path, t0=EPOCH_S, offset=0.0):
    """(seconds since t0, plus offset; the message without colours) of each line that starts with a time."""
    with open(path, errors='replace') as f:
        for line in f:
            t, _, msg = line.partition(' ')
            try:
                yield float(t) - t0 + offset, ANSI.sub('', msg.rstrip('\n'))
            except ValueError:
                pass
