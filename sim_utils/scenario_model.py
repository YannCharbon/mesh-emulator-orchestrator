# SPDX-License-Identifier: Apache-2.0
"""The stacks' items in the tables.

A scenario names its stack ("stack", default "wisun"): the steps, actions, conditions, selectors and metrics it may use
depend on it. The stacks are sim_utils/stacks: Wi-SUN built in, the others plugins, whose items extend() adds to the
tables of the core. The validator refuses what the stack lacks, with the reason; catalog() gives the vocabulary per
stack to the tools that write scenarios.
"""
from scenario_vocab import (ACTIONS, CONDITION_KINDS, MEASURE_SETS, METRICS, METRIC_TITLES, NODE_EVENTS, PICKS, RANK_ALIASES,
                            RANK_METRICS, SELECTS, _ACTION_INFO, _COND_INFO)
from scenario_fields import ACTION, COND_PROPS, END, MEASURE, PHASE, REL, SETTINGS, START, schema_top_fields
from scenario_blocks import BLOCKS

_COND_WORDS = {}        # a stack's condition -> f(c, start): its words in the dry run
_ACTION_WORDS = {}      # a stack's action -> f(a): its words in a phase title
_BLOCK_TITLES = {}      # a stack's block -> f(p): the title of its phases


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


def fragment_problem(st):
    """Why a plugin's description or schema items cannot be installed (None:
    they can). Its items must be new: a name that the core or another plugin
    already has is refused, so that no plugin changes another stack's items."""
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
            ('metric', f.get('metrics', {}), METRICS), ('measurement', f.get('sets', {}), MEASURE_SETS),
            ('condition', f.get('conditions', {}), CONDITION_KINDS),
            ('condition field', [x[0] for x in f.get('condition_props', [])], COND_PROPS),
            ('action', f.get('actions', {}), ACTIONS), ('action field', f.get('action_props', {}), ACTION['properties']),
            ('block', f.get('blocks', {}), BLOCKS)):
        why = new(kind, names, table)
        if why:
            return why
    for k, m in f.get('metrics', {}).items():
        if not (isinstance(m, tuple) and len(m) == 4):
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
        if b not in BLOCKS:
            return f'block_params for the unknown block "{b}"'
        why = new(f'parameter of {b}', params, BLOCKS[b]['params'])
        if why:
            return why
    for kind, extra in f.get('condition_fields', {}).items():
        if kind not in _COND_INFO:
            return f'condition_fields for the unknown condition "{kind}"'
    return None


def extend(st):
    """Add a stack's own items (Stack.fragment) to the tables of the schema,
    the catalog and the dry run. Called once per stack by stacks.registry().

    fragment keys: metrics {name: (unit, description, set, worse)},
    metric_titles {name: title}, sets {name: description}, conditions {kind:
    {info: (title, description, catalog fields), text: added to the kind's
    description, words: f(c, start)}}, condition_props [(field, schema, after
    field)], condition_fields {core condition: [(catalog field, after
    field)]}, actions {name: {info: (title, description, required, optional),
    text: added to the action's description, rule: an if/then rule, words:
    f(a)}}, action_props {field: schema}, blocks {name: block, its optional
    phase_title: f(p)}, block_params {core block: {parameter: schema}}."""
    f = st.fragment or {}
    METRICS.update(f.get('metrics', {}))
    METRIC_TITLES.update(f.get('metric_titles', {}))
    MEASURE_SETS.update(f.get('sets', {}))
    for k, c in f.get('conditions', {}).items():
        CONDITION_KINDS.append(k)
        _COND_INFO[k] = c['info']
        if c.get('text'):
            COND_PROPS['is']['description'] += '; ' + c['text']
        if c.get('words'):
            _COND_WORDS[k] = c['words']
    for k, x, after in f.get('condition_props', []):
        for d in (COND_PROPS, START['properties'], END['properties']):
            _insert_after(d, k, after, x)
    for kind, extra in f.get('condition_fields', {}).items():
        fields = _COND_INFO[kind][2]
        for k, after in extra:
            fields.insert(fields.index(after) + 1 if after in fields else len(fields), k)
    for k, a in f.get('actions', {}).items():
        ACTIONS.append(k)
        _ACTION_INFO[k] = a['info']
        if a.get('text'):
            ACTION['properties']['do']['description'] += '; ' + a['text']
        if a.get('rule'):
            ACTION['allOf'].append(a['rule'])
        if a.get('words'):
            _ACTION_WORDS[k] = a['words']
    ACTION['properties'].update(f.get('action_props', {}))
    for k, b in f.get('blocks', {}).items():
        BLOCKS[k] = b
        if b.get('phase_title'):
            _BLOCK_TITLES[k] = b['phase_title']
    for b, params in f.get('block_params', {}).items():
        BLOCKS[b]['params'].update(params)
    # what is derived from the tables
    COND_PROPS['metric']['enum'] = sorted(METRICS)
    REL['properties']['metric']['enum'] = sorted(METRICS) + ['capacity_pps']
    sets = MEASURE['properties']['sets']
    sets['description'] = 'Any of: ' + '; '.join(f'{k}: {v}' for k, v in MEASURE_SETS.items())
    sets['items'] = {'type': 'string', 'enum': list(MEASURE_SETS)}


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
