#!/usr/bin/env python3
"""The Wi-SUN stack (Nanostack border router and routers): built in, and
implemented through the same interface as a stack plugin (stacks/__init__.py).

Its vocabulary is the core's (scenario_schema: every block, action,
condition, selector and metric that is not a plugin's). Its adapter reads
the NET1 lines and the border router's table (sim_utils/runlog.py), asked
for with the commands "stats" and "tree", and sets the application load of
the routers. Standard library only.
"""
import runlog
import stacks
from measure import joined_fraction, queue_peak
from scenario_schema import load_of
from simlib import compress_ids


class WisunAdapter(stacks.Adapter):
    nodes_word = 'nodes'
    depth_word = 'hop count'
    net_sets = ('mesh', 'queues')

    def ack_filter(self, bad):
        # a radio-interface client in a Wi-SUN run does not know the Wi-SUN
        # commands: its refusal is not an error
        d = self.d
        if not d.run.if_nodes:
            return bad
        return [(nid, why) for nid, why in bad if not (nid in d.run.if_nodes and why.startswith('unknown command'))]

    def refresh(self, net=True, tree=False):
        """The nodes' NET1 lines (and the border router's table)."""
        d = self.d
        if net:
            d.node('all', 'stats', ask=True)
        if tree:
            d.node('0', 'tree', ask=True)
        d.run_until(d.now)
        if d.open_disruptions():
            d.track(refreshed=True)

    def poll(self):
        self.d.node('all', 'stats', ask=True)

    def topology(self):
        """Parents (from fresh NET1 lines), depths, children of the running routers."""
        d = self.d
        self.refresh(net=True, tree=True)
        par = {n: p for n, p in d.run.parents(d.now).items() if n not in d.killed}
        return par, runlog.depths(par), runlog.children(par)

    def node_off(self, n):
        # no more packets to or from it (down streams, p2p peers)
        self.d.node('all', f'load exclude {n}')

    def node_on(self, n):
        self.d.node('all', f'load include {n}')

    def cond_formed(self, c, ctx):
        d = self.d
        ms = c['milestone']
        if c.get('nodes'):
            nodes = d.select(c['nodes'])[0]
        else:
            nodes = [n for n in d.run.routers() if n not in d.killed]
        # Joined: the milestone in the node's current instance, and the node in
        # the border router's routing table now (its DAO accepted)
        t_tree, tree = d.run.br_tree(d.now)
        done = [n for n in nodes if n in d.run.nodes and ms in d.run.nodes[n].ms and n in tree]
        frac = len(done) / len(nodes) if nodes else 0
        ok = frac >= c['fraction'] - 1e-9
        detail = f'{len(done)}/{len(nodes)} routers {ms} and in the border router\'s table'
        stable = c['stable_s']
        if ok and stable:
            par = d.run.parents(d.now)
            hist = ctx.setdefault('parents_hist', [])
            hist.append((d.now, par))
            last_change = ctx.get('last_change', d.now if len(hist) == 1 else None)
            if len(hist) >= 2 and hist[-2][1] != par:
                last_change = d.now
            if last_change is None:
                last_change = hist[0][0]
            ctx['last_change'] = last_change
            ok = d.now - last_change >= stable - 1e-9
            detail += f', parents unchanged for {d.now - last_change:.0f} s'
        return ok, detail

    def cond_event(self, c, ref_t, ctx):
        d = self.d
        nodes = ctx.get('event_nodes')
        if nodes is None:
            nodes = ctx['event_nodes'] = d.select(c['nodes'])[0]
        ev = c['event']
        hit = []
        for n in nodes:
            node = d.run.nodes.get(n)
            if not node:
                continue
            if ev == 'joined':
                if any(t >= ref_t for inst, k, t in node.ms_history if k == c['milestone']):
                    hit.append(n)
            elif ev == 'restarted':
                if any(t >= ref_t - 1e-9 for t in d.restart_times.get(n, [])):
                    hit.append(n)
            else:
                first = d.run.last_net(n, ref_t)
                last = d.run.last_net(n, d.now)
                p0 = first.get('rpl', {}).get('parent') if first else None
                p1 = last.get('rpl', {}).get('parent') if last else None
                if ev == 'parent_changed' and last and p1 != p0 and last['t'] > ref_t:
                    hit.append(n)
                if ev == 'parent_lost' and last and p1 is None and last['t'] > ref_t:
                    hit.append(n)
        return bool(nodes) and len(hit) == len(nodes), f'{ev}: {len(hit)}/{len(nodes)} nodes'

    def repaired_detail(self, d, ok, n, c):
        return (f'{n}/{n} cut-off routers have a route again' + (' end to end' if c.get('e2e') else '')
                if ok else f'{d.get("routed", 0)}/{n} cut-off routers have a route again'
                + (f', {d.get("e2e_ok", 0)}/{n} end to end' if c.get('e2e') else ''))

    def track(self, refreshed=False):
        """One poll of every open disruption: detection, routes, end-to-end
        repair; a disruption closes when both repairs are seen."""
        dr = self.d
        if not refreshed:
            dr.node('all', 'stats', ask=True)
            dr.node('0', 'tree', ask=True)
            dr.run_until(dr.now)
        dr.last_track = dr.now
        par = {n: p for n, p in dr.run.parents(dr.now).items() if n not in dr.killed}
        dep = runlog.depths(par)
        t_tree, tree = dr.run.br_tree(dr.now)
        members = set((dr.load or {}).get('member_ids', []))
        echoed = dr.load and 'up' in dr.load['flows'] and load_of(dr.load.get('spec', {}))['echo']
        for d in dr.open_disruptions():
            bad = set(d['down'])
            routed = e2e = 0
            for n in d['affected'] + d['marginal']:
                if n in dr.killed:
                    continue
                chain, x, ok = [], n, True
                while x not in (0, None):
                    if x in bad or x in chain:
                        ok = False
                        break
                    chain.append(x)
                    x = par.get(x)
                ok = ok and x == 0 and dep.get(n) is not None
                if n in d['marginal']:
                    if ok:
                        d['marginal_repaired_s'].setdefault(str(n), round(dr.now - d['t_s'], 3))
                    continue
                if ok:
                    routed += 1
                    d['orphan_s'].setdefault(str(n), round(dr.now - d['t_s'], 3))
                ok_e2e = ok and n in tree and tree.get(n) not in bad
                if ok_e2e and echoed and n in members:
                    ok_e2e = any(t_tx >= d['t_s'] and (1, n, sq) in dr.run.echo
                                 for (f, src, sq), (t_tx, *_r) in dr.run.tx.items() if f == 1 and src == n)
                e2e += ok_e2e
            d['routed'], d['e2e_ok'] = routed, e2e
            changed = [n for n in d['affected'] + d['marginal'] if str(n) in d['parents_before']
                       and par.get(n) != d['parents_before'][str(n)]]
            if changed and d['detect_t_s'] is None:
                d['detect_t_s'] = round(dr.now - d['t_s'], 3)
            if routed == len(d['affected']) and d['repair_t_s'] is None:
                d['repair_t_s'] = round(dr.now - d['t_s'], 3)
            if e2e == len(d['affected']) and d['repair_e2e_t_s'] is None:
                d['repair_e2e_t_s'] = round(dr.now - d['t_s'], 3)
            if d['repair_t_s'] is not None and d['repair_e2e_t_s'] is not None:
                dr.finalize(d)

    def finalize(self, d, at_end=False):
        """Close a disruption: its repair and what it cost."""
        dr = self.d
        d['open'] = False
        d['tracked_until_s'] = round(dr.now, 3)
        d['open_at_end'] = at_end
        par = {n: p for n, p in dr.run.parents(dr.now).items() if n not in dr.killed}
        dep = runlog.depths(par)
        d['depths_after'] = {str(k): v for k, v in dep.items() if v is not None}
        t_end = d['t_s'] + d['repair_e2e_t_s'] if d.get('repair_e2e_t_s') is not None else dr.now
        nd_rep = runlog.net_delta(dr.run, d['t_s'], t_end)
        d['churn'] = {'parent_changes': parent_changes(dr, d['t_s'], t_end),
                      'rpl_better_parent_counter': sum(x['parent_changes'] for x in nd_rep.values()),
                      'depth_changes': sum(1 for n in par if str(n) in d['parents_before'] and
                                           (d['depths_before'].get(str(n)) != d['depths_after'].get(str(n)))),
                      'control_messages': {k: sum(x.get('ctl_' + k, 0) for x in nd_rep.values())
                                           for k in ('dis', 'dio', 'dao')}}
        pm = runlog.packet_metrics(dr.run, d['t_s'], t_end, dr.now)
        d['packets_during_repair'] = {f: {'sent': v['sent'], 'lost': round(v['sent'] * (1 - (v['pdr'] or 0)))}
                                      for f, v in pm.items()}
        aff = set(d['affected'])
        sent = [k for k, v in dr.run.tx.items() if k[1] in aff and d['t_s'] <= v[0] < t_end and v[4] >= 0]
        lost = sum(1 for k in sent if not (dr.run.echo.get(k) and dr.run.echo[k][0] <= dr.now))
        d['packets_of_cut_off_routers'] = {'sent': len(sent), 'lost': lost}
        d['nodes_affected'] = len(d['affected'])
        d['orphan_time_s'] = runlog.stats(list(d['orphan_s'].values()))
        d['repaired'] = d['repair_t_s'] is not None
        d['repaired_e2e'] = d['repair_e2e_t_s'] is not None
        dr.note(f'disruption of {d["phase"]} ({d["do"]}) closed: route repair '
                f'{d["repair_t_s"]} s, end to end {d["repair_e2e_t_s"]} s'
                + (' (scenario ended first)' if at_end else ''),
                'disruption_closed', phase=d['phase'], do=d['do'], repair_t_s=d['repair_t_s'],
                repair_e2e_t_s=d['repair_e2e_t_s'])


# What follows is called with the scenario driver as dr (or self): the defaults
# of the adapter's hooks of the same names (stacks.Adapter), for every stack.

def leave(dr, nodes):
    dr.node(compress_ids(nodes), 'iface down')


def rejoin(dr, nodes):
    dr.node(compress_ids(nodes), 'iface up')


# The load: the programs' generator (app_wsbrd/app_load.c), set by commands

def load_stop(dr):
    dr.node('all', 'load stop')


def load_members(dr, nodes):
    """Only routers with a route now take part (a parent chain to the border
    router, from the samples select() just asked for): one cut off by a
    failure would only lower the delivery ratio."""
    par = {n: p for n, p in dr.run.parents(dr.now).items() if n not in dr.killed}
    dep = runlog.depths(par)
    if not any(v is not None for k, v in dep.items() if k):
        return nodes, []
    return [n for n in nodes if dep.get(n) is not None], [n for n in nodes if dep.get(n) is None]


def load_args(dr, load, rate, interval, members, everyone):
    return ' '.join([f'flows={",".join(load["flows"])}', f'interval_s={interval:.6f}',
                     f'down_interval_s={interval:.6f}', f'mcast_interval_s={1 / rate:.6f}',
                     f'p2p_interval_s={interval:.6f}', f'payload={load["payload_b"]}',
                     f'dist={load["dist"]}', f'echo={"true" if load["echo"] else "false"}',
                     'jitter_s=-1', 'after_ready_s=-1',
                     f'nodes={"all" if everyone else compress_ids(members)}', f'step={dr.step}'])


def load_set(dr, n=None):
    if n is None:
        dr.node('all', 'load set ' + dr.load_args)
    elif n not in getattr(dr.run, 'if_nodes', ()):      # a client of the radio interface takes no Wi-SUN command
        dr.node(str(n), 'load set ' + dr.load_args)


# The core's metrics, read from the nodes' lines (NET1) and packets (runlog)

def core_metrics(self, m, t_from, t_to, t_eval, sets):
    """The traffic, queue and mesh metrics over packets sent in [t_from, t_to), added to m."""
    if 'traffic' in sets:
        m['flows'] = runlog.packet_metrics(self.run, t_from, t_to, t_eval)
    if 'queues' in sets or 'mesh' in sets:
        nd = runlog.net_delta(self.run, t_from, t_eval)
        routers = [n for n in nd if n != 0]
        if 'queues' in sets:
            cca = sum(d['mac_cca_att'] for d in nd.values())
            peak_node, peak = queue_peak(nd)
            m['queues'] = {
                'mean_max': peak, 'mean_max_node': peak_node,
                'now_max': max((d['mac_q_now'] + d['al_q_now'] for d in nd.values()), default=None),
                'drops': sum(d['red_drop'] for d in nd.values()),
                'retries_per_frame': runlog.retries_per_frame(nd.values()),
                'retries': sum(d['retries'] for d in nd.values()),
                'give_up': sum(d['give_up'] for d in nd.values()),
                'cca_fail_rate': sum(d['mac_cca_fail'] for d in nd.values()) / cca if cca else None,
                'per_node': {str(k): {x: (round(y, 4) if isinstance(y, float) else y) for x, y in d.items()
                                      if x not in ('parent', 'rank', 'dag_rank')} for k, d in nd.items()},
            }
        if 'mesh' in sets:
            par = {n: nd[n]['parent'] for n in routers if n not in self.killed}
            dep = runlog.depths(par)
            hops = [dep.get(n) for n in par]
            ch = runlog.children(par)
            m['mesh'] = {
                'routers': len(par),
                'joined_fraction': joined_fraction(par, dep),
                'orphans': sum(1 for h in hops if h is None),
                'max_hops': max((h for h in hops if h is not None), default=None),
                'hops_histogram': {str(h): hops.count(h) for h in sorted({h for h in hops if h is not None})},
                'max_children': max((len(v) for v in ch.values()), default=0),
                'parent_changes': parent_changes(self, t_from, t_eval),
                'control_messages': {k: sum(nd[n].get('ctl_' + k, 0) for n in nd) for k in ('dis', 'dio', 'dao')},
                'parents': {str(k): v for k, v in par.items()},
            }
            t_tree, tree = self.run.br_tree(t_eval)
            m['mesh']['br_table_size'] = len(tree) if t_tree is not None else None


def core_value(m, top, sub, flow, hop):
    if top in ('pdr', 'rtt', 'latency', 'offered_pps', 'delivered_pps'):
        f = (m.get('flows') or {}).get(flow)
        if not f:
            return None
        if top == 'pdr':
            return f.get('pdr')
        if top in ('offered_pps', 'delivered_pps'):
            return f.get(top)
        st = f['rtt_ms' if top == 'rtt' else 'latency_ms']
        if hop is not None:
            st = f['rtt_ms_by_hops' if top == 'rtt' else 'latency_ms_by_hops'].get(str(hop), {'n': 0})
        key = sub.replace('_ms', '')
        return st.get(key) if st.get('n') else None
    if top == 'queue':
        q = m.get('queues') or {}
        return {'mean_max': q.get('mean_max'), 'now_max': q.get('now_max'), 'drops': q.get('drops')}.get(sub)
    if top == 'mac':
        q = m.get('queues') or {}
        return {'retries_per_frame': q.get('retries_per_frame'), 'give_up': q.get('give_up'),
                'retries': q.get('retries'),
                'cca_fail_rate': q.get('cca_fail_rate')}.get(sub)
    if top == 'mesh':
        return (m.get('mesh') or {}).get(sub)
    return stacks.NotMine


def node_values(dr, pn, t_from, t_to, t_eval, sets):
    if 'traffic' in sets:
        for n, a in runlog.node_packets(dr.run, t_from, t_to, t_eval).items():
            r = a['rtt_ms']
            x = pn.setdefault(n, {'sent': a['sent'], 'lost': a['lost']})
            x.update(sent=a['sent'], lost=a['lost'])
            if a['sent'] >= dr.min_node_samples:        # too few packets: no value
                x.update({'loss': a['loss'], 'pdr': a['pdr'], 'rtt_mean_ms': r.get('mean'),
                          'rtt_p95_ms': r.get('p95'), 'rtt_max_ms': r.get('max')})
    if 'queues' in sets:
        nd = runlog.net_delta(dr.run, t_from, t_eval)
        peaks = runlog.queue_peaks(dr.run, t_from, t_eval)
        for n, d in nd.items():
            pn.setdefault(n, {}).update({'retries': d['retries'], 'retries_per_frame': d['retries_per_frame'],
                                         'uc_frames': d['uc_frames'], 'give_up': d['give_up'],
                                         'drops': d['red_drop'], 'queue_mean': d['mac_q_mean'] + d['al_q_mean'],
                                         'queue_max': peaks.get(n)})


def rank_nodes(dr, rank_by, w):
    if rank_by in ('rtt.mean_ms', 'rtt.max_ms', 'loss'):
        t_to = max(dr.now - dr.drain, 0)
        t_from = max(t_to - w, 0)
        pn = dr.per_node(t_from, t_to, dr.now, {'traffic'})
        dr.rank_sent = {n: x.get('sent') for n, x in pn.items()}
    else:
        t_from = max(dr.now - w, 0)
        t_to = dr.now
        pn = dr.per_node(t_from, t_to, dr.now, {'queues'})
    return pn, t_from, t_to


def parent_changes(self, t_from, t_to):
    """Changes to a new parent seen in the NET1 samples (resolution: their
    times), all routers."""
    seen = 0
    for n in self.run.routers():
        last = None
        for smp in self.run.nodes[n].net:
            if smp['t'] < t_from - 1e-9 or smp['t'] > t_to + 1e-9:
                continue
            p = smp.get('rpl', {}).get('parent')
            if p is None:
                continue        # a new parent counts once, not its loss
            if last is not None and p != last:
                seen += 1
            last = p
    return seen


# The figures of a phase's row of the result's summary (stacks.Stack)

def _fmt(v, nd=1):
    return None if v is None else round(v, nd)


def summary_queues(m, row):
    q = m.get('queues') or {}
    row['retries'] = q.get('retries')
    row['retries_per_frame'] = _fmt(q.get('retries_per_frame'), 4)


def summary_packets(m, row):
    f = (m.get('flows') or {}).get('up') or next(iter((m.get('flows') or {}).values()), None)
    if f:
        row['pdr'] = _fmt(f.get('pdr'), 4)
        row['loss'] = None if f.get('pdr') is None else _fmt(1 - f['pdr'], 4)
        row['rtt_ms'] = {k: _fmt(f['rtt_ms'].get(k)) for k in ('n', 'mean', 'p95', 'max')} if f['rtt_ms']['n'] else None
        row['rtt_ms_by_hops'] = {h: {'n': s['n'], 'mean': _fmt(s.get('mean')), 'p95': _fmt(s.get('p95'))}
                                 for h, s in f['rtt_ms_by_hops'].items()}
        row['offered_pps'] = _fmt(f.get('offered_pps'), 3)


class WisunStack(stacks.Stack):
    id = 'wisun'
    info = {'title': 'Wi-SUN stack (Nanostack)',
            'description': 'Nanostack border router and routers: an application load with echoes (RTT, delivery '
                           'per hop count), RPL routing, the border router\'s routing table',
            'node': 'router', 'root': 'border router'}
    vocab = None            # the core's items (stacks.registry())

    def adapter(self, driver):
        return WisunAdapter(driver)


STACK = WisunStack()
