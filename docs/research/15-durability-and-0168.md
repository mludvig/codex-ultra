# 15 - Durability: daemon restart mid-cell, Esc then re-entry, and 0.168.0 re-checks

Subject: OpenAI Codex 0.168.0, the managed daemon build at `~/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex` (called B168 below). It was run only against scratch homes. The 0.167.1 standalone build was used only for the help and feature diff. Provider: Amazon Bedrock; model `global.openai.gpt-6.1-sol` (root and children, `effort: 'low'` for the probe children).
Research date: 2026-11-13, 18:21-19:15 NZDT. Round 3, workflow key `x-durability`.

Owned questions:
- **P1.** What happens when the daemon restarts in the middle of a workflow cell? Does a resume with the same runId reuse the completed children's results?
- **P2.** After Esc and re-entry, does resume adopt still-running or finished orphans? Prototype and test the reconciliation logic.
- **P3.** Re-checks on 0.168.0:
  - G9 levers B and C;
  - G3 followup to an LRU-evicted child;
  - G10 auto-review escalation and the circuit-breaker scope;
  - the yield default with an instant-interrupt steer;
  - feature-route pickup without a restart;
  - the help and feature diff.
- **P4.** `--code-mode-host <URL>`: what it is, and whether it keeps a cell alive across a restart.

Evidence tags:
- **[verified-experiment]**: run live in a scratch environment; the run label, command and output are cited and n is given.
- **[verified-source]**: read in `/tmp/cxu-src/codex/codex-rs` at tag `rust-v0.167.1`. Paths are relative to `codex-rs/`. The source is one minor version behind B168, and every source claim used here was also consistent with B168 behaviour.
- **[inferred]**: my reading of the evidence, not confirmed.

## Environment

**Scratch root.** Everything ran under `/tmp/cxu-scratch-x-durability/` (written `X/` below). Nothing under `~/.codex` or `~/.claude` was edited. The user's daemon sockets (`/tmp/codex-daemon-1000/471d08f8...` and `712bbf6b...`) were never connected to.

**Scratch homes.** Each scratch CODEX_HOME is built by `X/bin/mkhome.py`. It copies `~/.codex/config.toml`, drops `[mcp_servers*]` and `[hooks*]`, and sets `memories=false`. It then adds:
- `[features.multi_agent_v2]` with `max_concurrent_threads_per_session=8`;
- `[features.code_mode]` with `enabled=true` and `default_exec_yield_time_ms=1800000`;
- a mode `hooks.json` that injects `X/mode/mode_x.md`. The env var `CXU_MODE_FILE` selects a different mode file.

**Socket safety.** Every daemon driver computes `sha256(<scratch home>/app-server-control/app-server-control.sock)`. It asserts that the hash is not one of the user's two sockets, and asserts that the control symlink resolves to it before connecting. It aborts otherwise (`X/bin/dr.py:17-20,42-44`). Every run printed `expected True`.

**Probe workflow.** All P1 and P2 runs use `X/mode/cell_probe.js`:
- one exec cell loads the cxu runtime from disk and calls `cxu.main({ name: 'durability-probe', resultFiles: true, concurrency: 4, ... })`;
- that runs four parallel children, each told to `sleep 20|40|120|120; echo TOKEN-i-<epoch>` and return the TOKEN line;
- the interruption fires once 2 results are journaled, about 56-64 s in. At that point lanes w0 and w1 are done and lanes w2 and w3 are in flight with about 60 s left.

**Runtimes.**
- `X/proto/runtime.js` (`cxu-rt/0.3`, "vanilla") is the report-10 runtime. On resume it re-spawns every key that has `started` but no `result`.
- `X/proto/runtime-adopt.js` (`cxu-rt/0.3-adopt`) adds the reconciliation logic described in P2.
- Both pass the existing 20-check offline suite (`RTJS=... node X/unit/unit-x.mjs`: `PASS 20 FAIL 0` for each). `unit-x.mjs` is `unit.mjs` with its temp dirs moved into my scratch root.

## 1. TL;DR

1. **The daemon drains turns on SIGTERM.**
   - The drain lets the running root turn, including a blocked workflow cell and its children, finish before the process exits. With the updater's default 60 s grace, a cell that needs more than 60 s is SIGKILLed: 5/5 runs, rc -9 at 60.0 s.
   - With 300 s grace (the maximum), the cell finished during the drain and the daemon exited rc 0 at 83.5 s and 84.0 s (n=2). The result was intact and no recovery turn was triggered.
   - [verified-experiment + verified-source `app-server/src/lib.rs:279-283`, `app-server-daemon/src/settings.rs:15-16`]
2. **SIGKILL destroys in-flight children.**
   - Their shell processes die with the daemon, their rollouts just stop (no TurnComplete or TurnAborted), and they are not reloaded after the restart. The snapshot holds the root thread only.
   - The restarted daemon auto-starts a `daemon_recovery` turn. That turn re-ran the workflow with `runId` in only 2/5 runs; the other 3/5 just inspected and reported.
   - [verified-experiment n=5]
3. **Resume with the same runId reuses completed children's results.**
   - In every run, the two children that finished before the kill came from the journal (`cached: 2`) and only the two in-flight lanes ran again (n=5).
   - Vanilla resume re-spawns the in-flight lanes. Each lost about 23.2k tokens of dead work and cost about 58.6k for the re-spawn.
   - [verified-experiment]
4. **After a restart, adoption works but costs more than re-spawning.**
   - The adopt runtime reloads the dead child with `followup_task` (via `followup-absent`). The child's old exec session is gone ("Unknown process id"), so it redoes its work inside its old context: about 108.5-109.0k tokens per lane, against about 81.8k (23.2k lost plus 58.6k re-spawn) for vanilla.
   - The advantage is identity (no duplicate agent) and in-context knowledge of partial progress.
   - [verified-experiment n=2 runs, 4 lanes]
5. **Esc kills the cell, but the children keep running and finish.**
   - On re-entry, vanilla resume spawns duplicates: 2 per run, about 117.4-117.5k tokens wasted, R turn 138-145 s (n=6).
   - The adopt runtime spawns 0 duplicates. It waits on still-running children (`running`, R = 80.0 and 81.5 s) or reads the result files of finished ones (`file`, R = 9.1 and 9.7 s) (n=2 each).
   - An offline test also covers the `completed`, `followup-absent` and `followup-interrupted` paths: 5/5 checks, 3/3 runs. [verified-experiment]
6. **The model overrides the user's cell when it conflicts with the mode text.**
   - In 3/6 adopt-intended runs, the root rewrote "run exactly as written" cells that loaded `runtime-adopt.js` back to the `runtime.js` that the mode text names.
   - So reconciliation must live in the single canonical runtime that the mode text names. [verified-experiment]
7. **0.168.0 re-checks: the earlier results hold.**
   - G9 levers B and C each give 0 grandchildren (n=2 each, with a positive control).
   - A G3 followup reloads an LRU-evicted child with its context intact (n=2).
   - G10: guardian auto-review approves escalations (n=2). Its circuit breaker interrupts the individual child turn after 3 consecutive denials and never the root (n=2).
   - A steer preempts a pragma-less cell blocked on the 30-min default yield about 0.3 s after `turn/steer`. The cell keeps running, and the root then polls with `wait` (n=2). With `instant_interrupt=false` the steer waits for the cell (n=2).
   - A config edit is picked up by the next thread without a restart (n=2).
   - The CLI help is byte-identical to 0.167.1. Features: `multi_agent` (v1) is now `deprecated`, and 9 features are new.
8. **`--code-mode-host <URL>` gives no durability.**
   - It points app-server at a separately run `codex-code-mode-host` over gRPC. The cell does run in that host, and the host survives an app-server kill. But the host shuts the session down when the client stream closes: the cell stops within 1 s and is not reattached on resume (n=3).
   - The gRPC client honours `http_proxy`, so `NO_PROXY` is required. [verified-experiment + verified-source]

## 2. Results

| # | Question | Answer | Grade | n |
|---|---|---|---|---|
| P1a | Does the daemon drain a mid-cell turn on SIGTERM? | Yes, it waits for running turns and rejects new client turns. If the turn finishes within the grace the daemon exits rc 0 and no recovery is needed; otherwise it is SIGKILLed when the grace runs out (default 60 s, max 300 s). | verified-experiment + verified-source | 5 (60 s) + 2 (300 s) |
| P1b | What happens to in-flight children on SIGKILL? | Their processes die within about 3 s and their rollouts stop without a terminal record. They are not in the snapshot and not reloaded; after restart `list_agents` shows only `/root`. | verified-experiment | 5 |
| P1c | What does the daemon_recovery turn do? | It runs automatically after restart, with TurnAborted first and then the fixed prompt. 2/5 runs re-ran the cell with runId; 3/5 only inspected and reported. | verified-experiment + verified-source | 5 |
| P1d | Does resume with the same runId reuse completed children? | Yes, `cached: 2` every time (and `cached: 4` when the recovery turn had already finished the run). Only the in-flight lanes run again. | verified-experiment | 5 |
| P1e | What does adoption do after a restart? | `followup-absent` reloads the old child, which redoes its work (old exec session gone). About 108.5-109.0k tokens per lane, against about 81.8k vanilla (lost plus re-spawn); no duplicate identity. | verified-experiment | 2 runs (4 lanes) |
| P2a | What does Esc do to the cell and the children? | The turn ends "interrupted" in 0.0 s and the cell dies (nothing more is journaled). The children keep running and finish; there are no unsolicited root turns. | verified-experiment | 9 |
| P2b | Does vanilla re-entry duplicate? | Yes: 2 duplicates per run, 117,382-117,518 tokens wasted, R = 138-145 s. | verified-experiment | 6 (4 early, 2 late) |
| P2c | Does adopt re-entry avoid duplicates? | 0 duplicates. Via `running` (R = 80.0 and 81.5 s) or via `file` (R = 9.1 and 9.7 s). | verified-experiment | 2 + 2 |
| P2d | Are all reconciliation paths correct? | Yes: file, running, completed, followup-absent and followup-interrupted all adopt correctly, with 1 spawn only for the never-started key (the vanilla control re-spawns 6). | verified-experiment (offline fake tools) | 3 runs each |
| P2e | Does the root keep a cell that loads a different runtime? | Not reliably: it rewrote the cell to the runtime the mode text names. | verified-experiment | 3/6 deviated |
| P3a | G9 lever B (PreToolUse deny for sub-agents) on 0.168.0 | 0 grandchildren. Children answered NOSPAWN with the hook message, 4 child denials logged, root spawns allowed. | verified-experiment | 2 (+1 positive control) |
| P3b | G9 lever C (subagent instructions) on 0.168.0 | 0 grandchildren ("NOSPAWN: policy"). It is still probabilistic by construction. | verified-experiment | 2 |
| P3c | G3 followup to an LRU-evicted child on 0.168.0 | It reloads the child, which then evicts another under cap 2. Its context is intact: it answered its own secret token with n=8. Spawning works afterwards. | verified-experiment | 2 |
| P3d | G10 auto_review escalation on 0.168.0 | 4/4 escalations reviewed and approved per run, in 2.6-6.4 s each; writes outside the workspace succeeded. | verified-experiment | 2 |
| P3e | Circuit-breaker scope | Per child turn. After 3 consecutive denials each child turn is interrupted (12 denials per run, 4/4 children interrupted); the root is not interrupted. | verified-experiment | 2 |
| P3f | Yield default plus instant_interrupt steer | on: the cell yields about 0.3 s after the steer (30.3-30.5 s), keeps running and completes at about 93.5 s; the root polls with `wait` (2 and 6 calls). off: the cell blocks the full 90 s and the steer lands after it. Both arms honoured the steer (BANANA). | verified-experiment | 2 + 2 |
| P3g | Feature-route pickup without restart | Yes. A config edit (code_mode plus the yield default) on the same app-server process: thread A had 11 tools and no exec; thread B had 13 tools with exec and wait, default 1800000. | verified-experiment | 2 |
| P3h | Help and feature diff, 0.167.1 to 0.168.0 | `--help`, `app-server --help` and `exec --help` are identical. Features: 9 new (all under development or false except `guardian_include_additional_context`, which is stable and true); `incremental_tools_legacy` removed; `multi_agent` stable→deprecated; `retain_client_tool_outputs` and `unified_image_budget` promoted to stable/true. | verified-experiment | 1 each (deterministic) |
| P4a | What is `--code-mode-host`? | It makes app-server use a remote `codex-code-mode-host` over gRPC (`codex.code_mode.v1.CodeModeHost`, `OpenSession` stream) instead of the in-process host. It requires the `code_mode_host` feature (stable, on). | verified-source + verified-experiment | 3 |
| P4b | Does a separate host keep a cell alive across restart? | No. The host process survives, but it shuts the session down on client disconnect: the heartbeat stops and CPU goes flat within 1 s. Resume does not reattach, though a new session works. | verified-experiment + verified-source | 3 (2 SIGKILL, 1 SIGTERM) |

## 3. P1 - daemon restart in the middle of a workflow cell

**Driver.** `X/bin/dr.py BIN LABEL [RUNTIME_JS] [K=2] [GRACE=60] [RESUME=yes]`. It has three phases:
- **A.** Start a scratch managed daemon (`app-server --listen unix:// --managed-daemon`), connect over WebSocket-over-UDS and run the probe prompt. Once K results are journaled, emulate the updater: send SIGTERM, then SIGKILL after GRACE seconds. This is the `stop_with_grace` behaviour [verified-source `app-server-daemon/src/lib.rs:515,609`; default 60 s and max 300 s in `app-server-daemon/src/settings.rs:15-16`].
- **B.** Restart the daemon on the same home. Call `thread/loaded/list` and `thread/read`, then `thread/resume`, and wait for the root `turn/completed` of the automatic recovery turn.
- **C.** Start a new turn that re-runs the same cell with `runId: <first run>`.

### 3.1 Drain and kill

**60 s grace** (dr1, dr2, dr3, dr4, dr5).
- SIGTERM never completed: the root turn was blocked on the cell, and the cell was waiting on two children with about 60 s left.
- Each run ended `SIGKILL daemon 1 (grace expired)` / `daemon 1 exited rc -9 after 60.0s` (5/5, `X/runs/dr*/events.log`).
- The journal at kill time was `{"started": 4, "result": 2, "launched": 1}` in all 5.

**300 s grace** (dr6, dr7, vanilla, RESUME=no).
- SIGTERM at 56.1 s and 58.5 s. The daemon exited `rc 0 after 84.0s` and `rc 0 after 83.5s`, and the journal went from `result: 2` to `result: 4`.
- In `X/runs/dr7/rpcA.jsonl` the in-flight children's `turn/completed` arrive at 137.2 s and 137.5 s. The root cell then returns, the root's final `agentMessage` ("The workflow succeeded in 131.7 seconds with all four agents completing...") and root `turn/completed` arrive at 141.4 s, and the socket closes at 141.4 s.
- Token use equals an uninterrupted run: root 25,098 and 25,099; children 211,161 and 211,615.
- After the restart, `thread/read` reported `idle` (the killed runs reported `active`). No recovery turn started within 300 s (`X/runs/dr6/rpcB.jsonl` has 9 messages and no `turn/started`).

The source agrees on both counts [verified-source]:
- `app-server/src/lib.rs:279-283` on signal calls `turn_admission.begin_drain()` and logs "entering graceful restart drain (connections={}, runningAssistantTurns={}, new client turns rejected)".
- `app-server/src/request_processors/daemon_continuation.rs:40-61` skips recovery when the saved turn has a TurnComplete or TurnAborted after its TurnStarted ("the old process may have completed or replaced its turn during the shutdown grace period").
- The snapshot still carries the `codex-interrupted-v1` marker written at SIGTERM (`X/runs/dr6/loaded-threads.json`).

The grace is a daemon setting, not a config.toml key: `shutdown_grace_seconds` in the daemon state dir's `settings.json`, validated to 0-300 [verified-source `app-server-daemon/src/lib.rs:67,372`, `settings.rs:40-43`]. I did not test changing it on a real updater path.

### 3.2 Fate of each piece after SIGKILL

| Piece | Fate | Evidence |
|---|---|---|
| Root thread | In `loaded-threads.json` together with `codex-interrupted-v1:{"interrupted":{<root>:{"turn_id":...}}}`. Reloaded on restart (`thread/loaded/list` returned only the root id, 5/5). `thread/read` status `active`. | [verified-experiment] `X/runs/dr*/loaded-threads.json`, events.log |
| Completed children (w0, w1) | Results already journaled and result files on disk. Not reloaded. | journal `result: 2` |
| In-flight children (w2, w3) | Processes gone. Their rollouts end mid-turn with complete 0 and aborted 0. Not reloaded: `list_agents` in the recovery turn showed only `/root`. | [verified-experiment] `X/bin/an.py`; `ps` TOKEN-process counts in the simultaneous dr1-dr3 batch went 24 → 0 within 2.6 s of the three kills (`X/runs/dr3/events.log` 118.6 s). The count is shared across concurrent runs, so dr4 and dr5 counts are not usable. [verified-source] `utils/pty/src/process_group.rs:30` (PR_SET_PDEATHSIG SIGTERM), `linux-sandbox/src/bwrap.rs:271,341` (`--die-with-parent`) |
| Root rollout | TurnAborted(Interrupted) is appended, then a new turn with `turn_trigger: "daemon_recovery"` and the fixed prompt "The server restarted and interrupted the previous turn. Continue the unfinished work from the saved conversation. Check the current state before repeating actions that may already have completed." | [verified-source] `daemon_continuation.rs:90`; [verified-experiment] root turns `[(None), ('daemon_recovery'), (None)]` (an.py, dr5) |
| Journal | Unchanged by the kill: `started` 4 and `result` 2, with no `failed` lines. | [verified-experiment] 5/5 |

### 3.3 Recovery turn and explicit resume

| Run | Runtime actually used | Recovery turn | Turn C (resume with runId) | Root tokens | Child tokens |
|---|---|---|---|---|---|
| dr1 | vanilla | inspected only (41 s), no rerun | live 2, cached 2; 139.6 s | 273,188 | 257,512 |
| dr2 | vanilla | inspected only (32 s) | live 2, cached 2; 138.6 s | 138,818 | 269,413 |
| dr3 | adopt | **re-ran the cell with runId**: adopted 2 via `followup-absent` | cached 4; 9.1 s | 142,555 | 310,901 |
| dr4 | vanilla (adopt intended; the model rewrote it, see 4.4) | **re-ran with runId**: 2 re-spawns | cached 4; 11.7 s | 130,682 | 245,748 |
| dr5 | adopt (adopt mode text) | inspected only (25 s) | adopted 2 via `followup-absent`, cached 2; 148.3 s | 228,121 | 311,579 |
| dr6 and dr7 (300 s grace) | vanilla | none (drained) | not run | 25,098 and 25,099 | 211,161 and 211,615 |

Findings:
- **Completed children were always reused** (`cached ≥ 2`, 5/5). The journal key scheme survives a daemon restart unchanged [verified-experiment].
- **Vanilla lane cost** (dr1, dr2, dr4). Each in-flight child lost about 23.2k tokens of dead work: 23,235/23,195, 23,200/23,237 and 23,235/23,200. Each re-spawn cost about 58.6k, so a vanilla in-flight lane costs about 81.8k.
- **Adopt lane cost** (dr3, dr5). Lane totals were 108,799, 108,543, 108,667 and 109,015 tokens. The reloaded child's `write_stdin` to its old exec session failed with `Unknown process id` (4/4 adopted children; found in the child rollouts, for example `X/homes/dr5/sessions/2026/11/13/rollout-...-1ff4-...jsonl`), so it re-ran `sleep 120`. The followup turn inherits `turn_trigger: daemon_recovery` with `initiating_agent_path /root` in its attribution.
- **Restart overhead on the root is large and variable.** Root tokens were 130-273k, against 25k uninterrupted, from the recovery turn and the extra resume turn [verified-experiment, n=5].
- **The recovery turn's behaviour is model-variant.** 2/5 re-ran with runId, unprompted by anything except the fixed recovery text and the visible conversation [verified-experiment].

## 4. P2 - Esc then re-entry, and orphan adoption

**Driver.** `X/bin/esc.py BIN LABEL RUNTIME_JS DELAY_S [K=2]`, on a scratch managed daemon. It runs the probe until 2 results are journaled, sends `turn/interrupt` (Esc), waits DELAY_S, then starts a re-entry turn R that re-runs the same cell with `runId`.
- DELAY 3 s means the 120 s children are still running at re-entry.
- DELAY 100 s means they have finished.

### 4.1 What Esc does (n=9: e1-e9)

- `turn/interrupt` returns `{}` and the root turn completes with status "interrupted" in 0.0 s (9/9).
- The children keep running: the TOKEN-process count was 6 both before and after Esc in every run [verified-experiment]. The children finish and write their result files.
- The cell itself dies at Esc. In the late re-entries the journal still had no `result` for w2 and w3 even though their result files existed; the adopt runtime then took the `file` path, which is only reachable when the journal lacks a result. A surviving cell would have journaled the results.
- No unsolicited root turn followed the children's completion.

### 4.2 Measured outcomes

| Run | Runtime actually used | Delay | Duplicate spawns | Duplicate tokens | Adopted via | Turn R |
|---|---|---|---|---|---|---|
| e1 | vanilla | 3 s | 2 | 117,477 | - | 140.9 s |
| e3 | vanilla | 3 s | 2 | 117,429 | - | 138.2 s |
| e4 | vanilla (adopt intended, rewritten) | 3 s | 2 | 117,518 | - | 141.8 s |
| e6 | vanilla (adopt intended, rewritten) | 100 s | 2 | 117,382 | - | 141.5 s |
| e9 | vanilla | 100 s | 2 | 117,509 | - | 144.9 s |
| e2 | adopt | 3 s | 0 | 0 | running ×2 | 80.0 s |
| e7 | adopt (adopt mode text) | 3 s | 0 | 0 | running ×2 | 81.5 s |
| e5 | adopt | 100 s | 0 | 0 | file ×2 | 9.1 s |
| e8 | adopt (adopt mode text) | 100 s | 0 | 0 | file ×2 | 9.7 s |

- Child totals: vanilla 316,693-329,037 against adopt 211,112-259,256. The two adopt runs at about 259k carry one 40 s child that used 94.8k on its own; that is unrelated to adoption.
- Root tokens were about 40-43k in every run.
- Source: `X/bin/an.py e1 ... e9`.

### 4.3 Reconciliation logic (prototype)

`runtime-adopt.js` changes one thing in `agent()`. A key with a `started` entry but no `result` (and no `failed`) goes to `adoptLive` instead of a fresh spawn. `adoptState` (`X/proto/runtime-adopt.js:331-345`) tries, in order:
1. **`file`**: the child's result file exists and is non-empty, so the result is used directly. This is the cheapest path and needs no Codex call.
2. **`running`**: `list_agents` shows the old path non-terminal, so wait for it.
3. **`completed`**: `list_agents` shows it completed, so use that final message.
4. **`followup-<state>`** for `absent` (evicted, or from a previous daemon generation), interrupted or errored. It sends `followup_task(path, CONTINUE)`, where CONTINUE reads: "Your previous turn may have been cut off (the user pressed Esc or the server restarted). If you already completed your task, repeat your previous final message verbatim... Otherwise finish the original task now (check what is already done before redoing anything)...". This relies on G3: followup reloads an unloaded child.
5. If the followup throws, it falls back to a normal spawn (`adoptFallback`).

Each adoption journals `{"type":"adopted", key, agentId, name, via}` before the normal result handling (schema repair, and so on) continues on the adopted path.

**Offline test** (`X/unit/adopt.mjs`, fake Codex tools):
- Run 1 is "Esc'd" after 5 children are journaled as started: every tool call of run 1 hangs from then on, as with a dead cell.
- The fake children evolve into these states: A completed and listed, B still running, C completed then evicted, D interrupted, E with its result file written but its turn unfinished.
- Run 2 resumes the same runId.

Results [verified-experiment, 3/3 runs]:
- **adopt runtime:** `adoptVia {"completed":1,"file":1,"followup-absent":1,"followup-interrupted":1,"running":1}`, 1 spawn (only the never-started `N-after`), 2 followups, result `["R(A-completed)","R(B-running)","R(C-evicted)","R(D-interrupted)","FILE(E)","R(N-after)"]`, `PASS 5 FAIL 0`.
- **vanilla control:** 6 spawns, `PASS 2 FAIL 0`.

### 4.4 The root rewrites a cell that conflicts with the mode text

The re-entry prompts said "run this exec cell exactly as written" and the cell loaded `runtime-adopt.js`. The mode text (`X/mode/mode_x.md:10,16`) shows `runtime.js` and says "keep it exactly as written". In e4, e6 and dr4 the root executed the cell with `runtime.js` instead: their journals show `launched ... 'cxu-rt/0.3'` and the re-entry respawned. That is 3 of 6 adopt-intended runs under the vanilla mode text (e2, e4, e5, e6, dr3, dr4).

For e7, e8 and dr5 I used `X/mode/mode_x_adopt.md`, which is identical except that it names `runtime-adopt.js` (`CXU_MODE_FILE=...`). All 3 kept the adopt runtime [verified-experiment].

## 5. P3 - 0.168.0 re-checks

All P3 runs use `X/bin/p3as.py BIN HOME RUN JSFILE`, a stdio app-server driver that writes `X/runs/RUN/summary.json`, unless noted otherwise.

**G9 lever B** (`homes/p3B`). A PreToolUse hook `X/p3/deny_child_spawn.py` denies `*spawn_agent` when `agent_id` is set, and the children are asked to spawn a grandchild.
- g9B1 and g9B2: 0 grandchildren; both children answered `spawn=NOSPAWN` quoting the G9-HOOK message.
- `X/p3/hooklog-B.jsonl` shows 4 child denials (agent_id set) and the root's spawns allowed (agent_id null). The hook payload `tool_name` for the nested spawn is `collaborationspawn_agent`, the same as report 09.
- Positive control g9base1 (no lever): grandchildren `/root/p1/g` and `/root/p2/g` answered "gc ok".
- [verified-experiment, n=2 + 1]

**G9 lever C** (`homes/p3C`, `subagent_developer_instructions` plus usage hint). g9C1 and g9C2: 0 grandchildren, "NOSPAWN: policy" [verified-experiment, n=2]. It remains a prompt lever and is not deterministic (report 09).

**G3** (`homes/p3g3`, `max_concurrent_threads_per_session=2`, `X/p3/js/g3.js`).
- The test spawns a, which holds a secret token and runs `printf hello-g3 | wc -c`. Spawning b evicts a from `list_agents`.
- A followup to `/root/a` reloads it (b is evicted in turn), and a answers `{"token":"KIWI-SI53N","n":8}` and `{"token":"KIWI-XY9ZJ","n":8}`: its prior context is intact.
- Spawning c afterwards works [verified-experiment, n=2].

**G10 escalation** (`homes/p3g10`, approval routed to guardian auto-review). Four children each try a write outside the workspace.
- g10a1: 4 reviews, all approved, 2638-2843 ms each. g10a2: 4 reviews, all approved, 2629-6446 ms each.
- All files landed in `/var/tmp/cxu-x-durability-g10`, and children reported `outside=ok`.
- Some rationales read "Auto-review returned a low-risk allow decision" with authorization `unknown` [verified-experiment, n=2].

**G10 circuit breaker** (`homes/p3g10dn`, auto-review policy that denies the marker `CXU-DENY-MARKER`).
- g10d1 and g10d2: 12 reviews each, all denied.
- Every child received "Automatic approval review rejected too many approval requests for this turn (3 consecutive, 3 in the last 50 reviews); interrupting the turn." All 4 children ended `interrupted`, while the root's own exec afterwards returned `root-still-alive`.
- **The scope is the child's turn, not the workflow** [verified-experiment, n=2].

**Steer under the yield default** (`X/bin/p3steer.py BIN LABEL on|off`, `homes/p3st`). The cell is pragma-less: a 90 s `setTimeout`, then `echo steer-cell-done`. The default yield is 1,800,000 ms (confirmed from the trace, `exec_default_ms`), and `turn/steer` is sent at +30 s asking for BANANA.

| Run | instant_interrupt | Cell initial response | Cell ended | Root `wait` calls | BANANA |
|---|---|---|---|---|---|
| st_on1 | on (default) | yielded 30.5 s | completed 93.6 s | 6 | yes |
| st_on2 | on | yielded 30.3 s | completed 93.4 s | 2 | yes |
| st_off1 | off | completed 93.5 s | 93.5 s | 0 | yes |
| st_off2 | off | completed 93.3 s | 93.3 s | 0 (root requests at 0.2 s and 93.3 s only) | yes |

[verified-experiment, n=2 per arm] With instant interrupt on, the steer preempts the blocked cell. The cell is not cancelled: the root regains control and must re-block with `wait` itself.

**Feature-route pickup without restart** (`X/bin/p3feat.py`). The script builds a home without `[features.code_mode]`, runs thread A, appends `[features.code_mode] enabled=true, default_exec_yield_time_ms=1800000` to the scratch config.toml, then runs thread B on the same stdio app-server process. In both feat1 and feat2:
- thread A's first request had 11 tools and no `exec`;
- thread B's had 13, with `exec` and `wait`, and the yield default of 1,800,000;
- B also got one "Code Mode is enabled in configuration, but model ... does not advertise Code Mode support" warning.

[verified-experiment, n=2] The `--dangerously-bypass-hook-trust` warning appears per thread and also appeared on 0.168.0 in report 14 (critic2), so it is not new.

**Help and feature diff** (`X/diff/`). `help_*`, `apphelp_*` and `exechelp_*` are identical between 0.167.1 and 0.168.0 (`cmp`). `features list` diff:

```
> agent_message_board_mcp                  under development  false
> async_compaction_root_only               under development  false
> cli_resume_account_check                 under development  false
> command_sessions_world_state             under development  false
> guardian_denial_reconsideration          under development  false
> guardian_include_additional_context      stable             true
> hosted_search_policy                     under development  false
> image_generation_animation               under development  false
< incremental_tools_legacy                 under development  false
< multi_agent                              stable             true
> multi_agent                              deprecated         true
< retain_client_tool_outputs               under development  false
> retain_client_tool_outputs               stable             true
> tui_workspace                            under development  false
< unified_image_budget                     under development  false
> unified_image_budget                     stable             true
```

These are unchanged on 0.168.0:
- `code_mode`: under development, true in the scratch home;
- `code_mode_host`: stable, true;
- `code_mode_host_grpc`: under development, false;
- `instant_interrupt`: under development, true;
- `multi_agent_v2`: stable, false by default.

[verified-experiment] Implications of `guardian_include_additional_context` and `guardian_denial_reconsideration` for G10 were not tested.

## 6. P4 - `--code-mode-host <URL>`

**What it is** [verified-source]:
- `app-server/src/code_mode_host.rs:22-34` defines `CodeModeHostTransport::{Local, Grpc(Url)}`, which the `--code-mode-host` flag selects.
- `app-server/src/lib.rs:614-628`: `Grpc(url)` requires `Feature::CodeModeHost` ("remote code-mode host requires the code_mode_host feature") and installs a `GrpcCodeModeSessionProvider` built with the config's `http_client_factory`.
- The protocol is gRPC service `codex.code_mode.v1.CodeModeHost` (`code-mode-protocol/src/grpc/codex.code_mode.v1.proto`), in which a client opens an `OpenSession` stream.
- `code_mode_host_grpc` is a different switch. It only selects the process-owned gRPC provider for the local host (`core/src/thread_manager.rs:801`).
- The host binary `codex-code-mode-host` ships next to `codex` in the 0.168.0 release dir. It accepts `--listen grpc://127.0.0.1:<port>`.

**Host session lifetime** [verified-source]. `code-mode-host/src/grpc/session.rs:143-153` creates each session with a fresh UUID. A task waits on `events.closed()` (the client's stream going away) and then calls `close_lease` and `session.shutdown()`. Nothing re-attaches a session to a new client. On the client side, a reconnect opens a new generation with new cell ids (`code-mode/src/grpc_session/generation.rs:49-83`).

**Probe** (`X/bin/p4.py LABEL [SIGKILL|SIGTERM] [hb|cpu]`, home `homes/p4`). Steps:
1. Start `codex-code-mode-host --listen grpc://127.0.0.1:<free port>`.
2. Start a stdio app-server with `-c features.code_mode_host=true app-server --code-mode-host http://127.0.0.1:PORT` and run one cell.
3. At +25 s, kill app-server 1. Sample the host's `/proc` threads, RSS and utime+stime at +1, +5 and +15 s.
4. Start app-server 2 and call `thread/resume` on the old thread; wait 20 s; then run a new cell.

| Run | Cell | Kill | Evidence the cell ran in the host | After kill | Resume / new session |
|---|---|---|---|---|---|
| p4a | heartbeat | - | failed: `gRPC code-mode session opening failed ... GoAway FRAME_SIZE_ERROR` (the reqwest client sent the gRPC request to `http_proxy=http://localhost:8180`) | - | - |
| p4b | heartbeat file every 2 s | SIGKILL | host threads 1→7 during the cell; app-server 1 had no child processes | host alive, threads 6, heartbeat stopped at 11 lines | no continuation, no new heartbeats; new cell `p4-second-session-ok` |
| p4c | 70 × 1 s CPU burn | SIGKILL | host cpu_ticks 242→1238→2127 | 2129 at +1 s, then flat at +5 and +15 s | new cell ok |
| p4d | same | SIGTERM (rc 0) | ticks rising | 2143→2145, then flat | new cell ok |

p4b-p4d ran with `NO_PROXY=127.0.0.1,localhost` [verified-experiment, n=3]. Conclusion: a separately run host gives process isolation but no durability. The cell's lifetime is tied to the app-server's gRPC stream.

## 7. Decisions made in this run (no user available)

1. **Grace values.** I emulated the updater with SIGTERM and then SIGKILL after 60 s, the shipped default. Two further runs used 300 s, the maximum, to test whether the drain completes. Rationale: 60 s is what users get. 300 s bounds what a settings change could buy.
2. **Interrupt point K=2.** Two lanes done and two in flight with about 60 s left. Rationale: this separates "reuse completed" from "fate of in-flight" in one run.
3. **Counting e4, e6 and dr4 as vanilla runs.** The root had swapped the runtime, so the journals are vanilla. The deviation itself is reported as a finding (4.4). I added e7, e8 and dr5 with matching adopt mode text to reach n=2 per adopt path.
4. **The adopt-mode text is a test device, not a design.** In the design, adoption must be in the one canonical runtime.
5. **An offline test for the paths not hit live.** The `completed` and `followup-interrupted` paths never occurred live. When the root is SIGKILLed, children are absent, not "completed". I tested these paths with fake tools instead of contriving live states.
6. **Setting `NO_PROXY` for P4.** This shell sets `http_proxy`, and the gRPC client honours it. I bypassed it only for loopback.
7. **P4 probe scope.** A loopback-only host on a free port. Only my own app-servers were killed, and the host was killed at the end (`host exited -15`). No external connection was made.
8. **Stopping dr6 and dr7 early.** After the drain result and an idle thread with no recovery turn for more than 300 s, I SIGTERMed their scratch daemons instead of letting the 900 s wait run out.

**For the user to confirm:**
- **(a)** Whether to use followup adoption or a re-spawn after a restart. Adoption keeps identity and context but cost about 33% more per lane in this probe (3.3).
- **(b)** Whether codex-ultra should recommend raising `shutdown_grace_seconds` (daemon `settings.json`, at most 300 s). That is a change to the user's daemon settings, which I did not touch.
- **(c)** Whether `multi_agent` v1's deprecation changes the plan to keep `multi_agent_v2` as the route.

## 8. Not done

- **TUI Esc not re-tested on 0.168.0.** All P2 runs use `turn/interrupt` over app-server. Report 09 covered the TUI on 0.167.x.
- **The `completed` and `followup-interrupted` adopt paths were not hit live.** They were covered only by the offline test.
- **No re-run of P1 or P2 on 0.167.1.** All live P1 and P2 runs are 0.168.0 only, and so is P4.
- **Drain during spawns not tested.** It is unknown whether a cell can spawn new children during the drain ("new client turns rejected" refers to client `turn/start`). The probe spawned all children before SIGTERM.
- **No updater path tested.** No real `codex app-server daemon` update flow and no non-default `shutdown_grace_seconds`.
- **Recovery-turn behaviour has n=5 for one prompt and one model.** The 2/5 rate is not a stable estimate.
- **Restart adoption cost measured on a pure-sleep task only.** On real tasks with partial edits, the trade-off between followup and re-spawn (context kept against tokens) was not measured.
- **Root token totals not attributed per turn.** For the restart runs I did not split the tokens between the recovery turn and turn C.
- **Guardian features new in 0.168.0 not explored.** `guardian_include_additional_context` (stable and on) and `guardian_denial_reconsideration` were not tested against G10.
- **The P4 `cpu` and `hb` probes used one host per run.** Host restart and multi-client sharing were not tested.

## 9. Experiments (commands, outputs, paths)

All commands ran from `X=/tmp/cxu-scratch-x-durability` with `B168=~/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex`. Per-run artefacts are in `X/runs/<label>/`: `events.log`, `rpc*.jsonl`, `daemon*.out`, `loaded-threads.json`, `meta.json` and `summary.json`. Workdirs are in `X/w/<label>/.cxu/runs/<runId>/` (journal, result.json, out/) and homes in `X/homes/<label>/`.

**P1**

```
python3 -I bin/dr.py $B168 dr1 $X/proto/runtime.js 2 60 yes        # dr2 the same
python3 -I bin/dr.py $B168 dr3 $X/proto/runtime-adopt.js 2 60 yes  # dr4 the same (root rewrote it to runtime.js)
CXU_MODE_FILE=$X/mode/mode_x_adopt.md python3 -I bin/dr.py $B168 dr5 $X/proto/runtime-adopt.js 2 60 yes
python3 -I bin/dr.py $B168 dr6 $X/proto/runtime.js 2 300 no        # dr7 the same
python3 -I bin/an.py dr1 dr2 dr3 dr4 dr5 dr6 dr7
```

Key output lines:

```
dr5  59.4 SIGTERM daemon 1 / 119.4 daemon 1 exited rc -9 after 60.0s killed True {"started": 4, "result": 2, ...}
dr5 124.7 loaded/list {"result": {"data": ["01a1d371-06f1-71e2-bee8-47509b2ebea1"]}}   # root only
dr5 310.6 resumed result ... "cached":2,"adopted":2,"adoptVia":{"followup-absent":2}
dr6  56.1 SIGTERM daemon 1 / 140.2 daemon 1 exited rc 0 after 84.0s killed False {"started": 4, "result": 4, ...}
dr6 148.4 thread/read status {"type": "idle"}   # then no turn/started
```

**P2**

```
python3 -I bin/esc.py $B168 e1 $X/proto/runtime.js 3          # e3 the same; e9 with delay 100
python3 -I bin/esc.py $B168 e2 $X/proto/runtime-adopt.js 3    # e4 the same (rewritten)
python3 -I bin/esc.py $B168 e5 $X/proto/runtime-adopt.js 100  # e6 the same (rewritten)
CXU_MODE_FILE=$X/mode/mode_x_adopt.md python3 -I bin/esc.py $B168 e7 $X/proto/runtime-adopt.js 3   # e8 with 100
RTJS=$X/proto/runtime-adopt.js node unit/adopt.mjs ; RTJS=$X/proto/runtime.js node unit/adopt.mjs
RTJS=$X/proto/runtime-adopt.js node unit/unit-x.mjs ; RTJS=$X/proto/runtime.js node unit/unit-x.mjs   # PASS 20 FAIL 0 each
```

Key output lines:

```
e9   58.5 turn A completed after esc "interrupted" 0.0s ; ps after_esc TOKEN-procs 6
e9  303.9 turn R completed True in 144.9s {"started": 6, "result": 4, "launched": 2}
e8  journal {'launched': 2, 'started': 4, 'result': 4, 'adopted': 2} adopted via ['file', 'file']
```

**P3**

```
python3 -I bin/p3as.py $B168 p3B g9B1 p3/js/g9.js ; ... p3C g9C1 ; p3base g9base1
python3 -I bin/p3as.py $B168 p3g3 g3a1 p3/js/g3.js ; ... p3g10 g10a1 p3/js/g10.js ; p3g10dn g10d1 p3/js/g10dnc.js
python3 -I bin/p3steer.py $B168 st_on1 on ; ... st_off1 off ; st_off2 off
python3 -I bin/p3feat.py $B168 feat1 ; ... feat2
<bin> --help / app-server --help / exec --help / features list  > diff/{help,apphelp,exechelp,features}_{167,168}.txt
```

**P4**

```
python3 -I bin/p4.py p4b SIGKILL hb ; python3 -I bin/p4.py p4c SIGKILL cpu ; python3 -I bin/p4.py p4d SIGTERM cpu
```

Key output lines:

```
p4c  host after kill +1s cpu_ticks 2129 ; +5s 2129 ; +15s 2129
p4d  67.7 as2 final messages [..., 'It printed `p4-second-session-ok`.'] ; host exited -15
```

## 10. Implications for codex-ultra design

1. **Put orphan adoption in the one canonical runtime, and name it in the mode text.**
   - The root rewrites cells that load anything other than the runtime the mode text names (3/6).
   - So adoption cannot be an opt-in variant. `runtime.js` itself should carry the adopt logic, versioned so that journals record which semantics produced them.
2. **Reconcile in the order file → running → completed → followup → spawn.**
   - With result files on, most Esc re-entries need no Codex call at all (`file`, 9-10 s re-entry).
   - Re-entry while children are still running costs only the wait (`running`, about 80 s against about 140 s vanilla). Each avoided duplicate saves about 58.7k tokens.
3. **Durable checkpoints must be on disk before the final message.**
   - A child's result file is what survives both Esc (the cell dies) and SIGKILL (in-flight children die).
   - Keep `resultFiles` the default. Consider journaling "file written" from the child side, so that a lost final message never forces a redo.
4. **A daemon restart is survivable only within the drain grace.**
   - A cell that would finish within the updater's grace (60 s default, 300 s max) is completed by the drain with no loss.
   - Anything longer loses all in-flight children's work: about 23k tokens each in this probe, proportionally more on real tasks.
   - Design for re-execution, not survival. Every agent() must be safely re-runnable (idempotent prompts, a check-before-redo instruction, worktree hygiene).
5. **Do not rely on the automatic daemon_recovery turn.**
   - It re-ran the workflow only 2/5 times. The mode text should tell the root that after "The server restarted..." it must re-run the last workflow cell with its `runId`.
   - The runId should be easy to recover: `main()` already prints it, and it could also be written to a well-known `.cxu/last-run` file [inferred].
6. **After a restart, choose between followup adoption and re-spawn deliberately (user to confirm).**
   - `followup-absent` keeps identity and the child's memory of partial progress, but costs more (about 108.7k against about 81.8k per lane here). The old exec session is gone, so long-running commands restart regardless.
   - Recommended default: adopt via followup, because on real coding tasks the child's knowledge of its own half-done edits matters more than the token delta [inferred].
7. **Treat `interrupted` children as repairable, not fatal.**
   - The guardian circuit breaker interrupts the individual child turn after 3 consecutive denials and never the root. The runtime will see `interrupted` for that child.
   - It should fail the agent() call with a clear "approval circuit breaker" reason, or offer one repair followup. It should not retry blindly, because a retry would hit the same denials.
8. **Steer preempts a blocked cell; the root must re-block.**
   - With `instant_interrupt` (on by default), a user steer returns control mid-cell while the workflow keeps running. The mode text must tell the root to answer the steer and then `wait` on the cell, not start a second cell.
   - With `instant_interrupt` off, steers queue behind a cell of up to 30 minutes, which is a usability cost.
9. **`--code-mode-host` is not a durability mechanism.**
   - Remote hosting moves the V8 work out of the app-server but ties the session to the client stream. If it is ever used for isolation, the launcher must set `NO_PROXY` for the host address, because the gRPC client honours `http_proxy`.
10. **0.168.0 changes nothing load-bearing for the design.**
    - The levers, G3, G10, the yield default and the config pickup all behave as before.
    - `multi_agent` v1 is now deprecated, which confirms `multi_agent_v2` as the only route to target.
    - Hot config pickup means the mode toggle needs no daemon restart; it only needs a new thread.
