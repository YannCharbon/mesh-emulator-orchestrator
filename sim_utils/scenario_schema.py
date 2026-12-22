#!/usr/bin/env python3
"""Scenario files: vocabulary, JSON Schema, building blocks, validation and
dry check (docs/SCENARIOS.md). Used by sim_utils/scenario.py; standard library
only.

The JSON Schema carries every rule a form generator needs: titles,
descriptions, units ("x-unit"), defaults, enumerations, mutually exclusive
fields (oneOf / not), fields required per kind (if / then), and a plain-words
message per composite rule ("x-message"). check() validates a document in one
round: the schema with a small validator of the keywords used here, then the
meaning (references to earlier phases, labels, disruptions, interferer
specifications), with every error as {"path", "message"} against what the
user wrote (a block's errors point at the block's own parameters).

The parts are the modules scenario_vocab.py to scenario_plan.py below; their names are imported from here (the same
objects).
"""
from scenario_vocab import (  # noqa: F401
    FORMAT, METRICS, PER_NODE, RANK_METRICS, RANK_ALIASES, METRIC_TITLES, SAMPLED, SERIES_COLUMNS, PLOT_POINTS,
    PLOT_KINDS, REPORT_WINDOW_S, MEASURE_SETS, FLOWS, CONDITION_KINDS, NODE_EVENTS, DISRUPTIONS, ACTIONS, SELECTS,
    PICKS, RANKED_PICKS, OUTAGE_MODES, OPS, INTERFERER_KEYS, default_op, ALL_SETS, NUMERIC_COLUMNS)
from scenario_fields import (  # noqa: F401
    S, obj, when, exclusive, SELECTOR, REL, COND_PROPS, COND_RULES, CONDITION, START, END, LOAD, ACTION, MEASURE,
    REPEAT, PHASE, SETTINGS, schema_top_fields, PLOT, REPORT)
from scenario_defaults import (  # noqa: F401
    OMITTED, UNDECLARED, defaults_of, selector_of, relative_of, rate_of, load_of, settings_of,
    report_of, plot_of)
from scenario_blocks import (  # noqa: F401
    SEL_HOP1_WORST, node_outage, _node_outage, START_TIMES_BASELINE, BLOCKS, complete)
from scenario_model import (  # noqa: F401
    model, installed, fragment_problem, core_vocab)
from scenario_entries import (  # noqa: F401
    params_of, condition_of, part_of, phase_defaults, effective_settings)
from scenario_catalog import (  # noqa: F401
    catalog, block_schema, legacy_schema, schema)
from scenario_expansion import (  # noqa: F401
    stack_of, expand_block, expand, step_name)
from scenario_interferer import (  # noqa: F401
    interferer_name_issue, check_interferer)
from scenario_checks import (  # noqa: F401
    not_installed, Validator, check)
from scenario_words import (  # noqa: F401
    fmt_value, sel_words, _sel_words, cond_words, phase_title, step_title)
from scenario_plan import (  # noqa: F401
    PLAN_FORMAT, DRY_MARGIN_S, dry)
