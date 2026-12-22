#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The format of report.json as data: docs/report.schema.json (JSON Schema, "wssim-report 1"), and its check.

usage: test_report_schema.py                 the test: the stored reports of golden/ match the schema and hold nothing
                                             it does not describe; reports with an error are refused
       test_report_schema.py FILE...         whether these reports match the schema (exit status 1 if one does not);
                                             properties it does not describe are allowed, and listed with --strict

The validator knows the keywords this schema uses, and refuses a schema with another one: type (a name or a list),
const, enum, properties, required, additionalProperties, items, $ref. Standard library only.
"""
import copy, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = os.path.join(HERE, '..', '..', 'docs', 'report.schema.json')
KNOWN = {'type', 'const', 'enum', 'properties', 'required', 'additionalProperties', 'items', '$ref',
         '$schema', '$id', '$defs', 'title', 'description', 'x-unit'}     # the second line: no rule
TYPES = {'object': lambda v: isinstance(v, dict), 'array': lambda v: isinstance(v, list),
         'string': lambda v: isinstance(v, str), 'boolean': lambda v: isinstance(v, bool), 'null': lambda v: v is None,
         'number': lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v),
         'integer': lambda v: TYPES['number'](v) and v == int(v)}


def errors(v, schema, strict=False):
    """What of value v does not match the schema: ["path: message"]. strict: a property that an object's schema
    does not describe counts too."""
    out = []

    def walk(v, s, path):
        unknown = set(s) - KNOWN
        if unknown:
            raise ValueError(f'the schema uses {", ".join(sorted(unknown))}, which this validator does not know')
        while '$ref' in s:
            s = schema['$defs'][s['$ref'].removeprefix('#/$defs/')]
        types = s.get('type')
        if types and not any(TYPES[t](v) for t in ([types] if isinstance(types, str) else types)):
            out.append(f'{path or "/"}: {json.dumps(v)[:60]} is not {types if isinstance(types, str) else " or ".join(types)}')
            return
        if 'const' in s and v != s['const'] or 'enum' in s and v not in s['enum']:
            out.append(f'{path or "/"}: {json.dumps(v)[:60]} is not {json.dumps(s.get("const", s.get("enum")))}')
        if isinstance(v, dict):
            props, more = s.get('properties', {}), s.get('additionalProperties', True)
            out.extend(f'{path}/{k}: missing' for k in s.get('required', []) if k not in v)
            for k, x in v.items():
                if k in props:
                    walk(x, props[k], f'{path}/{k}')
                elif isinstance(more, dict):
                    walk(x, more, f'{path}/{k}')
                elif more is False or strict and props:
                    out.append(f'{path}/{k}: not described by the schema')
        elif isinstance(v, list) and 'items' in s:
            for i, x in enumerate(v):
                walk(x, s['items'], f'{path}/{i}')
    walk(v, schema, '')
    return out


def load(path):
    with open(path) as f:
        return json.load(f)


def test(schema):
    fails = []

    def check(ok, what):
        print(('ok   ' if ok else 'FAIL ') + what)
        if not ok:
            fails.append(what)
    good = {}
    for name in ('report-synthetic.json', 'report-live.json'):
        good[name] = load(os.path.join(HERE, 'golden', name))
        e = errors(good[name], schema, strict=True)
        check(not e, f'{name} matches docs/report.schema.json, every property described' + ''.join(f'\n       {x}' for x in e[:10]))
    live = good['report-live.json']
    never = [k for k in schema['properties'] if not any(k in r for r in good.values())]
    check(never == ['generator', 'stack'], f'sections in neither stored report, only those of other writers: {never}')
    for what, change in (('another format', lambda r: r.update(format='wssim-report 2')),
                         ('no run', lambda r: r.pop('run')),
                         ('a seed that is text', lambda r: r['run'].update(seed='1')),
                         ('a flow without its delivery ratio', lambda r: r['traffic']['flows']['up'].pop('pdr')),
                         ('a hop count of 1.5', lambda r: r['topology']['nodes'][1].update(hops=1.5)),
                         ('a series column that is text', lambda r: r['series']['windows'][3].update({'power.mean_ma': 'x'})),
                         ('an outcome that is null', lambda r: r['medium']['outcomes'].update(ok=None))):
        bad = copy.deepcopy(live)
        change(bad)
        e = errors(bad, schema)
        check(len(e) == 1, f'refused: {what} ({"; ".join(e)})')
    other = copy.deepcopy(live)
    other['later'] = {'x': 1}
    check(not errors(other, schema) and errors(other, schema, strict=True), 'a section the schema does not describe: allowed, listed when strict')
    print('test_report_schema:', f'FAILED ({len(fails)})' if fails else 'PASSED')
    return 1 if fails else 0


def main(argv):
    schema = load(SCHEMA)
    strict = '--strict' in argv
    files = [a for a in argv if a != '--strict']
    if not files:
        return test(schema)
    bad = 0
    for p in files:
        e = errors(load(p), schema, strict)
        bad += bool(e)
        print(f'{p}: ' + ('matches' if not e else f'{len(e)} differences' + ''.join(f'\n    {x}' for x in e[:10])))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
