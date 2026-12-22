# SPDX-License-Identifier: Apache-2.0
"""A file's steps as phases."""
import copy

import stacks

from scenario_blocks import _outage_name
from scenario_model import installed
from scenario_entries import params_of


def stack_of(doc):
    """The stack of a scenario document (default: Wi-SUN; a stack that is not
    installed: Wi-SUN too, check() refuses the file)."""
    s = doc.get('stack', stacks.DEFAULT) if isinstance(doc, dict) else stacks.DEFAULT
    return s if s in stacks.registry() else stacks.DEFAULT


def expand_block(use, p, stack=stacks.DEFAULT):
    """The phases of a block entry, for the stack (its own version of a shared block: Stack.expand). Every
    expansion gets the entry with its defaults filled in."""
    st = stacks.get(stack)
    p = params_of(use, p)
    out = st.expand(use, p) if st is not None else None
    return installed().blocks[use]['expand'](p) if out is None else out


def expand(doc):
    """The phases, blocks expanded. Each phase gets x_index (its entry in the
    file: the user's step), x_step_name (the step's name) and, from a block,
    x_block and x_part (its rank in the block)."""
    out = []
    stack = stack_of(doc)
    for i, p in enumerate(doc.get('phases', []) if isinstance(doc, dict) else []):
        if isinstance(p, dict) and p.get('use') in installed().blocks:
            try:
                qs = expand_block(p['use'], p, stack)
            except (KeyError, TypeError, ValueError):
                continue
            for k, q in enumerate(qs):
                q['x_block'] = p['use']
                q['x_index'] = i
                q['x_step_name'] = step_name(p)
                q['x_part'] = k
                q['x_parts'] = len(qs)
                out.append(q)
        elif isinstance(p, dict):
            q = copy.deepcopy(p)
            q['x_index'] = i
            q['x_step_name'] = p.get('name')
            out.append(q)
    return out


def step_name(p):
    """The name of a user's step (a block entry or a phase)."""
    if p.get('use') == 'node_outage':
        return _outage_name(p)
    return p.get('name') or p.get('use')
