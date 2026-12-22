# Virtual time (EM3): design for implementers

This note fixes the interfaces of steps 0 and 1 so they can be built in parallel. Scope of step 1: **in-process nodes only** (`wsnode-inproc`, `wsbrd-inproc`), batch mode, one node at a time.

## 1. Pieces and where they live

| Piece | Repo / path | What |
| --- | --- | --- |
| Simulation port | `nanostack-generic-standalone/port/sim/` | `NANOSTACK_PORT=nanostack_port_sim`. Replaces the POSIX port's `os_timer.c`, `fhss_timer.c`, `time.c`, `os_scheduler.c`, `random.c`; shares the others from `port/posix/common/`. API and wire messages: `port/sim/ns_port_sim.h` |
| Conductor | `app_wssimserver/wssimserver.c`, option `--vtime` | Global virtual time, event queue, one node at a time |
| Hello and shared memory | `app_wssimserver/sim_proto.h` | `SIM_HELLO_VTIME` flag; `sim_shm_name()` |
| Radio side | `app_wshwsim/sl_rf_driver.c`, `sl_rf_inproc.c` | Under `NS_PORT_SIM`: hello with the flag, `ns_port_sim_attach()`, seed from the conductor, no D-Bus thread |
| BR batch output | `app_wsbrd/wsbr.c` | Under `NS_PORT_SIM`: the node table logged every 30 s of virtual time |
| Tooling | `sim_utils/vtime/` | Run script, determinism and speed checks; `sim_utils/migration/analyze.py` reads virtual-time logs |

## 2. Build

A virtual-time build is a separate out-of-tree build directory, with the whole stack on the simulation port:

```bash
cmake -S . -B build-vt -G Ninja -DNANOSTACK_PORT=nanostack_port_sim \
  -DCMAKE_PREFIX_PATH=<mbedtls> -DCMAKE_C_FLAGS="-std=gnu17 -fpermissive"
ninja -C build-vt wssimserver wsnode-inproc wsbrd-inproc
```

`nanostack_port_sim` defines `NS_PORT_SIM` publicly, so programs can test it. The in-tree build stays on the POSIX port. Only the in-process programs and `wssimserver` run in virtual time. The split programs (`wsbrd`, `wsnode`, `wshwsim`) have no virtual time: a virtual-time build leaves them out of its default target (`ninja -C build-vt wsbrd wsnode wshwsim` still compiles them), and split mode in virtual time (step 2) is deferred.

## 3. Conductor protocol

Node side: `ns_port_sim.h`. Summary:

```
node                                   conductor (wssimserver --vtime)
connect; "xh"{id, flags=VTIME} ---->
                               <---- "xw"{version, seed, drift, start}  (when all N nodes said hello; one node at a time)
run until idle; "xi"{next} ------->
                               <---- "xa"{t, frames=k} + k frames for this node at t
deliver frames; fire timers due at t; run until idle;
any "xx" frames it sends ------->   (queued for the neighbours at t)
"xi"{next} ---------------------->
...
                               <---- "xq"   (end of run)
```

Rules:

- **Start.** `--vtime=N` makes the conductor wait for N hellos before it sends any welcome, so the nodes' start order and start time do not matter, as long as the server is already listening (a node whose connect fails stops). All nodes start at virtual time 0, except those started later (below). Welcomes go out one node at a time in node-ID order, and the conductor reads each node's first run up to its `"xi"` before welcoming the next, so frames queued at t = 0 are in a deterministic order. A node that disconnects before the run starts is dropped and the conductor waits for another hello. A hello without `SIM_HELLO_VTIME` is refused in `--vtime` mode, and one with it is refused in wall-clock mode.
- **Late starts.** `--vtime-power-up=ID:SECONDS`: node ID's only instance connects with the others but is welcomed at that time (a device powered up later); until then it neither runs nor hears, and its radio reads as off in the shared memory. `--vtime-start=ID:SECONDS`: one more instance of node ID connects at the start (after the first) and is welcomed at that time, the running one stopped then. In both cases the welcome carries `start_us`, the virtual time of the start (protocol version 4; 0 for the nodes that start with the run): the node's first run happens at that time and its own clock starts at 0 there (§4.1), as a device's at power-up, so its timers count from its start. `run.sh` passes them as `POWER_UP`, `SPREAD` with `SPREAD_NODES` (offsets drawn from the seed and the node ID) and `RESTART`.
- **Seeds.** The conductor reads `WSSIM_SEED` (default 1) and sends it in the welcome. With the legacy medium, the radio's loss generator uses `seed + node ID`, as in EM1, so a seed means the same loss draws in both modes; the central medium draws in the server, from streams of its own (`docs/MEDIUM.md` §7). The port's random source uses its own stream: splitmix64 started at `mix64(seed + mix64(node ID + 1))`, where `mix64` is splitmix64's output function. (A plain `seed ^ GOLDEN_GAMMA × (ID + 1)` would put nodes on one sequence a few draws apart.)
- **Order.** The conductor waits until no node is running. It then takes the earliest event by `(time, node ID, sequence)`. The sequence number grows with every event queued, so ties are ordered by when they were queued. Two kinds of event: a node's deadline (from its last `"xi"`; a new `"xi"` replaces it) and a frame delivery.
- **Wake.** For the chosen node and time t, the conductor sends `"xa"{t, frames = k}`, then the k frames queued for that node at time t, in queue order, and waits for its `"xi"`. Messages the node sends before that `"xi"` are frames: with the legacy medium each goes to the sender's neighbours in the graph (as `relay()` does in wall-clock mode) with delivery time t; with the central medium, to the neighbours that lock onto it, followed by a verdict at its end (`docs/MEDIUM.md` §3–4). A node is never woken at a time earlier than its last wake; a deadline earlier than now in an `"xi"` is moved to now, with a warning.
- **Same-time loops.** If more than 100 000 wakes in a row happen without time moving forward, the conductor logs the queue head and stops.
- **Floods.** A node that sends messages without end at one time (a loop in its program that does not wait for virtual time) would make the server read and queue them without end, growing by about 50 bytes per `"xn"`, and by more per frame. Two bounds stop the run instead, with exit status 1 (which the run scripts report as a failure), a warning naming the node and the virtual time, and the reason at the end (`virtual time: end (message flood)` or `(event queue limit)`); the server closes that node's connection and does not wait for it at the end:
  - `--vtime-max-msgs=N` (default 100 000): more than N messages from one node at one virtual time, its `"xi"` left out, summed over its wakes at that time. Correct nodes send a few: at most 5 in a `dag_simple` run (15 nodes, 1200 s, power and application load) and 6 in a 501-node building of `radio_if/scale/` load clients (heavy load, 180 s, power). The server reads 100 000 messages in about 0.1 s; in the flood test of `radio_if/test_ref_client.py` (`flood`: one client sending `"xn"` at time 0), the server peaked at 22 to 25 MB, against 125 MB after 2 million `"xn"` with both bounds off.
  - `--vtime-max-queue=N` (default 4 000 000): more than N events queued (checked before each message the running node sends): a flood spread over virtual time. At most 33 events were queued in the `dag_simple` run above and 3 547 in the 501-node one, so the default leaves room for 4000-node runs; 4 million events take about 230 MB.
  - 0 turns a bound off. At the end, any node that keeps sending after `"xq"` is given 10 s to close, as one that sends nothing.
- **End.** `--vtime-end=<seconds>`: when the next event is later than that, the conductor sends `"xq"` to every node, waits for them to close, and exits 0. SIGINT and SIGTERM also send `"xq"`.
- **Frames.** As in EM1 (`sim_frame_hdr`, server-stamped `src`); since 2026-10-28 the header also carries the sender's SHR and FCS lengths (`docs/POWER_MODEL.md` §3.1). Delivery at TX start; the receiver's airtime and RX-end timers run on virtual time.
- **Radio medium** (EM4, [MEDIUM.md](MEDIUM.md)): with `--vtime`, the server decides reception by default (the central medium: received power, lock, capture, interference, the loss draw, the CCA energy). `--medium=legacy` keeps the behaviour this section describes, where each radio draws its own losses and reads its neighbours' state for CCA; the permanent reference runs (`sim_utils/reference-runs.md`) were made with it, so the non-regression scripts pass it. Wall-clock mode has no medium.
- **Other stacks** (EM7): a client of the stack-neutral radio interface ([RADIO_INTERFACE.md](RADIO_INTERFACE.md)) speaks this protocol without the simulation port. Its hello has `SIM_HELLO_RADIO_IF` and the interface version, its welcome carries that version, and it reports its radio state with "xr" instead of writing the shared memory: the server writes the node's entry from those reports.
- **Power recording** (`--power`, EM2): the welcome's `flags` word has `NSIM_WELCOME_POWER`, and the nodes then also send "xc" before each "xi" and "xr" for their radio's state changes. See [POWER_MODEL.md](POWER_MODEL.md) §8.
- **Shared memory.** Its names come from `sim_shm_name(base, socket path)`: the default socket keeps `/wssimcca` and `/wssimnodesinfos`, and any other socket gets its own names. This is one of the conditions for several runs on one PC; the others are in `sim_utils/vtime/README.md` (a TUN device per border router, D-Bus names, per-run storage, and no `headless_run.sh` at the same time, since it uses `pkill`). CCA reads the neighbours' state there, which stays correct while nodes run one at a time.

## 4. The simulation port

- **Timers.** Callback timers and FHSS timers are entries with an absolute 64-bit deadline in µs, or unarmed. `eventOS_callback_timer_start(id, slots)` arms at `now + slots × 50 µs`. **A zero-length start disarms the timer**, as `timerfd_settime` does in the POSIX port; this keeps step 1 comparable with wall-clock runs. Count such calls and log the count at exit. `_expired()` and `_expired_usec()` return 1 when the timer is unarmed or due. `fhss_get_remaining_slots` returns `deadline − now` (0 if due or unarmed). `fhss_get_timestamp` and `ns_port_time_us()` return the low 32 bits of `now + NSIM_CLOCK32_OFFSET_US`: the 32-bit clock starts 120 s before its wrap, so no code sees a timestamp of 0 and every run crosses the wrap. `ns_port_time_wall_s()` returns `NSIM_EPOCH_S + (start + local) / 10⁶` (§4.1): the run's date, also for a node that started late.
- **Event loop tick.** The stack's event loop skips idle ticks by default (`NANOSTACK_EVENTLOOP_SKIP_IDLE_TICKS`, the stack's `docs/PORTING.md`): its 10 ms tick timer runs only when an event timer is due, on the same 10 ms grid, so a node no longer wakes 100 times a second for nothing. The port declares `NS_PORT_TIMER_USEC`, so the tick lands exactly on the grid; `dag_simple` logs are then identical to those of the periodic tick (seeds 1–10). Build with `-DNANOSTACK_EVENTLOOP_SKIP_IDLE_TICKS=OFF` for the periodic tick.
- **Run loop.** `ns_port_run()` repeats until idle:
  1. The sources in the order they were added (`os_scheduler.h`): the event loop (one event, or until idle, as configured) when it was signalled; for application sources, `cb()` only while `pending()` returns true. File descriptors other than the conductor's are never polled in batch mode.
  2. The callback timers due at `now`, in order of deadline then timer ID, each disarmed before its callback runs; then the FHSS timers due, in the same order.
  3. The poll hooks.

  Idle: no event signalled, nothing pending, no timer due. It then sends `"xi"` and blocks on the conductor socket. On `"xa"` it sets `now`; then, k times (`frames` in the `"xa"`), it waits until the next message is readable (blocking `poll()`; it may not have arrived yet) and calls the callback registered for the conductor fd, which reads it. `ns_port_posix_set_busy()` is not supported (split mode, step 2): FATAL if called.
- **`eventOS_scheduler_signal()`** sets a flag; there is no pipe.
- **Random.** `ns_port_random_bytes()` draws from the seeded splitmix64 stream. Calling it before `ns_port_sim_attach()` is FATAL, so no unseeded draw goes unnoticed.
- **Logs.** At program start (a constructor), the port replaces `stdout` and `stderr` with `fopencookie()` streams that write whole lines to fds 1 and 2, each prefixed with `"%llu.%06llu "` of `NSIM_EPOCH_S` + virtual time. Lines printed before attach get virtual time 0 (also for a node that starts later: its banner). `TRACE()`'s own timestamp (`log.h`) also uses virtual time. The run scripts then need no timestamping wrapper, and `analyze.py` reads the same format as today's (`<seconds> <message>`), with `t0` = `NSIM_EPOCH_S`.
- **Unit tests** in `nanostack-generic-standalone/tests/port_sim/`, against a fake conductor over `socketpair()`: arm, re-arm, stop, zero length, ordering of same-time timers, `_expired`, FHSS remaining slots, 32-bit wrap of `ns_port_time_us()`, frame delivery before timers, idle reports, random reproducibility, quit.

## 4.1 Clock drift (step 5)

Each node's clock may run fast or slow against virtual time, as a crystal does.

- **Setting.** `wssimserver --drift=[IDS:]PPM` (repeatable; without IDS, every node; the last option that names a node wins) and `--drift-random=PPM` (each node draws its error uniformly in [−PPM, +PPM] from `WSSIM_SEED` and its ID, on a stream of its own; a `--drift` that names the node takes precedence). The value goes to the node in the welcome (`drift_ppb`, protocol version 2; `start_us` since version 4). `run.sh` passes `SIM_OPTS` to `wssimserver`.
- **Node side** (`port/sim/sim_scheduler.c`). The node's clock is `local(v) = e + floor(e × ppb / 10⁹)`, with `e = v − start`, `v` the virtual time in µs and `start` the node's start from the welcome (0 for a node that starts with the run): the clock counts from the node's start. Everything the porting API shows is on that clock: `ns_port_time_us()`, the FHSS timestamp and remaining time, `ns_port_time_wall_s()`, and the length of every timer: a timer of `d` µs fires at the first virtual µs at which `local` has advanced by `d`. The conductor, frame delivery, the `"xi"` deadlines, the log timestamps and the power ledger stay on virtual time. With drift 0, for a node that starts with the run, the node's clock is virtual time exactly.
- **FHSS drift compensation.** The FHSS measures its drift against its parent's broadcast schedule and corrects its own timers. Upstream disables this on Linux (the POSIX timers are not stable); the simulation port's clocks are exact, so it is enabled there (`NS_PORT_SIM`). The measurement has 1 ms resolution, so with no drift it may still apply ±10 ns/ms; this changed `dag_simple` logs, not its statistics (10 seeds: 129/140 routers ready, median 146.8 s, against 130/140 and 146.6 s before).
- **Checks.** `tests/port_sim` (timers and timestamps at ±100 ppm), `test_conductor.py` (`drift`: options, precedence, reproducible random draws within the bound). `dag_simple` with `--drift-random=20`, 10 seeds × 600 s: 130/140 routers ready, median 150.1 s.

## 4.2 The server's closing figures

`simserver.log` ends with sentences that give the run's totals. The server writes the same counters as JSON in the file that the environment variable `WSSIM_RUN_SUMMARY` names, and none without it; `run.sh` sets it to `<run directory>/run_summary.json`. `WSSIM_COMMIT` is the text of its `commit`, which the launcher takes from the build (`commits.txt`). The log is the same with and without them, and a file that cannot be written is left out without a word.

Format `wssim-run-summary 1`:

| Key | Content |
| --- | --- |
| `commit` | What the server was built from, or `unknown` |
| `end_reason`, `status`, `seed`, `nodes`, `reached_s`, `wall_s` | How the run ended and the server's exit status; the virtual time reached; the time on the wall |
| `wakes`, `frames_sent`, `frames_delivered` | Totals of the conductor |
| `radio_interface` | `control_messages` and, of these, `measurement_requests`, delivered to clients; `errors[]`: `node`, `n`, `what` |
| `medium` | `model`: `central` or `legacy` (the legacy medium has nothing more); `preset`, `preset_how`, `preset_options`; `frames` and `outcomes` (receptions per outcome, [MEDIUM.md](MEDIUM.md) §7); the verdicts, CCA queries and sniffs; `destroyed`, `loss_bursts`, `link_variation`, `smooth_capture`, `interferers[]` when the run has them |

A figure that the log leaves out because it is 0 is 0 here. The power ledger's own lines are in `power.json`. A server that stops before the run's end (an option refused, a crash) writes no summary.

## 5. Border router in batch mode

`wsbrd-inproc` still opens `tun0` and registers on D-Bus, but neither is read in batch mode. Every 30 s of virtual time it logs one line per node of the table that D-Bus `Nodes` returns (`dbus.c`, `dbus_get_nodes()`): `brtree t=<s> node=<eui64> parent=<eui64>` with real EUI-64s (the table holds IIDs, whose U/L bit is flipped back), then `brtree t=<s> nodes=<n>`. `analyze.py` uses these lines when there is no `dbus_nodes.txt`.

**mbedTLS.** The virtual-time build needs an mbedTLS built with `MBEDTLS_NO_PLATFORM_ENTROPY` (README, "Compile mbedtls"; in this repo's ignored `mbedtls/` directory, installed to `mbedtls/install`). With the reference's default mbedTLS, TLS also reads `/dev/urandom` and runs are not reproducible.

## 6. Step 0 (wall clock, before any of the above)

Remove the time and random leaks outside the port, without changing behaviour:

- `sl_rf_driver.c`: `rf_get_timestamp()` returns `ns_port_time_us()`; `get_sys_time_ms()` is removed; the FHSS-state thread (`set_fhss_status`) becomes a poll hook (`ns_port_add_poll_hook()`) that sets `fhss_on` once `fhss_synch_global_state_get()` is true, and is never cleared again.
- `wsbr_mac.c`, `wsbr_fhss_mac.c`: `ns_port_time_us()`.
- `wsbr.c`, `wsrouter.c` log file, `multicast_helper.c`, the MQTT timer (`MQTTMbed.c`, since removed with the unused MQTT client): `ns_port_time_wall_s()` / `ns_port_time_us()`.
- mbedTLS: `MBEDTLS_NO_PLATFORM_ENTROPY` in `examples/mbedtls-config.h`, and `NANOSTACK_TLS_STRONG_PORT_ENTROPY=ON` in this repo's build, so all TLS randomness comes from `ns_port_random_bytes()`.

Gate: `dag_simple`, 5 split and 5 in-process runs (`sim_utils/migration/headless_run.sh`, 300 s), compared with the EM1 figures (split 64/70 routers ready, median 154 s; in-process 65/70, 154 s) with `analyze.py`; no parent outside the topology.

## 7. Step 1 gate

1. The port's unit tests pass.
2. **Determinism:** two runs with the same seed give byte-identical node and border-router logs (not `simserver.log`, which reports wall time) (run under `setarch -R` to remove address randomisation from printed pointers); a different seed gives different logs.
3. **Equivalence:** in-process `dag_simple`, 10 seeds in virtual time, against 10 wall-clock in-process runs of the step-0 build: routers ready by 295 s, ready-time median and range, parent-selection and authentication medians, no parent outside the topology. Expected differences: zero CPU time (faster joins).
4. **Speed:** wall time per simulated second at 15, 100 and 500 nodes.
