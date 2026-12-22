# SPDX-License-Identifier: Apache-2.0
"""The words of a scenario: metrics, measurement sets, conditions, actions, selections, the columns of the report's
time series, with their units and descriptions.
"""

FORMAT = 'wssim-scenario 1'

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


def default_op(metric, metrics):
    """The comparison when a condition gives none: "worse than" the value. metrics: the table, a stack's own included."""
    return '<' if metrics.get(metric, ('', '', '', 'high'))[3] == 'low' else '>='


ALL_SETS = ['traffic', 'queues', 'mesh', 'power', 'medium']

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

NUMERIC_COLUMNS = list(SERIES_COLUMNS)
