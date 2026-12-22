#!/usr/bin/env python3
"""Scenario files: vocabulary, JSON Schema, building blocks, validation and
dry check (docs/SCENARIOS.md). Used by sim_utils/scenario.py; standard library
only.

The JSON Schema carries every rule a form generator needs: titles,
descriptions, units ("x-unit"), defaults, enumerations, mutually exclusive
fields (oneOf / not), fields required per kind (if / then), and a plain-words
message per composite rule ("x-message"). check() validates a document in one
round: the schema with a small validator of the keywords used here, then the
meaning (references to earlier phases, labels, disruptions, interferer
specifications), with every error as {"path", "message"} against what the
user wrote (a block's errors point at the block's own parameters).
"""
import copy, math, re

import stacks

FORMAT = 'wssim-scenario 1'

# --------------------------------------------------------------- vocabulary

# name: (unit, description, measurement set, worse: "high" or "low")
METRICS = {
    'pdr': ('ratio', 'Delivery ratio of the flow: echoes received / requests sent; for multicast, receptions / '
            '(sends x members expected to receive)', 'traffic', 'low'),
    'rtt.mean_ms': ('ms', 'Mean round-trip time (request and echo)', 'traffic', 'high'),
    'rtt.p50_ms': ('ms', 'Median round-trip time', 'traffic', 'high'),
    'rtt.p95_ms': ('ms', '95th percentile of the round-trip time', 'traffic', 'high'),
    'rtt.max_ms': ('ms', 'Maximum round-trip time', 'traffic', 'high'),
    'rtt.min_ms': ('ms', 'Minimum round-trip time', 'traffic', 'high'),
    'latency.mean_ms': ('ms', 'Mean one-way delay (send to reception at the target)', 'traffic', 'high'),
    'latency.p95_ms': ('ms', '95th percentile of the one-way delay', 'traffic', 'high'),
    'latency.max_ms': ('ms', 'Maximum one-way delay', 'traffic', 'high'),
    'offered_pps': ('packets/s', 'Packets sent per second by the flow, measured over the whole network', 'traffic', 'high'),
    'delivered_pps': ('packets/s', 'Packets delivered (echoed) per second, whole network', 'traffic', 'low'),
    'queue.mean_max': ('frames', 'Highest mean queue depth of a node (MAC and adaptation layer) over the window',
                       'queues', 'high'),
    'queue.now_max': ('frames', 'Highest queue depth of a node at the end of the window', 'queues', 'high'),
    'queue.drops': ('packets', 'Packets dropped by full adaptation-layer queues (all nodes) in the window', 'queues',
                    'high'),
    'mac.retries_per_frame': ('retries', 'MAC retries per unicast frame delivered, whole network', 'queues', 'high'),
    'mac.give_up': ('frames', 'Unicast frames the MAC gave up (no ACK, channel access, other), all nodes, in the '
                    'window', 'queues', 'high'),
    'mac.cca_fail_rate': ('ratio', 'Channel-access failures / CCA attempts, whole network', 'queues', 'high'),
    'mesh.joined_fraction': ('ratio', 'Routers with a route to the border router (parent chain)', 'mesh', 'low'),
    'mesh.orphans': ('nodes', 'Running routers without a route to the border router', 'mesh', 'high'),
    'mesh.parent_changes': ('changes', 'Parent changes in the window, all routers', 'mesh', 'high'),
    'mesh.max_hops': ('hops', 'Depth of the deepest router', 'mesh', 'high'),
    'power.avg_ma': ('mA', 'Mean of the routers\' average currents in the window (needs power recording)', 'power',
                     'high'),
    'medium.frames_per_s': ('frames/s', 'Frames sent per second, whole network', 'medium', 'high'),
    'medium.airtime_s_per_s': ('s/s', 'Total airtime of the frames sent, per second of the window (all nodes)',
                               'medium', 'high'),
    'medium.loss_share': ('ratio', 'Share of the frames heard by listening receivers that were lost (central medium)',
                          'medium', 'high'),
    'loss': ('ratio', 'Share of the application packets lost in the window (not delivered, or not echoed for an '
             'echoed flow): one minus the delivery ratio', 'traffic', 'high'),
    'mac.retries': ('retries', 'MAC retransmissions of the unicast frames delivered in the window, all nodes', 'queues', 'high'),
    'medium.collisions': ('frames', 'Frames lost at a receiver because another frame or an external interferer '
                          'overlapped them, all receivers, in the window', 'medium', 'high'),
    'medium.collision_share': ('ratio', 'Share of the frames heard by listening receivers that were lost to a '
                               'collision', 'medium', 'high'),
}
# The metrics that also exist per node, for "over": "worst_node" (the border
# router is not counted): name -> what the per-node value is
PER_NODE = {
    'pdr': 'the delivery ratio of the packets the router originated',
    'loss': 'the share of the packets the router originated that were lost',
    'rtt.mean_ms': 'the mean RTT of the packets the router originated',
    'rtt.p95_ms': 'the 95th percentile RTT of the packets the router originated',
    'rtt.max_ms': 'the maximum RTT of the packets the router originated',
    'queue.mean_max': 'the router\'s mean queue depth (MAC and adaptation layer)',
    'queue.drops': 'the packets the router\'s full queue dropped',
    'mac.retries': 'the MAC retransmissions of the router\'s unicast frames delivered',
    'mac.retries_per_frame': 'the router\'s MAC retries per unicast frame delivered',
    'mac.give_up': 'the unicast frames the router\'s MAC gave up',
    'medium.collisions': 'the frame receptions lost to a collision at the router',
    'medium.collision_share': 'the frame receptions lost to a collision at the router over those it heard',
    'power.avg_ma': 'the router\'s average current',
}
# Node ranking for selectors (rank_by): name -> (unit, title, description).
# The highest values are picked; the border router is never ranked.
RANK_METRICS = {
    'queue.mean': ('frames', 'mean queue', 'Mean queue depth of the node (MAC plus adaptation layer) over the '
                   'ranking window'),
    'queue.max': ('frames', 'queue peak', 'Exact peak of the node\'s queue depth (MAC plus adaptation layer), '
                  'reported at every report window: the ranking window may start up to one window early'),
    'rtt.mean_ms': ('ms', 'mean RTT', 'Mean round-trip time of the node\'s packets in the ranking window'),
    'rtt.max_ms': ('ms', 'maximum RTT', 'Maximum round-trip time of the node\'s packets in the ranking window'),
    'mac.retries_per_frame': ('retries', 'MAC retries per frame', 'MAC retries per unicast frame the node delivered '
                              'in the ranking window'),
    'mac.retries': ('retries', 'MAC retries', 'MAC retransmissions of the unicast frames the node delivered in the '
                    'ranking window'),
    'medium.collisions': ('frames', 'collisions', 'Frames lost to a collision while the node was receiving, in the '
                          'ranking window (another frame or an external interferer overlapping them)'),
    'loss': ('ratio', 'loss', 'Share of the node\'s packets lost in the ranking window (packets it sent, and for '
             'downlink traffic the packets sent to it)'),
    'subtree': ('nodes', 'subtree size', 'Routers below the node in the routing tree when the step starts'),
    'children': ('nodes', 'number of children', 'Routers whose preferred parent is the node when the step starts'),
}
RANK_ALIASES = {'mac.collisions': 'medium.collisions'}     # accepted, hidden
# Plain titles of the metrics, for sentences
METRIC_TITLES = {
    'pdr': 'the delivery ratio', 'loss': 'the loss', 'rtt.mean_ms': 'the mean RTT', 'rtt.p50_ms': 'the median RTT',
    'rtt.p95_ms': 'the RTT p95', 'rtt.max_ms': 'the maximum RTT', 'rtt.min_ms': 'the minimum RTT',
    'latency.mean_ms': 'the mean one-way delay', 'latency.p95_ms': 'the one-way delay p95',
    'latency.max_ms': 'the maximum one-way delay', 'offered_pps': 'the offered load',
    'delivered_pps': 'the delivered load', 'queue.mean_max': 'the highest mean queue depth',
    'queue.now_max': 'the highest queue depth at the end', 'queue.drops': 'the queue drops', 'mac.retries': 'the MAC retries',
    'mac.retries_per_frame': 'the MAC retries per frame', 'mac.give_up': 'the frames given up by the MAC',
    'mac.cca_fail_rate': 'the channel-access failure rate', 'mesh.joined_fraction': 'the share of joined routers',
    'mesh.orphans': 'the routers without a route', 'mesh.parent_changes': 'the parent changes',
    'mesh.max_hops': 'the depth of the deepest router', 'power.avg_ma': 'the routers\' mean current',
    'medium.frames_per_s': 'the frames per second', 'medium.airtime_s_per_s': 'the airtime',
    'medium.loss_share': 'the share of frames lost', 'medium.collisions': 'the collisions',
    'medium.collision_share': 'the share of frames lost to collisions', 'capacity_pps': 'the capacity',
}
SAMPLED = ('pdr', 'rtt.', 'latency.', 'loss')     # metrics that need min_samples packets
# The columns of report.json "series" (windows and steps), for plots: name ->
# (unit, title, description). Every column is a number (null when not measured).
SERIES_COLUMNS = {
    't_start_s': ('s', 'Start', 'Start of the window or step (virtual time)'),
    't_end_s': ('s', 'End', 'End of the window or step (virtual time)'),
    't_mid_s': ('s', 'Time', 'Middle of the window or step (virtual time)'),
    'step_index': ('', 'Step', 'Index of the scenario step running; empty outside a step'),
    'offered_pps': ('packets/s', 'Offered load', 'Packets sent per second by the main flow (up if running, else '
                    'the first), whole network'),
    'delivered_pps': ('packets/s', 'Delivered load', 'Packets delivered (echoed) per second, main flow'),
    'pdr': ('ratio', 'Delivery ratio', 'Packets delivered (echoed) over packets sent, main flow'),
    'loss': ('ratio', 'Loss', 'One minus the delivery ratio, main flow'),
    'rtt.min_ms': ('ms', 'RTT min', 'Smallest round-trip time, main flow'),
    'rtt.mean_ms': ('ms', 'RTT mean', 'Mean round-trip time, main flow'),
    'rtt.p95_ms': ('ms', 'RTT p95', '95th percentile of the round-trip time, main flow'),
    'rtt.max_ms': ('ms', 'RTT max', 'Maximum round-trip time, main flow'),
    'latency.mean_ms': ('ms', 'One-way delay mean', 'Mean one-way delay, main flow'),
    'latency.p95_ms': ('ms', 'One-way delay p95', '95th percentile of the one-way delay, main flow'),
    'mac.retries': ('retries', 'MAC retries', 'MAC retransmissions of the unicast frames delivered, all nodes'),
    'mac.retries_per_frame': ('retries', 'MAC retries per frame', 'MAC retries per unicast frame delivered, all nodes'),
    'medium.collisions': ('frames', 'Collisions', 'Frames lost at a receiver to a collision, all receivers'),
    'medium.collision_share': ('ratio', 'Collision share', 'Receptions lost to a collision over frames heard'),
    'queue.mean_max': ('frames', 'Highest mean queue depth', 'Highest mean queue depth of a node (MAC plus adaptation '
                       'layer)'),
    'power.min_ma': ('mA', 'Current min', 'Lowest average current of a router (needs power recording)'),
    'power.mean_ma': ('mA', 'Current mean', 'Mean of the routers\' average currents (needs power recording)'),
    'power.max_ma': ('mA', 'Current max', 'Highest average current of a router (needs power recording)'),
    'power.max_node': ('', 'Highest-current router', 'The router with the highest average current'),
    'power.br_ma': ('mA', 'Border router current', 'Average current of the border router (needs power recording)'),
    'mesh.joined_fraction': ('ratio', 'Joined routers', 'Share of the running routers with a route to the border router '
                             'at the end of the window or step'),
}
PLOT_POINTS = ['windows', 'steps']
PLOT_KINDS = ['line', 'scatter']
REPORT_WINDOW_S = 10
MEASURE_SETS = {
    'traffic': 'Delivery, RTT and one-way delay (overall and per hop count), offered and delivered load',
    'queues': 'Per node: queue depths, drops, MAC retries and give-ups, channel-access failures',
    'mesh': 'Topology: parents, depths, orphans, parent changes, RPL control messages',
    'power': 'Per node: charge and average current in the phase, by state (needs power recording)',
    'medium': 'Frames, airtime and reception outcomes of the radio medium',
}
FLOWS = ['up', 'down', 'mcast', 'p2p']
CONDITION_KINDS = ['immediately', 'time', 'elapsed', 'formed', 'node_event', 'repaired', 'metric', 'all', 'any']
NODE_EVENTS = ['joined', 'parent_changed', 'parent_lost', 'restarted']
DISRUPTIONS = ['kill', 'leave', 'cut_links', 'partition', 'degrade_links']
ACTIONS = DISRUPTIONS + ['restart', 'interferer_add', 'interferer_remove', 'mark']
SELECTS = ['id', 'ids', 'all', 'hop', 'br_children', 'ancestor', 'storey', 'area', 'step', 'label', 'deepest']
PICKS = ['all', 'top', 'top_fraction', 'above', 'largest_subtree', 'most_children', 'random', 'fraction', 'first']
RANKED_PICKS = ['top', 'top_fraction', 'above']
OUTAGE_MODES = ['off', 'off_then_on', 'on']
OPS = ['>=', '>', '<=', '<', '==']
INTERFERER_KEYS = ['chan', 'level', 'at', 'pos', 'eirp', 'pattern', 'hop', 'kind', 'rate', 'pre', 'adj', 'name',
                   'from', 'until']


def default_op(metric):
    """The comparison when a condition gives none: "worse than" the value."""
    return '<' if METRICS.get(metric, ('', '', '', 'high'))[3] == 'low' else '>='

# ------------------------------------------------------------- JSON Schema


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

SEL_HOP1_WORST = {'select': 'hop', 'hop': 1, 'pick': 'largest_subtree'}
ALL_SETS = ['traffic', 'queues', 'mesh', 'power', 'medium']


# The load of a probe without a rate: "per_router" in the probe's x-default
PROBE_INTERVAL_S, PROBE_MAX_PPS = 30, 0.5


# The expansions below read an entry with every default filled in (params_of).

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
    return _probe_phase(name, params_of('probe', {'duration_s': p['probe_s'], 'flows': p['flows'],
                                                  'payload_b': p['payload_b']}))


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
    return p.get('name') or params_of('node_outage', {k: v for k, v in p.items() if k != 'name'})['name']


def _outage_back(name, nodes, max_s, sets=None):
    """A phase that switches back on the nodes of step `nodes` and ends when they are back."""
    sel = {'select': 'step', 'step': nodes}
    return {'name': name, 'actions': [{'do': 'restart', 'nodes': sel}], 'measure': {'sets': sets or ALL_SETS},
            'end': {'is': 'formed', 'milestone': 'ready', 'fraction': 1, 'nodes': sel, 'max_s': max_s}}


def node_outage(p, sets=None, with_load=True):
    """sets: the measurements (default ALL_SETS); with_load False: no load
    (a stack's own version of the block, Stack.expand)."""
    name = _outage_name(p)
    p = params_of('node_outage', p)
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


def name_default(use):
    """The x-default of a block entry's name."""
    return BLOCKS[use].get('name_default', {'value': use, 'text': 'the block\'s name'})


# ---------------------------------------------------------------- defaults
#
# A default is declared once, in the schema of its field ("default", or "x-default" with a value or a rule), and read
# through defaults_of: the expansions, the dry run, the driver and the report take a completed copy and read p['field'].
# What a file wrote stays as written in the plan and in the result. The defaults that no field's schema can state (of a
# field the schema requires, or of a whole part of a phase) are the tables OMITTED and UNDECLARED.

# What a hand-written phase does without the field
OMITTED = {'start': {'is': 'immediately'}, 'actions': [], 'load': 'keep', 'measure': {}, 'end': {'after_s': 60}}
UNDECLARED = {
    'selector': {'select': 'all', 'hop': 1},        # hop: the border router's children
    'condition': {'is': 'immediately'},
    'load': {'nodes': {'select': 'all'}},
    'rate_of': {'metric': 'capacity_pps'},          # a load relative to an earlier phase: to its capacity
}


def _given_default(x):
    """(whether field schema x declares a default that does not depend on other fields, that default)"""
    xd = x.get('x-default') or {}
    return ('default' in x or 'value' in xd), x.get('default', xd.get('value'))


def _ruled_default(xd, entry, settings):
    """(whether the rule of an x-default gives a value for this entry, that value)"""
    rule = xd.get('rule')
    if rule in ('by_field', 'by_kind'):
        field, by = entry.get(xd['field'] if rule == 'by_field' else 'is'), xd['map']
        if isinstance(field, str) and field in by:
            return True, by[field]
        # an unknown value is an error of its own: the first
        return rule == 'by_field', next(iter(by.values()))
    if rule == 'if_field':
        return True, xd['then'] if xd['field'] in entry else xd['else']
    if rule == 'setting' and settings is not None:
        return True, settings[xd['setting']]
    if rule == 'worse_than' and 'metric' in entry:
        return True, default_op(entry['metric'])
    return False, None


def defaults_of(props, entry, settings=None, also=None, skip=()):
    """A copy of entry with the default of each field of props (field schemas) that it leaves out. settings: the
    scenario's, for a field whose default is one of them; also: defaults that props does not state, which win; skip: fields
    left as they are."""
    out = {}
    also = also or {}
    for k, x in props.items():
        if k not in entry and k not in skip and k not in also:
            has, v = _given_default(x)
            if has:
                out[k] = copy.deepcopy(v)
    out.update({k: copy.deepcopy(v) for k, v in also.items() if k not in entry})
    out.update(entry)
    for k, x in props.items():
        if k not in out and k not in skip and 'x-default' in x:
            has, v = _ruled_default(x['x-default'], out, settings)
            if has:
                out[k] = v
    return out


def params_of(use, p):
    """A block entry with every default filled in, its name included."""
    b = BLOCKS[use]
    return defaults_of(dict(b['params'], name={'x-default': name_default(use)}), p, also=b.get('defaults'))


def selector_of(sel):
    return defaults_of(SELECTOR['properties'], sel, also=UNDECLARED['selector'])


def condition_of(c, settings=None, sch=None):
    """A condition (sch: START or END, for the fields a phase's start or end adds to it). The flow is left out: "up, else
    the first flow running" is known during the run only (scenario.Driver.flow_of)."""
    also = {} if 'after_s' in c else UNDECLARED['condition']
    return defaults_of((sch or CONDITION)['properties'], c, settings, also, skip=('flow',))


def relative_of(rel, also=None):
    """A reference to an earlier phase. Without a metric: the condition's, or of a load's (rate_of) the capacity."""
    return defaults_of(REL['properties'], rel, also=also)


def rate_of(load):
    return relative_of(load['rate_of'], UNDECLARED['rate_of'])


def load_of(load):
    return defaults_of(LOAD['properties'], load, also=UNDECLARED['load'])


def part_of(p, field):
    """The start, measure, end or repeat of a phase, complete; what the phase does without the field when it has none."""
    given = p.get(field)
    if not isinstance(given, dict):
        given = OMITTED[field]
    sch = {'start': START, 'measure': MEASURE, 'end': END, 'repeat': REPEAT}[field]
    return condition_of(given, sch=sch) if field in ('start', 'end') else defaults_of(sch['properties'], given)


def settings_of(doc, st):
    """Every setting of a scenario of stack st (a registered Stack), complete."""
    return defaults_of(SETTINGS['properties'], doc.get('settings', {}), also=st.defaults)


def report_of(doc):
    return defaults_of(REPORT['properties'], doc.get('report') or {})


def plot_of(plot):
    return defaults_of(PLOT['properties'], plot)


def _reading_defaults(use, f):
    return lambda p: f(params_of(use, p))


for _use, _b in BLOCKS.items():
    _b['expand'] = _reading_defaults(_use, _b['expand'])


# ------------------------------------------------------------------ stacks
#
# A scenario names its stack ("stack", default "wisun"): the steps,
# actions, conditions, selectors and metrics it may use depend on it. The
# stacks are sim_utils/stacks: Wi-SUN built in, the others plugins, whose
# items extend() adds to the tables above. The validator refuses what the
# stack lacks, with the reason; catalog() gives the vocabulary per stack to
# the tools that write scenarios.

_COND_WORDS = {}        # a stack's condition -> f(c, start): its words in the dry run
_ACTION_WORDS = {}      # a stack's action -> f(a): its words in a phase title
_BLOCK_TITLES = {}      # a stack's block -> f(p): the title of its phases
_CORE = {}              # the core's own schema, before any plugin (freeze_core)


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


def freeze_core():
    """Keep the core's own schema (before any plugin): a file without
    "stack" is checked against it (legacy_schema)."""
    sch = copy.deepcopy(schema())
    sch['properties'].pop('stack', None)
    _CORE['legacy'] = sch


def not_installed(stack):
    return f'The stack "{stack}" is not installed in this emulator ({stacks.ENV})'


def _not_in(stack, kind, name):
    """The message refusing an item of a kind that the stack lacks."""
    reg = stacks.registry()
    st = reg[stack]
    what = {'blocks': 'The step', 'actions': 'The action', 'conditions': 'The condition',
            'node_events': 'The event', 'selects': 'The selection', 'picks': 'The pick', 'rank_by': 'The ranking',
            'metrics': 'The metric', 'sets': 'The measurement', 'settings': 'The setting',
            'phase_fields': 'The field', 'top_level': 'The field', 'block_params': 'The parameter',
            'condition_fields': 'The field'}[kind]
    why = st.why(name, kind)
    if why is None:
        has = [o.info['title'] for o in reg.values() if o.id != stack and name in (o.vocab.get(kind) or [])]
        why = f'it exists only for the {has[0]}' if has else 'it does not exist for this stack'
    return f'{what} "{name}" is not available for the {st.info["title"]}: {why}'


def _stack_checks(doc, errs):
    """Refuse what the file's stack lacks (docs/SCENARIOS.md §13)."""
    stack = doc.get('stack', stacks.DEFAULT)
    reg = stacks.registry()
    if stack not in reg:
        return                                  # refused by check()
    v = reg[stack].vocab

    def bad(path, kind, name):
        errs.append({'path': path, 'message': _not_in(stack, kind, name)})

    def sel(s, path):
        if not isinstance(s, dict):
            return
        # only known names: an unknown one is the schema's error
        if s.get('select') in SELECTS and s['select'] not in v['selects']:
            bad(path + '/select', 'selects', s['select'])
        if s.get('pick') in PICKS and s['pick'] not in v['picks']:
            bad(path + '/pick', 'picks', s['pick'])
        if s.get('rank_by') in RANK_METRICS and s['rank_by'] not in v['rank_by']:
            bad(path + '/rank_by', 'rank_by', s['rank_by'])

    def cond(c, path):
        if not isinstance(c, dict):
            return
        if c.get('is') in CONDITION_KINDS and c['is'] not in v['conditions']:
            bad(path + '/is', 'conditions', c['is'])
        if c.get('event') in NODE_EVENTS and c['event'] not in v['node_events']:
            bad(path + '/event', 'node_events', c['event'])
        if c.get('metric') in METRICS and c['metric'] not in v['metrics']:
            bad(path + '/metric', 'metrics', c['metric'])
        if v['condition_fields'] is not None:
            for k in c:
                if k not in v['condition_fields'] and k in COND_PROPS:
                    bad(f'{path}/{k}', 'condition_fields', k)
        if 'nodes' in c:
            sel(c['nodes'], path + '/nodes')
        for i, x in enumerate(c.get('of') or []):
            cond(x, f'{path}/of/{i}')
        rel = c.get('relative_to')
        if isinstance(rel, dict) and rel.get('metric') in METRICS and rel['metric'] not in v['metrics']:
            bad(path + '/relative_to/metric', 'metrics', rel['metric'])

    for k in doc:
        if k not in v['top_level'] and k in schema_top_fields():
            bad('/' + k, 'top_level', k)
    st = doc.get('settings')
    if isinstance(st, dict):
        for k in st:
            if k not in v['settings'] and k in SETTINGS['properties']:
                bad('/settings/' + k, 'settings', k)
    for i, p in enumerate(doc.get('phases') or []):
        if not isinstance(p, dict):
            continue
        path = f'/phases/{i}'
        if 'use' in p:
            use = p.get('use')
            if use not in BLOCKS:
                continue                        # the schema's error
            if use not in v['blocks']:
                bad(path + '/use', 'blocks', use)
                continue
            allowed = v['block_params'].get(use)
            for k in p:
                if allowed is not None and k not in allowed + ['use', 'name'] and k in BLOCKS[use]['params']:
                    errs.append({'path': f'{path}/{k}', 'message': _not_in(stack, 'block_params', k)})
            if 'nodes' in p:
                sel(p['nodes'], path + '/nodes')
            continue
        for k in p:
            if k not in v['phase_fields'] and k in PHASE['properties'] and not (k == 'load' and p[k] == 'keep'):
                bad(f'{path}/{k}', 'phase_fields', k)
        for j, x in enumerate(((p.get('measure') or {}).get('sets') or []) if isinstance(p.get('measure'), dict)
                              else []):
            if x in MEASURE_SETS and x not in v['sets']:
                bad(f'{path}/measure/sets/{j}', 'sets', x)
        for j, a in enumerate(p.get('actions') or []):
            if not isinstance(a, dict):
                continue
            if a.get('do') is not None and a['do'] not in v['actions'] and a['do'] in ACTIONS:
                bad(f'{path}/actions/{j}/do', 'actions', a['do'])
            for o in reg.values():          # the fields a stack added, wherever they are
                o.action_check(a, f'{path}/actions/{j}', errs)
            for f in ('nodes', 'peers', 'a', 'b'):
                if f in a:
                    sel(a[f], f'{path}/actions/{j}/{f}')
        for o in reg.values():
            o.phase_check(p, path, errs)
        for f in ('start', 'end'):
            cond(p.get(f), f'{path}/{f}')
        if isinstance(p.get('repeat'), dict):
            cond(p['repeat'].get('until'), path + '/repeat/until')


def schema_top_fields():
    return ['format', 'stack', 'name', 'description', 'settings', 'report', 'phases', 'plots']


# ----------------------------------------------------------------- catalog

_ACTION_INFO = {    # title, description, fields (required first)
    'kill': ('Switch off', 'Switch the nodes off (the program stopped, its radio off); with a duration, started '
             'again afterwards as fresh instances (a power-up)', ['nodes'], ['for_s', 'label']),
    'restart': ('Restart', 'Switch the nodes off and start them again at once (fresh instances); a node switched '
                'off earlier is started again', ['nodes'], ['label']),
    'leave': ('Leave the network', 'Interface down (a graceful leave); with a duration, up again afterwards',
              ['nodes'], ['for_s', 'label']),
    'cut_links': ('Cut links', 'Cut every link of the nodes (or only those to the peers), both directions; with a '
                  'duration, restored afterwards', ['nodes'], ['peers', 'for_s', 'label']),
    'partition': ('Split the network', 'Cut every link between group a and group b; with a duration, restored '
                  'afterwards', ['a', 'b'], ['for_s']),
    'degrade_links': ('Weaken links', 'Set every link of the nodes to the given level; with a duration, restored '
                      'afterwards', ['nodes', 'rssi_dbm'], ['for_s', 'label']),
    'interferer_add': ('Add an interferer', 'An external interferer on the central medium', ['spec'],
                       ['name', 'for_s']),
    'interferer_remove': ('Remove an interferer', 'Remove an interferer by name ("all": every one)', ['name'], []),
    'mark': ('Mark', 'A note in the logs and the result', [], ['text']),
}
_COND_INFO = {      # title, description (a stack may reword it: Stack.text), fields
    'immediately': ('At once', None, []),
    'time': ('At a time', 'At a virtual time since the start of the run', ['t_s']),
    'elapsed': ('After a delay', 'After a delay: from the previous step\'s end for a start, from the step\'s start '
                'for an end', ['s']),
    'formed': ('Network formed', 'The share of the routers (or the chosen nodes) are ready and in the border '
               'router\'s routing table, with no parent change for the stable time',
               ['fraction', 'stable_s', 'nodes', 'milestone']),
    'node_event': ('Node event', 'Every chosen node joined, changed or lost its parent, or restarted',
                   ['event', 'nodes', 'milestone']),
    'repaired': ('Mesh repaired', 'Every router cut off by the last disruption has a route to the border router '
                 'again; end to end: also in its routing table, with an echo when it takes part in an echoed flow',
                 ['e2e']),
    'metric': ('Measured value', 'A measured value over a trailing window compared with a threshold',
               ['metric', 'op', 'value', 'relative_to', 'over', 'window_s', 'flow', 'per_hop', 'min_samples']),
    'all': ('All of', 'Every condition of the list holds', ['of']),
    'any': ('Any of', 'At least one condition of the list holds', ['of']),
}
_SELECT_FIELDS = {'id': ['id'], 'ids': ['ids'], 'all': [], 'hop': ['hop'], 'br_children': [],
                  'ancestor': ['of', 'hop'], 'storey': ['storey'], 'area': ['box'], 'step': ['step'],
                  'label': ['label'], 'deepest': []}
_PICK_FIELDS = {'all': [], 'top': ['rank_by', 'count'], 'top_fraction': ['rank_by', 'fraction'],
                'above': ['rank_by', 'value'], 'largest_subtree': ['count'], 'most_children': ['count'],
                'random': ['count'], 'fraction': ['fraction'], 'first': ['count']}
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


def phase_defaults(st):
    """The defaults of a hand-written phase of stack st (a registered Stack), as data. omitted: what a phase
    without the field does. fields: the values of the fields left out of a start condition, a load, ... that is
    given (interval_s: without a rate)."""
    fields = st.vocab['phase_fields']
    out = {'omitted': {k: copy.deepcopy(v) for k, v in OMITTED.items() if k in fields}, 'fields': {}}
    for name, sch in (('start', START), ('load', LOAD), ('measure', MEASURE), ('end', END), ('repeat', REPEAT)):
        if name not in fields:
            continue
        # A condition's own fields have their defaults in the catalog's "conditions"
        own = [k for k in sch['properties'] if k not in COND_PROPS or sch is LOAD or sch is REPEAT]
        got = {k: _given_default(sch['properties'][k]) for k in own}
        out['fields'][name] = {k: v for k, (has, v) in got.items() if has}
    if 'measure' in fields:
        sets = out['fields']['measure']['sets']
        out['fields']['measure']['sets'] = [x for x in sets if x in st.vocab['sets']]
        out['omitted']['measure'] = dict(out['fields']['measure'])
    return out


def effective_settings(doc, st):
    """The scenario's settings with the defaults of stack st (a registered Stack) filled in."""
    every = settings_of(dict(doc, settings={}), st)
    return dict({k: every[k] for k in st.vocab['settings'] if k in every}, **doc.get('settings', {}))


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


NUMERIC_COLUMNS = list(SERIES_COLUMNS)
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

# --------------------------------------------------------------- validation


class Validator:
    """The keywords this schema uses: type, enum, const, minimum, maximum,
    exclusiveMinimum, minItems, maxItems, items, properties, required,
    additionalProperties, $ref, allOf, anyOf, oneOf, not, if/then; a
    composite rule that fails gives its "x-message"."""

    def __init__(self, root, blocks=None):
        self.root = root
        self.blocks = blocks or list(BLOCKS)    # the known blocks named in an error

    def resolve(self, s):
        while '$ref' in s:
            node = self.root
            for p in s['$ref'].lstrip('#/').split('/'):
                node = node[p]
            s = dict(node, **{k: v for k, v in s.items() if k != '$ref'})
        return s

    def ok(self, v, s):
        e = []
        self.run(v, s, '', e)
        return not e

    def run(self, v, s, path, errs):
        s = self.resolve(s)
        if 'oneOf' in s and 'x-discriminator' in s:
            # a phase, or a block named by "use"
            if not isinstance(v, dict):
                return errs.append({'path': path, 'message': 'must be an object (a phase or a block)'})
            for a in s['oneOf']:
                a = self.resolve(a)
                use = a.get('properties', {}).get('use', {}).get('enum')
                if ('use' in v and use == [v['use']]) or ('use' not in v and use is None):
                    return self.run(v, a, path, errs)
            errs.append({'path': path + '/use', 'message': f'unknown block "{v["use"]}" (known: {", ".join(self.blocks)})'})
            return
        t = s.get('type')
        types = {'object': dict, 'array': list, 'string': str, 'boolean': bool}
        if t == 'integer' and (not isinstance(v, int) or isinstance(v, bool)):
            return errs.append({'path': path, 'message': 'must be a whole number'})
        if t == 'number' and (not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v)):
            return errs.append({'path': path, 'message': 'must be a number'})
        if t in types and not isinstance(v, types[t]):
            return errs.append({'path': path, 'message': f'must be {"an" if t[0] in "aeio" else "a"} {t}'})
        if 'const' in s and v != s['const']:
            return errs.append({'path': path, 'message': f'must be "{s["const"]}"'})
        if 'enum' in s and v not in s['enum']:
            return errs.append({'path': path, 'message': f'must be one of: {", ".join(map(str, s["enum"]))}'})
        if t in ('integer', 'number'):
            unit = f' {s["x-unit"]}' if s.get('x-unit') and s['x-unit'] not in ('ratio',) else ''
            if 'minimum' in s and v < s['minimum']:
                errs.append({'path': path, 'message': f'must be at least {s["minimum"]}{unit}'})
            if 'exclusiveMinimum' in s and v <= s['exclusiveMinimum']:
                errs.append({'path': path, 'message': f'must be more than {s["exclusiveMinimum"]}{unit}'})
            if 'maximum' in s and v > s['maximum']:
                errs.append({'path': path, 'message': f'must be at most {s["maximum"]}{unit}'})
        if t == 'array':
            if 'minItems' in s and len(v) < s['minItems']:
                errs.append({'path': path, 'message': f'needs at least {s["minItems"]} entries'})
            if 'maxItems' in s and len(v) > s['maxItems']:
                errs.append({'path': path, 'message': f'has at most {s["maxItems"]} entries'})
            if 'items' in s:
                for i, x in enumerate(v):
                    self.run(x, s['items'], f'{path}/{i}', errs)
        if isinstance(v, dict) and (t == 'object' or 'required' in s or 'properties' in s):
            props = s.get('properties', {})
            for k in s.get('required', []):
                if k not in v:
                    errs.append({'path': f'{path}/{k}', 'message': 'is required'})
            for k, x in v.items():
                if k in props:
                    self.run(x, props[k], f'{path}/{k}', errs)
                elif s.get('additionalProperties') is False and not k.startswith('x_'):
                    errs.append({'path': f'{path}/{k}', 'message': f'unknown field (known: {", ".join(props)})'})
        for sub in s.get('allOf', []):
            self.run(v, sub, path, errs)
        if 'if' in s:
            if self.ok(v, s['if']) and not self.ok(v, s['then']):
                if s.get('x-message'):
                    errs.append({'path': path, 'message': s['x-message']})
                else:
                    self.run(v, s['then'], path, errs)
        if 'oneOf' in s and 'x-discriminator' not in s:
            n = sum(1 for a in s['oneOf'] if self.ok(v, a))
            if n != 1:
                # one alternative of the value's type: its own, precise errors
                alts = [self.resolve(a) for a in s['oneOf']]
                same = [a for a in alts if 'type' in a and (a['type'] == 'object') == isinstance(v, dict)]
                if len(same) == 1 and n == 0:
                    self.run(v, same[0], path, errs)
                else:
                    errs.append({'path': path, 'message': s.get('x-message', 'not a valid value here')})
        if 'anyOf' in s and not any(self.ok(v, a) for a in s['anyOf']):
            errs.append({'path': path, 'message': s.get('x-message', 'not a valid value here')})
        if 'not' in s and self.ok(v, s['not']):
            errs.append({'path': path, 'message': s.get('x-message', 'not a valid combination of fields')})


def stack_of(doc):
    """The stack of a scenario document (default: Wi-SUN; a stack that is not
    installed: Wi-SUN too, check() refuses the file)."""
    s = doc.get('stack', stacks.DEFAULT) if isinstance(doc, dict) else stacks.DEFAULT
    return s if s in stacks.registry() else stacks.DEFAULT


def expand_block(use, p, stack=stacks.DEFAULT):
    """The phases of a block entry, for the stack (its own version of a shared block: Stack.expand). Every
    expansion gets the entry with its defaults filled in."""
    st = stacks.get(stack)
    p = params_of(use, p)
    out = st.expand(use, p) if st is not None else None
    return BLOCKS[use]['expand'](p) if out is None else out


def expand(doc):
    """The phases, blocks expanded. Each phase gets x_index (its entry in the
    file: the user's step), x_step_name (the step's name) and, from a block,
    x_block and x_part (its rank in the block)."""
    out = []
    stack = stack_of(doc)
    for i, p in enumerate(doc.get('phases', []) if isinstance(doc, dict) else []):
        if isinstance(p, dict) and p.get('use') in BLOCKS:
            try:
                qs = expand_block(p['use'], p, stack)
            except (KeyError, TypeError, ValueError):
                continue
            for k, q in enumerate(qs):
                q['x_block'] = p['use']
                q['x_index'] = i
                q['x_step_name'] = step_name(p)
                q['x_part'] = k
                q['x_parts'] = len(qs)
                out.append(q)
        elif isinstance(p, dict):
            q = copy.deepcopy(p)
            q['x_index'] = i
            q['x_step_name'] = p.get('name')
            out.append(q)
    return out


def step_name(p):
    """The name of a user's step (a block entry or a phase)."""
    if p.get('use') == 'node_outage':
        return _outage_name(p)
    return p.get('name') or p.get('use')


_NUM = r'-?\d+(\.\d+)?'
_TIME = r'\d+(\.\d+)?(us|ms|s)?'


def interferer_name_issue(v):
    """Why an interferer name is refused (the conductor's rule, sim_interf.c: 1 to 31 characters, no space or tab;
    no comma, which separates the SPEC's fields), or None."""
    if not isinstance(v, str) or not v or len(v) > 31 or re.search(r'[\s,]', v):
        return 'name: 1 to 31 characters, no space or comma'
    return None


def check_interferer(spec):
    """The errors of an interferer SPEC (the server's rules: docs/MEDIUM.md
    §13.1); channels beyond the PHY's plan are accepted, as by the server."""
    errs = []
    seen = set()
    kind = None
    has_level = False
    for kv in spec.split(','):
        if '=' not in kv:
            errs.append(f'"{kv}": expected KEY=VALUE')
            continue
        k, v = kv.split('=', 1)
        if k not in INTERFERER_KEYS:
            errs.append(f'"{k}": unknown key (known: {", ".join(INTERFERER_KEYS)})')
            continue
        seen.add(k)
        def num(x, lo, hi):
            try:
                f = float(x)
                return lo <= f <= hi
            except ValueError:
                return False
        if k == 'chan':
            chans = []
            for part in v.split('/'):
                m = re.fullmatch(r'(\d+)(?:-(\d+))?', part)
                if not m or int(m.group(1)) > 65535 or (m.group(2) and not int(m.group(1)) <= int(m.group(2)) <= 65535):
                    errs.append(f'chan: "{part}" is not a channel or an ascending range (0-65535)')
                    continue
                chans += list(range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1))
            if len(chans) != len(set(chans)):
                errs.append('chan: a channel given twice')
        elif k == 'level':
            has_level = v != 'off'
            if v != 'off' and not num(v, -200, 50):
                errs.append('level: dBm from -200 to 50, or off')
        elif k == 'at':
            m = re.fullmatch(r'(\d+)(?:-(\d+))?:(.+)', v)
            if not m or (m.group(3) != 'off' and not num(m.group(3), -200, 50)):
                errs.append('at: IDS:DBM (e.g. 3:-70, 10-20:-80, 5:off)')
            has_level = True
        elif k == 'pos':
            if not re.fullmatch(rf'{_NUM}/{_NUM}(/{_NUM})?', v):
                errs.append('pos: X/Y[/Z] in metres')
            has_level = True
        elif k == 'eirp' and not num(v, -100, 60):
            errs.append('eirp: dBm from -100 to 60')
        elif k == 'pattern':
            if not (v == 'const' or re.fullmatch(rf'periodic:{_TIME}:{_TIME}(:{_TIME})?', v)
                    or re.fullmatch(rf'(ge|burst):{_TIME}:{_TIME}', v)):
                errs.append('pattern: const, periodic:PERIOD:ON[:PHASE], ge:MEAN_ON:MEAN_OFF or burst:ON:MEAN_OFF '
                            '(times in us, or with us, ms, s)')
        elif k == 'hop' and v not in ('on', 'off'):
            errs.append('hop: on or off')
        elif k == 'kind':
            kind = v
            if v not in ('noise', 'fsk'):
                errs.append('kind: noise or fsk')
        elif k == 'rate' and not num(v, 1000, 10000000):
            errs.append('rate: bit/s from 1000 to 10000000')
        elif k in ('pre', 'from', 'until') and not re.fullmatch(_TIME, v):
            errs.append(f'{k}: a time (us, or with us, ms, s)')
        elif k == 'adj' and not all(x == 'off' or num(x, -100, 200) for x in v.split('/')):
            errs.append('adj: DB/DB/... (or off)')
        elif k == 'name' and interferer_name_issue(v):
            errs.append(interferer_name_issue(v))
    if 'chan' not in seen:
        errs.append('needs chan=')
    if not has_level:
        errs.append('needs level=, at= or pos=')
    if 'pre' in seen and kind != 'fsk':
        errs.append('pre= needs kind=fsk')
    return errs


def _cond_kinds(c):
    if not isinstance(c, dict):
        return set()
    out = {c.get('is')}
    for x in c.get('of') or []:
        out |= _cond_kinds(x)
    return out


def _semantic(doc, errs):
    earlier, labels = {}, set()
    off_steps = set()           # steps that switched nodes off (kill, leave)
    names = set()
    disrupted = False

    in_outage = False

    def cond(c, path, here=None):
        if not isinstance(c, dict):
            return
        for i, x in enumerate(c.get('of') or []):
            cond(x, f'{path}/of/{i}', here)
        rel = c.get('relative_to')
        if isinstance(rel, dict):
            ok = rel.get('phase') in earlier or (here is not None and rel.get('phase') == here)
            if not ok:
                errs.append({'path': path + '/relative_to/phase', 'message': f'"{rel.get("phase")}" is not an earlier phase'})
            elif rel.get('metric') == 'capacity_pps' and 'repeat' not in earlier.get(rel['phase'], {}):
                errs.append({'path': path + '/relative_to/metric', 'message': f'"{rel["phase"]}" is not a capacity search'})
        if c.get('over') == 'worst_node' and c.get('is') == 'metric' and c.get('metric') not in PER_NODE:
            errs.append({'path': path + '/over', 'message': f'{METRIC_TITLES.get(c.get("metric"), "this metric")[:1].upper()}'
                         f'{METRIC_TITLES.get(c.get("metric"), "this metric")[1:]} has no value per router: use the '
                         'whole network'})
        if c.get('over') == 'worst_node' and c.get('per_hop'):
            errs.append({'path': path + '/per_hop', 'message': 'Per hop count does not go with the worst router'})
        if c.get('over') == 'worst_node' and c.get('relative_to'):
            errs.append({'path': path + '/relative_to', 'message': 'With the worst router, give a fixed value, not a '
                                                                   'value relative to an earlier phase'})
        if c.get('per_hop') and not str(c.get('metric', '')).startswith(('rtt.', 'latency.')):
            errs.append({'path': path + '/per_hop', 'message': 'Only for RTT and one-way delay metrics'})
        if c.get('is') == 'repaired' and not disrupted:
            errs.append({'path': path, 'message': 'A repair condition needs a disruption in this phase or an earlier one '
                                                  '(kill, leave, cut_links, partition or degrade_links)'})
        if 'nodes' in c:
            sel(c['nodes'], path + '/nodes', in_outage)

    def sel(s, path, in_outage=False):
        if not isinstance(s, dict):
            return
        if s.get('select') == 'label' and s.get('label') not in labels:
            errs.append({'path': path + '/label', 'message': f'no earlier action has the label "{s.get("label")}"'})
        if s.get('select') == 'step' and not in_outage and s.get('step') not in off_steps:
            errs.append({'path': path + '/step', 'message': f'"{s.get("step")}" is not an earlier step that '
                                                            'switched nodes off'})
        if 'rank_by' in s and selector_of(s)['pick'] not in RANKED_PICKS:
            errs.append({'path': path + '/pick', 'message': 'A ranking goes with picking the highest (a number or a '
                                                            'share) or those at or above a threshold'})

    for p in expand(doc):
        path = f'/phases/{p["x_index"]}' + (f'#{p["x_part"]}' if p.get('x_block') else '')
        name = p.get('name')
        in_outage = p.get('x_block') == 'node_outage'
        if name in names:
            errs.append({'path': path + '/name', 'message': f'the name "{name}" is used twice'})
        names.add(name)
        if isinstance(p.get('start'), dict):
            cond(p['start'], path + '/start')
        load = p.get('load')
        if isinstance(load, dict):
            ro = load.get('rate_of')
            if isinstance(ro, dict):
                if ro.get('phase') not in earlier:
                    errs.append({'path': path + '/load/rate_of', 'message': f'"{ro.get("phase")}" is not an earlier phase'})
                elif ro.get('metric') == 'capacity_pps' and 'repeat' not in earlier[ro['phase']]:
                    errs.append({'path': path + '/load/rate_of', 'message': f'"{ro["phase"]}" is not a capacity search'})
            if 'nodes' in load:
                sel(load['nodes'], path + '/load/nodes')
        for j, a in enumerate(p.get('actions') or []):
            if not isinstance(a, dict):
                continue
            ap = f'{path}/actions/{j}'
            if a.get('do') == 'interferer_add' and isinstance(a.get('spec'), str):
                for m in check_interferer(a['spec']):
                    errs.append({'path': ap + '/spec', 'message': m})
                # The driver appends the action's name to the SPEC (name=...): the conductor's rule applies to it.
                if 'name' in a and 'name=' not in a['spec'] and (m := interferer_name_issue(a['name'])):
                    errs.append({'path': ap + '/name', 'message': m})
            if a.get('do') == 'interferer_remove' and 'name' in a and a['name'] != 'all' \
                    and (m := interferer_name_issue(a['name'])):
                errs.append({'path': ap + '/name', 'message': m})
            for f in ('nodes', 'peers', 'a', 'b'):
                if f in a:
                    sel(a[f], f'{ap}/{f}', p.get('x_block') == 'node_outage')
            if a.get('label'):
                labels.add(a['label'])
            if a.get('do') in ('kill', 'leave'):
                off_steps.add(p.get('x_step_name'))
            if a.get('do') in DISRUPTIONS:
                disrupted = True
        if isinstance(p.get('end'), dict):
            cond(p['end'], path + '/end')
        if isinstance(p.get('repeat'), dict):
            cond(p['repeat'].get('until'), path + '/repeat/until', here=None)
        earlier[name] = p


def _step_checks(doc, errs):
    """Checks on the user's steps as written: the "Switch nodes off" blocks
    (which step they switch back on) and the plots."""
    phases = doc.get('phases') if isinstance(doc.get('phases'), list) else []
    steps = []                  # (name, entry) of the steps so far
    off = {}                    # step name -> 'off' (still off) or 'on' (switched back on)
    for i, p in enumerate(phases):
        if not isinstance(p, dict):
            continue
        name = step_name(p) if p.get('use') in BLOCKS else p.get('name')
        if p.get('use') == 'node_outage':
            mode = params_of('node_outage', p)['mode']
            if mode == 'on':
                if 'nodes' in p:
                    errs.append({'path': f'/phases/{i}/nodes', 'message': 'Switching back on takes the nodes of the '
                                 'earlier step: no node selection here'})
                ref = p.get('of_step')
                if isinstance(ref, str):
                    if ref not in off:
                        errs.append({'path': f'/phases/{i}/of_step', 'message': f'"{ref}" is not an earlier step '
                                     'that switched nodes off'})
                    elif off[ref] == 'on':
                        errs.append({'path': f'/phases/{i}/of_step', 'message': f'The nodes of step "{ref}" are '
                                     'already switched back on'})
                    else:
                        off[ref] = 'on'
            else:
                if 'of_step' in p:
                    errs.append({'path': f'/phases/{i}/of_step', 'message': 'The step that switched them off is only '
                                 'used when switching nodes back on'})
                sel = p.get('nodes')
                if isinstance(sel, dict) and (sel.get('select') == 'id' and sel.get('id') == 0 or
                                              sel.get('select') == 'ids' and 0 in (sel.get('ids') or [])):
                    errs.append({'path': f'/phases/{i}/nodes', 'message': 'The border router (node 0) cannot be '
                                 'switched off by this step'})
                off[name] = 'on' if mode == 'off_then_on' else 'off'
            if 'off_s' in p and mode != 'off_then_on':
                errs.append({'path': f'/phases/{i}/off_s', 'message': 'The minimum time off is only used when the '
                             'nodes are switched back on afterwards'})
        elif p.get('use') == 'node_failure':
            off[name] = 'off'
        elif p.get('use') is None:
            if any(isinstance(a, dict) and a.get('do') in ('kill', 'leave') for a in p.get('actions') or []):
                off[name] = 'off'
            if any(isinstance(a, dict) and a.get('do') == 'restart' and isinstance(a.get('nodes'), dict)
                   and a['nodes'].get('select') == 'step' and a['nodes'].get('step') in off
                   for a in p.get('actions') or []):
                for a in p['actions']:
                    if isinstance(a, dict) and isinstance(a.get('nodes'), dict) and a['nodes'].get('step') in off:
                        off[a['nodes']['step']] = 'on'
        steps.append(name)
    for j, pl in enumerate(doc.get('plots') or []):
        if isinstance(pl, dict):
            for k, st in enumerate(pl.get('steps') or []):
                if st not in steps:
                    errs.append({'path': f'/plots/{j}/steps/{k}', 'message': f'"{st}" is not a step of this '
                                 f'scenario (its steps: {", ".join(str(x) for x in steps)})'})


def _map_block_errors(doc, errs):
    """Errors inside an expanded block, against the block's own parameters."""
    out = []
    for e in errs:
        m = re.match(r'^/phases/(\d+)#(-?\d+)(/.*)?$', e['path'])
        if not m:
            out.append(e)
            continue
        i, part, rest = int(m.group(1)), int(m.group(2)), (m.group(3) or '').lstrip('/')
        use = doc['phases'][i].get('use')
        parts = len(expand_block(use, doc['phases'][i], stack_of(doc)))
        param = None
        mp = BLOCKS[use]['map']
        for k, v in (mp(doc['phases'][i]) if callable(mp) else mp).items():
            kp, _, kr = k.partition('/')
            if int(kp) % parts == part and (rest == kr or rest.startswith(kr + '/')):
                param = v
        if param:
            out.append({'path': f'/phases/{i}/{param}', 'message': e['message']})
        else:
            out.append({'path': f'/phases/{i}', 'message': f'block {use}: {rest or "phase"}: {e["message"]}'})
    return out


def check(doc, topology=None):
    """Every error of a scenario document (schema and meaning), as {path, message}.
    topology: the run's node IDs, when known (selections outside it are refused)."""
    if not isinstance(doc, dict):
        return [{'path': '', 'message': 'a scenario is a JSON object'}]
    if isinstance(doc.get('stack'), str) and doc['stack'] not in stacks.registry():
        # a stack of a plugin that is not installed: nothing else can be checked
        return [{'path': '/stack', 'message': not_installed(doc['stack'])}]
    # A file without "stack" is checked as before stacks existed (the same
    # messages): the schema without any stack plugin's items
    legacy = 'stack' not in doc
    sch = legacy_schema() if legacy else schema()
    errs = []
    stack = stack_of(doc)
    st = stacks.get(stack)
    Validator(sch, [b for b in BLOCKS if b in st.vocab['blocks']]).run(doc, sch, '', errs)
    sem = []
    try:
        _semantic(doc, sem)
    except (TypeError, AttributeError, KeyError, ValueError) as e:
        # a part the schema refused (its error is above): the meaning of the
        # rest is checked as far as it goes
        if not errs:
            sem.append({'path': '', 'message': f'could not be checked further ({type(e).__name__}: {e})'})
    errs += _map_block_errors(doc, sem)
    try:
        _step_checks(doc, errs)
    except (TypeError, AttributeError, KeyError, ValueError):
        pass
    if not legacy:
        try:
            _stack_checks(doc, errs)
            st.checks(doc, errs, topology)
        except (TypeError, AttributeError, KeyError, ValueError):
            pass
    seen, out = set(), []
    for e in errs:
        key = (e['path'], e['message'])
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out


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
    if k in _COND_WORDS:
        return _COND_WORDS[k](c, start)
    if k == 'metric':
        m = c.get('metric')
        unit = METRICS.get(m, ('',))[0]
        title = METRIC_TITLES.get(m, m)
        if c.get('over') == 'worst_node':
            title += ' of the worst router'
        op = c['op']
        if 'relative_to' in c:
            r = relative_of(c['relative_to'])
            rm = r.get('metric', m)
            ref = 'that' if rm == m else METRIC_TITLES.get(rm, rm).replace('the ', '', 1)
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
        elif do in _ACTION_WORDS:
            acts.append(_ACTION_WORDS[do](a))
    if b == 'formed':
        return 'Wait for the network to form'
    if b in _BLOCK_TITLES:
        return _BLOCK_TITLES[b](p)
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
        what = 'capacity' if rm == 'capacity_pps' else METRIC_TITLES.get(rm, rm).replace('the ', '', 1)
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
    if p.get('use') in BLOCKS:
        return BLOCKS[p['use']]['title']
    return p.get('name')


PLAN_FORMAT = 'wssim-scenario-plan 1'
DRY_MARGIN_S = 60

def dry(doc):
    """The expanded phases and an upper bound of the virtual duration
    (docs/SCENARIOS.md §10): per phase its step, title, start and end in plain
    words, its cap and its latest end; per step its phases; the total; the stack, and
    the settings and the defaults of hand-written phases in force."""
    total, rows, steps = 0.0, [], []
    stack = stacks.get(stack_of(doc))
    drain = settings_of(doc, stack)['drain_s']
    words = stack.words
    for k, p in enumerate(expand(doc)):
        start = part_of(p, 'start')
        wait = 0.0
        if start['is'] != 'immediately':
            wait = start['timeout_s']
            if start['is'] == 'elapsed':
                wait = min(wait, start['s'])
        if 'repeat' in p:
            r = part_of(p, 'repeat')
            # a window can grow to 4 x window_s for its samples
            body = r['max'] * (r['settle_s'] + 4 * r['window_s'] + drain)
            n = r['confirm']
            in_row = {1: 'in one window', 2: 'two windows in a row', 3: 'three windows in a row'}.get(
                n, f'{n} windows in a row')
            end_words = f'when {cond_words(r.get("until"), False)[5:]}, {in_row}, or after {r["max"]} windows'
        else:
            e = part_of(p, 'end')
            body = e['after_s'] if 'after_s' in e else e['max_s']
            end_words = cond_words(e, False) + ('' if 'after_s' in e else f', or after {body:g} s at most')
            own = stack.end_words(p, body)
            if own is not None:
                end_words = own
        total += wait + body
        rows.append({'index': k, 'name': p['name'], 'title': words(phase_title(p)), 'step': p['x_index'],
                     'step_name': p.get('x_step_name'), 'block': p.get('x_block'), 'part': p.get('x_part', 0),
                     'parts': p.get('x_parts', 1), 'start': words(cond_words(p.get('start'), True)), 'end': words(end_words),
                     'wait_max_s': wait, 'run_max_s': body, 'cap_s': wait + body, 't_max_s': total,
                     'entry': p['x_index'], 'phase': {q: v for q, v in p.items() if not q.startswith('x_')}})
        if not steps or steps[-1]['step'] != p['x_index']:
            steps.append({'step': p['x_index'], 'name': p.get('x_step_name'), 'use': p.get('x_block'),
                          'title': step_title(doc['phases'][p['x_index']]), 'phases': [], 'cap_s': 0.0})
        steps[-1]['phases'].append(k)
        steps[-1]['cap_s'] += wait + body
        steps[-1]['t_max_s'] = total
    stack.step_titles(steps, rows, doc)
    return {'ok': True, 'format': PLAN_FORMAT, 'stack': stack.id, 'settings': effective_settings(doc, stack),
            'report': report_of(doc),
            'plots': doc.get('plots') or [], 'phase_defaults': phase_defaults(stack), 'steps': steps, 'phases': rows, 'virtual_s_max': total,
            'run_s': int(math.ceil(total + DRY_MARGIN_S))}
