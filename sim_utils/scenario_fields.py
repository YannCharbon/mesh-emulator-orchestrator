# SPDX-License-Identifier: Apache-2.0
"""The JSON Schema of each part of a scenario: a selection of nodes, a condition, a load, an action, a phase, the settings,
a plot. A field carries its title, description, unit, default and enumeration, and a composite rule a message in plain words.
"""
from scenario_vocab import (ACTIONS, CONDITION_KINDS, FLOWS, MEASURE_SETS, METRICS, NODE_EVENTS, NUMERIC_COLUMNS, OPS, PICKS,
                            PLOT_KINDS, PLOT_POINTS, RANK_ALIASES, RANK_METRICS, REPORT_WINDOW_S, SELECTS, SERIES_COLUMNS)


def S(t, title, desc, unit=None, **kw):
    d = {'type': t, 'title': title, 'description': desc}
    if unit:
        d['x-unit'] = unit
    d.update(kw)
    return d


def obj(title, desc, props, required=(), **kw):
    d = {'type': 'object', 'title': title, 'description': desc, 'properties': props, 'additionalProperties': False}
    if required:
        d['required'] = list(required)
    d.update(kw)
    return d


def when(field, value, then, message):
    """if field == value then ... (with a message for the user)"""
    return {'if': {'properties': {field: {'const': value}}, 'required': [field]}, 'then': then, 'x-message': message}


def exclusive(fields, message):
    """At most one of these fields."""
    return {'not': {'anyOf': [{'required': [a, b]} for i, a in enumerate(fields) for b in fields[i + 1:]]},
            'x-message': message}


SELECTOR = obj('Nodes', 'The nodes an action applies to, resolved from the topology when the action runs: the '
               'candidates, optionally ranked by a measured value, then picked', {
    'select': S('string', 'Candidates', 'The nodes considered: given by ID, every router, the routers at a hop count, '
                'the border router\'s children, the router at a hop count on the path of a given node, by storey or '
                'area (needs a positions file), the nodes an earlier step switched off, or the deepest nodes (the '
                'highest hop count; with a count, the deepest first)', enum=SELECTS,
                **{'x-hidden-values': ['label'],
                   'x-enum-titles': {'id': 'One node', 'ids': 'Several nodes', 'all': 'Every router',
                                     'hop': 'Routers at a hop count', 'br_children': 'Border router\'s children',
                                     'ancestor': 'Router on the path of a node', 'storey': 'Routers on a storey',
                                     'area': 'Routers in an area', 'step': 'Nodes switched off by an earlier step',
                                     'label': 'Labelled nodes (older files)', 'deepest': 'Deepest nodes'}}),
    'step': S('string', 'Step', 'The earlier step that switched the nodes off'),
    'id': S('integer', 'Node ID', 'For select id (0: the border router)', minimum=0, maximum=4095),
    'ids': S('array', 'Node IDs', 'For select ids', items={'type': 'integer', 'minimum': 0, 'maximum': 4095},
             minItems=1),
    'hop': S('integer', 'Hop count', 'For select hop and ancestor: hops to the border router', 'hops', minimum=1,
             maximum=64),
    'of': S('integer', 'Of node', 'For select ancestor: the node whose path is taken', minimum=1, maximum=4095),
    'storey': S('integer', 'Storey', 'For select storey: the FLOOR of the positions file (else Z / 3.5 m)'),
    'box': S('array', 'Area', 'For select area: [x0, y0, x1, y1]', 'm', items={'type': 'number'},
             minItems=4, maxItems=4),
    'label': S('string', 'Label', 'Older files only: the label of an earlier action (use an earlier step instead)',
               **{'x-hidden': True}),
    'rank_by': S('string', 'Rank by', 'Order the candidates by this measured value, highest first. The border '
                 'router is never ranked, and a node without a value (too few packets, no sample) is not ranked',
                 enum=list(RANK_METRICS) + list(RANK_ALIASES),
                 **{'x-hidden-values': list(RANK_ALIASES),
                    'x-enum-titles': {k: v[1][:1].upper() + v[1][1:] for k, v in RANK_METRICS.items()}}),
    'rank_window_s': S('number', 'Ranking window', 'The ranking value is measured over this period before the step '
                       'starts', 's', minimum=1, default=60),
    'pick': S('string', 'Pick', 'Which candidates: all of them; the highest by the ranking (a number, a share, or '
              'all those at or above a threshold; when none reaches it, the step is skipped); the routers with the '
              'largest subtree or the most children; drawn at random; the lowest IDs', enum=PICKS,
              **{'x-default': {'rule': 'if_field', 'field': 'rank_by', 'then': 'top', 'else': 'all',
                               'text': 'the highest when a ranking is given, else all'},
                 'x-enum-titles': {'all': 'All of them', 'top': 'The highest (a number)',
                                   'top_fraction': 'The highest (a share)', 'above': 'All at or above a threshold',
                                   'largest_subtree': 'Largest subtree', 'most_children': 'Most children',
                                   'random': 'Drawn at random (a number)', 'fraction': 'Drawn at random (a share)',
                                   'first': 'Lowest IDs'}}),
    'count': S('integer', 'Count', 'How many nodes to pick', 'nodes', minimum=1, default=1),
    'fraction': S('number', 'Share', 'The share of the candidates: the highest ones by the ranking (at least one '
                  'node), or drawn at random', 'ratio', minimum=0, maximum=1),
    'value': S('number', 'Threshold', 'The ranking value a node must reach, in the unit of the ranking',
               **{'x-unit-from': 'rank_by'}),
}, ['select'], allOf=[
    when('select', 'step', {'required': ['step']}, 'Choose the earlier step whose nodes are meant'),
    when('pick', 'top', {'required': ['rank_by']}, 'Picking the highest needs a ranking (rank by)'),
    when('pick', 'top_fraction', {'required': ['rank_by', 'fraction']},
         'Picking the highest share needs a ranking (rank by) and the share'),
    when('pick', 'above', {'required': ['rank_by', 'value']},
         'Picking those at or above a threshold needs a ranking (rank by) and the threshold'),
    when('select', 'id', {'required': ['id']}, 'Give the node ID'),
    when('select', 'ids', {'required': ['ids']}, 'Give the node IDs'),
    when('select', 'hop', {'required': ['hop']}, 'Give the hop count'),
    when('select', 'ancestor', {'required': ['of', 'hop']}, 'Give the node and the hop count'),
    when('select', 'storey', {'required': ['storey']}, 'Give the storey'),
    when('select', 'area', {'required': ['box']}, 'Give the area'),
    when('select', 'label', {'required': ['label']}, 'Give the label'),
    when('pick', 'fraction', {'required': ['fraction']}, 'Give the share'),
])

REL = obj('Relative to', 'A multiple of a metric measured in an earlier phase', {
    'phase': S('string', 'Phase', 'Name of an earlier phase'),
    'metric': S('string', 'Metric', 'The metric of the earlier phase (default: the condition\'s metric); a capacity '
                'search also gives its capacity (capacity_pps)', enum=sorted(METRICS) + ['capacity_pps']),
    'factor': S('number', 'Factor', 'Multiplier of the earlier value', 'ratio', exclusiveMinimum=0, default=1),
}, ['phase'])

COND_PROPS = {
    'is': S('string', 'Kind', 'immediately: at once; time: at a virtual time; elapsed: after a delay (from the previous '
            'phase\'s end for a start, from the phase\'s start for an end); formed: the network has joined; '
            'node_event: nodes joined, changed or lost their parent, or restarted; repaired: every router cut off by '
            'the last repairable disruption has a route again; metric: a measured value compared with a threshold; '
            'all / any: a combination', enum=CONDITION_KINDS),
    't_s': S('number', 'Time', 'For time: virtual time since the start of the run', 's', minimum=0),
    's': S('number', 'Elapsed time', 'For elapsed: time after the reference', 's', minimum=0),
    'fraction': S('number', 'Share of routers', 'For formed: the share of the routers (or of nodes) that must have '
                  'joined', 'ratio', minimum=0, maximum=1, default=1),
    'milestone': S('string', 'Milestone', 'For formed (default ready) and node_event joined (default operational): '
                   'operational (Wi-SUN join done) or ready (RPL routing ready; not repeated when an interface comes '
                   'back up)', enum=['operational', 'ready'],
                   **{'x-default': {'rule': 'by_kind', 'map': {'formed': 'ready', 'node_event': 'operational'},
                                    'text': 'ready for formed, operational for node_event'}}),
    'stable_s': S('number', 'Stable for', 'For formed: no parent change anywhere for this long', 's', minimum=0,
                  default=0),
    'nodes': SELECTOR,
    'event': S('string', 'Event', 'For node_event', enum=NODE_EVENTS),
    'e2e': S('boolean', 'End to end', 'For repaired: every cut-off router must also be in the border router\'s routing '
             'table and, in an echoed flow, receive an echo for a packet sent after the disruption',
             default=False),
    'metric': S('string', 'Metric', 'For metric', enum=sorted(METRICS)),
    'op': S('string', 'Comparison', 'For metric. Default: worse than the value (< for the delivery ratio, the delivered '
            'load and the share of joined routers; >= otherwise)', enum=OPS,
            **{'x-default': {'rule': 'worse_than', 'up': '<', 'down': '>=',
                             'up_metrics': ['pdr', 'delivered_pps', 'joined_fraction'],
                             'text': 'worse than the value (< for the delivery ratio, the delivered load and the share of joined '
                             'routers, else >=)'}}),
    'value': S('number', 'Value', 'For metric: the threshold, in the metric\'s unit (or a value relative to an earlier phase)'),
    'relative_to': REL,
    'per_hop': S('boolean', 'Per hop count', 'For RTT and one-way delay metrics: met when the comparison holds at any hop '
                 'count, each against the same hop count of the earlier phase', default=False),
    'flow': S('string', 'Flow', 'For traffic metrics: the flow (default: up, else the first one running)',
              enum=FLOWS, **{'x-default': {'value': 'up', 'text': 'up, else the first flow running'}}),
    'over': S('string', 'Over', 'For a metric: the value of the whole network, or that of the worst router (the '
              'border router not counted; only for the metrics that exist per router)', enum=['mesh', 'worst_node'],
              default='mesh', **{'x-enum-titles': {'mesh': 'Whole network', 'worst_node': 'Worst router'}}),
    'window_s': S('number', 'Window', 'For metric: the trailing window of packets sent', 's', minimum=1, default=60),
    'min_samples': S('integer', 'Minimum samples', 'For delivery ratio, RTT and one-way delay metrics: at least this many packets '
                     'in the window, else the condition is not decided yet', 'packets',
                     minimum=1, **{'x-default': {'rule': 'setting', 'setting': 'min_samples',
                                                 'text': 'the scenario\'s minimum samples setting'}}),
    'of': S('array', 'Conditions', 'For all / any', items={'$ref': '#/$defs/condition'}, minItems=1),
}
COND_RULES = [
    when('is', 'time', {'required': ['t_s']}, 'Give the time'),
    when('is', 'elapsed', {'required': ['s']}, 'Give the elapsed time'),
    when('is', 'node_event', {'required': ['event', 'nodes']}, 'Choose the event and the nodes'),
    when('is', 'metric', {'required': ['metric'], 'oneOf': [
        {'required': ['value'], 'not': {'required': ['relative_to']}},
        {'required': ['relative_to'], 'not': {'required': ['value']}}]},
        'Choose a metric, and either a value or a reference to an earlier phase (not both)'),
    when('is', 'all', {'required': ['of']}, 'Give the conditions to combine'),
    when('is', 'any', {'required': ['of']}, 'Give the conditions to combine'),
]
CONDITION = obj('Condition', 'A condition on the run, evaluated at each poll', COND_PROPS, ['is'],
                allOf=COND_RULES)

START = obj('Start', 'When the phase starts (default: right after the previous phase): a condition, with a timeout '
            'and what to do when it expires', dict(COND_PROPS, **{
                'timeout_s': S('number', 'Timeout', 'Give up waiting after this long', 's', minimum=0, default=3600),
                'on_timeout': S('string', 'On timeout', 'start: start anyway (flagged in the result); skip: skip this '
                                'phase; abort: end the scenario', enum=['start', 'skip', 'abort'], default='start'),
            }), ['is'], allOf=COND_RULES)

END = obj('End', 'When the phase ends: after a fixed duration, or when a condition holds, with a time limit. '
          'Default: after 60 s', dict(COND_PROPS, **{
              'after_s': S('number', 'Duration', 'A fixed duration (no condition)', 's', minimum=0),
              'max_s': S('number', 'Time limit', 'With a condition: the phase ends after this long at the latest', 's', minimum=0,
                         default=600),
          }), [], allOf=COND_RULES + [
              {'oneOf': [{'required': ['after_s'], 'not': {'anyOf': [{'required': ['is']}, {'required': ['max_s']}]}},
                         {'required': ['is'], 'not': {'required': ['after_s']}}],
               'x-message': 'The end is either a fixed duration, or a condition with a time limit'}])

LOAD = obj('Load', 'The application load from the start of the phase', {
    'flows': S('array', 'Flows', 'up: routers to border router; down: border router to each router; mcast: border '
               'router to a group; p2p: router to router. Up, down and p2p are echoed',
               items={'type': 'string', 'enum': FLOWS}, minItems=1, default=['up']),
    'rate_pps': S('number', 'Rate', 'Offered packets per second of each flow, whole network', 'packets/s',
                  exclusiveMinimum=0),
    'interval_s': S('number', 'Interval', 'Instead of a rate: mean interval between a router\'s packets', 's',
                    minimum=0.001, **{'x-default': {'value': 30, 'text': '30 s when no rate is given'}}),
    'rate_of': REL,
    'max_rate_pps': S('number', 'Rate limit', 'With an interval: at most this rate over the whole network, so '
                      'that the load stays light at any network size', 'packets/s', exclusiveMinimum=0),
    'payload_b': S('integer', 'Payload', 'UDP payload', 'bytes', minimum=32, maximum=1232, default=64),
    'dist': S('string', 'Packet spacing', 'fixed: regular; exp: random (Poisson)', enum=['fixed', 'exp'], default='exp'),
    'nodes': SELECTOR,
    'echo': S('boolean', 'Echo', 'The targets answer each packet so that the senders measure the RTT', default=True),
}, [], allOf=[exclusive(['rate_pps', 'interval_s', 'rate_of'], 'Give one of rate, interval and relative rate'),
              exclusive(['rate_pps', 'max_rate_pps'], 'A rate limit applies only with an interval'),
              exclusive(['rate_of', 'max_rate_pps'], 'A rate limit applies only with an interval')])

ACTION = obj('Action', 'Something done at the start of the phase, after the load is set', {
    'do': S('string', 'Action', 'kill: switch off; restart: switch off and start again; leave: interface down (a graceful '
            'leave); cut_links: cut every link of the nodes (or those to the peers); partition: cut the links '
            'between groups a and b; degrade_links: set every link of the nodes to the given RSSI; interferer_add, '
            'interferer_remove: external interference (central medium); mark: a note in the logs', enum=ACTIONS),
    'nodes': SELECTOR,
    'peers': SELECTOR,
    'a': SELECTOR,
    'b': SELECTOR,
    'for_s': S('number', 'Duration', 'Undone after this long (switched-off nodes restarted, interface up, '
               'links restored, interferer removed); permanent when omitted', 's', exclusiveMinimum=0),
    'rssi_dbm': S('number', 'RSSI', 'For degrade_links: the RSSI of every link of the nodes', 'dBm', maximum=0, minimum=-200),
    'spec': S('string', 'Interferer', 'For interferer_add: as wssimserver --interferer (docs/MEDIUM.md §13.1), '
              'e.g. "chan=0-9,level=-75,kind=fsk,pattern=ge:20ms:80ms"'),
    'name': S('string', 'Name', 'For interferer_add and interferer_remove ("all": every one)'),
    'label': S('string', 'Label', 'Name of the nodes this action picked, for later selections (select label)'),
    'text': S('string', 'Text', 'For mark: the note written in the logs'),
}, ['do'], allOf=[
    when('do', 'kill', {'required': ['nodes']}, 'Choose the nodes to switch off'),
    when('do', 'restart', {'required': ['nodes']}, 'Choose the nodes to restart'),
    when('do', 'leave', {'required': ['nodes']}, 'Choose the nodes that leave'),
    when('do', 'cut_links', {'required': ['nodes']}, 'Choose the nodes whose links are cut'),
    when('do', 'degrade_links', {'required': ['nodes', 'rssi_dbm']}, 'Choose the nodes and the RSSI of their links'),
    when('do', 'partition', {'required': ['a', 'b']}, 'Choose the two groups (a and b)'),
    when('do', 'interferer_add', {'required': ['spec']}, 'Give the interferer specification'),
    when('do', 'interferer_remove', {'required': ['name']}, 'Give the interferer name'),
])

MEASURE = obj('Measure', 'What the phase measures (default: traffic)', {
    'sets': S('array', 'Measurements', 'Any of: ' + '; '.join(f'{k}: {v}' for k, v in MEASURE_SETS.items()),
              items={'type': 'string', 'enum': list(MEASURE_SETS)}, default=['traffic']),
    'settle_s': S('number', 'Settling time', 'Time after the start that is not measured', 's', minimum=0, default=0),
}, [])

REPEAT = obj('Repeat', 'The load changes at each iteration until a condition holds (a capacity search)', {
    'max': S('integer', 'Iterations', 'Maximum number, confirmations included', minimum=1, maximum=100, default=12),
    'mul': S('number', 'Rate factor', 'The rate is multiplied by this at each iteration', 'ratio', exclusiveMinimum=1,
             default=1.5),
    'add_pps': S('number', 'Rate increment', 'Instead of a factor: the rate grows by this at each iteration', 'packets/s',
                 exclusiveMinimum=0),
    'window_s': S('number', 'Measurement window', 'Measured time of an iteration (extended when the rate '
                  'gives too few packets)', 's', minimum=1, default=60),
    'settle_s': S('number', 'Settling time', 'Time at the new load before the window', 's', minimum=0, default=15),
    'confirm': S('integer', 'Confirmations', 'The condition must hold on this many windows in a row at the same load',
                 'windows', minimum=1, maximum=5, default=2),
    'until': {'$ref': '#/$defs/condition', 'description': 'Stop when this holds on an iteration\'s measurements'},
}, ['until'], allOf=[exclusive(['mul', 'add_pps'], 'Give a rate factor or a rate increment, not both')])

PHASE = obj('Phase', 'A hand-written phase: start condition, load, actions, measurements, and end condition or '
            'repetition', {
    'name': S('string', 'Name', 'Unique name, used by later phases'),
    'start': START,
    'actions': S('array', 'Actions', 'Done in order at the start, after the load is set', items=ACTION),
    'load': {'oneOf': [LOAD, {'type': 'string', 'enum': ['off', 'keep']}], 'title': 'Load',
             'description': 'The load from this phase on: settings, "off", or "keep" (the default)',
             'x-message': 'The load is either settings, "off" or "keep"'},
    'measure': MEASURE,
    'end': END,
    'repeat': REPEAT,
}, ['name'], allOf=[exclusive(['end', 'repeat'], 'A phase has an end or a repetition, not both')])

SETTINGS = obj('Settings', 'Settings of the whole scenario', {
    'poll_s': S('number', 'Poll interval', 'How often conditions and disruptions are evaluated while waiting', 's',
                minimum=0.5, default=5),
    'drain_s': S('number', 'Drain time', 'Packets sent this long before an evaluation are not counted yet', 's',
                 minimum=0, default=10),
    'min_samples': S('integer', 'Minimum samples', 'Packets a window needs before a delivery ratio, RTT or '
                     'one-way delay condition is decided', 'packets', minimum=1, default=100),
    'min_node_samples': S('integer', 'Minimum samples per router', 'Packets a router needs in a window before '
                          'its own delivery ratio, loss or RTT counts (for the worst router and for rankings)', 'packets',
                          minimum=1, default=5),
    'parent_min_dbm': S('number', 'Parent threshold', 'Links at or below this level cannot carry a new parent: '
                        'routers that would need them are not counted as repairable (the stack\'s DEVICE_MIN_SENS '
                        '-93 dBm + CAND_PARENT_THRESHOLD 10 dB + hysteresis 3 dB)', 'dBm', default=-80),
    'load': LOAD,
}, [])


def schema_top_fields():
    return ['format', 'stack', 'name', 'description', 'settings', 'report', 'phases', 'plots']


PLOT = obj('Plot', 'A graph of the run\'s report: one measured quantity against another, per report window or '
           'per step', {
    'title': S('string', 'Title', 'Shown above the graph',
               **{'x-default': {'text': '"<vertical axis> against <horizontal axis>"'}}),
    'x': S('string', 'X axis', 'The quantity along the horizontal axis', enum=NUMERIC_COLUMNS,
           **{'x-enum-titles': {k: v[1] for k, v in SERIES_COLUMNS.items()}}),
    'y': {'title': 'Y axis', 'description': 'One quantity, or several drawn together (for instance the lowest, '
          'mean and highest router current)', 'x-enum-titles': {k: v[1] for k, v in SERIES_COLUMNS.items()},
          'oneOf': [{'type': 'string', 'enum': NUMERIC_COLUMNS},
                    {'type': 'array', 'items': {'type': 'string', 'enum': NUMERIC_COLUMNS}, 'minItems': 1}],
          'x-message': 'Choose one or more quantities for the vertical axis'},
    'points': S('string', 'Points', 'One point per report window (10 s by default), or one per step (a capacity '
                'search gives one per load level)', enum=PLOT_POINTS, default='windows',
                **{'x-enum-titles': {'windows': 'Over time (each report window)', 'steps': 'Per step'}}),
    'steps': S('array', 'Steps', 'Only the points of these steps; default: every step',
               items={'type': 'string'}, minItems=1),
    'kind': S('string', 'Kind', 'Points joined by a line (in order along the horizontal axis), or points only',
              enum=PLOT_KINDS,
              **{'x-default': {'rule': 'by_field', 'field': 'points', 'map': {'windows': 'line', 'steps': 'scatter'},
                               'text': 'a line over time, points per step'},
                 'x-enum-titles': {'line': 'Line', 'scatter': 'Points'}}),
}, ['x', 'y'])

REPORT = obj('Report', 'How the run\'s report is made', {
    'window_s': S('number', 'Report window', 'The report\'s time series have one row per window of this length; '
                  'counters and power are sampled at this period', 's', minimum=1,
                  default=REPORT_WINDOW_S),
}, [])
