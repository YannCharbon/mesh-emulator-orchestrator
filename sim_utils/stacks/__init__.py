#!/usr/bin/env python3
"""The protocol stacks of the scenario driver (docs/SCENARIOS.md §13).

A scenario names its stack ("stack", default "wisun"). The stack sets the
steps, actions, conditions, selectors and metrics a scenario may use, their
words, and how the driver reads and commands the run's nodes. Wi-SUN is
built in (stacks/wisun.py); any other stack is a plugin.

Plugins. A plugin is a module wssim_stack_<id>.py (or a package
wssim_stack_<id>/) in a directory listed in the environment variable
WSSIM_STACKS (directories separated by ":") or given to scenario.py with
--stacks DIR (repeatable). It defines STACK, an instance of Stack whose id is
<id>, and API, the major version of this interface it was written for. No
other directory is searched: without WSSIM_STACKS and --stacks, Wi-SUN alone
is installed. The plugin's directory is added to the module search path, so
the plugin may import its own modules.

Interface (API 1):
  Stack    the stack's static description: its vocabulary, its additions to
           the scenario schema (fragment), its words in the catalog and the
           dry run, its checks, and its run adapter (adapter(driver)).
  Adapter  one per run: the hooks the driver calls where the stacks differ
           (reading and polling the nodes, topology, conditions, the stack's
           own actions, disruption tracking, metrics, the result).

Standard library only.
"""
import importlib, os, re, sys

API = 1
DEFAULT = 'wisun'
ENV = 'WSSIM_STACKS'


# What an adapter may use of its driver (self.d, scenario.Driver): these names
# keep their meaning while API is 1; any other may change without notice.
# vtime/test_stacks.py checks that the driver has them all, and that the
# built-in stack and the test stack use no other.
DRIVER = {
    # the run
    'run': 'the reader of the nodes\' lines (runlog.Run; init() may replace it)',
    'dir': 'the run directory',
    'programs': 'node -> its command line',
    'now': 'the virtual time, s',
    'run_until': 'run_until(t): advance the virtual time and read the lines',
    'node': 'node(ids, text, ask=False, soft=False): send a command to nodes',
    'seq': 'the sequence number of the last command',
    'soft_errors': 'sequence number -> the reason a soft command was refused',
    'note': 'note(text, kind="note", **fields): a line of scenario.log and an event',
    'pending': '[(t, description, function)]: what is to be done later',
    # settings
    'drain': 'the time allowed to packets under way, s (init() may set it)',
    'window_s': 'the length of a row of the series, s',
    'min_node_samples': 'the packets a node needs for a value of its own',
    # nodes and links
    'select': 'select(sel, why_prefix=""): the nodes of a selection, and why',
    'last_sel': 'what the last selection recorded',
    'labels': 'label -> nodes',
    'killed': 'the nodes switched off now',
    'off': 'node -> [[t_off, t_on or None]]',
    'was_off': 'was_off(n, t_from, t_to)',
    'restart_times': 'node -> the times it was started again',
    'neighbors': 'neighbors(n): neighbour -> level, dBm, of the weaker direction of their link',
    'reachable': 'reachable(failed): the nodes with a path to node 0, over good links and over any',
    'cut': 'the (src, dst) links cut now',
    # the load
    'load': 'the load in force (its rate, members, flows), or None',
    'load_args': 'the arguments of the nodes\' load command (load_args())',
    'step': 'the tag of the load step',
    # metrics and disruptions
    'base_metrics': 'base_metrics(t_from, t_to, t_eval, sets, ...): the core\'s metrics of a window',
    'per_node': 'per_node(t_from, t_to, t_eval, sets, ...): the values per node of a window',
    'rank_sent': 'node -> packets sent, of a ranking by a packet metric (rank_nodes() sets it)',
    'open_disruptions': 'open_disruptions(): the disruptions not repaired yet',
    'last_track': 'the time of the last poll of the open disruptions (track() sets it)',
    'track': 'track(refreshed=False): one poll of the open disruptions',
    'finalize': 'finalize(d, at_end=False): close a disruption',
}


class _NotMine:
    """A hook's answer: not this stack's item (the driver goes on)."""
    def __repr__(self):
        return 'NotMine'


NotMine = _NotMine()


class Stack:
    """A stack's static description. Defaults: no addition, no rewording."""
    id = None
    # title, description, node and root words (the catalog's "node", "root")
    info = {}
    # The vocabulary: blocks, block_params (block -> the parameters offered;
    # a block not listed offers all), actions, conditions, condition_fields,
    # node_events, selects, picks, rank_by, metrics, sets, settings,
    # phase_fields, top_level. None: computed by register() (Wi-SUN: the
    # core's items)
    vocab = None
    # The stack's additions to the scenario schema (scenario_schema.model)
    fragment = {}
    # Settings whose default differs for this stack
    defaults = {}

    def why(self, name, kind):
        """Why the stack lacks an item of a kind (None: the generic reason)."""
        return None

    def text(self, key, default):
        """The stack's wording of a description in the catalog. Keys:
        ('block', name), (block, parameter), ('condition', kind),
        ('cond', field), ('settings', name), ('metric', name), ('set', name)."""
        return default

    def title(self, key, default):
        """The stack's wording of a title in the catalog. Keys: (block,
        parameter), ('cond', field), ('event', name), ('select', name)."""
        return default

    def words(self, text):
        """The stack's words in a dry-run sentence."""
        return text

    def expand(self, use, p):
        """The stack's own expansion of a shared block (None: the block's)."""
        return None

    def end_words(self, p, body):
        """The dry run's end sentence of a phase (None: the generic one)."""
        return None

    def step_titles(self, steps, rows, doc):
        """Retitle the dry run's steps (in place)."""

    def checks(self, doc, errs, topology):
        """Extra checks of a file of this stack (topology: the run's node IDs, or None)."""

    def action_check(self, a, path, errs):
        """A check of an action of any file, for the fields this stack added."""

    def phase_check(self, p, path, errs):
        """A check of a hand-written phase of any file, for this stack's items."""

    def summary_queues(self, ph, m, row):
        """The queue and MAC figures of a phase's row (default: stacks/wisun.py)."""
        from stacks import wisun
        wisun.summary_queues(m, row)

    def summary_packets(self, ph, m, row):
        """The packet figures of a phase's row (default: stacks/wisun.py)."""
        from stacks import wisun
        wisun.summary_packets(m, row)

    def summary(self, ph, m, row):
        """The stack's figures in a phase's row of the result's summary."""

    def report_sections(self, data):
        """The sections of a run's report read from the nodes' lines, {name:
        content}, in the order of report.json, between "run" and "medium"
        (default: stacks/wisun_report.py). data: dir, run (runlog.Run), info,
        load (the load options), server (simserver.log), scenario (its result
        or None), end_s, routers, links, positions, and the options top,
        pdr_min, lat_factor, tail of report.py."""
        from stacks import wisun_report
        return wisun_report.sections(data)

    def report_lines(self, rep):
        """The lines of these sections in the report's text summary."""
        from stacks import wisun_report
        return wisun_report.lines(rep)

    def adapter(self, driver):
        raise NotImplementedError


class Adapter:
    """The hooks of one run. self.d is the scenario driver (scenario.Driver); DRIVER lists what of it a stack may use.
    Defaults: those of a stack without anything of its own."""
    nodes_word = 'nodes'            # the nodes in the driver's notes
    depth_word = 'hop count'        # a node's depth in the driver's notes
    net_sets = ('mesh', 'queues')   # the measurement sets that need fresh node lines
    mesh_sets = ('mesh',)           # the sets the conditions formed, node_event and repaired need
    late_start_not_met = False      # a start condition that timed out leaves its step not met

    def __init__(self, driver):
        self.d = driver

    def init(self):
        """At the driver's start (it may replace the driver's reader d.run)."""

    def ack_filter(self, bad):
        """The command refusals [(node, reason)] that are errors."""
        return bad

    def refresh(self, net=True, tree=False):
        """Ask the nodes for fresh lines now, and read them."""
        raise NotImplementedError

    def poll(self):
        """A series sample: ask the nodes for fresh lines (read by the caller)."""
        raise NotImplementedError

    def topology(self):
        """(parents, depths, children) of the running nodes, from fresh lines."""
        raise NotImplementedError

    def select_why(self, kind, sel, why):
        """The words of a selection (why: the generic ones)."""
        return why

    def pre_select(self, p, a):
        """A selection made before the step's load (NotMine; a skip reason;
        or (nodes, why, selection info))."""
        return NotMine

    def action(self, a, rec, nodes, why, out):
        """Do a stack's own action (NotMine: not one of them)."""
        return NotMine

    def disruption_start(self, d, a, nodes):
        """The stack's additions to a new disruption record d."""

    def node_off(self, n):
        """Node n was switched off."""

    def node_on(self, n):
        """Node n was started again."""

    def leave(self, nodes):
        """The nodes leave the network and stay powered (action leave)."""
        from stacks import wisun
        wisun.leave(self.d, nodes)

    def rejoin(self, nodes):
        """The nodes that left come back."""
        from stacks import wisun
        wisun.rejoin(self.d, nodes)

    def restart_cmdline(self, n, cmdline):
        """The command line of a fresh instance of node n."""
        return cmdline

    # The hooks whose default calls stacks/wisun.py do what the Wi-SUN nodes
    # need: for a stack without a load, or whose reader is a runlog.Run.

    def load_stop(self):
        """End the application load on every node."""
        from stacks import wisun
        wisun.load_stop(self.d)

    def load_members(self, nodes):
        """The nodes chosen for a load: (those that take part now, those left out)."""
        from stacks import wisun
        return wisun.load_members(self.d, nodes)

    def load_args(self, load, rate, interval, members, everyone):
        """The nodes' arguments of a load: rate in packets/s per flow, one
        packet every interval s per member; everyone: no node is left out."""
        from stacks import wisun
        return wisun.load_args(self.d, load, rate, interval, members, everyone)

    def load_set(self, n=None):
        """Send the load in force (d.load_args) to every node, or to node n, started again."""
        from stacks import wisun
        wisun.load_set(self.d, n)

    def window_metrics(self, t_from, t_to, t_eval, sets, ctr_a=None, ctr_b=None, snap_a=None, snap_b=None,
                       step=None):
        """The metrics of a window (step: the step whose own metrics these are)."""
        return self.d.base_metrics(t_from, t_to, t_eval, sets, ctr_a, ctr_b, snap_a, snap_b)

    def core_metrics(self, m, t_from, t_to, t_eval, sets):
        """The core's traffic, queue and mesh metrics of a window, added to m
        by d.base_metrics (default: as Wi-SUN measures them, stacks/wisun.py)."""
        from stacks import wisun
        wisun.core_metrics(self.d, m, t_from, t_to, t_eval, sets)

    def core_value(self, m, top, sub, flow, hop):
        """The value of a packet, queue, MAC or mesh metric top.sub from window
        metrics m, of a flow and a hop count (None: all); NotMine: another one."""
        from stacks import wisun
        return wisun.core_value(m, top, sub, flow, hop)

    def node_values(self, pn, t_from, t_to, t_eval, sets):
        """The packet and queue values of every node over a window, added to pn
        {node: values} (the keys: scenario.PER_NODE_KEY and RANK_KEY)."""
        from stacks import wisun
        wisun.node_values(self.d, pn, t_from, t_to, t_eval, sets)

    def rank_nodes(self, rank_by, w):
        """The per-node values that rank the nodes by a packet or queue metric
        over w seconds: ({node: values}, t_from, t_to)."""
        from stacks import wisun
        return wisun.rank_nodes(self.d, rank_by, w)

    def metric_value(self, m, name, top, sub):
        """A stack's metric from window metrics m (NotMine: not one of them)."""
        return NotMine

    def cond_sets(self, c):
        """The measurement sets a stack's condition needs (None: not one of them)."""
        return None

    def condition(self, kind, c, ref_t, ctx):
        """Evaluate a stack's own condition: (met, detail), or NotMine."""
        return NotMine

    def cond_formed(self, c, ctx):
        raise NotImplementedError

    def cond_event(self, c, ref_t, ctx):
        raise NotImplementedError

    def repaired_detail(self, d, ok, n, c):
        """The words of a repair condition on disruption d (n: nodes cut off)."""
        raise NotImplementedError

    def track(self, refreshed=False):
        """One poll of every open disruption."""
        raise NotImplementedError

    def finalize(self, d, at_end=False):
        """Close a disruption."""
        raise NotImplementedError

    def phase_end(self, p, rec):
        """At the end of a phase, after its metrics."""

    def result(self, record):
        """The stack's additions to the result, at every write of it."""


# ------------------------------------------------------------------ registry

_REG = None
_DIRS = []
REFUSED = {}            # module name -> the reason it was not loaded


_ONLY = None            # load only this stack (scenario.py --schema --stack S)


def only(sid):
    """Install Wi-SUN and the stack sid alone (before the first use): the
    schema of a file of that stack, without another plugin's items."""
    global _ONLY
    _ONLY = sid


def add_dirs(dirs):
    """Plugin directories given on the command line (before the first use)."""
    _DIRS.extend(dirs)


def plugin_dirs():
    env = [x for x in os.environ.get(ENV, '').split(':') if x]
    out = []
    for d in env + _DIRS:
        d = os.path.abspath(d)
        if d not in out:
            out.append(d)
    return out


_NAME = re.compile(r'^wssim_stack_([A-Za-z0-9_]+?)(\.py)?$')


def _discover(d):
    """The plugin module names of a directory."""
    try:
        names = sorted(os.listdir(d))
    except OSError as e:
        REFUSED[d] = f'cannot read the directory: {e.strerror}'
        return []
    out = []
    for f in names:
        m = _NAME.match(f)
        if not m:
            continue
        p = os.path.join(d, f)
        if m.group(2) and os.path.isfile(p) or not m.group(2) and os.path.isfile(os.path.join(p, '__init__.py')):
            out.append(f[:-3] if m.group(2) else f)
    return out


def _warn(text):
    print(f'scenario driver: {text}', file=sys.stderr)


def registry():
    """{stack id: Stack}, Wi-SUN first, then the plugins found (loaded once)."""
    global _REG
    if _REG is not None:
        return _REG
    _REG = {}
    import scenario_schema
    from stacks import wisun
    _register(wisun.STACK, scenario_schema)
    for d in plugin_dirs():
        for name in _discover(d):
            if _ONLY is not None and name != f'wssim_stack_{_ONLY}':
                continue
            if d not in sys.path:
                sys.path.append(d)
            try:
                mod = importlib.import_module(name)
            except Exception as e:      # noqa: BLE001 (a broken plugin: Wi-SUN still works)
                REFUSED[name] = f'{type(e).__name__}: {e}'
                _warn(f'stack plugin {name} ({d}) not loaded: {REFUSED[name]}')
                continue
            api, st = getattr(mod, 'API', None), getattr(mod, 'STACK', None)
            sid = name[len('wssim_stack_'):]
            if api != API:
                REFUSED[name] = f'written for the plugin interface {api}, this driver has {API}'
            elif not isinstance(st, Stack) or st.id != sid:
                REFUSED[name] = f'no STACK with the id "{sid}"'
            elif sid in _REG:
                REFUSED[name] = f'the stack "{sid}" is already installed'
            if name in REFUSED or not _register(st, scenario_schema, name):
                _warn(f'stack plugin {name} ({d}) not loaded: {REFUSED[name]}')
                continue
    return _REG


def _register(st, schema_mod, name=None):
    """Install a stack: its description and fragment checked first, then its items added to those of the stacks before it.
    A plugin that fails is refused (REFUSED), Wi-SUN goes on."""
    if name is None:                    # the built-in Wi-SUN: a failure is a bug
        st.vocab = schema_mod.core_vocab() if st.vocab is None else st.vocab
        _REG[st.id] = st
        return True
    why = schema_mod.fragment_problem(st, schema_mod.installed())
    if why is None:
        try:
            schema_mod.model([*_REG.values(), st])
        except Exception as e:          # noqa: BLE001
            why = f'its schema items could not be added ({type(e).__name__}: {e})'
    if why is not None:
        REFUSED[name] = why
        return False
    _REG[st.id] = st
    return True


def get(sid):
    """The installed stack of this id, or None."""
    return registry().get(sid)
