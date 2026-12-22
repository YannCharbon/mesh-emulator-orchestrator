# SPDX-License-Identifier: Apache-2.0
"""What the scenario driver and the modules it loads share (docs/SCENARIOS.md §1).

scenario.py runs as the program (__main__): a module that imports "scenario" gets a second copy of it, whose classes are
others than the running driver's. What both sides must have in common is here. Standard library only.
"""


class Abort(Exception):
    """The scenario cannot go on: an error (the run fails)."""


class Stop(Exception):
    """The scenario ends as it says (on_timeout: abort): not an error."""


class Skip(Exception):
    """The phase cannot act (no node selected): it is skipped, with its reason."""
