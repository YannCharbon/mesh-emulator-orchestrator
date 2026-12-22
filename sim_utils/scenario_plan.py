# SPDX-License-Identifier: Apache-2.0
"""The plan of a file: its phases with their parts in words and the time they take at most (scenario.py --dry)."""
import math

import stacks

from scenario_defaults import report_of, settings_of
from scenario_entries import effective_settings, part_of, phase_defaults
from scenario_expansion import expand, stack_of
from scenario_words import cond_words, phase_title, step_title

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
