#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The structured records of a run agree with the texts beside them, and a run that ends badly leaves a valid one:

  run.json               run_info.txt, exit_codes.txt, programs.txt (runinfo.py)
  run_summary.json       the closing sentences of simserver.log
  scenario_events.jsonl  scenario.log and the events of scenario_result.json
  scenario_plan.json     the settings the driver runs with, and what a phase without its fields does

usage: test_records.py <bindir> <workdir(holds examples/)> <outdir>

About ten short runs at once, some stopped by a signal to their process group, as the programs that start runs do.
Exit status 0 if every check holds. The run directories are kept when one fails.
"""
import concurrent.futures, io, json, os, re, shutil, signal, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path[:0] = [HERE, os.path.join(HERE, '..')]
import runinfo  # noqa: E402
import scenario  # noqa: E402
import scenario_schema  # noqa: E402
import test_stacks  # noqa: E402

FAILS = []


def check(ok, what):
    print(('ok   ' if ok else 'FAIL ') + what)
    if not ok:
        FAILS.append(what)
    return ok


def text(d, name):
    try:
        with open(os.path.join(d, name), errors='replace') as f:
            return f.read()
    except OSError:
        return ''


def start(d, seconds, **env):
    base = {k: v for k, v in os.environ.items() if k in ('PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'LD_LIBRARY_PATH')}
    base.update(TUN='none', COMPACT='1', PYTHONDONTWRITEBYTECODE='1', **env)
    with open(d + '.out', 'w') as out:
        return subprocess.Popen([os.path.join(HERE, 'run.sh'), BIN, WORK, d] + ([str(seconds)] if seconds else []),
                                env=base, stdout=out, stderr=out, start_new_session=True)


def left(pgid):
    """Whether a process of the group is left."""
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False


# ------------------------------------------------------------- run.json

SAME = ('seed', 'nodes', 'client_nodes', 'vtime_end_s', 'conf', 'tun', 'socket', 'control_socket', 'setarch', 'build_dir',
        'work_dir', 'phy_env', 'tags', 'power', 'events', 'server_options', 'app_options', 'start_wall')


def run_record(d, name, state, reason='', status=None):
    """run.json of a run that ended: its format, its agreement with the texts, the end it states."""
    rec, txt = runinfo.load(d), text(d, 'run_info.txt')
    if not check(rec is not None and rec['format'] == runinfo.FORMAT, f'{name}: run.json, format "{runinfo.FORMAT}"'):
        return None
    old = runinfo.from_text(txt)
    diff = [k for k in SAME if rec[k] != old[k]]
    check(not diff and rec['inputs']['scenario'] == old['inputs']['scenario'],
          f'{name}: the values of run_info.txt' + ''.join(f'; {k}: {rec[k]} against {old[k]}' for k in diff))
    e = rec['end']
    codes = dict((ln.rsplit(' ', 1)[0], int(ln.rsplit(' ', 1)[1])) for ln in text(d, 'exit_codes.txt').splitlines())
    progs = dict(ln.split(' ', 1) for ln in text(d, 'programs.txt').splitlines())
    check(e['exit_codes'] == codes and {k: v for k, v in rec['programs'].items() if k != 'server'} == {k: v.strip() for k, v in progs.items()},
          f'{name}: the exit statuses and the command lines ({len(codes)}, {len(progs)})')
    check(e['state'] == state and reason in (e['reason'] or '') and (e['status'] == status if status is not None else e['status'] != 0)
          and all(e[k] == old['end'][k] for k in ('end_wall', 'driver_status', 'stopped')),
          f'{name}: ended "{e["state"]}", status {e["status"]}, reason: {e["reason"]}')
    commits = dict(ln.split(' ', 1) for ln in text(BIN, 'commits.txt').splitlines())
    check(rec['emulator']['commit'] == commits.get('emulator', 'unknown') and rec['stack']['commit'] == commits.get('stack', 'unknown'),
          f'{name}: the commits of the build ({rec["emulator"]["commit"]}, {rec["stack"]["commit"]})')
    check(not [f for f in os.listdir(d) if f.endswith('.json.tmp')], f'{name}: no half-written record')
    return rec


# ----------------------------------------------------- run_summary.json

N = r'(\d+)'
# A closing sentence of the log, and where the summary holds its numbers (or words), in order
SENTENCES = [
    (r'virtual time: end \((.*)\)', ['end_reason']),
    (rf'virtual time: reached (\S+) s, {N} wakes, {N} frames sent, {N} frames delivered', ['reached_s', 'wakes', 'frames_sent', 'frames_delivered']),
    (r'virtual time: wall (\S+) s, \S+ wall s per simulated s', ['wall_s']),
    (rf'medium: {N} verdicts delivered, {N} CCA queries answered', ['medium/verdicts', 'medium/cca_answered']),
    (rf'medium: {N} sniffs requested, {N} sniff results delivered', ['medium/sniffs_requested', 'medium/sniff_results']),
    (rf'radio interface: {N} control messages delivered to clients \({N} measurement requests\)',
     ['radio_interface/control_messages', 'radio_interface/measurement_requests']),
    (rf'medium: {N} frames, outcomes at receivers:', ['medium/frames']),
    (rf'medium: {N} frames destroyed by --medium-loss=\S+ .*', ['medium/destroyed/random']),
    (rf'medium: {N} frames destroyed by --medium-loss-burst .*', ['medium/destroyed/bursts']),
    (rf'medium: {N} sync searches broken .*', ['medium/sync_broken']),
    (rf'medium: {N} CCA queries, {N} with a frame on air', ['medium/cca_queries', 'medium/cca_with_frame']),
    (rf'medium: {N} sniffs, outcomes:', ['medium/sniffs/n']),
    (rf'medium: {N} locks made by a sniff, {N} detection draws', ['medium/sniffs/locks', 'medium/sniffs/draws']),
    (rf'medium: detections: {N} by energy, {N} false \(noise\), {N} of an external interferer, {N} of a frame on another channel',
     ['medium/sniffs/detected_' + k for k in ('energy', 'false', 'interferer', 'adjacent')]),
    (rf'medium: an external interferer on at {N} of the channel-energy queries', ['medium/cca_with_interferer']),
    (rf'medium: {N} draws of the smooth capture model, {N} captures below the lock threshold refused',
     ['medium/smooth_capture/draws', 'medium/smooth_capture/below_lock_refused']),
    (rf'medium: frame-loss bursts: {N} frames asked, {N} in a bad state', ['medium/loss_bursts/frames_asked', 'medium/loss_bursts/in_bad_state']),
    (rf'medium: link variation: {N} samples, {N} in a bad state, {N} Gaussian pairs drawn, {N} processes cached \(of \d+\), {N} evicted',
     ['medium/link_variation/' + k for k in ('samples', 'in_bad_state', 'gaussian_pairs', 'processes_cached', 'processes_evicted')]),
]


def leaves(v, path=''):
    """The paths of the numbers and words of a JSON value."""
    if isinstance(v, dict):
        return {p for k, x in v.items() for p in leaves(x, f'{path}/{k}')}
    if isinstance(v, list):
        return {p for x in v for p in leaves(x, path + '[]')}
    return set() if v is None else {path[1:]}


def summary_record(d, name, preset):
    """run_summary.json against simserver.log: every closing sentence is in it, and nothing else is."""
    log = text(d, 'simserver.log')
    try:
        s = json.loads(text(d, 'run_summary.json'))
    except ValueError as e:
        check(False, f'{name}: run_summary.json ({e})')
        return set()
    at = log.index('virtual time: end (')
    seen, bad, intf, errs = set(), [], [], []
    for ln in log[at:].splitlines():
        if ln == 'Graceful teardown' or ln.startswith('power: '):      # the ledger's own sentences: power.json
            break
        if m := re.fullmatch(r'medium:   (sniff )?(\w+) +(\d+)', ln):
            path = f'medium/{"sniffs/" if m[1] else ""}outcomes/{m[2]}'
            values = [(path, m[3])]
        elif m := re.fullmatch(r'medium: interferer (\S+): (?:on all the time|(\d+) bursts, on (\S+) % of \S+ s)', ln):
            intf.append((m[1], m[2] is None, None if m[2] is None else int(m[2]), float(m[3] or 100)))
            continue
        elif m := re.fullmatch(r'(?:warning: )?radio interface: node (\d+): (\d+) (.*)', ln):
            errs.append((int(m[1]), int(m[2]), m[3]))
            continue
        else:
            paths, m = next(((p, m) for rx, p in SENTENCES if (m := re.fullmatch(rx, ln))), (None, None))
            if not m:
                bad.append(f'a sentence without a value: {ln}')
                continue
            values = list(zip(paths, m.groups()))
        for path, word in values:
            v = s
            for k in path.split('/'):
                v = v.get(k) if isinstance(v, dict) else None
            seen.add(path)
            if v is None or (v != word if isinstance(v, str) else float(v) != float(word)):
                bad.append(f'{path}: {v}, in the log {word}')
    med = s['medium']
    got = [(x['name'], x['always_on'], x['bursts'], round(100 * x['on_share'], 3)) for x in med.get('interferers', [])]
    if got != intf:
        bad.append(f'interferers {got}, in the log {intf}')
    got = [(x['node'], x['n'], x['what']) for x in s['radio_interface']['errors']]
    if got != errs:
        bad.append(f'errors of clients {got}, in the log {errs}')
    m = re.search(r'^medium: preset (\S+) \((.*?)\): (.*)$', log, re.M)
    note = (med.get('preset'), med.get('preset_how'), med.get('preset_options') or 'no option added') if med.get('preset') else None
    if note != (m and m.groups()) or med.get('preset') != preset:
        bad.append(f'preset {note}, in the log {m and m.groups()}')
    # What the log leaves out because it is 0 is 0 here; the rest was compared
    apart = {'format', 'commit', 'status', 'seed', 'nodes', 'medium/model', 'medium/preset', 'medium/preset_how', 'medium/preset_options'}
    zero = {'medium/sniffs_requested', 'medium/sniff_results', 'radio_interface/control_messages', 'radio_interface/measurement_requests',
            *('medium/sniffs/detected_' + k for k in ('energy', 'false', 'interferer', 'adjacent'))}
    for p in leaves(s) - seen - apart:
        if p.startswith(('medium/interferers[]', 'radio_interface/errors[]')):
            continue
        v = s
        for k in p.split('/'):
            v = v[k]
        if p not in zero or v != 0:
            bad.append(f'{p}: {v}, not in the log')
    rec = runinfo.load(d)
    head = re.search(r'^virtual time: (\d+) nodes, seed (\d+)', log, re.M)
    if (s['nodes'], s['seed']) != (int(head[1]), int(head[2])) or s['status'] != rec['end']['exit_codes'].get('simserver', s['status']) \
            or s['format'] != 'wssim-run-summary 1' or s['commit'] != rec['emulator']['commit']:
        bad.append(f'format, commit, seed, nodes or status: {s["format"]}, {s["commit"]}, {s["seed"]}, {s["nodes"]}, {s["status"]}')
    check(not bad, f'{name}: run_summary.json, {len(seen)} values, {len(intf)} interferers as in simserver.log'
          + ''.join(f'\n       {x}' for x in bad[:8]))
    return seen


# ------------------------------------------- the scenario driver's files


def event_records(d, name, stack):
    """scenario_events.jsonl against scenario.log and scenario_result.json: (its events, that result, the scenario)"""
    lines = [json.loads(x) for x in text(d, 'scenario_events.jsonl').splitlines()]
    res = json.loads(text(d, 'scenario_result.json'))
    doc = json.loads(text(d, 'scenario.json'))
    check(lines[0] == {'format': 'wssim-scenario-events 1', 'scenario': doc.get('name'), 'stack': stack},
          f'{name}: scenario_events.jsonl starts with its format')
    ev = lines[1:]
    log = re.findall(r'^scenario +([\d.]+) s: (.*)$', text(d, 'scenario.log'), re.M)
    check(ev and [(f'{e["t_s"]:.3f}', e['text']) for e in ev] == log, f'{name}: {len(ev)} events, the lines of scenario.log')
    check([{'t_s': e['t_s'], 'text': e['text']} for e in ev] == res['events'], f'{name}: the events of scenario_result.json')
    return ev, res, doc


def doc_phases(doc):
    """The phases of a scenario, its blocks expanded."""
    return [p['phase'] for p in scenario_schema.dry(doc)['phases']]


def scenario_records(d, name):
    ev, res, doc = event_records(d, name, 'wisun')
    bad = []
    for e in ev:        # the values of an event are those of its sentence
        if e['kind'] == 'load' and e['flows']:
            left_out = f'; without a route, left out: {scenario.compress_ids(e["left_out"])}' if e['left_out'] else ''
            want = (f'load {",".join(e["flows"])} {e["rate_pps"]:.4g} packets/s per flow ({e["members"]} routers, '
                    f'one every {e["interval_s"]:.4g} s each), step tag {e["step_tag"]}{left_out}')
            if e['text'] != want or e['phase'] not in [p['name'] for p in doc_phases(doc)]:
                bad.append(f'{e}')
            continue
        for k, v in e.items():
            words = [str(v)] if k in ('step', 'name', 'phase', 'state', 'reason', 'detail', 'spec', 'mark', 'what', 'do', 'node', 'window') else []
            if any(w not in e['text'] for w in words if w != 'None') and not (k == 'do' and v.startswith('interferer_')) \
                    and not (k == 'step' and e['kind'].startswith(('phase_', 'start_'))):
                bad.append(f'{k}={v} in "{e["text"]}"')
    check(not bad, f'{name}: the values of the events are those of their texts ' + '; '.join(bad[:4]))
    kinds = {}
    for e in ev:
        kinds[e['kind']] = kinds.get(e['kind'], 0) + 1
    ran = [p for p in res['phases'] if not p.get('skipped')]
    check(kinds.get('phase_started') == kinds.get('phase_ended') == len(ran) and kinds.get('step_started') == len(doc['phases']) and kinds.get('done') == 1,
          f'{name}: an event per phase and step ({kinds})')
    check([(e['phase'], e['t_s']) for e in ev if e['kind'] == 'phase_ended'] == [(p['name'], p['end']['t_s']) for p in ran],
          f'{name}: the phases end when scenario_result.json says')
    plan = json.loads(text(d, 'scenario_plan.json'))
    check(plan['format'] == 'wssim-scenario-plan 1' and plan['stack'] == 'wisun' and plan == json.loads(json.dumps(scenario_schema.dry(doc))),
          f'{name}: scenario_plan.json, format and stack; the dry output')


def plan_defaults():
    """The defaults the plan and the catalog state are those the driver and the dry run use."""
    class Quiet(scenario.Driver):
        def __init__(self, doc, d):
            real = scenario.socket.socket
            scenario.socket.socket = lambda *a: type('Sock', (), {'connect': lambda *a: None, 'makefile': lambda *a: io.StringIO()})()
            try:
                super().__init__('none', d, doc)
            finally:
                scenario.socket.socket = real
    d = os.path.join(OUT, 'plan')
    os.makedirs(d, exist_ok=True)
    phases = [{'name': 'a'}]
    for given in ({}, {'poll_s': 2, 'drain_s': 4, 'min_samples': 7, 'min_node_samples': 3, 'parent_min_dbm': -70}):
        doc = {'format': 'wssim-scenario 1', 'phases': phases, **({'settings': given, 'report': {'window_s': 20}} if given else {})}
        dr, p = Quiet(doc, d), scenario_schema.dry(doc)
        used = {'poll_s': dr.poll, 'drain_s': dr.drain, 'min_samples': dr.min_samples, 'min_node_samples': dr.min_node_samples,
                'parent_min_dbm': dr.parent_min_dbm}
        check(p['settings'] == used and p['report'] == {'window_s': dr.window_s}, f'plan: the settings of the driver ({used})')
    dflt = scenario_schema.dry({'phases': phases})['phase_defaults']
    check(dflt == scenario_schema.catalog()['stacks']['wisun']['phase_defaults'], 'plan and catalog: the same defaults of a phase')

    def bounds(ph):
        r = scenario_schema.dry({'phases': [dict(ph, name='a')]})['phases'][0]
        return [r[k] for k in ('start', 'end', 'wait_max_s', 'run_max_s')]
    omitted, fields = dflt['omitted'], dflt['fields']
    until = {'is': 'metric', 'metric': 'pdr', 'value': 0.9}
    for what, short, full in (
            ('a phase without fields', {}, omitted),
            ('a start condition', {'start': {'is': 'formed'}}, {'start': {'is': 'formed', **fields['start']}}),
            ('an end condition', {'end': {'is': 'formed'}}, {'end': {'is': 'formed', **fields['end']}}),
            ('a repetition', {'repeat': {'until': until}}, {'repeat': {'until': until, **fields['repeat']}})):
        errs = scenario_schema.check({'format': 'wssim-scenario 1', 'phases': [dict(full, name='a')]})
        check(not errs and bounds(short) == bounds(full), f'phase defaults: {what} with its defaults written means the same {errs or ""}')

    def load_sent(load):
        """The load command and the measured sets of a phase, from the driver's own code."""
        dr = Quiet({'format': 'wssim-scenario 1', 'phases': phases}, d)
        sent = []
        dr.note = lambda *a, **k: None
        dr.node = lambda ids, t, **k: sent.append(t)
        dr.select = lambda sel, why_prefix='': ([1, 2, 3], '')
        dr.apply_load(load, 'a')
        return sent
    check(load_sent({}) == load_sent(fields['load']), f'phase defaults: a load without fields is {load_sent({})[0]}')


# --------------------------------------------------------------- the runs


def finished(d, seconds, **env):
    p = start(d, seconds, **env)
    p.wait(timeout=120)
    return p.returncode


def signalled(d, sig, until, **env):
    """A long run whose process group gets a signal once until(d) holds: (exit status, seconds to the end)."""
    p = start(d, 100000, **env)
    for _ in range(1200):
        if until(d) or p.poll() is not None:
            break
        time.sleep(0.005)
    t = time.monotonic()
    os.killpg(p.pid, sig)
    try:
        p.wait(timeout=30)
        for _ in range(100):
            if not left(p.pid):
                break
            time.sleep(0.02)
        res = p.returncode, time.monotonic() - t, left(p.pid)
    finally:
        if left(p.pid):
            os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    return res


def writing(d):
    """The scenario has started; a record half-written, as when the signal comes between the writing and the renaming."""
    if 'phase' not in text(d, 'scenario.log'):
        return False
    try:
        with open(os.path.join(d, 'scenario_result.json.tmp'), 'x') as f:
            f.write('{')
    except FileExistsError:             # the driver is writing it right now
        pass
    return True


def running(d):
    return 'virtual time: 15 nodes' in text(d, 'simserver.log')


def main():
    clients = os.path.join(OUT, 'clients.topo')
    with open(clients, 'w') as f:
        f.write('0,1:-50\n1,2:-60\n1,20:-60\n1,21:-60\n20,21:-55\n')
    echo = os.path.join(OUT, 'echo.json')
    with open(echo, 'w') as f:
        json.dump(test_stacks.ECHO, f)
    ref = f'python3 {os.path.join(WORK, "radio_if", "ref_client.py")}'
    sniff = '--if-version 2 --chan 8 --rate 150000 --sniff-period-ms 100 --sniff-us 1000'
    power = os.path.join(WORK, 'examples/power/efr32fg25-soc.ini')
    jobs = {
        'scenario': lambda d: finished(d, None, SCENARIO=os.path.join(HERE, 'golden/scenario.json'), POWER=power),
        'options': lambda d: finished(d, 120, TOPO=clients, IF_NODES='21 20', IF_CMD=ref, POWER=power, POWER_CELL='2000:3.0', WSSIM_SEED='7',
                                      IF_OPTS_20=sniff + ' ' + ' '.join(f'--lp-tx {k}' for k in range(5250, 100250, 5000)) + ' --lp-preamble-ms 110',
                                      IF_OPTS_21=sniff, POWER_OPTS=f'--power-node=2:{power}', CUT='1:2:90',
                                      SIM_OPTS='--medium-loss=0.01 --medium-loss-burst=1,5,0.5 --sniff-false=0.5/s '
                                               '--interferer=name=a,chan=0-9,level=-75,kind=fsk,pattern=ge:20ms:80ms '
                                               '--interferer=name=b,chan=12,level=-85,kind=noise,pattern=const',
                                      WSSIM_PHY_PREAMBLE='16', RUN_TAG_CONFIG='two words, seed=9 power=1', RUN_TAG_B=''),
        'echo': lambda d: finished(d, None, SCENARIO=echo, WSSIM_STACKS=test_stacks.TEST_STACK, TOPO=clients, REPORT='0', IF_CMD=ref,
                                   IF_NODES='0 1 2 20 21', **{f'IF_OPTS_{i}': '--if-version 3 --mop-period-ms 5000' for i in (0, 1, 2, 20, 21)}),
        'legacy': lambda d: finished(d, 60, SIM_OPTS='--medium=legacy', LOAD='up', KILL='2:40'),
        'wall timeout': lambda d: finished(d, 100000, WALL_TIMEOUT='2'),
        'server refuses': lambda d: finished(d, 60, SIM_OPTS='--no-such-option'),
        'no such node': lambda d: finished(d, 60, RESTART='99:10'),
        'node fails': lambda d: finished(d, 60, NODE_OPTS_3='-o no_such_key=1'),
        'TERM': lambda d: signalled(d, signal.SIGTERM, running),
        'TERM scenario': lambda d: signalled(d, signal.SIGTERM, writing,
                                             SCENARIO=os.path.join(HERE, 'golden/scenario.json')),
        'INT': lambda d: signalled(d, signal.SIGINT, running),
        'TERM at once': lambda d: signalled(d, signal.SIGTERM, lambda d: os.path.lexists(os.path.join(d, 'examples'))),   # its traps are set
        'KILL': lambda d: signalled(d, signal.SIGKILL, running),
    }
    dirs = {k: os.path.join(OUT, k.replace(' ', '_')) for k in jobs}
    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        fut = {k: ex.submit(f, dirs[k]) for k, f in jobs.items()}
        res = {k: f.result() for k, f in fut.items()}

    seen = set()
    for name, preset in (('scenario', 'calibrated'), ('options', 'calibrated'), ('echo', 'calibrated'), ('legacy', None)):
        check(res[name] == 0, f'{name}: the run, exit status {res[name]}')
        run_record(dirs[name], name, 'completed', status=0)
        seen |= summary_record(dirs[name], name, preset)
    every = {p for _, ps in SENTENCES for p in ps}
    check(every <= seen, f'every closing sentence was met in these runs {sorted(every - seen) or ""}')
    scenario_records(dirs['scenario'], 'scenario')
    event_records(dirs['echo'], 'echo', 'echo')
    rec = runinfo.load(dirs['options'])
    check(rec['tags'] == {'b': '', 'config': 'two words, seed=9 power=1'} and rec['client_nodes'] == [21, 20] and rec['seed'] == 7
          and rec['power']['cell'] == '2000:3.0' and rec['inputs']['topology'] == clients
          and rec['phy_env'] == {'WSSIM_PHY_PREAMBLE': '16'},
          'options: values with spaces, a tag that looks like other values, the clients')
    rec = runinfo.load(dirs['legacy'])
    check(rec['end']['stopped'] == {'node2': 'conductor'} and rec['events'], f'legacy: the stopped node {rec["end"]["stopped"]}, {rec["events"]}')
    run_record(dirs['wall timeout'], 'wall timeout', 'failed', 'WALL_TIMEOUT')
    summary_record(dirs['wall timeout'], 'wall timeout', 'calibrated')
    run_record(dirs['server refuses'], 'server refuses', 'failed', 'wssimserver exited at start')
    run_record(dirs['node fails'], 'node fails', 'failed', 'node3 exited with status')
    run_record(dirs['no such node'], 'no such node', 'failed', 'run.sh ended with status 1')
    for name in ('TERM', 'TERM scenario', 'INT', 'TERM at once'):
        status, took, alive = res[name]
        # run.sh leaves its programs one second to end
        check(status == 1 and took < 5 and not alive, f'{name}: exit status {status}, no process left after {took:.1f} s')
        run_record(dirs[name], name, 'interrupted', 'interrupted')
    rec = runinfo.load(dirs['KILL'])
    check(rec['format'] == runinfo.FORMAT and rec['end'] == {'state': 'running'}, f'KILL: the record as it was, {rec["end"]}')
    plan_defaults()
    print('test_records:', f'FAILED ({len(FAILS)})' if FAILS else 'PASSED')
    if not FAILS:
        for d in dirs.values():
            shutil.rmtree(d, ignore_errors=True)
    return 1 if FAILS else 0


if __name__ == '__main__':
    if len(sys.argv) != 4:
        sys.exit('usage: test_records.py <bindir> <workdir> <outdir>')
    BIN, WORK, OUT = map(os.path.realpath, sys.argv[1:])
    os.makedirs(OUT, exist_ok=True)
    sys.exit(main())
