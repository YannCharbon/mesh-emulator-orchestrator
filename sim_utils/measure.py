# SPDX-License-Identifier: Apache-2.0
"""The figures that the scenario driver, the report and the medium's statistics compute from the same records: the shares
of the medium's outcomes, the mean current of a window, the queues of a window. Each has one definition here; where two
callers treat an incomplete record differently, their rule is a parameter. Standard library only.
"""
import json

# The outcomes of a frame at a receiver (docs/MEDIUM.md), as the medium's log and the server's counters name them
OUTCOMES = ('ok', 'noise', 'interference', 'captured', 'below_lock', 'busy', 'not_listening', 'tx_abort', 'left')
LOSSES = tuple(k for k in OUTCOMES if k not in ('ok', 'not_listening'))
COLLISIONS = ('interference', 'captured', 'busy')


def medium_shares(c):
    """{heard, collisions, loss_share, collision_share} of counts per outcome. Heard: every frame at a receiver that
    listened; the shares are None without one."""
    heard = sum(c.get(k, 0) for k in OUTCOMES if k != 'not_listening')
    coll = sum(c.get(k, 0) for k in COLLISIONS)
    return {'heard': heard, 'collisions': coll,
            'loss_share': (heard - c.get('ok', 0)) / heard if heard else None,
            'collision_share': coll / heard if heard else None}


def was_off(intervals, t_from, t_to):
    """Whether one of the intervals [(from, to; None: still off)] a node was off in meets [t_from, t_to]."""
    return any(a < t_to - 1e-9 and (b is None or b > t_from + 1e-9) for a, b in intervals)


def window_charge(first, last, from_zero=False):
    """(seconds, {node: its charges over them, in µC}) between two records of power_snap.jsonl: the total, then its parts.
    A node that the first record lacks is left out, or with from_zero counted from the start of the run, as every node is
    when there is no first record."""
    span = (last['t_us'] - (first['t_us'] if first else 0)) / 1e6
    old = {n[0]: n[1:] for n in (first['nodes'] if first else [])}
    if span <= 0:
        return span, {}
    return span, {n[0]: [x - y for x, y in zip(n[1:], old.get(n[0], [0] * (len(n) - 1)))]
                  for n in last['nodes'] if from_zero or n[0] in old}


def mean_ma(charge_uc, span_s):
    return charge_uc / 1e3 / span_s


def queue_peak(net):
    """(node, its mean queue in frames, MAC and adaptation layer together) of the node with the longest one, from
    runlog.net_delta(); (None, None) without a node."""
    n = max(net, key=lambda k: net[k]['mac_q_mean'] + net[k]['al_q_mean'], default=None)
    return n, None if n is None else net[n]['mac_q_mean'] + net[n]['al_q_mean']


def joined_fraction(parents, depths):
    """The share of the nodes of a {node: parent} map with a route to node 0 (runlog.depths); None without a node."""
    return sum(1 for n in parents if depths.get(n) is not None) / len(parents) if parents else None


def r4(v, n=4):
    return None if v is None else round(v, n)


def read_jsonl(path):
    """The records of a file with one JSON document a line; a missing file or a broken line gives none."""
    out = []
    try:
        for line in open(path):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def latest(samples, t):
    """The latest sample (t, x) at or before t: x, or None."""
    best = None
    for tt, x in samples:
        if tt <= t + 1e-6:
            best = x
        else:
            break
    return best
