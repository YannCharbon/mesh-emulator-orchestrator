#!/usr/bin/env python3
"""Self-test of the scenario driver's stacks (docs/SCENARIOS.md §13).

Without any plugin: the validator and the catalog of the built-in Wi-SUN
stack, the answers of main's validator (validator_main.json), a stack that
is not installed. With the public echo test stack (test_stack/, built on
radio_if/ref_client.py; each case in its own scenario.py process): plugin
discovery through WSSIM_STACKS and --stacks, the schema merge, the refusal
reasons, a plugin of another interface version refused, and with a build a
live run driven through the plugin (about 5 s). Without the build: under 5 s.

A stack plugin's own tests live with the plugin.

usage: test_stacks.py <scratch dir> [<bindir (a virtual-time build)>]
       (scratch dir default: $TMPDIR; files go to <dir>/test_stacks, removed at the end)
"""
import ast, glob, importlib, json, os, shutil, subprocess, sys, tempfile
from unittest import mock

os.environ.pop('WSSIM_STACKS', None)        # this process: the core alone
HERE = os.path.dirname(os.path.abspath(__file__))
SIM = os.path.normpath(os.path.join(HERE, '..'))
TEST_STACK = os.path.join(HERE, 'test_stack')
sys.path.insert(0, SIM)
import report, runlog, scenario, scenario_schema, stacks  # noqa: E402

FAILS = []
F = scenario.FORMAT


def check(cond, what):
    print(('ok   ' if cond else 'FAIL ') + what)
    if not cond:
        FAILS.append(what)


def errs(doc):
    return scenario.check(doc)


def paths(e):
    return sorted(x['path'] for x in e)


def driver(*args, plugins=None, cwd=None, stdin=None):
    """scenario.py in its own process: (exit status, stdout, stderr)."""
    env = dict(os.environ)
    if plugins:
        env['WSSIM_STACKS'] = ':'.join(plugins)
    r = subprocess.run([sys.executable, os.path.join(SIM, 'scenario.py')] + list(args), capture_output=True,
                       text=True, env=env, cwd=cwd, input=stdin)
    return r.returncode, r.stdout, r.stderr


def checks(docs, plugins=None):
    """scenario.check() of each document in a process with the plugins."""
    env = dict(os.environ)
    if plugins:
        env['WSSIM_STACKS'] = ':'.join(plugins)
    code = ('import json, sys; sys.path.insert(0, sys.argv[1]); import scenario; '
            'print(json.dumps([scenario.check(d) for d in json.load(sys.stdin)]))')
    r = subprocess.run([sys.executable, '-c', code, SIM], input=json.dumps(docs), capture_output=True, text=True,
                       env=env)
    return json.loads(r.stdout) if r.returncode == 0 else [r.stderr]


def test_core():
    check(list(stacks.registry()) == ['wisun'], 'no plugin: Wi-SUN alone is installed')
    for f in sorted(os.listdir(os.path.join(SIM, 'scenarios'))):
        doc = json.load(open(os.path.join(SIM, 'scenarios', f)))
        check(errs(dict(doc, stack='wisun')) == errs(doc) == [], f'wisun: {f} valid with and without "stack"')
    e = errs({'format': F, 'phases': [{'use': 'nosuch'}]})
    check(e and e[0]['message'] == 'unknown block "nosuch" (known: formed, probe, capacity, interference, recovery, '
          'node_outage, node_failure, node_restart, capacity_check)', 'wisun: unknown block message unchanged')
    d = {'format': F, 'phases': [{'use': 'formed'}, {'name': 'k', 'actions': [
        {'do': 'kill', 'nodes': {'select': 'deepest', 'pick': 'random', 'count': 2}}], 'end': {'after_s': 5}}]}
    check(errs(d) == [], 'wisun: the deepest selector is valid')
    for s in ('nosuch', 'echo'):
        e = errs({'format': F, 'stack': s, 'phases': [{'use': 'formed'}]})
        check(e == [{'path': '/stack', 'message': f'The stack "{s}" is not installed in this emulator (WSSIM_STACKS)'}],
              f'a stack that is not installed ({s}) is refused, with the reason ({e})')
    check(errs({'format': F, 'stack': 3, 'phases': [{'use': 'formed'}]})[0]['path'] == '/stack',
          'a stack that is not a name is refused by the schema')
    sch = scenario.schema()
    check(sch['properties']['stack']['enum'] == ['wisun'], 'schema: the stacks installed (Wi-SUN alone)')
    helpers = [scenario_schema.S, scenario_schema.when, scenario_schema.node_outage, scenario_schema.sel_words,
               scenario_schema.BLOCKS, scenario_schema.NODE_EVENTS, scenario_schema.PICKS, scenario.compress_ids,
               runlog.children, runlog.stats]
    # scenario_schema is where the names are imported from; its parts, scenario_*.py, hold them
    parts = [importlib.import_module(os.path.basename(f)[:-3]) for f in glob.glob(os.path.join(SIM, 'scenario_*.py'))]
    names = [(m, k) for m in parts for k in vars(m) if not k.startswith('__') and hasattr(scenario_schema, k)]
    check(len(names) > 100 and all(getattr(m, k) is getattr(scenario_schema, k) for m, k in names),
          'scenario_schema: the same objects as in its parts')
    check(all(helpers) and scenario_schema._node_outage is scenario_schema.node_outage
          and scenario_schema._sel_words is scenario_schema.sel_words,
          'interface 1: the core helpers a plugin may use (§13.4), and their former names')
    check(scenario.compress_ids([3, 1, 2, 7]) == '1-3,7' and runlog.children({1: 0, 2: 0, 0: None}) == {0: [1, 2]}
          and runlog.stats([1, 2, 3])['n'] == 3, 'interface 1: compress_ids, children, stats')


def test_model():
    """The tables per set of stacks are built by a function: nothing is changed in place, the order of use is indifferent."""
    sch = scenario_schema
    before = json.dumps([sch.METRICS, sch.COND_PROPS, sch.ACTION, sch.REL, sch.BLOCKS], default=str)

    class Other(stacks.Stack):
        id = 'other'
        fragment = {'metrics': {'other.x': ('', 'X', 'other', 'low')}, 'sets': {'other': 'Its measurements'},
                    'conditions': {'other': {'info': ('Other', 'Other', ['nodes']), 'text': 'other: something else'}},
                    'condition_props': [('other_s', sch.S('number', 'Other', 'Other', default=3), 'nodes')],
                    'block_params': {'formed': {'other': sch.S('boolean', 'Other', 'Other', default=True)}}}
    core, one, again = sch.model([]), sch.model([Other()]), sch.model([])
    check(core.__dict__ == again.__dict__ and before == json.dumps([sch.METRICS, sch.COND_PROPS, sch.ACTION, sch.REL,
                                                                    sch.BLOCKS], default=str),
          'model: the core and the model without the stack are unchanged')
    check('other.x' in one.metrics and 'other.x' not in core.metrics and 'other.x' in one.relative['properties']['metric']['enum']
          and one.condition['properties'] is one.condition_props and one.end['properties']['other_s']['default'] == 3
          and one.condition_props['is']['description'].endswith('other: something else')
          and 'other' in one.blocks['formed']['params'] and 'other' not in core.blocks['formed']['params'],
          'model: the items of a stack are in its model alone')
    a, b = sch.schema(core), sch.schema(one)
    check(a == sch.schema() and a != b and b['$defs']['selector'] == a['$defs']['selector']
          and a['$defs']['phase']['properties']['load'] == b['$defs']['phase']['properties']['load'],
          'model: the schema of a model')


def test_same_as_main():
    """Invalid Wi-SUN files without "stack": the same errors as main's validator gave (validator_main.json)."""
    ref = json.load(open(os.path.join(HERE, 'validator_main.json')))
    for name, c in ref['cases'].items():
        e = errs(c['doc'])
        check(e == c['errors'], f'wisun: invalid file "{name}" answered as on main' + ('' if e == c['errors'] else f' ({e})'))
    got = checks([c['doc'] for c in ref['cases'].values()], [TEST_STACK])
    check(got == [c['errors'] for c in ref['cases'].values()], 'wisun: the same answers with a stack plugin installed')


def test_catalog():
    rc, out, err = driver('--catalog')
    c = json.loads(out)
    check(c['format'] == 'wssim-scenario-catalog 1' and list(c['stacks']) == ['wisun'] and not err,
          'catalog: Wi-SUN alone without a plugin')
    w = c['stacks']['wisun']
    check(list(w['blocks']) == list(scenario_schema.BLOCKS), 'catalog: Wi-SUN blocks')
    check('deepest' in w['selectors'] and 'storey' in w['selectors'], 'catalog: selectors')
    check('milestone' in w['conditions']['formed']['fields'], 'catalog: conditions and their fields')
    rc, out, err = driver('--catalog', '--stack', 'echo')
    check(rc == 2 and 'unknown stack echo (known: wisun)' in err, f'catalog --stack of a stack not installed ({err.strip()})')
    # every item the catalog offers is accepted by the validator
    for a in w['actions']:
        act = {'do': a}
        for r in w['actions'][a]['required']:
            act[r] = {'nodes': {'select': 'all'}, 'a': {'select': 'id', 'id': 0}, 'b': {'select': 'id', 'id': 1},
                      'rssi_dbm': -90, 'spec': 'chan=1,level=-70', 'name': 'x'}[r]
        e = errs({'format': F, 'stack': 'wisun', 'phases': [{'use': 'formed'}, {'name': 'p', 'actions': [act],
                                                                                'end': {'after_s': 1}}]})
        check(e == [], f'catalog wisun: action {a} accepted ({e})')
    return w


ECHO = {'format': F, 'stack': 'echo', 'settings': {'poll_s': 1}, 'phases': [
    {'name': 'ping', 'actions': [{'do': 'ping', 'nodes': {'select': 'all'}, 'repeat_s': 2},
                                 {'do': 'tick', 'tick_text': 'started'}],
     'measure': {'sets': ['power']}, 'end': {'is': 'answered', 'max_s': 20}},
    {'name': 'rest', 'end': {'after_s': 3}}]}


def test_plugin(scratch, wisun_catalog):
    rc, out, err = driver('--catalog', plugins=[TEST_STACK])
    c = json.loads(out)
    check(list(c['stacks']) == ['wisun', 'echo'] and not err, 'plugin: found through WSSIM_STACKS')
    check(c['stacks']['wisun'] == wisun_catalog, 'plugin: the Wi-SUN catalog is the same with a plugin installed')
    e = c['stacks']['echo']
    check(list(e['actions']) == ['ping', 'tick', 'mark'] and list(e['conditions'])[-1] == 'answered'
          and e['actions']['ping']['fields']['nodes']['type'] == 'selector', 'plugin: its action and condition')
    rc2, out2, _ = driver('--stacks', TEST_STACK, '--catalog')
    check(out2 == out, 'plugin: found through --stacks, the same catalog')
    rc, out, _ = driver('--schema', plugins=[TEST_STACK])
    sch = json.loads(out)
    act = sch['$defs']['phase']['properties']['actions']['items']
    check(sch['properties']['stack']['enum'] == ['wisun', 'echo'] and 'ping' in act['properties']['do']['enum']
          and 'repeat_s' in act['properties']
          and 'answered (echo test stack)' in sch['$defs']['condition']['properties']['is']['description'],
          'plugin: its items merged into the schema')
    merged = out
    rc, out, _ = driver('--schema')
    core = open(os.path.join(SIM, '..', 'docs', 'scenario.schema.json')).read().strip()
    check(out.strip() == core, 'no plugin: the schema is docs/scenario.schema.json')
    rc, out, _ = driver('--schema', '--stack', 'wisun', plugins=[TEST_STACK])
    check(rc == 0 and out.strip() == core, 'plugin: the schema of a Wi-SUN file has no plugin item (--schema --stack)')
    rc, out, _ = driver('--schema', '--stack', 'echo', plugins=[TEST_STACK])
    check(rc == 0 and out == merged, 'plugin: the schema of a file of the plugin\'s stack (--schema --stack)')
    rc, out, err = driver('--schema', '--stack', 'echo')
    check(rc == 2 and not out and 'not installed' in err, 'no plugin: --schema --stack of it is refused')
    w = {'format': F, 'stack': 'wisun', 'phases': [
        {'name': 'a', 'actions': [{'do': 'ping', 'nodes': {'select': 'all'}}, {'do': 'kill', 'nodes': {'select': 'id',
                                                                                                    'id': 3},
                                                                              'repeat_s': 1}],
         'end': {'is': 'answered', 'max_s': 5}}]}
    legacy = {'format': F, 'phases': [{'name': 'a', 'actions': [{'do': 'ping', 'nodes': {'select': 'all'}}]}]}
    bad = {'format': F, 'stack': 'echo', 'phases': [{'use': 'probe'}, {'name': 'b', 'load': {'rate_pps': 1},
                                                                       'end': {'is': 'answered', 'max_s': 5}}]}
    r = checks([ECHO, w, legacy, bad], [TEST_STACK])
    check(r[0] == [], f'plugin: a file of the stack is valid ({r[0]})')
    m = {x['path']: x['message'] for x in r[1]}
    check(paths(r[1]) == ['/phases/0/actions/0/do', '/phases/0/actions/1/repeat_s', '/phases/0/end/is']
          and 'only for the echo test stack' in m['/phases/0/actions/0/do']
          and 'only to the action ping' in m['/phases/0/actions/1/repeat_s'],
          f'plugin: its items refused in a Wi-SUN file, with the reason ({r[1]})')
    check(len(r[2]) == 1 and r[2][0]['message'].startswith('must be one of: kill,') and 'ping' not in r[2][0]['message'],
          f'plugin: a file without "stack" is checked as before stacks existed ({r[2]})')
    m = {x['path']: x['message'] for x in r[3]}
    check('hand-written phases only' in m.get('/phases/0/use', '') and '/phases/1/load' in m
          and m.get('/phases/1/end') == 'answered needs a ping in the same phase',
          f'plugin: Wi-SUN items refused in its file, its own reason and check ({r[3]})')
    p = os.path.join(scratch, 'echo.json')
    json.dump(ECHO, open(p, 'w'))
    rc, out, _ = driver('--dry', p, plugins=[TEST_STACK])
    dr = json.loads(out)
    check(dr['phases'][0]['title'] == 'Ping every router; write a tick in the logs' and dr['phases'][0]['end'].startswith(
          'when every node pinged has answered'), f'plugin: its words in the dry run ({dr["phases"][0]})')
    # a plugin written for another version of the interface: refused, with the reason
    bad_dir = os.path.join(scratch, 'bad')
    os.makedirs(bad_dir)
    open(os.path.join(bad_dir, 'wssim_stack_old.py'), 'w').write('import stacks\nAPI = 0\n'
                                                                 'class S(stacks.Stack):\n    id = "old"\nSTACK = S()\n')
    rc, out, err = driver('--catalog', plugins=[bad_dir, TEST_STACK])
    check(list(json.loads(out)['stacks']) == ['wisun', 'echo'] and 'wssim_stack_old' in err
          and 'written for the plugin interface 0, this driver has 1' in err, f'plugin: another API refused ({err.strip()})')
    # plugins whose items exist already, or whose description or fragment is
    # broken: refused with the reason, the tables untouched (Wi-SUN unchanged)
    vocab = repr(json.loads(driver('--catalog', '--stack', 'wisun')[1])['stacks']['wisun']['phase_fields'])
    head = ('import stacks\nfrom scenario_schema import S\nAPI = 1\n'
            'V = dict(blocks=[], block_params={}, actions=[], conditions=[], condition_fields=[], node_events=[], '
            f'selects=[], picks=[], rank_by=[], metrics=[], sets=[], settings=[], phase_fields={vocab}, top_level=[])\n'
            'I = dict(title="t", description="d", node="n", root="r")\n')
    cases = {
        'clash': ('dict(actions={"kill": {"info": ("K", "k", ["nodes"], [])}})', 'I', 'its action "kill" exists already'),
        'clash2': ('dict(metrics={"rtt.p95_ms": ("ms", "x", "traffic", "high")})', 'I', 'its metric "rtt.p95_ms" exists already'),
        'field': ('dict(action_props={"nodes": S("string", "x", "y")})', 'I', 'its action field "nodes" exists already'),
        'noblock': ('dict(block_params={"nosuch": {"x": S("number", "x", "y")}})', 'I',
                    'block_params for the unknown block "nosuch"'),
        'notitle': ('{}', 'dict(description="d", node="n", root="r")', 'its info has no "title"'),
    }
    many = os.path.join(scratch, 'many')
    os.makedirs(many)
    for sid, (frag, info, _) in cases.items():
        open(os.path.join(many, f'wssim_stack_{sid}.py'), 'w').write(
            head + f'class P(stacks.Stack):\n    id = "{sid}"\n    info = {info}\n    vocab = V\n    fragment = {frag}\n'
            'STACK = P()\n')
    rc, out, err = driver('--catalog', plugins=[many, TEST_STACK])
    c = json.loads(out) if rc == 0 else {'stacks': {}}
    check(rc == 0 and list(c['stacks']) == ['wisun', 'echo'] and c['stacks']['wisun'] == wisun_catalog,
          'plugin: clashing or broken plugins refused, Wi-SUN unchanged')
    for sid, (_, _, why) in cases.items():
        check(f'wssim_stack_{sid} ({many}) not loaded: {why}' in err, f'plugin: {sid} refused: {why}')
    rc, out, _ = driver('--check', os.path.join(SIM, 'scenarios', 'node_failure.json'), plugins=[many])
    check(rc == 0, 'plugin: a Wi-SUN file still valid with refused plugins around')


def test_live(scratch, bindir):
    """A run of three reference clients driven through the plugin."""
    d = os.path.join(scratch, 'live')
    os.makedirs(d)
    open(os.path.join(d, 'topo'), 'w').write('0,1:-60\n1,2:-60\n0,2:-70\n')
    json.dump(ECHO, open(os.path.join(d, 'echo.json'), 'w'))
    env = dict(os.environ, WSSIM_STACKS=TEST_STACK, WSSIM_SEED='1', TUN='none', TOPO=os.path.join(d, 'topo'),
               SCENARIO=os.path.join(d, 'echo.json'), REPORT='0', IF_NODES='0 1 2',
               IF_CMD=f'{sys.executable} ' + os.path.join(SIM, '..', 'radio_if', 'ref_client.py'))
    for i in range(3):
        env[f'IF_OPTS_{i}'] = f'--if-version 3 --mop-period-ms 5000 --period-ms 1000 --window-ms 30 --tx {5 + 5 * i}'
    with open(os.path.join(d, 'run.out'), 'w') as f:
        rc = subprocess.run([os.path.join(HERE, 'run.sh'), bindir, os.path.join(SIM, '..'), os.path.join(d, 'run')],
                            env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    try:
        r = json.load(open(os.path.join(d, 'run', 'scenario_result.json')))
    except (OSError, ValueError) as e:
        check(False, f'live: no result ({e}; run.sh status {rc}, see {d}/run.out)')
        return
    ph = {p['name']: p for p in r['phases']}
    check(rc == 0 and r['status'] == 'completed' and r.get('stack') == 'echo', f'live: completed ({r["status"]})')
    # "all": every node but node 0 (the root), as for any stack
    check(ph['ping']['end']['met'] and ph['ping']['end']['detail'] == '2/2 nodes answered'
          and set(ph['ping'].get('pinged', {})) == {'1', '2'}, f'live: the plugin\'s action and condition '
          f'({ph["ping"]["end"]})')
    row = r['summary']['phases'][0]
    check(row.get('pinged') == 2, f'live: the plugin\'s figure in the summary ({row.get("pinged")})')
    check(any('ping again' in e['text'] for e in r['events']), 'live: the plugin\'s timed action (undo list)')
    check(any(e['text'] == 'tick: started' for e in r['events']), 'live: a plugin\'s action without nodes')


def driver_names(path):
    """The names a stack's module uses of its driver: of self.d, of a variable set to it, of a module function's first
    parameter dr or self."""
    out = set()
    tree = ast.parse(open(path).read())
    functions = [(f, True) for f in tree.body if isinstance(f, ast.FunctionDef)]
    functions += [(f, False) for c in tree.body if isinstance(c, ast.ClassDef) for f in c.body if isinstance(f, ast.FunctionDef)]
    for f, plain in functions:
        def of(e, names=()):
            return (isinstance(e, ast.Attribute) and e.attr == 'd' and isinstance(e.value, ast.Name) and e.value.id == 'self'
                    or isinstance(e, ast.Name) and e.id in names)
        names = {a.arg for a in f.args.args[:1] if plain and a.arg in ('dr', 'self')}
        names |= {t.id for x in ast.walk(f) if isinstance(x, ast.Assign) and of(x.value) for t in x.targets if isinstance(t, ast.Name)}
        out |= {x.attr for x in ast.walk(f) if isinstance(x, ast.Attribute) and of(x.value, names)}
    return out


def test_driver_names():
    with tempfile.TemporaryDirectory() as d, mock.patch.object(scenario.socket, 'socket'):
        dr = scenario.Driver('none', d, {'format': F, 'phases': [{'name': 'a'}]})
    lacks = [n for n in stacks.DRIVER if not hasattr(dr, n)]
    check(not lacks, f'driver: it has the {len(stacks.DRIVER)} names declared for the stacks {lacks}')
    for name, path in (('Wi-SUN', os.path.join(SIM, 'stacks', 'wisun.py')),
                       ('the test stack', os.path.join(TEST_STACK, 'wssim_stack_echo.py'))):
        used = driver_names(path)
        check(len(used) >= 5 and used <= set(stacks.DRIVER), f'driver: {name} uses {len(used)} names, all declared '
              f'{sorted(used - set(stacks.DRIVER))}')


def test_report_hooks():
    """A stack's own sections of the report stand in place of the Wi-SUN ones; a stack without the hooks has those."""
    class Own(stacks.Stack):
        def report_sections(self, data):
            return {'pings': {'nodes': len(data.routers), 'end_s': data.end_s}}

        def report_lines(self, rep):
            return [f'pings: {rep["pings"]["nodes"]} nodes']
    wisun = ['topology', 'join', 'traffic', 'nodes', 'network']
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, 'scenario_result.json'), 'w') as f:
            json.dump({'stack': 'own', 'phases': [], 'summary': {'phases': []}}, f)
        for st, own in ((Own(), ['pings']), (stacks.Stack(), wisun), (None, wisun)):
            with mock.patch.object(stacks, 'get', lambda sid, st=st: st if sid == 'own' else None):
                r = report.report(d)
                text = report.summary(r).split('\n')
                keys = list(r)
                ag = report.aggregate([d])
            check(keys[2:4 + len(own)] == ['run', *own, 'medium'] and (text[1] == 'pings: 0 nodes') == (own == ['pings'])
                  and ag['max_hops'] == {'n': 0}, f'report: the sections {own} of a stack '
                  + ('of its own' if own == ['pings'] else 'without the hooks' if st else 'not installed'))


def test_shared_classes():
    """The driver runs as the program; a stack module's exceptions must be its own classes."""
    code = ('import runpy, sys; sys.path.insert(0, sys.argv[1]); import scenario_base as b\n'
            'd = runpy.run_path(sys.argv[1] + "/scenario.py", run_name="driver")\nimport scenario\n'
            'print(all(d[k] is getattr(b, k) is getattr(scenario, k) for k in ("Abort", "Stop", "Skip")), '
            'd["Driver"] is scenario.Driver)')
    r = subprocess.run([sys.executable, '-c', code, SIM], capture_output=True, text=True)
    check(r.stdout.split() == ['True', 'False'], f'Abort, Stop and Skip: one class for the program and for the modules '
          f'it loads ({r.stdout.strip()}{r.stderr[-200:]})')


def main():
    base = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('TMPDIR')
    if not base:
        print('usage: test_stacks.py <scratch dir> [<bindir>] (or set TMPDIR)', file=sys.stderr)
        return 2
    scratch = os.path.join(base, 'test_stacks')
    shutil.rmtree(scratch, ignore_errors=True)
    os.makedirs(scratch)
    test_core()
    test_shared_classes()
    test_driver_names()
    test_report_hooks()
    test_model()
    test_same_as_main()
    w = test_catalog()
    test_plugin(scratch, w)
    if len(sys.argv) > 2:
        test_live(scratch, os.path.abspath(sys.argv[2]))
    if os.environ.get('KEEP') != '1':
        shutil.rmtree(scratch, ignore_errors=True)
    print('test_stacks:', f'FAILED ({len(FAILS)})' if FAILS else 'PASSED')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
