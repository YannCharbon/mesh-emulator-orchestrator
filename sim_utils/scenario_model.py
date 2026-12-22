# SPDX-License-Identifier: Apache-2.0
"""The stacks' items in the tables.

A scenario names its stack ("stack", default "wisun"): the steps, actions, conditions, selectors and metrics it may use
depend on it. The stacks are sim_utils/stacks: Wi-SUN built in, the others plugins, whose items model() adds to a
copy of the core's tables. The validator refuses what the stack lacks, with the reason; catalog() gives the vocabulary
per stack to the tools that write scenarios.
"""
import types

import stacks

from scenario_vocab import (ACTIONS, CONDITION_KINDS, MEASURE_SETS, METRICS, METRIC_TITLES, NODE_EVENTS, PICKS, RANK_ALIASES,
                            RANK_METRICS, SELECTS, _ACTION_INFO, _COND_INFO)
from scenario_fields import (ACTION, CONDITION, COND_PROPS, END, LOAD, MEASURE, PHASE, REL, REPEAT, SELECTOR, SETTINGS, START,
                             schema_top_fields)
from scenario_blocks import BLOCKS

# The tables of the core that a stack's items go into; every other one is the same for each stack
TABLES = dict(metrics=METRICS, metric_titles=METRIC_TITLES, sets=MEASURE_SETS, condition_kinds=CONDITION_KINDS,
              condition_info=_COND_INFO, condition_props=COND_PROPS, condition=CONDITION, relative=REL, start=START,
              end=END, load=LOAD, actions=ACTIONS, action_info=_ACTION_INFO, action=ACTION, measure=MEASURE,
              repeat=REPEAT, phase=PHASE, settings=SETTINGS, blocks=BLOCKS,
              condition_words={},      # a stack's condition -> f(c, start): its words in the dry run
              action_words={},         # a stack's action -> f(a): its words in a phase title
              block_titles={})         # a stack's block -> f(p): the title of its phases


def _copy(x, done):
    """A copy of the dicts, lists and tuples of x; what is neither (a function, a text) is the same. done: {id: copy},
    kept over several calls, so that what the tables share stays shared (the schema names the shared parts, _refs)."""
    if id(x) in done:
        return done[id(x)]
    if isinstance(x, dict):
        done[id(x)] = out = {}
        out.update((k, _copy(v, done)) for k, v in x.items())
        return out
    if isinstance(x, (list, tuple)):
        done[id(x)] = out = type(x)(_copy(v, done) for v in x)
        return out
    return x


def model(sts):
    """The tables of the core and of the stacks sts, in this order: a copy, so that neither the core's nor a stack's own
    are changed."""
    done = {id(SELECTOR): SELECTOR}     # the same in every model
    m = types.SimpleNamespace(**_copy(TABLES, done))
    for st in sts:
        _add(m, _copy(st.fragment or {}, done))
    return m


_INSTALLED = []         # the stacks last asked for, their model


def installed():
    """The model of the installed stacks (stacks.registry())."""
    sts = list(stacks.registry().values())
    if not _INSTALLED or _INSTALLED[0] != sts:
        _INSTALLED[:] = [sts, model(sts)]
    return _INSTALLED[1]


def _insert_after(d, key, after, value):
    """Insert key: value into the dict d right after the key `after` (at
    the end when it is absent), in place."""
    items = list(d.items())
    i = next((j + 1 for j, (k, _) in enumerate(items) if k == after), len(items))
    items.insert(i, (key, value))
    d.clear()
    d.update(items)


_VOCAB_KINDS = ('blocks', 'block_params', 'actions', 'conditions', 'condition_fields', 'node_events', 'selects',
                'picks', 'rank_by', 'metrics', 'sets', 'settings', 'phase_fields', 'top_level')


def fragment_problem(st, m):
    """Why a plugin's description or schema items cannot be added to the model m of the stacks before it
    (None: they can). Its items must be new: a name that the core or another plugin already has is refused, so that no
    plugin changes another stack's items."""
    info = st.info if isinstance(st.info, dict) else {}
    for k in ('title', 'description', 'node', 'root'):
        if not isinstance(info.get(k), str) or not info[k]:
            return f'its info has no "{k}"'
    v = st.vocab
    if not isinstance(v, dict) or any(k not in v for k in _VOCAB_KINDS):
        return 'its vocabulary lacks ' + ', '.join(k for k in _VOCAB_KINDS if not isinstance(v, dict) or k not in v)
    if not isinstance(v['block_params'], dict) or not all(isinstance(v[k], list) for k in _VOCAB_KINDS
                                                          if k != 'block_params'):
        return 'its vocabulary is not lists of names (block_params: a dict)'
    f = st.fragment or {}
    if not isinstance(f, dict):
        return 'its fragment is not a dict'
    known = {'metrics', 'metric_titles', 'sets', 'conditions', 'condition_props', 'condition_fields', 'actions',
             'action_props', 'blocks', 'block_params'}
    if set(f) - known:
        return 'unknown fragment keys: ' + ', '.join(sorted(set(f) - known))
    seen = set()

    def new(kind, names, table):
        for n in names:
            if n in table or (kind, n) in seen:
                return f'its {kind} "{n}" exists already'
            seen.add((kind, n))
        return None
    for kind, names, table in (
            ('metric', f.get('metrics', {}), m.metrics), ('measurement', f.get('sets', {}), m.sets),
            ('condition', f.get('conditions', {}), m.condition_kinds),
            ('condition field', [x[0] for x in f.get('condition_props', [])], m.condition_props),
            ('action', f.get('actions', {}), m.actions), ('action field', f.get('action_props', {}), m.action['properties']),
            ('block', f.get('blocks', {}), m.blocks)):
        why = new(kind, names, table)
        if why:
            return why
    for k, x in f.get('metrics', {}).items():
        if not (isinstance(x, tuple) and len(x) == 4):
            return f'its metric "{k}" is not (unit, description, set, worse)'
    for k, c in f.get('conditions', {}).items():
        if not (isinstance(c, dict) and isinstance(c.get('info'), tuple) and len(c['info']) == 3):
            return f'its condition "{k}" has no info (title, description, fields)'
    for k, a in f.get('actions', {}).items():
        if not (isinstance(a, dict) and isinstance(a.get('info'), tuple) and len(a['info']) == 4):
            return f'its action "{k}" has no info (title, description, required, optional)'
    for x in f.get('condition_props', []):
        if not (isinstance(x, tuple) and len(x) == 3 and isinstance(x[1], dict)):
            return 'its condition_props are not (field, schema, after)'
    for k, b in f.get('blocks', {}).items():
        if not (isinstance(b, dict) and all(x in b for x in ('title', 'doc', 'params', 'expand', 'map'))):
            return f'its block "{k}" lacks title, doc, params, expand or map'
    for b, params in f.get('block_params', {}).items():
        if b not in m.blocks:
            return f'block_params for the unknown block "{b}"'
        why = new(f'parameter of {b}', params, m.blocks[b]['params'])
        if why:
            return why
    for kind, extra in f.get('condition_fields', {}).items():
        if kind not in m.condition_info:
            return f'condition_fields for the unknown condition "{kind}"'
    return None


def _add(m, f):
    """Add a stack's own items (its Stack.fragment f) to the model m.

    fragment keys: metrics {name: (unit, description, set, worse)},
    metric_titles {name: title}, sets {name: description}, conditions {kind:
    {info: (title, description, catalog fields), text: added to the kind's
    description, words: f(c, start)}}, condition_props [(field, schema, after
    field)], condition_fields {core condition: [(catalog field, after
    field)]}, actions {name: {info: (title, description, required, optional),
    text: added to the action's description, rule: an if/then rule, words:
    f(a)}}, action_props {field: schema}, blocks {name: block, its optional
    phase_title: f(p)}, block_params {core block: {parameter: schema}}."""
    m.metrics.update(f.get('metrics', {}))
    m.metric_titles.update(f.get('metric_titles', {}))
    m.sets.update(f.get('sets', {}))
    for k, c in f.get('conditions', {}).items():
        m.condition_kinds.append(k)
        m.condition_info[k] = c['info']
        if c.get('text'):
            m.condition_props['is']['description'] += '; ' + c['text']
        if c.get('words'):
            m.condition_words[k] = c['words']
    for k, x, after in f.get('condition_props', []):
        for d in (m.condition_props, m.start['properties'], m.end['properties']):
            _insert_after(d, k, after, x)
    for kind, extra in f.get('condition_fields', {}).items():
        fields = m.condition_info[kind][2]
        for k, after in extra:
            fields.insert(fields.index(after) + 1 if after in fields else len(fields), k)
    for k, a in f.get('actions', {}).items():
        m.actions.append(k)
        m.action_info[k] = a['info']
        if a.get('text'):
            m.action['properties']['do']['description'] += '; ' + a['text']
        if a.get('rule'):
            m.action['allOf'].append(a['rule'])
        if a.get('words'):
            m.action_words[k] = a['words']
    m.action['properties'].update(f.get('action_props', {}))
    for k, b in f.get('blocks', {}).items():
        m.blocks[k] = b
        if b.get('phase_title'):
            m.block_titles[k] = b['phase_title']
    for b, params in f.get('block_params', {}).items():
        m.blocks[b]['params'].update(params)
    # what is derived from the tables
    m.condition_props['metric']['enum'] = sorted(m.metrics)
    m.relative['properties']['metric']['enum'] = sorted(m.metrics) + ['capacity_pps']
    sets = m.measure['properties']['sets']
    sets['description'] = 'Any of: ' + '; '.join(f'{k}: {v}' for k, v in m.sets.items())
    sets['items'] = {'type': 'string', 'enum': list(m.sets)}


def core_vocab():
    """The vocabulary of the core's items (Wi-SUN's)."""
    return {
        'blocks': list(BLOCKS),
        'block_params': {b: list(x['params']) for b, x in BLOCKS.items()},   # block -> the parameters offered
        'actions': list(ACTIONS),
        'conditions': list(CONDITION_KINDS),
        'condition_fields': list(COND_PROPS),
        'node_events': list(NODE_EVENTS),
        'selects': list(SELECTS),
        'picks': list(PICKS),
        'rank_by': list(RANK_METRICS) + list(RANK_ALIASES),
        'metrics': list(METRICS),
        'sets': list(MEASURE_SETS),
        'settings': list(SETTINGS['properties']),
        'phase_fields': list(PHASE['properties']),
        'top_level': schema_top_fields(),
    }
