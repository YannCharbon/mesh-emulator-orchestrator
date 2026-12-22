# Testing a stack that is not Nanostack in the emulator

This guide is the starting point for developers of a mesh stack that is not built on Nanostack and lives in its own repository. It explains how to test that stack in the emulator and how to make its network observable. It gives the order of the work and the commands, and it links to the specifications for the details; it does not repeat them.

The commands of §2 and §3 were run on 2026-11-09, the second time with an 80-node client written from this guide alone. Paths are relative to the emulator checkout unless stated otherwise; `<root>` is the directory that holds the emulator and the `nanostack-generic-standalone` checkout side by side.

## 1. What the environment offers, and its limits

**Virtual time.** The server, `wssimserver --vtime`, is the radio medium and the clock of the whole network. It runs one node at a time: it wakes a node at a virtual time, the node does its work in zero virtual time, and it tells the server when it next needs to wake. A run therefore does not depend on the speed of the PC and is usually much faster than real time. Each node is a separate process connected to the server through a UNIX socket; the protocol is the stack-neutral radio interface ([RADIO_INTERFACE.md](RADIO_INTERFACE.md)). Any language can be used.

**Central radio medium.** The server decides every physical outcome: who hears a frame and at what power, locking, collisions, capture, half duplex, CCA energy and the loss of each frame from its signal-to-noise-and-interference ratio. The client decides everything its radio does and the whole protocol above it ([RADIO_INTERFACE.md](RADIO_INTERFACE.md) §8, [MEDIUM.md](MEDIUM.md)). From interface version 2 a node can sniff a channel for a preamble, lock onto the frame that follows, and send frames with a long wake-up preamble ([MEDIUM.md](MEDIUM.md) §10, [RADIO_INTERFACE.md](RADIO_INTERFACE.md) §6.7).

**What the medium does by default.** The server's default is the `calibrated` preset ([MEDIUM.md](MEDIUM.md) §14): collisions, capture and adjacent channels from the FG25 kit measurements, with capture and break as probabilities; links that vary with Rician fading around the values of the topology (a link given at −90 dBm is received at about −90 dBm on average, a few dB above or below from frame to frame and channel to channel); a receiver curve that averages, over that fading, to the radio's field-fitted loss curve; the kits' preamble-detection figures; a sender radiates at most 16.9 dBm where links depend on the TX power. Not on by default: slow shadowing, bursts of losses, external interferers, node positions, an error on the reported RSSI. Choose another set with `--medium-preset` in the server options (`SIM_OPTS` of `run.sh`): `realistic` adds illustrative slow shadowing and RSSI error, `basic` gives fixed links and the medium before the presets (to compare with earlier runs), `em4` the first, pessimistic collision model. Any single option given after it overrides the preset; the server's log lists the preset and every setting at the start.

**Power report.** With a power profile, the server keeps a charge ledger per node from the radio states the client reports and from its wakes, and writes `power.json` at the end of the run ([RADIO_INTERFACE.md](RADIO_INTERFACE.md) §7, [POWER_MODEL.md](POWER_MODEL.md) §6–§7). The ledger knows nothing of the protocol, so the measured EFR32FG25 profiles apply to any stack that drives that radio in the same way.

**Scale.** Runs of up to 4096 node IDs work. A 1000-node building for one virtual hour with a light load (a 20 ms window every second, a beacon flood every 60 s) took 123 s of wall time; wall time is about 7–12 µs per node wake ([SCALE.md](SCALE.md) §1, §3). For the 48-node, four-floor building of §3 below, 300 virtual seconds take about 1 s in the server.

**Determinism.** For a given seed (`WSSIM_SEED`) and given options, two runs give the same events at the same times, provided the client uses no wall-clock time and draws its random numbers from the seed in its welcome ([RADIO_INTERFACE.md](RADIO_INTERFACE.md) §1, §6.4). Node logs, the medium log, the sniff log and `power.json` are then byte-identical between runs; only the server log's connection order and wall-time line differ.

**Limits to keep in mind when reading results:**

| Limit | Effect on results |
| --- | --- |
| Preamble detection figures (probability, dwell, settling time) were measured on the FG25 kits in EU mode 3 against an interferer, not near sensitivity; the datasheet gives none | Sniffing results near sensitivity and in other modes are indicative ([MEDIUM.md](MEDIUM.md) §10.5–§10.6) |
| Collisions, capture and adjacent-channel interference follow FG25 kit measurements (EU modes 3 and 1a, wanted signal far above sensitivity, no fading; [MEDIUM.md](MEDIUM.md) §2.1, §13.3); other PHYs take the mode-3 values | Collision losses are close to the kits' for strong links, including the 0–3 dB band where capture is a probability; near sensitivity noise and interference are added ([MEDIUM.md](MEDIUM.md) §12.4), whose weight is not measured. `--medium-preset=em4` gives the earlier, pessimistic model for comparison |
| Fast fading by default, fitted to the radio's field curve rather than measured in a building; no slow shadowing, bursts, external interferers, node positions or RX/TX turnaround times unless asked ([MEDIUM.md](MEDIUM.md) §9, §14) | A link's mean is the topology's value; its slow changes over minutes and site-specific losses are not modelled by default (`--medium-preset=realistic` adds an illustrative shadowing) |
| Code runs in zero virtual time; MCU time is modelled from cycle counts in the profile | A slow MCU does not delay the protocol in the emulator |
| The power profiles are measured on the FG25 kits (an always-listening router and our low-power firmware) | Another radio or MCU needs its own profile ([POWER_MODEL.md](POWER_MODEL.md) §6.1) |
| One process per node; each wake is a round trip between two processes | Wall time grows with the number of wakes, not with the network's size alone |

## 2. Step 1: write a client

**Build the server.** Only `wssimserver` is needed. The option `-DWSSIM_SERVER_ONLY=ON` builds it alone, without mbedtls, libnl, libsystemd or any stack library. It still reads six source files of a `nanostack-generic-standalone` checkout (the logger and the simulation port's protocol headers, which the server shares with the Nanostack nodes; nothing of the stack is configured or built), so clone that repository next to the emulator or pass its path ([README](../README.md), "The server alone"):

```bash
cmake -S . -B build-srv -G Ninja -DWSSIM_SERVER_ONLY=ON -DNANOSTACK_DIR=<root>/nanostack-generic-standalone \
    -DCMAKE_C_FLAGS="-std=gnu17 -fpermissive"
ninja -C build-srv
python3 radio_if/test_ref_client.py build-srv/wssimserver     # the server's interface tests, about 2 s
```

The server is the same as in the full virtual-time build (`build-vt`, emulator [README](../README.md), "Compile mbedtls"), which is needed to run Nanostack nodes next to the clients. The commands below use `build-srv`; `build-vt` works the same way.

**What to implement first,** in this order, each section of [RADIO_INTERFACE.md](RADIO_INTERFACE.md) being the reference:

1. Connect, hello and welcome (§2, §4.2–§4.3): ask for version 2 if the stack sniffs, and check the `SNIFF` flag in the welcome. Take the seed, clock drift and start time from the welcome.
2. The wake loop (§2, §5): send `"xi"` with the next deadline, read `"xa"` and exactly the number of messages it announces, then handle them before the node's own timers. The skeleton in §11 is the minimal correct loop.
3. The node's clock and timers (§6.3) and its random numbers from the seed (§6.4).
4. Radio-state reports (§6.1): every change of the radio's state, including `OFF` between windows; the medium and the power report both depend on them.
5. Receiving (§6.5): a frame `"xx"` followed by its verdict `"xv"`; accept any PSDU of any length up to 4096 bytes, since other nodes' frames may be foreign.
6. Transmitting with CCA (§6.2, §6.6): report `TX` before sending, and leave `TX` only after the frame's airtime.
7. Sniffing and long-preamble frames if the protocol uses them (§6.7).
8. `MOP1` lines in the node's output (§10, "Node logs"): a line starts with the virtual time in µs and the node's ID, and a `MOP1` line carries one JSON report or event. A report with the node's ID, its state and its parent is enough to follow the network (§4 of this guide).
9. Optionally the `"xc"` wake report (§4.10) to charge the MCU's work per cause, and the control messages of version 3 (§4.15), with which a scenario commands the nodes.

The clients in `radio_if/` (Python and C) illustrate the interface. The stack's client is written from the specification and is not copied from them (§5).

**Test against the server by hand** before using any script: three nodes, a topology on the command line, the medium log and the power report.

```bash
SOCK=/tmp/mystack.sock
WSSIM_SEED=1 build-srv/wssimserver --vtime=3 --vtime-end=60 -g 1,2:-70 -g 1,3:-70 -g 2,3:-75 \
    --medium-log=medium.log --power=examples/power/efr32fg25-lfn.ini --power-out=power.json \
    $SOCK > simserver.log 2>&1 &
for i in $(seq 200); do [ -S $SOCK ] && break; sleep 0.05; done
for n in 1 2 3; do my_client --sock $SOCK --id $n > if$n.log 2>&1 & done
wait
```

A UNIX socket path is at most 107 bytes: keep the socket in `/tmp` with a short name, not in a deep working directory. The server refuses a longer path with its length and the limit, and `run.sh` does the same for `SOCK` (its default, `/tmp/wssim-vt-*.sock`, is short). Servers before `be5f339` stopped with `fatal error: "strlen(argv[optind]) >= sizeof(ctxt->addr.sun_path)"` instead.

Then check:

- the end of `simserver.log`: the virtual time reached, wakes and frames, the medium's outcomes, one power line per node, and no interface warning (the warnings and their causes are in [RADIO_INTERFACE.md](RADIO_INTERFACE.md) §9);
- `medium.log`: one line per frame and receiver, `t_end_us src dst frame_id outcome rx_dbm sinr_min_db`; `ok` where a frame should have been received, `not_listening` where the receiver's radio was off;
- that a second run with the same seed gives identical node logs, medium log and `power.json` (§3 below).

## 3. Step 2: run a network

**Topology.** A topology file has one link per line, `A,B:RSSI` (the power at B of A's frames, and at A of B's frames unless a line `B,A:RSSI` gives the reverse direction); the format is in [sim_utils/vtime/README.md](../sim_utils/vtime/README.md), "Topology files", and the rules in [MEDIUM.md](MEDIUM.md) §2. A link without a value is a perfect 0 dBm link, which destroys every frame it overlaps; always give values when collisions matter. For a building, use the generator rather than writing another one ([SCALE.md](SCALE.md) §2, "The building generator on its own"):

```bash
python3 radio_if/scale/gen_building.py --nodes 48 --floors 4 -o topo48.txt --positions topo48.pos
# topology: {"nodes": 48, "floors": 4, "grid": "3x5", "links": 478, ..., "hops_max": 2}   (on stderr)
```

The generator draws nothing at random: the same options give the same file.

**Run with `run.sh`.** `sim_utils/vtime/run.sh` starts the server and one client per ID in `IF_NODES`, writes one log per client and records the run's settings ([sim_utils/vtime/README.md](../sim_utils/vtime/README.md), "run.sh"). With node 0 among the clients, the run has no Nanostack program and needs no TUN device:

```bash
TOPO=topo48.txt IF_NODES="$(seq -s ' ' 0 47)" IF_CMD=../mystack/build/my_client WSSIM_SEED=1 TUN=none \
    POWER=examples/power/efr32fg25-lfn.ini SIM_OPTS="--medium-log=medium.log --sniff-log=sniff.log" \
    sim_utils/vtime/run.sh build-srv . runs/mystack/seed1 300
```

- `IF_CMD` is the client's command, given `--sock <socket> --id <i>`; `IF_OPTS_<i>` and `IF_CMD_<i>` give one node its own arguments or program. The programs run in the output directory. In `IF_CMD`, `IF_CMD_<i>` and `IF_OPTS_<i>`, a word that contains a `/` and names an existing file or directory relative to the directory `run.sh` is called from is made absolute (`../mystack/build/my_client`, `./my_client`, `python3 radio_if/ref_client.py`, a schedule file `sched/3.txt`); a bare name (`my_client`) is looked up on `PATH`, as by the shell. A file that the client creates is relative to the output directory unless its path is absolute.
- `SIM_OPTS` passes any server option (`wssimserver --help`): the medium and sniff logs, clock drift (`--drift-random=20`), cut links and link changes in virtual time (`CUT`, `LINK`), late power-up (`POWER_UP`, `SPREAD`). `POWER_OPTS` passes the power options (`--power-node`, `--power-mode`, `--power-cell`).
- Paths in `POWER_OPTS` and `SIM_OPTS`: the files the server reads (`--power-node=IDS:PROFILE`, `--power`, `--group-file`) are relative to the directory `run.sh` is called from, as `POWER` and `TOPO`, and `run.sh` stops at once if one does not exist; the files the server writes (`--medium-log`, `--sniff-log`, `--power-log`, `--vtime-frames`) are relative to the output directory, so each run keeps its own.
- When the server fails, `run.sh` prints the end of `simserver.log`, which holds its error; the clients' non-zero exit statuses that follow are its consequence.
- The output directory must be new or empty.

**Choice of power profile** ([RADIO_INTERFACE.md](RADIO_INTERFACE.md) §7, "Which profile and `phy_mode`"): `examples/power/efr32fg25-lfn.ini` for battery nodes that open short receive windows or sniff and sleep in between; `examples/power/efr32fg25-soc.ini` for nodes whose receiver is on most of the time. Report the `phy_mode` number that matches the client's bit rate and modulation index, or 0; with 0 the profile's common values (EU mode 1a, 50 kbit/s) apply. Every value is a user setting: copy a profile and edit it for another radio, or give one per node with `POWER_OPTS="--power-node=IDS:PROFILE"`, for example a gateway that listens all the time next to battery nodes: `POWER=examples/power/efr32fg25-lfn.ini POWER_OPTS="--power-node=0:examples/power/efr32fg25-soc.ini"`. `simserver.log` names each profile's hardware kind (`soc` means MCU and radio on one chip, for both FG25 profiles) and, at the end, each node's profile, the PHY mode it reported and whether that mode's own values or the common values were used.

**A node that receives many frames should listen, not sniff.** A sniff detects and locks onto at most one frame, and frames that arrive while the radio is off between sniffs are lost (`not_listening`). In the dry run, a gateway that sniffed received one frame per sniff of the many sent to it. Keep the receiver of a gateway or of a busy parent in `LISTEN` and give it the SoC profile; sniff on battery nodes that receive little.

**Seeds and repeatability.** One seed per run (`WSSIM_SEED`). To check that the client is deterministic, run the same seed twice into two directories and compare:

```bash
cd runs/mystack/seed1
for f in if*.log medium.log sniff.log power.json; do cmp -s $f ../seed1b/$f || echo "differs: $f"; done
```

Size campaigns to what they must show: a few seeds of a reasonable length, not many repeats.

**Logs to read** in the run directory:

| File | Content |
| --- | --- |
| `simserver.log` | Settings of the medium and of sniffing, the power profiles (hardware kind, modes with values of their own), then at the end: virtual time reached, wakes, frames sent and delivered, outcomes at receivers, CCA queries, sniff outcomes, one power line per node; warnings about the interface |
| `run.json`, `run_summary.json` | The same as data: the run's settings, commits and end (`sim_utils/vtime/README.md`, "The run's record"), and the closing figures of `simserver.log` ([VIRTUAL_TIME.md](VIRTUAL_TIME.md) §4.2) |
| `medium.log` | One line per frame and receiver with its outcome (`ok`, `noise`, `interference`, `captured`, `below_lock`, `busy`, `not_listening`, `tx_abort`, `left`): [MEDIUM.md](MEDIUM.md) §7 |
| `sniff.log` | One line per sniff: request, window, outcome (`detected`, `none`, …), frame, power, SINR, lock: [MEDIUM.md](MEDIUM.md) §10.5 |
| `power.json` | Per node: average current, charge, time and charge per MCU and radio state, wakes, the sum check: [POWER_MODEL.md](POWER_MODEL.md) §7. `python3 sim_utils/power_summary.py <run directory>` prints a table |
| `if<i>.log` | The client's own output, with its `MOP1` lines |
| `run_info.txt`, `exit_codes.txt`, `topology.txt` | Seed, nodes, options, the wall-clock start and end; each program's exit status; the topology as used |

**Large runs.** `run.sh` gives the topology to the server with `--group-file`, so it takes any network up to 4096 node IDs: a 1000-node building (19 156 links) is prepared in under 1 s, and its 60 virtual seconds took 3.6 s in all (2.5 min before 2026-11-09, when `run.sh` passed every link as `-g`; same results); a 4000-node building ran through it too. Starting the server and the clients by hand ([SCALE.md](SCALE.md) §2) is no longer needed for size. Use the building generator for the topology:

```bash
python3 radio_if/scale/gen_building.py --nodes 1000 -o topo1000.txt
TOPO=topo1000.txt IF_NODES="$(seq -s ' ' 0 999)" IF_CMD=./my_client WSSIM_SEED=1 TUN=none \
    POWER=examples/power/efr32fg25-lfn.ini sim_utils/vtime/run.sh build-srv . runs/mystack/n1000 60
```

Plan the memory as the client's resident size × N ([SCALE.md](SCALE.md) §3–§4).

## 4. Step 3: observe the network

**From the logs.** Each client's `MOP1` lines give its state, parent, links, counters and events in virtual time; the format is in [RADIO_INTERFACE.md](RADIO_INTERFACE.md) §10, "Node logs". `sim_utils/mop_log.py` reads them from a run directory, during the run or after it:

```python
import sys; sys.path.insert(0, "sim_utils")
import mop_log
run = mop_log.MopRun("runs/mystack/seed1"); run.update()
print(run.parents())            # node -> its parent at the end; run.parents(60.0): at 60 s
print(run.report(5).state)      # the last report of node 5
```

It keeps one instance per start of a node, so a node that a scenario restarted is not confused with its earlier life. A reader of the stack's own lines subclasses it.

**During a run.** A scenario ([SCENARIOS.md](SCENARIOS.md)) stops and restarts clients, cuts or degrades links, adds interferers and sends control messages at virtual times. A stack's own vocabulary (its loads, its measures, its selections) comes with a plugin of the scenario driver ([SCENARIOS.md](SCENARIOS.md) §13); `sim_utils/vtime/test_stack/wssim_stack_echo.py` is a small one.

**Setting changes at a virtual time.** A setting changes at a virtual time given before the run, or on a scenario's command, never at a moment of the host's clock, so that a run stays repeatable. The simplest form is a schedule file that the client reads at its start and applies at its first wake at or after each time. The reference client's `--mop-set-file` is an example: one change per line, the virtual time in seconds, then the request:

```
60 {"mop":1,"op":"set","seq":1,"settings":[{"name":"tx_power_dbm","type":"int","value":0}]}
```

It prints an `ack` with one result per setting, an event and a new report, so the change is visible in the log at its time.

## 5. Rules

- **No copied code.** The stack and its client are written from the specifications. Nothing is copied from the emulator, from Nanostack or from the reference clients, and none of these is linked into the stack's image. The emulator is a test tool that the stack runs against; only knowledge crosses (interfaces, measured figures).
- **Reproducibility.** No wall-clock time and no random source other than the welcome's seed in the client. Each reported result names the emulator commit, the client's commit, the seed(s), the topology file or generator options, the server options, the power profile and the duration. Keep the topology file with the results.
- **What to report** for a result: the setup above; the figures with their range over seeds and the number of runs; delivery from the node logs and the medium log; power from `power.json` with the profile named; the limits of §1 that apply (sniffing model values, the collision model's limits, the profile's hardware).
- **Settings** change at a virtual time (§4), never at a moment of the host's clock.

## 6. Troubleshooting

| Symptom | Cause and remedy |
| --- | --- |
| `cmake` fails on `MbedTLS`, `libnl-route-3.0` or the stack's directory | Configure with `-DWSSIM_SERVER_ONLY=ON`, which needs neither mbedtls nor libnl, and point `-DNANOSTACK_DIR` at a checkout of `nanostack-generic-standalone` (§2). The full build (`build-vt`) needs mbedtls and is only for Nanostack nodes |
| `WSSIM_SERVER_ONLY: no stack checkout in NANOSTACK_DIR` | `-DNANOSTACK_DIR` does not point at a `nanostack-generic-standalone` checkout (§2) |
| A client exits with "can't open file" or "not found" under `run.sh` | The programs run in the output directory. `run.sh` makes a relative path absolute only if it contains a `/` and exists from the directory it is called from: write `./my_client`, not `my_client` (a bare name is looked up on `PATH`), and call `run.sh` from the directory the paths are relative to. A file the client opens through an option whose value is joined to it (`--file=x/y`) is not resolved: give it as a separate word or absolute (§3) |
| `run.sh` takes minutes before the run starts, or fails with "Argument list too long" | An emulator checkout from before 2026-11-09: `run.sh` then passed each link as `-g`. Update it; `run.sh` now uses `--group-file` (§3) |
| `--group-file: ...topology.txt:N: ...` in `simserver.log` | Line N of the topology (as cleaned in the output directory's `topology.txt`) is malformed: one `A,B:RSSI` per line, IDs 0 to 4095 ([sim_utils/vtime/README.md](../sim_utils/vtime/README.md), "Topology files") |
| `run.sh: ... is not empty` | Each run needs a new output directory |
| `run.sh: --power-node: no file ...` | The profile path in `POWER_OPTS` is relative to the directory `run.sh` is called from, as `POWER` (§3). Emulator checkouts before `4e8706b` passed it unchanged to the server, which runs in the output directory: every client then exited with status 1 and `run.sh` printed only "non-zero exit status"; the cause was at the end of `simserver.log` (`power profile ...: No such file or directory`) |
| `socket path too long` or `run.sh: SOCK is ... bytes long` | A UNIX socket path is at most 107 bytes: use `SOCK=/tmp/<name>.sock` or leave `SOCK` unset (§2) |
| `run.sh: wssimserver failed ...` | The server's error follows, from the end of `simserver.log`: a bad option, an unreadable file, an interface error. The clients' exit statuses are a consequence |
| The server closes the connection right after the hello | Wrong size or version, an ID used twice or above 4095, more clients than `--vtime=N`, or a server without `--vtime`: the warning is in `simserver.log` ([RADIO_INTERFACE.md](RADIO_INTERFACE.md) §9) |
| The run stops when one client exits | A client that disconnects during the run stops it; read that client's log |
| Frames lost where they should arrive: `not_listening` | The receiver's reported state was `OFF` or the channel differed when the frame started |
| A sniffing gateway or parent receives only some of the frames sent to it | A sniff locks onto at most one frame, and the radio is off between sniffs: let a node that receives many frames listen all the time, with the SoC profile (§3) |
| `simserver.log` names the profile kind `soc` for an LFN profile, or "values ... for PHY mode 3" while the clients report mode 1a | `soc` is the hardware's architecture (MCU and radio on one chip), not the use of the profile. The mode-3 line lists the modes that have values of their own; a node in mode 1a takes the common values. Each node's line at the end names the values it used (since `be5f339`) |
| `/tmp/radio_if_*` directories pile up | Left by `test_ref_client.py` before `b6a9397`; it now removes its directory when every test passes, keeps it on a failure and prints its path. The old ones can be deleted |
| Every overlapping frame lost | A link without a value is 0 dBm and destroys any frame it overlaps: give link values |
| A link behaves differently in each direction | A line `B,A:RSSI` sets the reverse direction; the server warns when a later line changes a value ([MEDIUM.md](MEDIUM.md) §2) |
| Two runs with the same seed differ | The client reads the wall clock or another random source, or iterates over something unordered; compare the node logs to find the first difference |
| A node is missing from `mop_log.py`'s results | Its log has no `MOP1` report line, or the line does not start with the virtual time in µs and the node's ID (§4) |
| The power figures look like mode 1a at another bit rate | The client reports `phy_mode` 0: report the number matching its PHY ([RADIO_INTERFACE.md](RADIO_INTERFACE.md) §7) |
