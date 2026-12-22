# SPDX-License-Identifier: Apache-2.0
"""The validation of a file: the schema with a small validator of the keywords used here, then the meaning (references to
earlier phases, labels, disruptions, what the file's stack has), every error as {"path", "message"} against what the
user wrote (a block's errors point at the block's own parameters).
"""
import math, re

import stacks

from scenario_vocab import DISRUPTIONS, NODE_EVENTS, PER_NODE, PICKS, RANKED_PICKS, RANK_METRICS, SELECTS
from scenario_fields import schema_top_fields
from scenario_defaults import selector_of
from scenario_model import installed
from scenario_entries import params_of
from scenario_catalog import legacy_schema, schema
from scenario_expansion import expand, expand_block, stack_of, step_name
from scenario_interferer import check_interferer, interferer_name_issue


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
    m = installed()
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
        if c.get('is') in m.condition_kinds and c['is'] not in v['conditions']:
            bad(path + '/is', 'conditions', c['is'])
        if c.get('event') in NODE_EVENTS and c['event'] not in v['node_events']:
            bad(path + '/event', 'node_events', c['event'])
        if c.get('metric') in m.metrics and c['metric'] not in v['metrics']:
            bad(path + '/metric', 'metrics', c['metric'])
        if v['condition_fields'] is not None:
            for k in c:
                if k not in v['condition_fields'] and k in m.condition_props:
                    bad(f'{path}/{k}', 'condition_fields', k)
        if 'nodes' in c:
            sel(c['nodes'], path + '/nodes')
        for i, x in enumerate(c.get('of') or []):
            cond(x, f'{path}/of/{i}')
        rel = c.get('relative_to')
        if isinstance(rel, dict) and rel.get('metric') in m.metrics and rel['metric'] not in v['metrics']:
            bad(path + '/relative_to/metric', 'metrics', rel['metric'])

    for k in doc:
        if k not in v['top_level'] and k in schema_top_fields():
            bad('/' + k, 'top_level', k)
    st = doc.get('settings')
    if isinstance(st, dict):
        for k in st:
            if k not in v['settings'] and k in m.settings['properties']:
                bad('/settings/' + k, 'settings', k)
    for i, p in enumerate(doc.get('phases') or []):
        if not isinstance(p, dict):
            continue
        path = f'/phases/{i}'
        if 'use' in p:
            use = p.get('use')
            if use not in m.blocks:
                continue                        # the schema's error
            if use not in v['blocks']:
                bad(path + '/use', 'blocks', use)
                continue
            allowed = v['block_params'].get(use)
            for k in p:
                if allowed is not None and k not in allowed + ['use', 'name'] and k in m.blocks[use]['params']:
                    errs.append({'path': f'{path}/{k}', 'message': _not_in(stack, 'block_params', k)})
            if 'nodes' in p:
                sel(p['nodes'], path + '/nodes')
            continue
        for k in p:
            if k not in v['phase_fields'] and k in m.phase['properties'] and not (k == 'load' and p[k] == 'keep'):
                bad(f'{path}/{k}', 'phase_fields', k)
        for j, x in enumerate(((p.get('measure') or {}).get('sets') or []) if isinstance(p.get('measure'), dict)
                              else []):
            if x in m.sets and x not in v['sets']:
                bad(f'{path}/measure/sets/{j}', 'sets', x)
        for j, a in enumerate(p.get('actions') or []):
            if not isinstance(a, dict):
                continue
            if a.get('do') is not None and a['do'] not in v['actions'] and a['do'] in m.actions:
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


class Validator:
    """The keywords this schema uses: type, enum, const, minimum, maximum,
    exclusiveMinimum, minItems, maxItems, items, properties, required,
    additionalProperties, $ref, allOf, anyOf, oneOf, not, if/then; a
    composite rule that fails gives its "x-message"."""

    def __init__(self, root, blocks=None):
        self.root = root
        self.blocks = blocks or list(installed().blocks)    # the known blocks named in an error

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


def _cond_kinds(c):
    if not isinstance(c, dict):
        return set()
    out = {c.get('is')}
    for x in c.get('of') or []:
        out |= _cond_kinds(x)
    return out


def _semantic(doc, errs):
    titles = installed().metric_titles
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
            errs.append({'path': path + '/over', 'message': f'{titles.get(c.get("metric"), "this metric")[:1].upper()}'
                         f'{titles.get(c.get("metric"), "this metric")[1:]} has no value per router: use the '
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
        name = step_name(p) if p.get('use') in installed().blocks else p.get('name')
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
        mp = installed().blocks[use]['map']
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
    Validator(sch, [b for b in installed().blocks if b in st.vocab['blocks']]).run(doc, sch, '', errs)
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
