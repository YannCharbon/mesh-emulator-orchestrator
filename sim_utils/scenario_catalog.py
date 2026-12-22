# SPDX-License-Identifier: Apache-2.0
"""What the tools that write scenarios read: the JSON Schema of a file (docs/scenario.schema.json) and the vocabulary per
stack (scenario.py --catalog).
"""
import copy

import stacks

from scenario_vocab import (FORMAT, MEASURE_SETS, METRICS, METRIC_TITLES, PER_NODE, RANKED_PICKS, RANK_METRICS, SERIES_COLUMNS,
                            _ACTION_INFO, _COND_INFO, _PICK_FIELDS, _SELECT_FIELDS)
from scenario_fields import ACTION, CONDITION, COND_PROPS, PHASE, PLOT, REL, REPORT, S, SELECTOR, SETTINGS, obj
from scenario_defaults import phase_defaults
from scenario_blocks import BLOCKS, name_default

_CORE = {}              # the core's own schema, before any plugin (freeze_core)


def freeze_core():
    """Keep the core's own schema (before any plugin): a file without
    "stack" is checked against it (legacy_schema)."""
    sch = copy.deepcopy(schema())
    sch['properties'].pop('stack', None)
    _CORE['legacy'] = sch


def _plain(x):
    """A field's schema for the catalog: selectors and references named, not expanded."""
    if not isinstance(x, dict):
        return x
    if x is SELECTOR or x.get('$ref') == '#/$defs/selector':
        out = {'type': 'selector', 'title': x.get('title', SELECTOR['title']),
               'description': x.get('description', SELECTOR['description'])}
        if 'x-default' in x:
            out['x-default'] = x['x-default']
        return out
    if x is REL:
        return {'type': 'relative', 'title': REL['title'], 'description': REL['description']}
    if x.get('$ref') == '#/$defs/condition':
        return {'type': 'condition', 'description': x.get('description', '')}
    out = {}
    for k, v in x.items():
        if k in ('allOf', 'properties', 'additionalProperties', 'required'):
            continue
        out[k] = _plain(v) if isinstance(v, dict) else v
    return out


def catalog(stack=None):
    """The vocabulary of every stack (or one), for the tools that write
    scenarios (scenario.py --catalog): blocks with their parameters,
    actions, conditions, node events, selectors, picks, rankings, metrics,
    measurement sets, settings, and the fields of a hand-written phase."""
    reg = stacks.registry()
    out = {'format': 'wssim-scenario-catalog 1', 'default_stack': stacks.DEFAULT, 'stacks': {}}
    for s in ([stack] if stack else list(reg)):
        st = reg[s]
        v = st.vocab
        text = st.text

        def title(px, key):
            t = st.title(key, None)
            if t is not None:
                px['title'] = t
        c = {'title': st.info['title'], 'description': st.info['description'],
             'node': st.info['node'], 'root': st.info['root']}
        blocks = {}
        for name in v['blocks']:
            b = BLOCKS[name]
            allowed = v['block_params'].get(name)
            params = {}
            for k, x in b['params'].items():
                if allowed is not None and k not in allowed:
                    continue
                px = _plain(x)
                px['description'] = text((name, k), px.get('description', ''))
                title(px, (name, k))
                params[k] = px
            blocks[name] = {'title': b['title'], 'description': text(('block', name), b['doc']),
                            'parameters': params, 'required': b.get('required', []),
                            'hidden': bool(b.get('legacy')), 'legacy': b.get('legacy'),
                            'name_default': name_default(name)}
            if name == 'node_outage':
                blocks[name]['conditional_required'] = {'mode=on': ['of_step']}
        c['blocks'] = blocks
        props = ACTION['properties']
        c['actions'] = {a: {'title': _ACTION_INFO[a][0], 'description': _ACTION_INFO[a][1],
                            'required': _ACTION_INFO[a][2],
                            'fields': {f: _plain(props[f]) for f in _ACTION_INFO[a][2] + _ACTION_INFO[a][3]}}
                        for a in v['actions']}
        cf = v['condition_fields']
        c['conditions'] = {}
        for k in v['conditions']:
            ctitle, desc, fields = _COND_INFO[k]
            fields = [f for f in fields if cf is None or f in cf]
            flds = {}
            for f in fields:
                px = _plain(COND_PROPS[f])
                if f == 'metric':                 # the stack's own metrics only
                    px['enum'] = [m for m in px['enum'] if m in v['metrics']]
                d = text(('cond', f), None)
                if d is not None:
                    px['description'] = d
                title(px, ('cond', f))
                flds[f] = px
            c['conditions'][k] = {'title': ctitle, 'description': text(('condition', k), desc), 'fields': flds}
        c['node_events'] = {e: st.title(('event', e), {'joined': 'Joined', 'parent_changed': 'Changed parent',
                                                      'parent_lost': 'Lost its parent',
                                                      'restarted': 'Restarted by the scenario'}[e])
                            for e in v['node_events']}
        titles = SELECTOR['properties']['select']['x-enum-titles']
        sp = SELECTOR['properties']
        c['selectors'] = {k: {'title': st.title(('select', k), titles.get(k, k)),
                              'hidden': k == 'label',
                              'fields': {f: _plain(sp[f]) for f in _SELECT_FIELDS[k]}} for k in v['selects']}
        pt = sp['pick']['x-enum-titles']
        c['picks'] = {k: {'title': pt.get(k, k), 'fields': _PICK_FIELDS[k],
                          'ranked': k in RANKED_PICKS} for k in v['picks']}
        c['rank_by'] = {k: {'unit': RANK_METRICS[k][0], 'title': RANK_METRICS[k][1][:1].upper() + RANK_METRICS[k][1][1:],
                            'description': RANK_METRICS[k][2]} for k in v['rank_by'] if k in RANK_METRICS}
        c['metrics'] = {m: {'unit': METRICS[m][0], 'title': METRIC_TITLES.get(m, m),
                            'description': text(('metric', m), METRICS[m][1]), 'set': METRICS[m][2],
                            'worse': METRICS[m][3], 'per_node': PER_NODE.get(m)} for m in v['metrics']}
        c['measure_sets'] = {x: text(('set', x), MEASURE_SETS[x]) for x in v['sets']}
        defaults = st.defaults
        c['settings'] = {}
        for k in v['settings']:
            px = _plain(SETTINGS['properties'][k])
            px['description'] = text(('settings', k), px.get('description', ''))
            if k in defaults:
                px['default'] = defaults[k]
            c['settings'][k] = px
        c['phase_fields'] = v['phase_fields']
        c['phase_defaults'] = phase_defaults(st)
        c['top_level'] = v['top_level']
        out['stacks'][s] = c
    return out


def block_schema():
    alts = []
    for name, b in BLOCKS.items():
        props = {'use': S('string', 'Block', b['doc'], enum=[name]),
                 'name': S('string', 'Name', 'Unique name of the step, used by later steps', **{'x-default': name_default(name)})}
        props.update(b['params'])
        kw = {}
        if b.get('legacy'):
            kw = {'x-hidden': True, 'x-legacy': f'kept for older files; the builder uses {b["legacy"]}'}
        if b.get('rules'):
            kw['allOf'] = b['rules']
        alts.append(obj(b['title'], b['doc'], props, ['use'] + b.get('required', []), **kw))
    return alts


def _refs(x, top=True):
    """The schema with the selector, the relative reference and the condition as $refs."""
    if not top and x is SELECTOR:
        return {'$ref': '#/$defs/selector'}
    if not top and x is REL:
        return {'$ref': '#/$defs/relative'}
    if isinstance(x, dict):
        return {k: _refs(v, False) for k, v in x.items()}
    if isinstance(x, list):
        return [_refs(v, False) for v in x]
    return x


def legacy_schema():
    """The schema of a file without "stack": as before stacks existed, so
    that every message is the same (no "stack" field, and no item of a
    stack plugin)."""
    stacks.registry()
    return _CORE['legacy']


def schema():
    sch = {
        '$schema': 'https://json-schema.org/draft/2020-12/schema',
        '$id': 'wssim-scenario-1',
        'title': 'Emulator measurement scenario',
        'description': 'An ordered list of phases or building blocks (docs/SCENARIOS.md)',
        'type': 'object', 'additionalProperties': False,
        'required': ['format', 'phases'],
        'properties': {
            'format': S('string', 'Format', 'Always "wssim-scenario 1"', const=FORMAT),
            'stack': S('string', 'Stack', 'The protocol stack the run\'s nodes run: it sets the steps, conditions, '
                       'selectors and metrics available (scenario.py --catalog)', enum=list(stacks.registry()),
                       default=stacks.DEFAULT,
                       **{'x-enum-titles': {k: v.info['title'] for k, v in stacks.registry().items()}}),
            'name': S('string', 'Name', 'Short name of the scenario'),
            'description': S('string', 'Description', 'What it measures'),
            'settings': SETTINGS,
            'report': REPORT,
            'phases': S('array', 'Steps', 'In order: building blocks or hand-written phases', minItems=1,
                        items={'oneOf': [{'$ref': '#/$defs/phase'}] + [{'$ref': f'#/$defs/block_{n}'} for n in BLOCKS],
                               'x-discriminator': 'use'}),
            'plots': S('array', 'Plots', 'Graphs of the report, from its time series', items={'$ref': '#/$defs/plot'}),
        },
        '$defs': dict({'condition': CONDITION, 'phase': PHASE, 'plot': PLOT},
                      **{f'block_{n}': a for n, a in zip(BLOCKS, block_schema())}),
        'x-metrics': {k: {'unit': v[0], 'description': v[1], 'set': v[2], 'worse': v[3],
                          'per_node': PER_NODE.get(k)} for k, v in METRICS.items()},
        'x-rank-metrics': {k: {'unit': v[0], 'title': v[1][:1].upper() + v[1][1:], 'description': v[2]}
                           for k, v in RANK_METRICS.items()},
        'x-series-columns': {k: {'unit': v[0], 'title': v[1], 'description': v[2]}
                             for k, v in SERIES_COLUMNS.items()},
    }
    sch['$defs'] = {k: _refs(v, False) for k, v in sch['$defs'].items()}
    sch['properties'] = _refs(sch['properties'], False)
    sch['$defs']['selector'] = _refs(SELECTOR)
    sch['$defs']['relative'] = _refs(REL)
    return sch
