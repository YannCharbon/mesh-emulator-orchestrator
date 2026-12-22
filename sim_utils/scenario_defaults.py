# SPDX-License-Identifier: Apache-2.0
"""The defaults of a scenario's fields.

A default is declared once, in the schema of its field ("default", or "x-default" with a value or a rule), and read
through defaults_of: the expansions, the dry run, the driver and the report take a completed copy and read p['field'].
What a file wrote stays as written in the plan and in the result. The defaults that no field's schema can state (of a
field the schema requires, or of a whole part of a phase) are the tables OMITTED and UNDECLARED.
"""
import copy

from scenario_vocab import default_op
from scenario_fields import CONDITION, COND_PROPS, END, LOAD, MEASURE, PLOT, REL, REPEAT, REPORT, SELECTOR, SETTINGS, START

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
