Emulator, November 2026: measurement scenarios
----------------------------------------------

The sections (§) are those of `docs/SCENARIOS.md`, which describes the present
state. Older scenario files keep working unchanged.

**Step "Switch nodes off"** (`"use": "node_outage"`, replaces `node_failure` and `node_restart` in the builder; both stay accepted, expanded as before, and are marked `x-hidden` in the schema). Fields: `name` (the step's name; default `node_outage`, `node_outage_on` for mode `on`), `mode` (`off` default, `off_then_on`, `on`), `nodes` (selector; default the hop-1 router with the largest subtree; not for mode `on`), `off_s` (mode `off_then_on` only: off at least this long), `of_step` (mode `on` only, required: the name of an earlier step that switched nodes off and has not switched them back on), `capacity_phase` (`capacity`; `""` keeps the load), `load_fraction` (0.5), `max_s` (600, the cap of each part), `e2e` (true). Expansion: `off` → one phase `<name>` (kill, ends when repaired); `off_then_on` → `<name>` (ends when repaired, and after `off_s` if given; cap max(`max_s`, `off_s`)) then `<name>_on` (restart, ends when the nodes are ready and in the border router's table); `on` → one phase `<name>`. No user-visible label: the step's name is the reference.

**Selectors**: `select: "step"` with `step: <name>` (the nodes that step switched off; `select: "label"` stays accepted, hidden: `x-hidden-values`, `x-hidden`). Ranking on any candidate set: `rank_by` (`queue.mean`, `queue.max`, `rtt.mean_ms`, `rtt.max_ms`, `mac.retries_per_frame`, `mac.retries`, `medium.collisions` (`mac.collisions` accepted as a hidden alias), `loss`, `subtree`, `children`; units, titles and descriptions in the schema's `x-rank-metrics`), `rank_window_s` (60), `pick` gains `top` (`count`), `top_fraction` (`fraction`, at least one node) and `above` (`value`, in the rank metric's unit, `x-unit-from: "rank_by"`). With `rank_by` the default `pick` is `top`. The border router is never ranked; a node without a value (e.g. no packet sent in the window) is not ranked. If `above` (or any selection of a switch-off) leaves no node, the step is **skipped** with its reason (`skipped: true`, `skip_reason`), as are the later parts of the same step and a later `on` step of it.

**Metrics** (`x-metrics`, now with `per_node`: what the per-node value is, or null): `loss` (1 − pdr, worse high), `mac.retries` (MAC retransmissions of the unicast frames delivered), `medium.collisions` and `medium.collision_share` (receptions lost to a collision — outcomes `interference`, `captured`, `busy` — over the frames heard; central medium). Condition field `over`: `mesh` (default) or `worst_node` (the worst router's value, the border router not counted; only for the metrics with `per_node`; not with `per_hop` or `relative_to`).

**Report window and plots**: top-level `report: {"window_s": 10}` and `plots: [{title, x, y (a column or a list), points: "windows"|"steps", steps: [step names], kind: "line"|"scatter"}]`; the columns, with unit, title and description, are the schema's `x-series-columns`. Default `kind`: `line` for windows, `scatter` for steps.

**Dry run** (`scenario.py --dry`): `{"ok", "steps": [{step, name, use, title, phases: [phase indices], cap_s, t_max_s}], "phases": [{index, name, title, step, step_name, block, part, parts, start, end, wait_max_s, run_max_s, cap_s, t_max_s, entry, phase}], "virtual_s_max", "run_s"}`. `start` and `end` are plain words; `cap_s` = longest wait + longest run of the phase; `t_max_s` the latest virtual time it can end; `run_s` = `virtual_s_max` + 60 s, rounded up: the run's end when no duration is given. `run.sh`'s `<seconds>` is optional with `SCENARIO` (or `auto`).

**Run records**: the driver writes `scenario_plan.json` (the dry output) in the run directory at the start, and `scenario_result.json` at every phase boundary (`status: "running"` until the end). Each phase record carries `step`, `step_name`, `title`, `part`, `parts`, and `skipped`/`skip_reason`; `user_steps[]` gives per step `step`, `name`, `title`, `state` (`pending`, `running`, `completed`, `skipped`, `not_met` (a part ended at its cap), `error`), `phases`, `t_start_s`, `t_end_s`. An action that selected nodes records `chosen: [{node, value}]` (value: the ranking value, or null), `rank_by`, `rank_unit`, `rank_window: [t_from_s, t_to_s]`, `candidates`. `scenario.log` keeps its lines and adds `step <i> <name> starts`, `step <i> <name> ends (<state>)`, `step <i> <name> skipped: <reason>`.

**Report** (`report.json`, still `wssim-report 1`, fields added; [TRAFFIC_AND_REPORT.md](docs/TRAFFIC_AND_REPORT.md) §5): `nodes.table[]` gains `retries`, `heard`, `collisions`, `collision_share`, `sent`, `lost`, `loss`; `network` gains `retries`, `collisions`, `loss`; `series` (`window_s`, `flow`, `columns`, `windows[]`, `steps[]`); `plots[]` resolved (`title`, `x` and `y[]` as `{column, title, unit}`, `points`, `kind`, `series[]`: `{column, title, unit, points: [[x, y]], labels}`); per scenario phase `metrics.per_node` and `metrics.worst`; summary rows gain `step`, `step_name`, `retries`, `collisions`, `loss`, `worst`, `chosen`.

**Review fixes.**
- Only a "Switch nodes off" step chooses its nodes before its load is set and is skipped when none is chosen. Hand-written phases select in each action, in order, as before: a later action can use an earlier one's label, and a second `kill` does not pick a node the first killed; an empty selection there acts on no node, as before.
- Per-router delivery, loss and RTT need `settings.min_node_samples` (5) packets in the window, else the router has no value (not ranked, not the worst router); `chosen` and `worst` entries of these metrics carry `sent`. A router's packets are those it sent and, for the down flow, those the border router sent to it.
- Routers the scenario switched off during part of a window are left out of that window's power (series columns, phase `power.avg_ma` and `power.max_ma`, per-node `power_ma`). `scenario_result.json` lists `off_intervals` (node → `[[t_off, t_on or null]]`). The power ledger itself still charges a switched-off node as asleep with its radio off (§12): changing the ledger's state accounting is left for later.
- The border router cannot be switched off by a "Switch nodes off" step (selection by ID 0 refused).
- Enumerated fields carry `x-enum-titles` (plain titles per value); descriptions and messages use plain words; dry titles, starts and ends use metric titles, percentages and step names.

**Figures that change for an unchanged scenario.** The driver now samples every `report.window_s` (10 s): every node's statistics line, the medium's counters and a power snapshot, none of them charged in the power ledger and none changing the simulation (a rerun of `node_failure.json`, seed 1, gave the same capacity, the same router switched off and the same repair time as before). What can change in the reports:
- queue figures of a window (`queue.mean_max`, per-node mean queues, `mac.retries_per_frame` of a window): a window's counters are taken from the latest sample at or before each bound, and with a sample every 10 s instead of only at phase bounds and polls, the window's start is closer to the asked one;
- conditions on `mesh.parent_changes` and the disruptions' `churn.parent_changes`: they count parent changes seen in the samples, so more samples can see more changes;
- metric conditions on non-packet metrics (queues, retries, medium, power): their trailing window is now `window_s` as given (before: lengthened like the packet metrics for `min_samples`), and the medium counters of a window start at the sample at or before its start (before: the previous poll's, none at the first evaluation);
- phase power figures of a phase in which a router was switched off: that router is left out.

The entries below are those of the `wsbrd` program this repository started
from.

v1.2.0
------

  - Add a D-Bus API to retrieve list of nodes and their parents. This API can
    be used by third party application to draw diagrams of the network
  - Add automatic subscription to multicast group ff03::
  - Add initial support for region regulations, initially only for ARIB (Japan)
  - Drop built-in MbedTLS; now users must build their own (see README for
    install instructions)
  - Fix missing fields in RCP protocol to support high data rates
  - Allow connection to the RCP even if the OS/HW buffers contain garbage
  - Fix possible overflow on timer IDs
  - Improve simulation tools (developers)


v1.1.0
------

  - Reduce Bufferbloat (https://en.wikipedia.org/wiki/Bufferbloat)
  - Fix possible crash if UART frames are too small to contains CRC
  - Explain some Wi-SUN specificities about frames fragmentation

v1.0.4
------

  - Fix possible dead-lock when wsbrd is started simultaneously with the RCP

v1.0.3
------

  - Fix regression during `ninja install` introduced in v1.0.2

v1.0.2
------

  - Support the way RCP >= 0.5.0 reset. This fix case where node were unable to
    reconnect after wsbrd restarted
  - Fix warning when RCP >= 0.5.0 starts
  - Remove useless --baudrate and --hardflow (it is still possible to use "-o
    uart_baudrate=115200" and "-o uart_rtscts=true"
  - Fix typos in broadcast_interval, broadcast_dwell_interval and
    unicast_dwell_interval
  - Show location when a certificate cannot be read

v1.0.1
------

  - Fix string termination in the configuration file. Especially, the network
    name could be wrong when specified twice
  - Fix a possible deadlock on high workload
  - Fix a possible deadlock when events are canceled
  - Fix support for Chinese PHY
  - Make DBus start more reliable when launched with sudo
  - Fix backtrace display on ARM hosts
  - Improve documentation

v1.0.0
------

  - Fix compatibility with RCP < 0.4.0 (which has a race condition in the UART
    frames reception)
  - Improve case where nodes are ejected from the network (add support for MCPS
    purge)
  - Do not show secrets in logs anymore
  - If available, show backtraces when a bug occurs

v0.4.0
------

  - Allow the filtering of Wi-SUN nodes. Mainly used to build specific network
    topologies
  - Allow retrieving GAKs from DBus interface
  - Add DBus events when GTKs and GAKs are modified
  - Fix build error if libsystemd is not available
  - Also copy documentation during the install process

v0.3.1
------

  - File "CHANGES" has been added in branch v0.2, but not in the main branch.

v0.3.0
------

  - Add DBus interface
  - Allow changing the TX power
  - Allow setting the UART device from a configuration file
  - Allow setting the PAN ID
  - Allow changing parameters relative to GTK lifetime
  - Allow changing dwell delays
  - Fix bug with frames > 1200 bytes
  - Fix error when prefix_storage did not end with '/'
  - Drop references to SPI bus since it is not yet implemented
  - Examples were not copied in the right directory

v0.2.3
------

  - File "CHANGES" was missing

v0.2.2
------

  - Fix creation of /var/lib/wsbrd during install

v0.2.1
------

  - v0.2.0 broke IPv6 routing

v0.2.0
------

  - Do not rely on external Router Advertisements anymore. It is no more
    necessary to launch radvd before wsbrd. wsbrd now relies on `ipv6_prefix`
    parameter.
  - Add parameter "tun_autoconf" to automatically configure the IP of the tun
    interface seen by Linux.
  - Command-line now accepts any parameter accepted in a configuration file
    through "-o KEY=VAL".
  - Fix accepted range for ws_class
  - Change default location of non-volatile data (was /tmp, it is now
    /var/lib/wsbrd)
  - Allow configuring location (and file prefix) of the non-volatile data
  - Allow setting initial GTKs
  - Add a list of valid domain/mode/class combinations in the documentation
  - Fix possible crash on 32bits hosts
  - Remove some traces
  - Provide a better error message if RCP firmware < 0.0.3 replies

v0.1.2
------

  - Fix support for allowed_channel
  - Improve documentation
  - Add a release note

v0.1.1
------

  - Add support for allowed_channel
  - Change the default size of the network (it is "small" now)
  - Do not raise an error if certificates are overloaded from the command line

v0.1
----

  - Fix random seed
  - Increase the number of EAPOL slots

v0.0.7
------

  - Initial pre-alpha release
