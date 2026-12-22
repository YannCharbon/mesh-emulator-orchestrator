# SPDX-License-Identifier: Apache-2.0
"""Selections, conditions and steps in plain words, for the plan and the run's log."""
from scenario_vocab import RANK_ALIASES, RANK_METRICS
from scenario_defaults import rate_of, relative_of, selector_of
from scenario_model import installed
from scenario_entries import condition_of, params_of


def fmt_value(v, unit):
    """A value with its unit in words: ratios as percentages."""
    if v is None:
        return 'unknown'
    if unit == 'ratio':
        return f'{100 * v:g} %'
    if unit in ('', None):
        return f'{v:g}'
    return f'{v:g} {unit}'


def _times(f):
    return {1: 'the same as', 2: 'twice', 3: 'three times'}.get(f, f'{f:g} times')


def sel_words(sel):
    """A node selection in plain words."""
    if not isinstance(sel, dict):
        return 'the nodes'
    sel = selector_of(sel)
    k = sel['select']
    hop = sel['hop'] if k in ('hop', 'br_children') else None
    adj = f'hop-{hop} ' if hop else ''
    among = {'id': f'node {sel.get("id")}', 'ids': f'nodes {", ".join(str(x) for x in sel.get("ids") or [])}',
             'all': 'the routers', 'hop': f'the hop-{hop} routers', 'br_children': 'the hop-1 routers',
             'ancestor': f'the hop-{sel.get("hop")} router on the path of node {sel.get("of")}',
             'storey': f'the routers on storey {sel.get("storey")}', 'area': 'the routers in the given area',
             'step': f'the nodes switched off in step "{sel.get("step")}"',
             'label': f'the nodes labelled "{sel.get("label")}"', 'deepest': 'the deepest routers'}.get(k, 'the nodes')
    pick, n = sel['pick'], sel['count']
    if k == 'deepest' and pick in ('first', 'random'):
        return ('the deepest router' if n == 1 else f'the {n} deepest routers') + \
            (', drawn at random among equals' if pick == 'random' else '')
    if pick == 'all':
        return 'every router' if k == 'all' else among
    rb = RANK_ALIASES.get(sel.get('rank_by'), sel.get('rank_by'))
    unit, title = RANK_METRICS.get(rb, ('', rb or ''))[:2]
    w = f' over the last {sel["rank_window_s"]:g} s' if rb not in (None, 'subtree', 'children') else ''
    rest = '' if k in ('all', 'hop', 'br_children') else f' among {among}'
    if pick == 'top':
        return (f'the {adj}router with the highest {title}{w}' if n == 1 else
                f'the {n} {adj}routers with the highest {title}{w}') + rest
    if pick == 'top_fraction':
        return f'the highest {100 * (sel.get("fraction") or 0):g} % of {among} by {title}{w}'
    if pick == 'above':
        return f'{among} whose {title}{w} is at least {fmt_value(sel.get("value"), unit)}'
    if pick in ('largest_subtree', 'most_children'):
        what = 'the largest subtree' if pick == 'largest_subtree' else 'the most children'
        return (f'the {adj}router with {what}' if n == 1 else f'the {n} {adj}routers with {what}') + rest
    if pick == 'random':
        return f'{"one router" if n == 1 else f"{n} routers"} drawn at random among {among}'
    if pick == 'fraction':
        return f'{100 * (sel.get("fraction") or 0):g} % of {among}, drawn at random'
    if pick == 'first':
        return f'the {"lowest ID" if n == 1 else f"{n} lowest IDs"} among {among}'
    return among


_sel_words = sel_words        # its name before interface 1 declared it (docs/SCENARIOS.md §13.4)

_OPS = {'>=': 'reaches', '>': 'exceeds', '<=': 'is at most', '<': 'falls below', '==': 'equals'}


def cond_words(c, start=True):
    """A condition in plain words."""
    if not isinstance(c, dict):
        return 'right after the previous step' if start else 'after 60 s'
    if 'after_s' in c and 'is' not in c:
        return f'after {c["after_s"]:g} s'
    c = condition_of(c)
    tables = installed()
    k = c['is']
    if k == 'immediately':
        return 'right after the previous step' if start else 'at once'
    if k == 'time':
        return f'at {c.get("t_s"):g} s of virtual time'
    if k == 'elapsed':
        return f'{c.get("s"):g} s after the previous step' if start else f'after {c.get("s"):g} s'
    if k == 'formed':
        if c.get('nodes'):
            who, verb = sel_words(c['nodes']), 'are'
        elif c['fraction'] >= 1:
            who, verb = 'every router', 'is'
        else:
            who, verb = f'{100 * c["fraction"]:g} % of the routers', 'are'
        state = 'joined' if c['milestone'] == 'operational' else 'ready'
        txt = f'when {who} {verb} {state} and in the border router\'s routing table'
        if c.get('stable_s'):
            txt += f', with no parent change for {c["stable_s"]:g} s'
        return txt
    if k == 'node_event':
        ev = {'joined': 'joined', 'parent_changed': 'changed parent', 'parent_lost': 'lost their parent',
              'restarted': 'restarted'}.get(c.get('event'), c.get('event'))
        return f'when {sel_words(c.get("nodes"))} {ev}'
    if k == 'repaired':
        return 'when the mesh is repaired' + (' end to end' if c.get('e2e') else '')
    if k in tables.condition_words:
        return tables.condition_words[k](c, start)
    if k == 'metric':
        m = c.get('metric')
        unit = tables.metrics.get(m, ('',))[0]
        title = tables.metric_titles.get(m, m)
        if c.get('over') == 'worst_node':
            title += ' of the worst router'
        op = c['op']
        if 'relative_to' in c:
            r = relative_of(c['relative_to'])
            rm = r.get('metric', m)
            ref = 'that' if rm == m else tables.metric_titles.get(rm, rm).replace('the ', '', 1)
            thr = f'{_times(r["factor"])} {ref} of step "{r.get("phase")}"'
        else:
            thr = fmt_value(c.get('value'), unit)
        return f'when {title} over the last {c["window_s"]:g} s {_OPS.get(op, op)} {thr}'
    if k in ('all', 'any'):
        parts = [cond_words(x, start) for x in c.get('of', [])]
        parts = [x[5:] if x.startswith('when ') else x for x in parts]
        return 'when ' + (' and ' if k == 'all' else ', or ').join(parts)
    return k


def phase_title(p):
    """What a phase does, in plain words."""
    tables = installed()
    b = p.get('x_block')
    acts = []
    for a in p.get('actions') or []:
        do = a.get('do')
        if do == 'kill':
            acts.append(f'switch off {sel_words(a.get("nodes"))}')
        elif do == 'restart':
            acts.append(f'switch back on {sel_words(a.get("nodes"))}')
        elif do == 'interferer_add':
            acts.append('add an external interferer')
        elif do == 'interferer_remove':
            acts.append('remove every interferer' if a.get('name') == 'all' else 'remove the interferer')
        elif do == 'leave':
            acts.append(f'take {sel_words(a.get("nodes"))} off the network (interface down)')
        elif do == 'cut_links':
            acts.append(f'cut every link of {sel_words(a.get("nodes"))}')
        elif do == 'degrade_links':
            acts.append(f'weaken every link of {sel_words(a.get("nodes"))}')
        elif do == 'partition':
            acts.append('split the network in two')
        elif do == 'mark':
            acts.append('write a mark in the logs')
        elif do in tables.action_words:
            acts.append(tables.action_words[do](a))
    if b == 'formed':
        return 'Wait for the network to form'
    if b in tables.block_titles:
        return tables.block_titles[b](p)
    if b == 'probe' or (b in ('capacity', 'capacity_check') and 'repeat' not in p):
        return 'Light-load baseline: RTT, one-way delay and delivery ratio per hop count'
    if 'repeat' in p:
        return 'Raise the load until saturation'
    if b == 'interference' and not acts:
        return 'Reference measurement at the same load without the interferer'
    load = p.get('load')
    txt = '; '.join(acts)
    if isinstance(load, dict) and 'rate_of' in load:
        r = rate_of(load)
        rm = r['metric']
        what = 'capacity' if rm == 'capacity_pps' else tables.metric_titles.get(rm, rm).replace('the ', '', 1)
        txt += (', ' if txt else '') + f'at {100 * r["factor"]:g} % of the {what} measured in step ' \
                                       f'"{r.get("phase")}"'
    elif load == 'off':
        txt += (', ' if txt else '') + 'load off'
    elif isinstance(load, dict):
        txt += (', ' if txt else '') + 'new load'
    return (txt[:1].upper() + txt[1:]) if txt else 'Measure'


def step_title(p):
    """The title of a user's step (a block entry or a hand-written phase)."""
    if not isinstance(p, dict):
        return None
    if p.get('use') == 'node_outage':
        return {'off_then_on': 'Switch nodes off, then back on', 'on': 'Switch nodes back on'}.get(
            params_of('node_outage', p)['mode'], 'Switch nodes off')
    if p.get('use') in installed().blocks:
        return installed().blocks[p['use']]['title']
    return p.get('name')
