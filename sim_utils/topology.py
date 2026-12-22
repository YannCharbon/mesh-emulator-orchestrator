# SPDX-License-Identifier: Apache-2.0
"""Topology files, read as wssimserver reads them (--group-file, app_wssimserver/wssimserver.c).

One group per line, "IDS[:RSSI]": IDS a list of node IDs and ranges ("2,5", "0-3", "0-2,7"), RSSI in dBm. "-g" or
"--group=" in front of it, blank lines and "#" comments are skipped. "A,B:RSSI", exactly two IDs, is the link
A -> B, and also B -> A unless a "B,A:RSSI" line gives that direction itself; any other list sets every pair of its
nodes, both ways. The later line wins. A line without RSSI links its nodes and sets no level.

A line the server would refuse is skipped: such a run does not start. Standard library only.
"""
import re

MAX_NODES = 4096
_LEVEL = re.compile(r'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?')


def _id(s):
    """A node ID as strtoul(s, ., 0): decimal, 0x hexadecimal, 0 octal."""
    if not re.fullmatch(r'0[xX][0-9a-fA-F]+|0[0-7]*|[1-9]\d*', s):
        raise ValueError(s)
    n = int(s, 16) if s[:2] in ('0x', '0X') else int(s, 8 if s[0] == '0' else 10)
    if n >= MAX_NODES:
        raise ValueError(s)
    return n


def groups(path):
    """Each line of the file: (its node IDs in order, whether it is a single link "A,B", its RSSI or None)."""
    with open(path, errors='replace') as f:
        for line in f:
            line = line.split('#')[0].strip(' \t\r\n')
            if line.startswith('--group='):
                line = line[8:]
            elif line.startswith('-g'):
                line = line[2:].lstrip(' \t')
            text, colon, level = line.partition(':')
            ids, single = [], True
            try:
                for part in filter(None, text.split(',')):
                    lo, dash, hi = part.partition('-')
                    a = _id(lo)
                    b = _id(hi) if dash else a
                    if b < a:
                        raise ValueError(part)
                    ids += range(a, b + 1)
                    single = single and not dash
            except ValueError:
                continue
            if not ids or (colon and not _LEVEL.fullmatch(level)):
                continue
            yield ids, single and len(ids) == 2 and ids[0] != ids[1], float(level) if colon else None


def node_ids(path):
    """The node IDs of the file."""
    return {n for ids, _, _ in groups(path) for n in ids}


def levels(path):
    """{(a, b): RSSI in dBm at b of a's frames} of the links with a level. The pairs are in the order of the file; the
    direction a line names comes before the reverse it implies."""
    out, given = {}, set()
    for ids, link, level in groups(path):
        if level is None:
            continue
        if link:
            a, b = ids
            out[a, b] = level
            given.add((a, b))
            if (b, a) not in given:
                out[b, a] = level
        else:
            for a in ids:
                for b in ids:
                    if a != b:
                        out[a, b] = level
                        given.discard((a, b))
    return out


def positions(path, storey_m=None, partial=True):
    """{node: [x, y, z(, storey)]} of a positions file ("ID X Y Z [STOREY]" per line, docs/MEDIUM.md §11). The storey
    is the file's; a line without one has none, or with storey_m (metres) the nearest to its height. A file that cannot
    be read to its end gives what precedes the fault, or without partial nothing."""
    pos = {}
    try:
        with open(path) as f:
            for line in f:
                w = line.split('#')[0].split()
                if len(w) >= 4:
                    x, y, z = map(float, w[1:4])
                    storey = [int(w[4])] if len(w) >= 5 else [] if storey_m is None else [round(z / storey_m)]
                    pos[int(w[0])] = [x, y, z] + storey
    except (OSError, ValueError):
        return pos if partial else {}
    return pos
