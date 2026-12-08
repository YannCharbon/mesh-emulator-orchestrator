#!/usr/bin/env python3
"""Incremental reader of the logs of the radio-interface clients of a run
(docs/RADIO_INTERFACE.md, docs/SCENARIOS.md §13).

A client of the stack-neutral radio interface logs to if<i>.log (node i), a
later instance of it (a restart by the scenario) to if<i>.r<k>.log. Every
line starts with the virtual time in microseconds and the node ID:
"<t_us> <id> <text>". The stack's code is not read: only these lines.

What it keeps (times in seconds of virtual time):
  - per node: the instances and their start times, and the MOP1 reports
    (Mesh Observation Protocol v1, "MOP1 {json}" with "type": "report"),
    each with its role, state, root flag and preferred parent relation;
  - the command answers (CTL1 ok|err <seq>), as runlog.Run.acks.

A stack's plugin reads its own lines by subclassing MopRun (line()) and
MopReport (its own fields from the report's "values").

Shared by sim_utils/scenario.py (live, at every pause of the run). Standard
library only.
"""
import json, os, re

from runlog import Tail

IF_LOG_RE = re.compile(r'^if(\d+)(?:\.r(\d+))?\.log$')


class MopNode:
    def __init__(self, nid):
        self.id = nid
        self.inst_start = {}        # instance -> virtual time of its first line
        self.reports = []           # MopReport, in time order

    def instance_at(self, t):
        """The instance running at t (the latest started at or before t)."""
        best = None
        for k, ts in self.inst_start.items():
            if ts <= t + 1e-9 and (best is None or k > best):
                best = k
        return best


class MopReport:
    """A MOP1 report reduced to what the scenarios use."""
    __slots__ = ('t', 'inst', 'role', 'state', 'root', 'parent', 'raw')

    def __init__(self, t, inst, j):
        self.t, self.inst, self.raw = t, inst, j
        node = j.get('node') or {}
        self.role = node.get('role')
        self.state = node.get('state')
        self.root = bool(node.get('root'))
        par = [r.get('peer_id') for r in j.get('relations') or []
               if isinstance(r, dict) and r.get('kind') == 'parent' and r.get('preferred')]
        self.parent = par[0] if par and isinstance(par[0], int) and par[0] >= 0 else None


class MopRun:
    """The radio-interface clients of a run directory, read incrementally."""
    node_class = MopNode
    report_class = MopReport

    def __init__(self, d):
        self.dir = d
        self.tails = {}
        self.nodes = {}
        self.acks = {}              # (node, seq) -> (ok, reason)
        self.lines_read = 0
        self.expected = self._if_nodes()

    def _if_nodes(self):
        """The node IDs the run started (run_info.txt if_nodes=)."""
        try:
            m = re.search(r'if_nodes=([\d ]*?)(?: \w+=|\n|$)', open(os.path.join(self.dir, 'run_info.txt')).read())
        except OSError:
            return []
        return sorted(int(x) for x in m.group(1).split()) if m else []

    def node(self, nid):
        n = self.nodes.get(nid)
        if n is None:
            n = self.nodes[nid] = self.node_class(nid)
        return n

    def _files(self):
        for f in os.listdir(self.dir):
            if IF_LOG_RE.match(f) and f not in self.tails:
                self.tails[f] = Tail(os.path.join(self.dir, f))

        def key(f):
            m = IF_LOG_RE.match(f)
            return int(m.group(1)), int(m.group(2) or 0)
        return sorted(self.tails, key=key)

    def update(self):
        """Read what the logs gained since the last call."""
        for f in self._files():
            m = IF_LOG_RE.match(f)
            self._read(f, int(m.group(1)), int(m.group(2) or 0))

    def _read(self, f, nid, inst):
        node = self.node(nid)
        for text in self.tails[f].lines():
            self.lines_read += 1
            w = text.split(' ', 3)
            if len(w) < 3:
                continue
            try:
                t = int(w[0]) / 1e6
            except ValueError:
                continue
            if inst not in node.inst_start:
                node.inst_start[inst] = t
            kind = w[2]
            rest = w[3] if len(w) > 3 else ''
            if kind == 'MOP1':
                try:
                    j = json.loads(rest)
                except ValueError:
                    continue
                if self.is_report(j):
                    node.reports.append(self.report_class(t, inst, j))
            elif kind == 'CTL1':
                x = rest.split(' ', 2)
                try:
                    self.acks[(nid, int(x[1]))] = (x[0] == 'ok', x[2] if len(x) > 2 else '')
                except (IndexError, ValueError):
                    pass
            else:
                self.line(t, node, inst, kind, rest)

    @staticmethod
    def is_report(j):
        """A MOP1 line that is a report (not an event or an answer); a line
        without a type counts as a report."""
        return j.get('type', 'report') == 'report'

    def line(self, t, node, inst, kind, rest):
        """Any other line: for the stack's own reader."""

    # ------------------------------------------------------------ views

    def routers(self):
        """Every node of the run but node 0 (the root)."""
        return sorted((set(self.expected) | set(self.nodes)) - {0})

    def report(self, nid, until=None):
        """The node's last report at or before until, from the instance
        running then (None: none yet)."""
        n = self.nodes.get(nid)
        if not n or not n.reports:
            return None
        if until is None:
            until = n.reports[-1].t
        inst = n.instance_at(until)
        for r in reversed(n.reports):
            if r.t <= until + 1e-9:
                return r if r.inst == inst else None
        return None

    def reports_between(self, nid, t_from, t_to):
        n = self.nodes.get(nid)
        return [r for r in (n.reports if n else []) if t_from - 1e-9 <= r.t <= t_to + 1e-9]

    def parents(self, until=None):
        """Each node's parent from its last report (None: none)."""
        out = {}
        for nid in self.routers():
            r = self.report(nid, until)
            if r is not None:
                out[nid] = r.parent
        return out
