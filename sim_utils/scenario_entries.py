# SPDX-License-Identifier: Apache-2.0
"""Entries of a file read with the defaults of the installed stacks' items (defaults.py): conditions, blocks, the parts of
a phase."""
import copy

from scenario_defaults import OMITTED, UNDECLARED, _given_default, defaults_of, settings_of
from scenario_blocks import complete
from scenario_model import installed


def params_of(use, p):
    """A block entry with every default filled in, its name included."""
    return complete(installed().blocks[use], use, p)


def condition_of(c, settings=None, sch=None):
    """A condition (sch: that of a phase's start or end, for the fields they add to it). The flow is left out: "up, else the
    first flow running" is known during the run only (scenario.Driver.flow_of)."""
    m = installed()
    also = {} if 'after_s' in c else UNDECLARED['condition']
    return defaults_of((sch or m.condition)['properties'], c, settings, also, skip=('flow',), metrics=m.metrics)


def part_of(p, field):
    """The start, measure, end or repeat of a phase, complete; what the phase does without the field when it has none."""
    m = installed()
    given = p.get(field)
    if not isinstance(given, dict):
        given = OMITTED[field]
    sch = {'start': m.start, 'measure': m.measure, 'end': m.end, 'repeat': m.repeat}[field]
    return condition_of(given, sch=sch) if field in ('start', 'end') else defaults_of(sch['properties'], given)


def phase_defaults(st):
    """The defaults of a hand-written phase of stack st (a registered Stack), as data. omitted: what a phase
    without the field does. fields: the values of the fields left out of a start condition, a load, ... that is
    given (interval_s: without a rate)."""
    m = installed()
    fields = st.vocab['phase_fields']
    out = {'omitted': {k: copy.deepcopy(v) for k, v in OMITTED.items() if k in fields}, 'fields': {}}
    for name, sch in [(k, getattr(m, k)) for k in ('start', 'load', 'measure', 'end', 'repeat')]:
        if name not in fields:
            continue
        # A condition's own fields have their defaults in the catalog's "conditions"
        own = [k for k in sch['properties'] if k not in m.condition_props or name in ('load', 'repeat')]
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
