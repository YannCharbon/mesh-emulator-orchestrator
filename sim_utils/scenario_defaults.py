# SPDX-License-Identifier: Apache-2.0
"""The defaults of a scenario's fields.

A default is declared once, in the schema of its field ("default", or "x-default" with a value or a rule), and read
through defaults_of: the expansions, the dry run, the driver and the report take a completed copy and read p['field'].
What a file wrote stays as written in the plan and in the result. The defaults that no field's schema can state (of a
field the schema requires, or of a whole part of a phase) are the tables OMITTED and UNDECLARED.
"""
import copy

from scenario_vocab import METRICS, default_op
from scenario_fields import LOAD, PLOT, REL, REPORT, SELECTOR, SETTINGS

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


def _ruled_default(xd, entry, settings, metrics):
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
        return True, default_op(entry['metric'], metrics)
    return False, None


def defaults_of(props, entry, settings=None, also=None, skip=(), metrics=METRICS):
    """A copy of entry with the default of each field of props (field schemas) that it leaves out. settings: the
    scenario's, for a field whose default is one of them; also: defaults that props does not state, which win; skip: fields
    left as they are; metrics: the table that the default of a comparison reads."""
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
            has, v = _ruled_default(x['x-default'], out, settings, metrics)
            if has:
                out[k] = v
    return out


def selector_of(sel):
    return defaults_of(SELECTOR['properties'], sel, also=UNDECLARED['selector'])


def relative_of(rel, also=None):
    """A reference to an earlier phase. Without a metric: the condition's, or of a load's (rate_of) the capacity."""
    return defaults_of(REL['properties'], rel, also=also)


def rate_of(load):
    return relative_of(load['rate_of'], UNDECLARED['rate_of'])


def load_of(load):
    return defaults_of(LOAD['properties'], load, also=UNDECLARED['load'])


def settings_of(doc, st):
    """Every setting of a scenario of stack st (a registered Stack), complete."""
    return defaults_of(SETTINGS['properties'], doc.get('settings', {}), also=st.defaults)


def report_of(doc):
    return defaults_of(REPORT['properties'], doc.get('report') or {})


def plot_of(plot):
    return defaults_of(PLOT['properties'], plot)
