#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The action degrade_links with for_s, through the scenario driver
(docs/SCENARIOS.md §4, §8): the links return exactly as they were.

    python3 sim_utils/vtime/test_degrade_restore.py <bindir (a virtual-time build)> <outdir>

Runs of run.sh with four radio-interface clients. The links of node 1 are
asymmetric and one has no level; in a second run the nodes have positions, in
a third the topology is written as groups of nodes, in a fourth two
degradations overlap, in a fifth one of them has no end, and in a sixth
unlink-change is refused, as by a server from before the command. At every
"levels" of the scenario the test's own stack (a temporary plugin, on the echo
test stack) copies the server's map of the links, both directions. Exit status
0 when every check passes. About 5 s.
"""
import json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.normpath(os.path.join(HERE, '..', '..'))
BIN, OUT = os.path.realpath(sys.argv[1]), os.path.realpath(sys.argv[2])

STACK = '''
import json, mmap, os, struct
import stacks, wssim_stack_echo as echo
from scenario_schema import S
API = 1
MAX_NODES = 4096


class Adapter(echo.EchoAdapter):
    def init(self):
        super().init()
        if os.environ.get('NO_UNLINK_CHANGE'):      # as a server from before the command
            cmd = self.d.cmd
            self.d.cmd = lambda ln: 'err unknown command unlink-change' if ln.startswith('unlink-change') else cmd(ln)

    def action(self, a, rec, nodes, why, out):
        if a['do'] != 'levels':
            return super().action(a, rec, nodes, why, out)
        path = '/dev/shm/wssimnodesinfos.' + os.environ['SOCK'].replace('/', '_')
        with open(path, 'rb') as f, mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ) as m:
            at = {f'{x}-{y}': round(struct.unpack_from('=f', m, (y * MAX_NODES + x) * 4)[0], 3)
                  for x in range(4) for y in range(4) if x != y}
        with open(os.path.join(self.d.dir, 'levels.jsonl'), 'a') as f:
            f.write(json.dumps(at) + '\\n')
        return True

    def track(self, refreshed=False):
        self.d.last_track = self.d.now

    def finalize(self, d, at_end=False):
        d['open'] = False


class Links(echo.EchoStack):
    id = 'links'
    fragment = {'actions': {'levels': {'info': ('Levels', 'Copy the levels of the links', [], []), 'text': 'levels',
                                       'words': lambda a: 'copy the levels'}}}
    vocab = dict(echo.EchoStack.vocab, actions=['levels', 'degrade_links', 'mark'], conditions=['immediately', 'time', 'elapsed'])

    def checks(self, doc, errs, topology):
        pass

    def adapter(self, driver):
        return Adapter(driver)


STACK = Links()
'''
FAILS = []


def check(cond, what):
    print(('ok   ' if cond else 'FAIL ') + what)
    if not cond:
        FAILS.append(what)


def run(name, phases, positions=False, links='0,1:-50\n1,0:-62\n1,2:-55\n0,3:-60\n1,3\n', **env):
    """The levels at each "levels" of the phases, the undo events, the events, the server's lines of changed links."""
    d = os.path.join(OUT, name.replace(' ', '_'))
    os.makedirs(d)
    topo, scenario = os.path.join(d, 'four.topo'), os.path.join(d, 'four.json')
    with open(topo, 'w') as f:
        f.write(links)
    with open(scenario, 'w') as f:
        json.dump({'format': 'wssim-scenario 1', 'stack': 'links', 'phases': phases}, f)
    env = dict(os.environ, SCENARIO=scenario, WSSIM_STACKS=os.path.join(HERE, 'test_stack') + ':' + os.path.join(OUT, 'stack'),
               SOCK=f'/tmp/degrade_{os.getpid()}.sock', TOPO=topo, REPORT='0', TUN='none', IF_NODES='0 1 2 3',
               IF_CMD=f'python3 {os.path.join(WORK, "radio_if", "ref_client.py")}',
               **{f'IF_OPTS_{i}': '--if-version 3 --mop-period-ms 1000' for i in range(4)}, **env)
    if positions:
        with open(os.path.join(d, 'four.pos'), 'w') as f:
            f.write('0 0 0 0\n1 30 0 0\n2 60 0 0\n3 45 40 0\n')
        env['SIM_OPTS'] = f'--positions={os.path.join(d, "four.pos")} --prop-model=logdist --prop-tx-dbm=14'
    r = subprocess.run([os.path.join(HERE, 'run.sh'), BIN, WORK, os.path.join(d, 'run'), 'auto'], env=env, capture_output=True, text=True)
    if r.returncode:
        check(False, f'{name}: exit status {r.returncode}: {(r.stdout + r.stderr)[-1500:]}')
        return [], [], [], []
    with open(os.path.join(d, 'run', 'levels.jsonl')) as f:
        levels = [json.loads(ln) for ln in f]
    with open(os.path.join(d, 'run', 'scenario_result.json')) as f:
        texts = [e['text'] for e in json.load(f)['events']]
    with open(os.path.join(d, 'run', 'simserver.log')) as f:
        lines = [ln.split('time: link ')[1].split(' from ')[0] for ln in f if 'time: link ' in ln]
    return levels, [t for t in texts if t.startswith('undo')], texts, lines


def degrade(rssi, for_s=None, node=1):
    return {'do': 'degrade_links', 'nodes': {'select': 'id', 'id': node}, 'rssi_dbm': rssi, **({'for_s': for_s} if for_s else {})}


def phase(name, actions, s):
    return {'name': name, 'actions': [{'do': 'levels'}] + actions + [{'do': 'levels'}], 'end': {'after_s': s}}


LAST = phase('after', [], 1)


def of(levels, node=1):
    return {k: v for k, v in levels.items() if str(node) in k.split('-')}


def one(name, restored, **kw):
    levels, undo, _, lines = run(name, [phase('degrade', [degrade(-95, 3)], 5), LAST], **kw)
    if levels:
        before, during, after = levels[:3]
        check(set(of(during).values()) == {-95}, f'{name}: the links of node 1 during it {of(during)}')
        check(after == before, f'{name}: both directions as before: {of(before)} before, {of(after)} after')
        check(undo == ['undo: degrade_links undone (3 links)'], f'{name}: {undo}')
        check(lines == ['1-0 at -95.0 dBm', '1-2 at -95.0 dBm', '1-3 at -95.0 dBm', *restored], f'{name}: simserver.log {lines}')
    return levels


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(os.path.join(OUT, 'stack'))
    with open(os.path.join(OUT, 'stack', 'wssim_stack_links.py'), 'w') as f:
        f.write(STACK)
    ab = '1-0 restored: -50.0 dBm at 1, -62.0 dBm at 0'
    lv = one('topology', [ab, '1-2 at -55.0 dBm', '1-3 restored: no level at 1, no level at 3'])
    if lv:
        check([lv[0][k] for k in ('0-1', '1-0', '1-3', '3-1')] == [-50, -62, 0, 0], 'topology: asymmetric levels, and a link without one')
    one('positions', [ab, '1-2 at -55.0 dBm', '1-3 at -67.4 dBm'], positions=True, links='0,1:-50\n1,0:-62\n1,2:-55\n0,3:-60\n')
    one('groups', ['1-0 at -60.0 dBm', '1-2 at -60.0 dBm', '1-3 at -55.0 dBm'], links='1,0-2:-60\n1,3:-55\n')

    # 0 to 6 s at -95 dBm, 2 to 4 s at -80 dBm: nothing returns before the last one ends
    lv, undo, _, lines = run('overlap', [phase('first', [degrade(-95, 6)], 2), phase('second', [degrade(-80, 2)], 3), phase('between', [], 3), LAST])
    if lv:
        check(set(of(lv[3]).values()) == {-80} and set(of(lv[4]).values()) == {-80},
              f'overlap: the links stay degraded while one is in force {of(lv[4])}')
        check(lv[6] == lv[0], f'overlap: as before after the last {of(lv[6])}')
        check(undo == ['undo: degrade_links undone (0 links; 3 still degraded by another action)',
                       'undo: degrade_links undone (3 links)'], f'overlap: {undo}')
        check(sum('restored' in x for x in lines) == 2 and len(lines) == 9, f'overlap: one line per link at the end {lines}')

    # node 1 without an end, node 0 (its links 0-1 and 0-3) for 2 s: only 0-3 returns
    lv, undo, _, _ = run('no end', [phase('both', [degrade(-95), degrade(-90, 2, 0)], 4), LAST])
    if lv:
        check(lv[2] == {**lv[1], '0-3': -60, '3-0': -60}, f'no end: 0-3 alone returns {lv[2]}')
        check(undo == ['undo: degrade_links undone (1 links; 1 still degraded by another action)'], f'no end: {undo}')

    # The class of a node cut off follows the links in force. 0-1-2 is the only path to node 2, 0-3 one of its own.
    # The first action makes the driver ask for the hearing graph; then node 1 weakens ("marginal": no path above
    # parent_min_dbm), or its links are back when node 2 is judged ("affected": a path)
    path = '0,1:-50\n1,2:-55\n0,3:-60\n'
    for name, second in (('weaker after a query', degrade(-95)), ('back after a query', degrade(-60, None, 2))):
        first = degrade(-61, None, 3) if name.startswith('weaker') else degrade(-95, 2)
        lv, _, _, _ = run(name, [phase('first', [first], 4), phase('second', [second], 1)], links=path)
        if lv:
            with open(os.path.join(OUT, name.replace(' ', '_'), 'run', 'scenario_result.json')) as f:
                d = [x for ph in json.load(f)['phases'] for x in ph.get('disruptions') or []][1]
            want = ([], [1]) if name.startswith('weaker') else ([2], [])
            check((d['affected'], d['marginal'], d['isolated']) == (*want, []),
                  f'{name}: affected {d["affected"]}, marginal {d["marginal"]}, isolated {d["isolated"]}')

    # an earlier server: the level that topology.txt gives, and the log says what is not as before
    lv, undo, texts, _ = run('old server', [phase('degrade', [degrade(-95, 3)], 5), LAST], NO_UNLINK_CHANGE='1')
    if lv:
        check(of(lv[2]) == {'0-1': -50, '1-0': -50, '1-2': -55, '2-1': -55, '1-3': -95, '3-1': -95}, f'old server: {of(lv[2])}')
        check(undo == ['undo: degrade_links undone (2 links; 1 not restored)']
              and any('no command unlink-change' in t for t in texts), f'old server: {undo}, {texts}')
    print('test_degrade_restore:', f'FAILED ({len(FAILS)})' if FAILS else 'PASSED')
    if not FAILS:
        shutil.rmtree(OUT)
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
