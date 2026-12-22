#!/usr/bin/env python3
"""Run report of a virtual-time run (docs/TRAFFIC_AND_REPORT.md §5).

usage: report.py <run dir> [--json OUT] [--top N] [--pdr-min R] [--latency-factor F] [--tail S] [--window S] [--quiet]
       report.py --aggregate <run dir>... [--json OUT]

Reads the run directory once (every log streamed once, sim_utils/runlog.py)
and writes report.json (format "wssim-report 1"): run parameters, final
topology, join timeline, application traffic (delivery, RTT and one-way delay
by hop count and by load step, offered against delivered throughput, the
saturation point of a ramp), per-node bottleneck table and the top
bottlenecks, medium totals, power per node and in total, and the scenario's
phases when the run had one. Prints a short summary.

--aggregate: several runs of the same configuration (other seeds): the
median, minimum and maximum of the main figures over the runs.

Options:
  --json OUT          write the report there (default: <run dir>/report.json)
  --top N             bottleneck nodes listed (default 5)
  --pdr-min R         a load step is saturated below this delivery ratio (default 0.99)
  --latency-factor F  ... or when its RTT p95 (one-way p95 without echoes) is
                      F x the first step's (default 3)
  --tail S            packets sent in the last S s of the run are not counted (default 20)
  --window S          length of a row of the time series (report.json "series"; default: the
                      scenario's report.window_s, else 10)
  --quiet             no summary on stdout

Standard library only.
"""
import bisect, json, os, re, statistics, sys, types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runinfo  # noqa: E402
import runlog  # noqa: E402
import topology  # noqa: E402
import stacks  # noqa: E402
from measure import (OUTCOMES, joined_fraction, latest, mean_ma, medium_shares, queue_peak, r4, read_jsonl,  # noqa: E402
                     was_off, window_charge)
from scenario_schema import SERIES_COLUMNS, plot_of, report_of  # noqa: E402

FORMAT = 'wssim-report 1'

def read_info(d):
    """The run's record (runinfo.load) in the words of run_info.txt that the report uses."""
    rec = runinfo.load(d)
    if rec is None:
        return {}
    info = {k: rec[v] for k, v in (('seed', 'seed'), ('nodes', 'nodes'), ('vtime_end', 'vtime_end_s'), ('conf', 'conf'))
            if rec.get(v) is not None}
    for k, v in (('app_opts', 'app_options'), ('sim_opts', 'server_options')):
        if rec.get(v):
            info[k] = ' '.join(rec[v])
    if rec.get('power'):
        info['power'] = rec['power']['profile']
    if (rec.get('inputs') or {}).get('scenario'):
        info['scenario'] = rec['inputs']['scenario']
    return info


def load_settings(app_opts):
    out = {}
    for m in re.finditer(r'-o (load_\w+|stats\w*|queue_limit|log_level)=(\S+)', app_opts or ''):
        out[m.group(1)] = m.group(2)
    return out


def topology_links(d):
    """{(a, b): rssi} of topology.txt's links (both directions)."""
    try:
        return topology.levels(os.path.join(d, 'topology.txt'))
    except OSError:
        return {}


def positions(sim_opts):
    m = re.search(r'--positions[= ](\S+)', sim_opts or '')
    return topology.positions(m.group(1)) if m else {}


def legacy_medium(sim_opts):
    """Whether the run used --medium=legacy: the server prints no line about it."""
    return re.findall(r'(?:^|\s)--medium[= ](\S+)', sim_opts or '')[-1:] == ['legacy']


def simserver(d):
    out = {'outcomes': {}}
    try:
        for line in open(os.path.join(d, 'simserver.log'), errors='replace'):
            m = re.match(r'^medium:\s{2,}([a-z_]+)\s+(\d+)\s*$', line)
            if m:
                out['outcomes'][m.group(1)] = int(m.group(2))
            m = re.match(r'^virtual time: reached ([0-9.]+) s, (\d+) wakes, (\d+) frames sent, (\d+) frames delivered', line)
            if m:
                out.update(reached_s=float(m.group(1)), wakes=int(m.group(2)), frames_sent=int(m.group(3)),
                           frames_delivered=int(m.group(4)))
            m = re.match(r'^virtual time: wall ([0-9.]+) s', line)
            if m:
                out['wall_s'] = float(m.group(1))
            m = re.match(r'^medium: preset (\w+)', line)
            if m:
                out['preset'] = m.group(1)
            # frames destroyed by the loss that does not depend on the link (MEDIUM.md §12.2)
            m = re.match(r'^medium: (\d+) frames destroyed by --medium-loss(-burst|=\S+) ', line)
            if m:
                out.setdefault('destroyed', {})['bursts' if m.group(2) == '-burst' else 'random'] = int(m.group(1))
            m = re.match(r'^medium: (\d+) CCA queries, (\d+) with a frame on air', line)
            if m:
                out['cca_queries'], out['cca_with_frame'] = int(m.group(1)), int(m.group(2))
            if line.startswith('virtual time: end ('):
                out['end_reason'] = line.strip()[len('virtual time: end ('):-1]
    except OSError:
        pass
    sh = medium_shares(out['outcomes'])
    out['loss_share'], out['collision_share'] = r4(sh['loss_share']), r4(sh['collision_share'])
    return out


def power(d):
    try:
        p = json.load(open(os.path.join(d, 'power.json')))
    except (OSError, ValueError):
        return None
    nodes = []
    for n in p['nodes']:
        span = n['check']['run_time_us'] or 1
        ms, rs = n['mcu']['states'], n['radio']['states']
        def q(states, k):
            return states.get(k, {}).get('charge_uc', 0)
        row = {'node': n['node'], 'avg_current_ma': r4(n['avg_current_ma'], 6), 'charge_uc': r4(n['charge_uc'], 1),
               'energy_mj': r4(n.get('energy_mj'), 3),
               'time_share': {'mcu_active': r4(ms['active']['time_us'] / span, 6),
                              'radio_listen': r4(rs['listen']['time_us'] / span, 6),
                              'radio_receive': r4(rs['receive']['time_us'] / span, 6),
                              'radio_tx': r4(rs['tx']['time_us'] / span, 6)},
               'charge_share': {}}
        tot = n['charge_uc'] or 1
        for k in ('active', 'sleep', 'deep_sleep'):
            row['charge_share']['mcu_' + k] = r4(q(ms, k) / tot)
        for k in ('listen', 'receive', 'tx', 'idle', 'off'):
            row['charge_share']['radio_' + k] = r4(q(rs, k) / tot)
        if n.get('battery'):
            row['battery_life_years'] = n['battery'].get('life_years')
        nodes.append(row)
    routers = [x['avg_current_ma'] for x in nodes if x['node'] != 0]
    return {'run_time_s': p['run_time_us'] / 1e6, 'profiles': [x['name'] for x in p['profiles']], 'nodes': nodes,
            'totals': {'routers_mean_ma': r4(statistics.mean(routers), 6) if routers else None,
                       'routers_max_ma': r4(max(routers), 6) if routers else None,
                       'network_charge_c': r4(sum(x['charge_uc'] for x in nodes) / 1e6, 6)}}


class Series:
    """The rows of report.json "series" (docs/TRAFFIC_AND_REPORT.md §5.6):
    the main flow's packets, the NET1 samples, the medium's counters and the
    power snapshots, over any interval."""

    def __init__(self, d, run, routers, end_s, off=None):
        self.run, self.routers, self.end_s = run, set(routers), end_s
        # nodes a scenario switched off: not counted in the power of a window they were off in
        self.off = {int(k): v for k, v in (off or {}).items()}
        # the packets by send time, once (each row takes its slice)
        self.tx = sorted(run.tx.items(), key=lambda kv: kv[1][0])
        self.tx_t = [v[0] for _, v in self.tx]
        smp = read_jsonl(os.path.join(d, 'series_samples.jsonl'))
        self.ctr = sorted((x['t_s'], x) for x in smp)
        snaps = read_jsonl(os.path.join(d, 'power_snap.jsonl'))
        self.snaps = sorted(((x['t_us'] / 1e6, x) for x in snaps), key=lambda kv: kv[0])
        flows = {k[0] for k in run.tx}
        self.flow = 'up' if 1 in flows or not flows else runlog.FLOW_NAMES.get(min(flows), str(min(flows)))

    def row(self, a, b):
        r = {k: None for k in SERIES_COLUMNS}
        r.update(t_start_s=round(a, 3), t_end_s=round(b, 3), t_mid_s=round((a + b) / 2, 3))
        sub = runlog.Run.__new__(runlog.Run)
        sub.__dict__.update(self.run.__dict__)
        sub.tx = dict(self.tx[bisect.bisect_left(self.tx_t, a):bisect.bisect_left(self.tx_t, b)])
        f = runlog.packet_metrics(sub, a, b, self.end_s, flows=[self.flow]).get(self.flow)
        if f and f['sent']:
            r['offered_pps'] = r4(f['offered_pps'])
            r['delivered_pps'] = r4(f['delivered_pps'])
            r['pdr'] = r4(f['pdr'])
            r['loss'] = r4(1 - f['pdr']) if f['pdr'] is not None else None
            for k in ('min', 'mean', 'p95', 'max'):
                r[f'rtt.{k}_ms'] = r4(f['rtt_ms'].get(k), 2)
            for k in ('mean', 'p95'):
                r[f'latency.{k}_ms'] = r4(f['latency_ms'].get(k), 2)
        nd = runlog.net_delta(self.run, a, b)
        if nd:
            r['mac.retries'] = sum(x['retries'] for x in nd.values())
            r['mac.retries_per_frame'] = r4(runlog.retries_per_frame(nd.values()))
            r['queue.mean_max'] = r4(queue_peak(nd)[1])
            par = {n: x['parent'] for n, x in nd.items() if n in self.routers}
            r['mesh.joined_fraction'] = r4(joined_fraction(par, runlog.depths(par)))
        ca, cb = latest(self.ctr, a), latest(self.ctr, b)
        if cb and cb is not ca and cb['t_s'] > a:
            c0 = (ca or {}).get('counters', {})
            c1 = cb['counters']
            sh = medium_shares({k: c1.get(k, 0) - c0.get(k, 0) for k in OUTCOMES})
            r['medium.collisions'], r['medium.collision_share'] = sh['collisions'], r4(sh['collision_share'])
        sa, sb = latest(self.snaps, a), latest(self.snaps, b)
        if sb and sb is not sa and sb['t_us'] / 1e6 > a:
            span, charge = window_charge(sa, sb, from_zero=True)
            per = {n: mean_ma(q[0], span) for n, q in charge.items() if not was_off(self.off.get(n, []), a, b)}
            rt = [(v, n) for n, v in per.items() if n != 0]
            if rt:
                r['power.min_ma'] = r4(min(rt)[0])
                r['power.mean_ma'] = r4(sum(v for v, _ in rt) / len(rt))
                mx = max(rt, key=lambda x: (x[0], -x[1]))
                r['power.max_ma'], r['power.max_node'] = r4(mx[0]), mx[1]
            if 0 in per:
                r['power.br_ma'] = r4(per[0])
        return r


def build_series(d, run, routers, end_s, scen, window_s):
    sr = Series(d, run, routers, end_s, (scen or {}).get('off_intervals'))
    phases = (scen or {}).get('phases') or []

    def step_at(t):
        for ph in phases:
            a = (ph.get('start') or {}).get('t_s')
            b = (ph.get('end') or {}).get('t_s')
            if a is not None and b is not None and a <= t < b and not ph.get('skipped'):
                return ph
        return None
    windows = []
    k = 0
    while k * window_s < end_s - 1e-9:
        a, b = k * window_s, min((k + 1) * window_s, end_s)
        r = sr.row(a, b)
        ph = step_at((a + b) / 2)
        r['step_index'] = ph.get('step', ph.get('index')) if ph else None
        r['step_name'] = ph.get('step_name', ph.get('name')) if ph else None
        r['phase'] = ph['name'] if ph else None
        windows.append(r)
        k += 1
    steps = []
    for ph in phases:
        if ph.get('skipped'):
            continue
        base = {'step_index': ph.get('step', ph.get('index')), 'step_name': ph.get('step_name', ph['name']),
                'phase': ph['name']}
        if ph.get('iterations'):
            levels = {}
            for it in ph['iterations']:
                m = it.get('metrics') or {}
                lv = levels.setdefault(it['step_tag'], {'a': m.get('t_from_s', it['t_s']), 'b': m.get('t_to_s'),
                                                        'rate': it['rate_pps'], 'iteration': it['iteration']})
                lv['b'] = m.get('t_to_s', lv['b'])
            for tag, lv in levels.items():
                if lv['b'] is None or lv['b'] <= lv['a']:
                    continue
                r = sr.row(lv['a'], lv['b'])
                r.update(base, label=f'{ph["name"]} at {lv["rate"]:.4g} packets/s', iteration=lv['iteration'],
                         rate_pps=r4(lv['rate']), kind='level')
                steps.append(r)
            continue
        m = ph.get('metrics') or {}
        a = m.get('t_from_s', (ph.get('start') or {}).get('t_s'))
        b = (ph.get('end') or {}).get('t_s')
        if a is None or b is None or b <= a:
            continue
        r = sr.row(a, b)
        r.update(base, label=ph['name'], iteration=None, rate_pps=r4(((ph.get('load') or {}).get('rate_pps'))),
                 kind='phase')
        steps.append(r)
    cols = {k: {'unit': v[0], 'title': v[1], 'description': v[2]} for k, v in SERIES_COLUMNS.items()}
    return {'window_s': window_s, 'flow': sr.flow, 'columns': cols, 'windows': windows, 'steps': steps}


def resolve_plots(plots, series):
    out = []
    cols = series['columns']
    for pl in map(plot_of, plots or []):
        ys = pl['y'] if isinstance(pl['y'], list) else [pl['y']]
        pts = pl['points']
        rows = series.get(pts) or []
        if pl.get('steps'):
            rows = [r for r in rows if r.get('step_name') in pl['steps']]
        kind = pl['kind']
        ser = []
        for y in ys:
            p = [(r[pl['x']], r[y], r.get('label') or r.get('step_name')) for r in rows
                 if r.get(pl['x']) is not None and r.get(y) is not None]
            if kind == 'line':
                p.sort(key=lambda x: x[0])
            ser.append({'column': y, 'title': cols[y]['title'], 'unit': cols[y]['unit'],
                        'points': [[x, v] for x, v, _ in p], 'labels': [lb for _, _, lb in p]})
        title = pl.get('title') or (', '.join(cols[y]['title'] for y in ys) + ' against ' + cols[pl['x']]['title'])
        out.append({'title': title, 'x': {'column': pl['x'], 'title': cols[pl['x']]['title'],
                                         'unit': cols[pl['x']]['unit']},
                    'y': [{'column': y, 'title': cols[y]['title'], 'unit': cols[y]['unit']} for y in ys],
                    'points': pts, 'kind': kind, 'steps': pl.get('steps'), 'series': ser})
    return out


def scenario_result(d):
    """The result of the run's scenario, or None."""
    try:
        with open(os.path.join(d, 'scenario_result.json')) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def stack_of_run(scen):
    """The stack of a run, from its scenario_result() (None: Wi-SUN). A stack that is not installed: the defaults."""
    sid = (scen or {}).get('stack', stacks.DEFAULT)
    return stacks.Stack() if sid == stacks.DEFAULT else stacks.get(sid) or stacks.Stack()


def report(d, top=5, pdr_min=0.99, lat_factor=3.0, tail=20.0, window_s=None):
    info = read_info(d)
    run = runlog.Run(d)
    run.update()
    srv = simserver(d)
    end_s = srv.get('reached_s') or float(info.get('vtime_end', 0) or 0)
    scen = scenario_result(d)
    routers = run.routers()
    rep = {'format': FORMAT, 'run_dir': os.path.abspath(d)}
    ls = load_settings(info.get('app_opts'))
    rep['run'] = {'seed': int(info.get('seed', 1)), 'nodes': int(info.get('nodes') or 0),
                  'routers': len(routers), 'virtual_s': end_s, 'vtime_end_s': float(info.get('vtime_end', 0) or 0),
                  'end_reason': srv.get('end_reason'), 'wall_s': srv.get('wall_s'), 'conf': info.get('conf'),
                  'medium_preset': 'legacy' if legacy_medium(info.get('sim_opts')) else srv.get('preset'),
                  'sim_opts': info.get('sim_opts'),
                  'power_profile': info.get('power'), 'load': ls,
                  'scenario': info.get('scenario')}

    data = types.SimpleNamespace(dir=d, run=run, info=info, load=ls, server=srv, scenario=scen, end_s=end_s, routers=routers,
                                 links=topology_links(d), positions=positions(info.get('sim_opts')), top=top,
                                 pdr_min=pdr_min, lat_factor=lat_factor, tail=tail)
    rep.update(stack_of_run(scen).report_sections(data))
    rep['medium'] = srv
    rep['power'] = power(d)
    if scen:
        rep['scenario'] = {'name': scen.get('scenario'), 'status': scen.get('status'), 'summary': scen.get('summary'),
                           'phases': scen.get('phases'), 'events': scen.get('events'), 'labels': scen.get('labels'),
                           'user_steps': scen.get('user_steps')}
    # ---- time series and plots
    doc = {}
    try:
        doc = json.load(open(os.path.join(d, 'scenario.json')))
    except (OSError, ValueError):
        pass
    if window_s is None:
        window_s = report_of(doc)['window_s']
    rep['series'] = None
    rep['plots'] = []
    if rep.get('traffic') is not None or scen or os.path.exists(os.path.join(d, 'power_snap.jsonl')):
        rep['series'] = build_series(d, run, routers, end_s, scen, window_s)
        rep['plots'] = resolve_plots(doc.get('plots'), rep['series'])
    return rep


def summary(rep):
    lines = [f'run {rep["run_dir"]}: seed {rep["run"]["seed"]}, {rep["run"]["routers"]} routers, '
             f'{rep["run"]["virtual_s"]} s virtual, {rep["run"]["wall_s"]} s wall']
    lines += stack_of_run(scenario_result(rep['run_dir'])).report_lines(rep)
    m = rep['medium']
    lines.append(f'medium: {m.get("frames_sent")} frames, loss share {m.get("loss_share")}, collisions {m.get("collision_share")}')
    if rep['power']:
        lines.append(f'power: routers mean {rep["power"]["totals"]["routers_mean_ma"]} mA, max '
                     f'{rep["power"]["totals"]["routers_max_ma"]} mA')
    sc = rep.get('scenario')
    if sc:
        lines.append(f'scenario {sc["name"]}: {sc["status"]}')
        for p in sc['summary']['phases']:
            lines.append(f'  {p["name"]}: {p.get("start_s")}-{p.get("end_s")} s; PDR {p.get("pdr")}; RTT {p.get("rtt_ms")}'
                         + (f'; capacity {p["capacity"]["capacity_pps"]} pkt/s' if p.get('capacity') else '')
                         + (f'; disruptions {p["disruptions"]}' if p.get('disruptions') else ''))
    return '\n'.join(lines)


def aggregate(dirs):
    reps = []
    for d in dirs:
        p = os.path.join(d, 'report.json')
        reps.append(json.load(open(p)) if os.path.exists(p) else report(d))
    def agg(vals):
        v = [x for x in vals if x is not None]
        return {'n': len(v), 'median': r4(statistics.median(v)), 'min': r4(min(v)), 'max': r4(max(v))} if v else {'n': 0}
    flows = set()
    for r in reps:
        flows |= set(((r.get('traffic') or {}).get('flows') or {}).keys())
    out = {'format': 'wssim-report-aggregate 1', 'runs': [r['run_dir'] for r in reps],
           'seeds': [r['run']['seed'] for r in reps],
           'join_ready_median_s': agg([(r.get('join') or {}).get('ready_median_s') for r in reps]),
           'join_last_ready_s': agg([(r.get('join') or {}).get('last_ready_s') for r in reps]),
           'max_hops': agg([(r.get('topology') or {}).get('max_hops') for r in reps]),
           'retries_per_frame': agg([(r.get('network') or {}).get('retries_per_frame') for r in reps]),
           'queue_drops': agg([(r.get('network') or {}).get('queue_drops') for r in reps]),
           'flows': {}}
    for fl in sorted(flows):
        fs = [((r.get('traffic') or {}).get('flows') or {}).get(fl) for r in reps]
        fs = [f for f in fs if f]
        hops = sorted({h for f in fs for h in f['rtt_ms_by_hops']}, key=int)
        out['flows'][fl] = {'pdr': agg([f['pdr'] for f in fs]),
                            'rtt_mean_ms': agg([f['rtt_ms'].get('mean') for f in fs]),
                            'rtt_p95_ms': agg([f['rtt_ms'].get('p95') for f in fs]),
                            'rtt_mean_ms_by_hops': {h: agg([f['rtt_ms_by_hops'].get(h, {}).get('mean') for f in fs])
                                                    for h in hops}}
    caps = [((r.get('traffic') or {}).get('saturation') or {}).get('capacity_offered_pps') for r in reps]
    out['capacity_offered_pps'] = agg(caps)
    sc = [p.get('capacity', {}).get('capacity_pps') for r in reps if r.get('scenario')
          for p in r['scenario']['summary']['phases'] if p.get('capacity')]
    if sc:
        out['scenario_capacity_pps'] = agg(sc)
    pw = [r['power']['totals']['routers_mean_ma'] for r in reps if r.get('power')]
    if pw:
        out['power_routers_mean_ma'] = agg(pw)
    return out


def main(argv):
    args, opts = [], {'--top': '5', '--pdr-min': '0.99', '--latency-factor': '3', '--tail': '20', '--window': None}
    it = iter(argv)
    quiet = agg = False
    out = None
    for a in it:
        if a in ('-h', '--help'):
            print(__doc__)
            return 0
        if a == '--quiet':
            quiet = True
        elif a == '--aggregate':
            agg = True
        elif a == '--json':
            out = next(it)
        elif a in opts:
            opts[a] = next(it)
        else:
            args.append(a)
    if not args:
        print(__doc__, file=sys.stderr)
        return 2
    if agg:
        rep = aggregate(args)
        js = json.dumps(rep, indent=1)
        if out:
            open(out, 'w').write(js + '\n')
        if not quiet:
            print(js)
        return 0
    rep = report(args[0], int(opts['--top']), float(opts['--pdr-min']), float(opts['--latency-factor']),
                 float(opts['--tail']), float(opts['--window']) if opts.get('--window') else None)
    out = out or os.path.join(args[0], 'report.json')
    with open(out, 'w') as f:
        json.dump(rep, f, indent=1)
    if not quiet:
        print(summary(rep))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
