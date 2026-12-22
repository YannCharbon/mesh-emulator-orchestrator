# SPDX-License-Identifier: Apache-2.0
"""What every reader of a run needs, whatever its stack: a file read as it grows, a routing tree given as a
{node: parent} map, statistics of a list, node IDs in words. The log readers (runlog.py for Nanostack, mop_log.py for the
clients of the radio interface) and the scenario driver import it; the names stay importable from runlog and scenario,
where interface 1 of the stack plugins declares some of them (docs/SCENARIOS.md §13.4). Standard library only.
"""


class Tail:
    """A file read from where the last call stopped, complete lines only."""
    def __init__(self, path):
        self.path, self.pos, self.rest = path, 0, b''

    def lines(self):
        try:
            with open(self.path, 'rb') as f:
                f.seek(self.pos)
                data = f.read()
        except OSError:
            return []
        if not data:
            return []
        self.pos += len(data)
        data = self.rest + data
        cut = data.rfind(b'\n')
        if cut < 0:
            self.rest = data
            return []
        self.rest = data[cut + 1:]
        return data[:cut].decode('utf-8', 'replace').split('\n')


def depths(parents):
    """Hop count to the border router of each node, from a {node: parent} map
    (None: no route, a loop or a parent with no route)."""
    out = {0: 0}
    def depth(n, seen):
        if n in out:
            return out[n]
        p = parents.get(n)
        if p is None or n in seen:
            out[n] = None
            return None
        seen.add(n)
        d = depth(p, seen)
        out[n] = None if d is None else d + 1
        return out[n]
    for n in parents:
        depth(n, set())
    return out


def children(parents):
    ch = {}
    for n, p in parents.items():
        if p is not None:
            ch.setdefault(p, []).append(n)
    return ch


def subtree(parents, root):
    """The nodes below root (not root itself)."""
    ch, out, todo = children(parents), [], [root]
    while todo:
        n = todo.pop()
        for c in ch.get(n, []):
            if c not in out and c != root:
                out.append(c)
                todo.append(c)
    return sorted(out)


def stats(vals):
    """n, min, mean, p50, p95, max of a list (ms values stay in their unit)."""
    if not vals:
        return {'n': 0}
    v = sorted(vals)
    n = len(v)
    def q(p):
        k = (n - 1) * p
        lo = int(k)
        hi = min(lo + 1, n - 1)
        return v[lo] + (v[hi] - v[lo]) * (k - lo)
    return {'n': n, 'min': v[0], 'mean': sum(v) / n, 'p50': q(0.5), 'p95': q(0.95), 'max': v[-1]}


def compress_ids(ids):
    ids = sorted(set(ids))
    out, i = [], 0
    while i < len(ids):
        j = i
        while j + 1 < len(ids) and ids[j + 1] == ids[j] + 1:
            j += 1
        out.append(str(ids[i]) if i == j else f'{ids[i]}-{ids[j]}')
        i = j + 1
    return ','.join(out)
