# SPDX-License-Identifier: Apache-2.0
"""The building blocks: their parameters and the phases they expand to."""
from scenario_vocab import ALL_SETS, OUTAGE_MODES
from scenario_fields import ACTION, COND_PROPS, LOAD, REPEAT, S, SELECTOR, exclusive, when
from scenario_defaults import defaults_of

SEL_HOP1_WORST = {'select': 'hop', 'hop': 1, 'pick': 'largest_subtree'}

# The load of a probe without a rate: "per_router" in the probe's x-default
PROBE_INTERVAL_S, PROBE_MAX_PPS = 30, 0.5


def name_default(b, use):
    """The x-default of the name of an entry of block b, whose identifier is use."""
    return b.get('name_default', {'value': use, 'text': 'the block\'s name'})


def complete(b, use, p):
    """An entry of block b with every default filled in, its name included."""
    return defaults_of(dict(b['params'], name={'x-default': name_default(b, use)}), p, also=b.get('defaults'))


# The expansions below read a complete entry.

def _probe_phase(name, p):
    load = {'flows': p['flows'], 'payload_b': p['payload_b'], 'dist': 'exp'}
    if 'rate_pps' in p:
        load['rate_pps'] = p['rate_pps']
    else:
        load.update(interval_s=PROBE_INTERVAL_S, max_rate_pps=PROBE_MAX_PPS)
    return {'name': name, 'load': load, 'measure': {'sets': ALL_SETS, 'settle_s': p['settle_s']},
            'end': {'after_s': p['duration_s'] + p['settle_s']}}


def _own_probe(name, p):
    """The light-load probe of a capacity search with the reference "self", of its probe_s and its load."""
    return _probe_phase(name, complete(BLOCKS['probe'], 'probe', {
        'duration_s': p['probe_s'], 'flows': p['flows'], 'payload_b': p['payload_b']}))


def _expand_capacity(p, name, base, start_load):
    w = p['window_s']
    until = [{'is': 'metric', 'metric': p['rtt_metric'], 'op': '>=',
              'relative_to': {'phase': base, 'factor': p['rtt_factor']}, 'window_s': w},
             {'is': 'metric', 'metric': 'pdr', 'op': '<', 'value': p['min_pdr'], 'window_s': w}]
    if 'max_rtt_ms' in p:
        until.append({'is': 'metric', 'metric': 'rtt.max_ms', 'op': '>=', 'value': p['max_rtt_ms'], 'window_s': w})
    load = dict({'flows': p['flows'], 'payload_b': p['payload_b'], 'dist': 'exp'}, **start_load)
    return {'name': name, 'load': load, 'measure': {'sets': ALL_SETS},
            'repeat': {'max': p['max_steps'], 'mul': p['mul'], 'window_s': w,
                       'settle_s': p['settle_s'], 'confirm': p['confirm'],
                       'until': {'is': 'any', 'of': until}}}


def _capacity(p):
    """A capacity search. Its reference RTT: an earlier phase (baseline), or with baseline "self" a light-load
    probe of its own first (<name>_probe, of probe_s). Its first rate: start_rate_pps, a share (start_fraction) of
    the capacity an earlier capacity search found (start_from), or twice the baseline's offered rate."""
    name = p['name']
    out = []
    base = p['baseline']
    if base == 'self':          # its own light-load probe: a baseline of the network as it is now
        base = name + '_probe'
        out.append(_own_probe(base, p))
    if 'start_from' in p:
        start = {'rate_of': {'phase': p['start_from'], 'metric': 'capacity_pps', 'factor': p['start_fraction']}}
    elif 'start_rate_pps' in p:
        start = {'rate_pps': p['start_rate_pps']}
    else:
        start = {'rate_of': {'phase': base, 'metric': 'offered_pps', 'factor': START_TIMES_BASELINE}}
    out.append(_expand_capacity(p, name, base, start))
    return out


def _capacity_map(p):
    """Where the expanded capacity search's references come from in the block's own fields."""
    return {'-1/repeat/until/of/0/relative_to': 'baseline',
            '-1/load/rate_of': 'start_from' if 'start_from' in p else 'baseline'}


def _interference(p):
    name, settle = p['name'], p['settle_s']
    load = _capacity_share(p)
    out = []
    if p['reference_s'] > 0:    # the same load without the interferer: a recovery's baseline
        out.append({'name': name + '_reference', 'load': load, 'measure': {'sets': ALL_SETS, 'settle_s': settle},
                    'end': {'after_s': p['reference_s'] + settle}})
    out.append({'name': name,
                'actions': [{'do': 'interferer_add', 'spec': p['spec'], 'name': p['interferer_name']}],
                'load': load, 'measure': {'sets': ALL_SETS, 'settle_s': settle},
                'end': {'after_s': p['duration_s']}})
    return out


def _recovery(p):
    return [{'name': p['name'],
             'actions': [{'do': 'interferer_remove', 'name': p['interferer_name']}] if p['interferer_name'] else [],
             'measure': {'sets': ALL_SETS},
             'end': {'is': 'metric', 'metric': 'rtt.p95_ms', 'op': '<=', 'window_s': 60,
                     'relative_to': {'phase': p['baseline'], 'factor': p['within']}, 'max_s': p['max_s']}}]


def _capacity_check(p):
    name = p['name']
    out = []
    base = p['baseline']
    if base == 'self':          # its own light-load probe: a baseline of the network as it is now
        base = name + '_probe'
        out.append(_own_probe(base, p))
    start = {'rate_of': {'phase': p['capacity_phase'], 'metric': 'capacity_pps', 'factor': p['start_fraction']}}
    out.append(_expand_capacity(p, name, base, start))
    return out


def _capacity_share(p):
    return {'rate_of': {'phase': p['capacity_phase'], 'metric': 'capacity_pps', 'factor': p['load_fraction']}}


def _outage_load(p):
    return {'load': _capacity_share(p)} if p['capacity_phase'] else {}


def _outage_name(p):
    return p.get('name') or complete(BLOCKS['node_outage'], 'node_outage',
                                     {k: v for k, v in p.items() if k != 'name'})['name']


def _outage_back(name, nodes, max_s, sets=None):
    """A phase that switches back on the nodes of step `nodes` and ends when they are back."""
    sel = {'select': 'step', 'step': nodes}
    return {'name': name, 'actions': [{'do': 'restart', 'nodes': sel}], 'measure': {'sets': sets or ALL_SETS},
            'end': {'is': 'formed', 'milestone': 'ready', 'fraction': 1, 'nodes': sel, 'max_s': max_s}}


def node_outage(p, sets=None, with_load=True):
    """sets: the measurements (default ALL_SETS); with_load False: no load
    (a stack's own version of the block, Stack.expand)."""
    name = _outage_name(p)
    p = complete(BLOCKS['node_outage'], 'node_outage', p)
    mode, max_s = p['mode'], p['max_s']
    sets = sets or ALL_SETS
    load = _outage_load(p) if with_load else {}
    if mode == 'on':
        return [dict(_outage_back(name, p['of_step'], max_s, sets), **load)]
    end = {'is': 'repaired', 'e2e': p['e2e'], 'max_s': max_s}
    if mode == 'off_then_on' and p.get('off_s'):
        end = {'is': 'all', 'of': [{'is': 'repaired', 'e2e': p['e2e']}, {'is': 'elapsed', 's': p['off_s']}],
               'max_s': max(max_s, p['off_s'])}
    off = dict({'name': name, 'actions': [{'do': 'kill', 'nodes': p['nodes'], 'label': name}],
                'measure': {'sets': sets}, 'end': end}, **load)
    if mode == 'off':
        return [off]
    return [off, _outage_back(name + '_on', name, max_s, sets)]


_node_outage = node_outage    # its name before interface 1 declared it (docs/SCENARIOS.md §13.4)


def _node_failure(p):
    return [dict({'name': p['name'], 'actions': [{'do': 'kill', 'nodes': p['nodes'], 'label': p['label']}],
                  'measure': {'sets': ALL_SETS},
                  'end': {'is': 'repaired', 'e2e': p['e2e'], 'max_s': p['max_s']}}, **_outage_load(p))]


def _node_restart(p):
    sel = {'select': 'label', 'label': p['label']}
    return [dict({'name': p['name'], 'actions': [{'do': 'restart', 'nodes': sel}], 'measure': {'sets': ALL_SETS},
                  'end': {'is': 'formed', 'milestone': 'ready', 'fraction': 1, 'nodes': dict(sel), 'max_s': p['max_s']}},
                 **_outage_load(p))]


START_TIMES_BASELINE = 2    # a capacity search's first rate, over the baseline's

P = {   # parameters shared by the blocks
    'flows': LOAD['properties']['flows'],
    'payload_b': LOAD['properties']['payload_b'],
    'mul': S('number', 'Rate factor', 'The rate is multiplied by this at each new load level', 'ratio', exclusiveMinimum=1, default=1.5),
    'window_s': S('number', 'Measurement window', 'Measured time of each window (extended when the rate gives '
                  'too few packets)', 's',
                  minimum=1, default=60),
    'settle_s_cap': S('number', 'Settling time', 'Time at a new load before it is measured', 's', minimum=0, default=15),
    'rtt_factor': S('number', 'RTT factor', 'Saturated when the RTT reaches this multiple of the baseline RTT', 'ratio',
                    exclusiveMinimum=1, default=2),
    'min_pdr': S('number', 'Minimum delivery ratio', 'Saturated when the delivery ratio falls below this', 'ratio', minimum=0,
                 maximum=1, default=0.95),
    'confirm': REPEAT['properties']['confirm'],
    'rtt_metric': S('string', 'RTT statistic', 'The RTT statistic compared with the baseline',
                    enum=['rtt.mean_ms', 'rtt.p50_ms', 'rtt.p95_ms'], default='rtt.p95_ms'),
}

# Each block: its parameters, its phases, and where its parameters land in
# the expanded phases (to report errors against what the user wrote)
BLOCKS = {
    'formed': {
        'title': 'Network formation',
        'doc': 'Wait until the routers have joined (ready and in the border router\'s routing table) and no parent '
               'has changed for the stable time',
        'params': {
            'fraction': S('number', 'Share of routers', 'Share that must have joined', 'ratio', minimum=0, maximum=1,
                          default=1),
            'stable_s': S('number', 'Stable for', 'No parent change for this long', 's', minimum=0, default=60),
            'timeout_s': S('number', 'Timeout', 'After this long, the scenario continues anyway and the timeout is reported', 's', minimum=0, default=3600),
        },
        'expand': lambda p: [{
            'name': p['name'],
            'start': {'is': 'formed', 'fraction': p['fraction'], 'milestone': 'ready',
                      'stable_s': p['stable_s'], 'timeout_s': p['timeout_s']},
            'measure': {'sets': ['mesh']}, 'end': {'after_s': 0}}],
        'map': {},
    },
    'probe': {
        'title': 'Per-hop RTT probe',
        'doc': 'Measure the RTT, one-way delay and delivery ratio per hop count under a light load, as the baseline '
               'for later steps',
        'params': {
            'rate_pps': S('number', 'Rate', 'Offered packets per second, whole network (default: one packet per '
                          'router every 30 s, at most 0.5 packets/s)', 'packets/s', exclusiveMinimum=0,
                          **{'x-default': {'rule': 'per_router', 'interval_s': PROBE_INTERVAL_S, 'max_pps': PROBE_MAX_PPS,
                                           'text': 'one packet per router every 30 s, at most 0.5 packets/s'}}),
            'flows': P['flows'],
            'duration_s': S('number', 'Duration', 'Measured time', 's', minimum=1, default=300),
            'settle_s': S('number', 'Settling time', 'Time at the start that is not measured', 's', minimum=0, default=30),
            'payload_b': P['payload_b'],
        },
        'expand': lambda p: [_probe_phase(p['name'], p)],
        'map': {},
    },
    'capacity': {
        'title': 'Capacity search',
        'doc': 'Raise the load until the RTT reaches the RTT factor times the baseline RTT, the maximum RTT reaches '
               'its limit, or the delivery ratio falls below its minimum, on several windows in a row. The capacity '
               'is the offered load measured at the last level before saturation. Optionally start from a share of '
               'an earlier capacity and measure a new reference first (for example after a repair)',
        'params': {
            'baseline': S('string', 'Reference RTT', 'The earlier phase whose RTT is the reference, or "self": a '
                          'light-load probe of the network as it is now, measured first', default='probe'),
            'probe_s': S('number', 'Probe duration', 'With reference "self": the probe\'s measured time', 's', minimum=1,
                         default=300),
            'start_from': S('string', 'Start from capacity', 'Start at a share of the capacity this earlier capacity '
                            'search found, instead of from the baseline\'s rate',
                            **{'x-default': {'text': 'from the light load of the baseline'}}),
            'start_fraction': S('number', 'Share of that capacity', 'With a start from an earlier capacity: the share '
                                'offered in the first window', 'ratio', exclusiveMinimum=0, default=0.5),
            'start_rate_pps': S('number', 'Initial rate', 'Offered load of the first window',
                                'packets/s', exclusiveMinimum=0,
                                **{'x-default': {'rule': 'times_baseline', 'factor': START_TIMES_BASELINE, 'field': 'baseline',
                                                 'text': 'twice the rate of the baseline phase'}}),
            'mul': P['mul'],
            'max_steps': S('integer', 'Windows', 'At most this many measurement windows', minimum=1, maximum=100, default=12),
            'window_s': P['window_s'],
            'settle_s': P['settle_s_cap'],
            'confirm': P['confirm'],
            'rtt_metric': P['rtt_metric'],
            'rtt_factor': P['rtt_factor'],
            'max_rtt_ms': S('number', 'Maximum RTT', 'Saturated when the maximum RTT reaches this', 'ms', minimum=1),
            'min_pdr': P['min_pdr'],
            'flows': P['flows'],
            'payload_b': P['payload_b'],
        },
        'rules': [exclusive(['start_from', 'start_rate_pps'], 'Give an initial rate or an earlier capacity to start '
                            'from, not both')],
        'expand': _capacity,
        'map': _capacity_map,
    },
    'interference': {
        'title': 'Interference',
        'doc': 'Add an external interferer under a share of the capacity found, optionally after a reference '
               'measurement at the same load without it (the baseline for a recovery)',
        'required': ['spec'],
        'params': {
            'spec': ACTION['properties']['spec'],
            'interferer_name': S('string', 'Interferer name', 'Name used to remove it later', default='jam'),
            'capacity_phase': S('string', 'Capacity source', 'The earlier capacity search that sets the load',
                                  default='capacity'),
            'load_fraction': S('number', 'Load', 'Share of the capacity offered', 'ratio', exclusiveMinimum=0,
                               maximum=2, default=0.8),
            'reference_s': S('number', 'Reference duration', 'Measured time at the same load without the '
                             'interferer, before it is added (0: none)', 's', minimum=0, default=0),
            'duration_s': S('number', 'Duration', 'Measured time with the interferer', 's', minimum=1, default=300),
            'settle_s': S('number', 'Settling time', 'Time at the start that is not measured (also for the reference)', 's', minimum=0,
                          default=30),
        },
        'expand': _interference,
        'map': {'-1/actions/0/spec': 'spec', '-1/load/rate_of': 'capacity_phase', '0/load/rate_of': 'capacity_phase'},
    },
    'recovery': {
        'title': 'Recovery',
        'doc': 'Remove the interferer (if any) at the same load and measure until the RTT is back near the baseline',
        'params': {
            'interferer_name': S('string', 'Interferer name', 'The interferer to remove ("all": every one; empty: none)',
                                 default='all'),
            'baseline': S('string', 'Baseline phase', 'The phase whose RTT is the reference', default='probe'),
            'within': S('number', 'Back within', 'Ends when the RTT p95 is at most this multiple of the baseline', 'ratio',
                        minimum=1, default=1.2),
            'max_s': S('number', 'Time limit', 'Ends after this long at the latest', 's', minimum=1, default=600),
        },
        'expand': _recovery,
        'map': {'0/end/relative_to': 'baseline'},
    },
    'node_outage': {
        'title': 'Switch nodes off',
        'doc': 'Switch nodes off under a share of the capacity and measure until the mesh is repaired; '
               'optionally switch them back on afterwards and measure until they are back in the border router\'s '
               'routing table; or switch back on the nodes an earlier step switched off',
        'name_default': {'rule': 'by_field', 'field': 'mode',
                         'map': {'off': 'node_outage', 'off_then_on': 'node_outage', 'on': 'node_outage_on'},
                         'text': 'node_outage (node_outage_on for mode on)'},
        'params': {
            'mode': S('string', 'Action', 'Switch the nodes off and keep them off (the step ends when the mesh is '
                      'repaired); switch them off, then back on once the mesh is repaired (the step ends when they '
                      'are back in the border router\'s routing table); or switch back on the nodes an earlier step '
                      'switched off (the step ends when they are back)', enum=OUTAGE_MODES, default='off',
                      **{'x-enum-titles': {'off': 'Switch off', 'off_then_on': 'Switch off, then back on',
                                           'on': 'Switch back on (nodes of an earlier step)'}}),
            'nodes': {'$ref': '#/$defs/selector', 'title': 'Nodes to switch off',
                      'description': 'Which nodes to switch off (routers only: the border router cannot be '
                                     'switched off here)',
                      'x-default': {'value': SEL_HOP1_WORST,
                                    'text': 'the hop-1 router with the largest subtree'}},
            'off_s': S('number', 'Minimum time off', 'When they are switched back on: keep them off at least this '
                       'long, even if the mesh is repaired sooner', 's', minimum=0,
                       **{'x-default': {'text': 'until the mesh is repaired (or the time limit)'}}),
            'of_step': S('string', 'Step that switched them off', 'The earlier step whose nodes are switched back '
                         'on (a step that switched nodes off and kept them off)'),
            'capacity_phase': S('string', 'Capacity source', 'The earlier capacity search whose capacity sets the '
                                'load (empty: keep the current load)', default='capacity'),
            'load_fraction': S('number', 'Load', 'Share of that capacity offered during the step', 'ratio',
                               exclusiveMinimum=0, maximum=2, default=0.5),
            'max_s': S('number', 'Time limit', 'Each part (off, back on) ends after this long at the latest and is '
                       'then reported as not met; with a minimum time off, the off part lasts at least that time', 's', minimum=1, default=600),
            'e2e': dict(COND_PROPS['e2e'], title='Repaired end to end',
                        description='The mesh counts as repaired only when every router cut off has a route, is '
                                    'in the border router\'s routing table and got an echo for a packet sent after '
                                    'the outage (when it takes part in an echoed flow)', default=True),
        },
        'rules': [when('mode', 'on', {'required': ['of_step']}, 'Choose the earlier step whose nodes are switched '
                       'back on')],
        'expand': node_outage,
        'map': {'0/actions/0/nodes': 'nodes', '0/load/rate_of': 'capacity_phase'},
    },
    'node_failure': {
        'title': 'Node failure',
        'legacy': 'node_outage with mode off',
        'doc': 'Switch off nodes (default: the hop-1 router with the largest subtree) under a share of the capacity, '
               'and measure until the mesh is repaired',
        'params': {
            'nodes': SELECTOR,
            'label': S('string', 'Label', 'Name of the failed nodes, for a later restart', default='failed'),
            'capacity_phase': S('string', 'Capacity source', 'The earlier capacity search that sets the load (empty: '
                                'keep the current load)',
                                default='capacity'),
            'load_fraction': S('number', 'Load', 'Share of the capacity offered', 'ratio', exclusiveMinimum=0,
                               maximum=2, default=0.5),
            'max_s': S('number', 'Time limit', 'Ends after this long at the latest', 's', minimum=1, default=600),
            'e2e': COND_PROPS['e2e'],
        },
        # docs/SCENARIOS.md §9; the schema gives the nodes in the description only, and for e2e the condition's default
        'defaults': {'nodes': SEL_HOP1_WORST, 'e2e': True},
        'expand': _node_failure,
        'map': {'0/actions/0/nodes': 'nodes', '0/load/rate_of': 'capacity_phase'},
    },
    'node_restart': {
        'title': 'Node restart',
        'legacy': 'node_outage with mode on',
        'doc': 'Start the failed nodes again (fresh instances) under a share of the capacity, and measure until they '
               'are ready again and in the border router\'s routing table',
        'params': {
            'label': S('string', 'Label', 'The nodes of an earlier action', default='failed'),
            'capacity_phase': S('string', 'Capacity source', 'The earlier capacity search that sets the load (empty: '
                                'keep the current load)',
                                default='capacity'),
            'load_fraction': S('number', 'Load', 'Share of the capacity offered', 'ratio', exclusiveMinimum=0,
                               maximum=2, default=0.5),
            'max_s': S('number', 'Time limit', 'Ends after this long at the latest', 's', minimum=1, default=600),
        },
        'expand': _node_restart,
        'map': {'0/actions/0/nodes': 'label', '0/end/nodes': 'label', '0/load/rate_of': 'capacity_phase'},
    },
    'capacity_check': {
        'title': 'Capacity recheck',
        'legacy': 'capacity with start_from and baseline "self"',
        'doc': 'Search the capacity again (for example after a repair), from a share of an earlier capacity and '
               'against a new baseline: by default, a probe of the network in its current state, then the search',
        'params': {
            'capacity_phase': S('string', 'Capacity source', 'The earlier capacity search whose capacity sets the '
                                'initial rate', default='capacity'),
            'start_fraction': S('number', 'Initial rate', 'Share of the earlier capacity offered in the first window', 'ratio',
                                exclusiveMinimum=0, default=0.5),
            'baseline': S('string', 'Baseline', '"self": its own probe first; otherwise the name of an earlier phase', default='self'),
            'probe_s': S('number', 'Probe duration', 'With baseline self: the probe\'s measured time', 's', minimum=1,
                         default=300),
            'mul': P['mul'],
            'max_steps': S('integer', 'Windows', 'At most this many measurement windows', minimum=1, maximum=100, default=8),
            'window_s': P['window_s'],
            'settle_s': P['settle_s_cap'],
            'confirm': P['confirm'],
            'rtt_factor': P['rtt_factor'],
            'min_pdr': P['min_pdr'],
            'flows': P['flows'],
            'payload_b': P['payload_b'],
        },
        'defaults': {'rtt_metric': P['rtt_metric']['default']},      # not a parameter of this older block
        'expand': _capacity_check,
        'map': {'-1/load/rate_of': 'capacity_phase', '-1/repeat/until/of/0/relative_to': 'baseline'},
    },
}


def _reading_defaults(use, f):
    return lambda p: f(complete(BLOCKS[use], use, p))


for _use, _b in BLOCKS.items():
    _b['expand'] = _reading_defaults(_use, _b['expand'])
