#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A stack plugin for the tests of the scenario driver's plugin interface
(sim_utils/stacks, docs/SCENARIOS.md §13): the "echo test stack".

Its nodes are radio-interface clients running the reference client
(radio_if/ref_client.py --if-version 3 --mop-period-ms ...), node 0 among
them. It adds one action and one condition to the scenario schema:

  ping      the chosen nodes are sent the command "report" (charged, not an
            "ask"): each answers "CTL1 ok" and prints a MOP1 report
  answered  every node the step pinged has answered its last ping (CTL1 ok)

and a second action, "tick" (a note in the logs; no node selection), for a
stack's action without nodes.

and reads the nodes with sim_utils/mop_log.py (MOP1 reports, CTL1 answers).
It has no load, no blocks and no disruptions: its vocabulary is the few
items it needs. Loaded only when a test points WSSIM_STACKS (or --stacks) to
this directory, never by default. Standard library only.
"""
import mop_log
import runlog
import stacks
from scenario_schema import S, when, _sel_words

API = 1

FRAGMENT = {
    'conditions': {
        'answered': {
            'info': ('Pings answered', 'Every node the step pinged has answered its last ping', []),
            'text': 'answered (echo test stack): every node the phase pinged has answered its last ping',
            'words': lambda c, start: 'when every node pinged has answered',
        },
    },
    'actions': {
        'ping': {
            'info': ('Ping', 'Send the command "report" to the chosen nodes', ['nodes'], ['label']),
            'text': 'ping: the nodes are sent a report command (echo test stack)',
            'rule': when('do', 'ping', {'required': ['nodes']}, 'Choose the nodes to ping'),
            'words': lambda a: f'ping {_sel_words(a.get("nodes"))}',
        },
        'tick': {
            'info': ('Tick', 'A note of the stack in the logs (no node selection)', [], ['tick_text']),
            'text': 'tick: a note of the echo test stack',
            'words': lambda a: 'write a tick in the logs',
        },
    },
    'action_props': {
        'tick_text': S('string', 'Tick text', 'For tick: the note written in the logs'),
        'repeat_s': S('number', 'Repeat', 'For ping: ping again after this long (once)', 's', exclusiveMinimum=0),
    },
}


class EchoStack(stacks.Stack):
    id = 'echo'
    info = {'title': 'echo test stack', 'description': 'Reference radio-interface clients answering a ping with '
            'a report (tests of the plugin interface only)', 'node': 'node', 'root': 'node 0'}
    fragment = FRAGMENT
    vocab = {
        'blocks': [],
        'block_params': {},
        'actions': ['ping', 'tick', 'mark'],
        'conditions': ['immediately', 'time', 'elapsed', 'all', 'any', 'answered'],
        'condition_fields': ['is', 't_s', 's', 'of', 'timeout_s', 'on_timeout', 'after_s', 'max_s'],
        'node_events': [],
        'selects': ['id', 'ids', 'all'],
        'picks': ['all', 'first'],
        'rank_by': [],
        'metrics': [],
        'sets': ['power', 'medium'],
        'settings': ['poll_s'],
        'phase_fields': ['name', 'start', 'actions', 'measure', 'end'],
        'top_level': ['format', 'stack', 'name', 'description', 'settings', 'report', 'phases'],
    }

    def why(self, name, kind):
        if kind == 'blocks':
            return 'the echo test stack has hand-written phases only'
        return None

    def action_check(self, a, path, errs):
        if 'repeat_s' in a and a.get('do') != 'ping':
            errs.append({'path': f'{path}/repeat_s', 'message': 'The repeat applies only to the action ping'})

    def checks(self, doc, errs, topology):
        for i, p in enumerate(doc.get('phases') or []):
            if isinstance(p, dict) and isinstance(p.get('end'), dict) and p['end'].get('is') == 'answered' \
                    and not any(isinstance(a, dict) and a.get('do') == 'ping' for a in p.get('actions') or []):
                errs.append({'path': f'/phases/{i}/end', 'message': 'answered needs a ping in the same phase'})

    def summary(self, ph, m, row):
        if ph.get('pinged'):
            row['pinged'] = len(ph['pinged'])

    def adapter(self, driver):
        return EchoAdapter(driver)


class EchoAdapter(stacks.Adapter):
    def init(self):
        self.d.run = mop_log.MopRun(self.d.dir)
        self.d.drain = 0
        self.pinged = {}            # phase name -> {node: (virtual time, sequence number) of its last ping}

    def running(self):
        d = self.d
        return sorted(({0} | set(d.run.routers())) - d.killed)

    def poll(self):
        from scenario import compress_ids
        ids = self.running()
        if ids:
            self.d.node(compress_ids(ids), 'report', ask=True)

    def refresh(self, net=True, tree=False):
        self.poll()
        self.d.run_until(self.d.now)

    def topology(self):
        d = self.d
        self.refresh()
        par = {n: p for n, p in d.run.parents(d.now).items() if n not in d.killed}
        return par, runlog.depths(par), runlog.children(par)

    def window_metrics(self, t_from, t_to, t_eval, sets, ctr_a=None, ctr_b=None, snap_a=None, snap_b=None,
                       step=None):
        return self.d.base_metrics(t_from, t_to, t_eval, set(sets) & {'power', 'medium'}, ctr_a, ctr_b, snap_a,
                                   snap_b)

    def ping(self, nodes, phase):
        from scenario import compress_ids
        d = self.d
        live = [n for n in nodes if n not in d.killed]
        if live:
            d.node(compress_ids(live), 'report')
        for n in live:
            self.pinged.setdefault(phase, {})[n] = (d.now, d.seq)
        d.note(f'ping: nodes {compress_ids(live) or "none"}')

    def action(self, a, rec, nodes, why, out):
        if a['do'] == 'tick':
            self.d.note('tick: ' + a.get('tick_text', ''))
            rec.setdefault('actions', []).append(out)
            return True
        if a['do'] != 'ping':
            return stacks.NotMine
        d = self.d
        if a.get('label'):
            d.labels[a['label']] = nodes
        self.ping(nodes, rec['name'])
        if a.get('repeat_s'):
            d.pending.append((d.now + a['repeat_s'], 'ping again', lambda: self.ping(nodes, rec['name'])))
        rec.setdefault('actions', []).append(out)
        return True

    def condition(self, kind, c, ref_t, ctx):
        if kind != 'answered':
            return stacks.NotMine
        d = self.d
        sent = self.pinged.get(ctx.get('phase'), {})
        done = [n for n, (t, seq) in sent.items() if d.run.acks.get((n, seq), (False,))[0]]
        return bool(sent) and len(done) == len(sent), f'{len(done)}/{len(sent)} nodes answered'

    def phase_end(self, p, rec):
        if p['name'] in self.pinged:
            rec['pinged'] = {str(n): round(t, 6) for n, (t, seq) in sorted(self.pinged[p['name']].items())}


STACK = EchoStack()
