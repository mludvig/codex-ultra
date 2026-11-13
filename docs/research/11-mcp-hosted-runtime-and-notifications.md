# 11 - MCP-hosted workflow runtime, long calls and completion notifications (G4, G6)

Subject: OpenAI Codex CLI 0.167.1 (TUI/CLI on PATH) and 0.167.2 (the managed daemon build at `~/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex`, run only against scratch homes). Provider: Amazon Bedrock. Models used: `global.openai.gpt-6.1-sol` and `global.openai.gpt-6-luna`.
Research date: 2026-11-13. Round 2.

Owned gaps:
- **G4.** Long MCP orchestrator calls end to end: a call of 10 minutes or more, TUI responsiveness, Esc propagation, and the async alternative.
- **G6.** Parity with the managed 0.167.2 daemon.
- **The CC analog** of "background task + `<task-notification>`".

Evidence tags:
- **[verified-experiment]**: reproduced live in a scratch environment. The command and output are quoted, and n is given.
- **[verified-source]**: read in `/tmp/cxu-src/codex` at tag `rust-v0.167.1`. Paths are relative to `codex-rs/`.
- **[inferred]**: my reading of the evidence, not confirmed.

## Environment

Scratch root: `/tmp/cxu-scratch-mcp-driver/`. Nothing in `~/.codex` was edited. The user's daemon (pids 1824 and 46572) was only inspected with `ps`; it was never connected to.

**Scratch homes** are built by `scripts/mkhome.py`. It copies `~/.codex/config.toml`, deletes every `[mcp_servers*]` and `[hooks*]` table, sets `[features] memories=false`, marks `repo/` trusted, and does not copy `hooks.json`. The homes are:
- `homes/worker`: CODEX_HOME for every worker agent.
- `homes/tui1` and `homes/tui3`: 0.167.1 scratch daemons. tui3 was later restarted as 0.167.2 with `--managed-daemon` for E13.
- `homes/tui2`: a 0.167.2 scratch daemon.
- `homes/tui4`: a `--no-daemon` TUI.
- `homes/hook`: worker config plus my own `hooks.json`.

**Scratch daemons.** Each TUI home got its own daemon, run in tmux as `CODEX_HOME=homes/tuiN codex app-server --listen unix://`. A TUI started with that CODEX_HOME then attaches to it as "existing_daemon".

**Prototype registration** in each TUI home (`homes/mcp-tuiN.toml`, appended by mkhome):
```toml
[mcp_servers.cxu]
command = "python3"
args = ["-I", "/tmp/cxu-scratch-mcp-driver/proto/cxu_orch.py"]
tool_timeout_sec = 3600
default_tools_approval_mode = "approve"
env = { CXU_WORKER_HOME = "/tmp/cxu-scratch-mcp-driver/homes/worker", CXU_TUI_HOME = "/tmp/cxu-scratch-mcp-driver/homes/tui1", CXU_LOG = "/tmp/cxu-scratch-mcp-driver/logs/orch-tui1.log" }
```

**Other setup:**
- Scratch git repo: `repo/` (commit 3175f2b, `inventory.py` with a seeded negative-stock bug, plus a test and a README).
- tmux sessions were named `cxu-mcp-driver-*`, created with `-x 220 -y 60`, and all were killed at the end.
- **Cleanup check:** after cleanup, no process with a `cxu-scratch-mcp-driver` environment remained. Note that `tmux kill-session` does not stop `timeout … app-server`, which has its own process group, so the daemons were stopped with an explicit `kill -TERM <app-server pid>`.

---

## 1. TL;DR

### G4, blocking: a 10+ minute MCP call works in the daemon-attached TUI [verified-experiment, n=2]

| Daemon | Run | Tool call | Turn display | Agents | Input tokens |
|---|---|---|---|---|---|
| 0.167.1 | `blk-a2d6ff74` | 599.2 s | "Worked for 10m 6s" | 7/7 | 486,976 |
| 0.167.2 | `blk-d10a894f` | `duration_ms: 661865` | "Worked for 11m 7s" | 7/7 | 544,663 |

Both runs used `tool_timeout_sec = 3600`. The default timeout is 300 s and has no ceiling (`codex-mcp/src/rmcp_client.rs:123`, `connection_manager.rs:529`) [verified-source].

Adversarial re-test with a different server and workflow (3 parallel shell-sleep workers, then plan, then 2 critics) [verified-experiment, n=2 more]:
- `blk-74e778`: TUI and daemon 0.167.1. The call took 623.6 s, the TUI showed "Worked for 10m 29s", 6/6 agents and 447,491 input tokens.
- `blk-41d09d`: TUI 0.167.1 with a 0.167.2 daemon. The call took 666.0 s, the TUI showed "Worked for 11m 11s", 6/6 agents and 477,532 input tokens.

The 300 s default was also checked live with no `tool_timeout_sec`, on `codex exec` 0.167.1 [verified-experiment, n=1]. The call failed with `timed out awaiting tools/call after 300s`. The server got `notifications/cancelled` at +300.0 s and SIGTERM 2.4 s later. A home with `tool_timeout_sec = 60` timed out at 60 s.

What the user sees during the call:
- The TUI stays responsive. It shows `Calling cxu.workflow_run … Working (8m 55s • esc to interrupt)`.
- Text typed mid-call is held under "Messages to be submitted after next tool call (press esc to interrupt and send immediately)". It is applied after the call returns. The re-test reproduced this: a marker word typed mid-call (OKAPI) was honoured.
- No progress is shown. The stdio MCP client only logs `notifications/progress` at info level (`rmcp-client/src/logging_client_handler.rs:63-71`), and nothing in core or app-server emits `item/mcpToolCall/progress` [verified-source].
  - Now also verified live [n=1, 0.167.1 `--no-daemon` TUI]. The server sent 6 `notifications/progress` with the call's `_meta.progressToken` during a 25 s call. The pane showed only `Calling vx.run … Working (23s …)`, and the rollout has no progress text.

### G4, Esc

**Esc sends `notifications/cancelled` to the MCP server within 5-10 ms** [verified-experiment, n=10 over both versions]:
- **Original runs (n=2):** 5 ms and 7 ms.
- **Re-test (n=6):** 0.167.1 took 5.5 / 10.2 / 5.8 ms, and a full 0.167.2 TUI plus daemon took 9.0 / 8.9 / 7.3 ms.
- **Ignore-cancel controls (n=2):** 6.2 and 10.2 ms.
- 0.167.2 log: `{"requestId": 3, "reason": "MCP request cancelled by caller"}` at t=…523.171.
- The TUI shows `Failed cxu.workflow_run └ Error: interrupted / ■ Conversation interrupted`.

**On cancel, Codex does not kill the server's children.** The cancel is only a notification, so the server must do the killing:
- The prototype kills each worker process group on cancel: `killed: [335745, 335744, 335743]`, and those pgids were gone afterwards.
- In the re-test (n=6) every worker was killed and none was alive 2.5 s after Esc.
- With cancel handling disabled (`CXU_IGNORE_CANCEL=1`), the workers ran on for about 100 s after Esc and finished (69,737 input tokens wasted). The late reply was dropped silently. They were orphans [verified-experiment, n=2].
  - The re-test, with workers in their own session, saw the same thing: they ran 42 s past Esc to completion, spending 123,274 input tokens, and the TUI showed only "interrupted".

**Codex does signal the server's process group when it shuts the server down** (thread unload, or exit of a `--no-daemon` TUI). This contradicts a blanket "Codex never kills children" reading.
- **Source** [verified-source]: Codex sends SIGTERM to the server's process group, waits up to 2 s, then SIGKILLs the group (`rmcp-client/src/stdio_server_launcher.rs:355, 640-664`, using `killpg`).
- **Live, on `/quit` of a `--no-daemon` TUI** [verified-experiment, n=1 per variant]: the server got SIGTERM 0.4-0.9 s later.
  - Workers left in the server's process group died, even with a server that ignores cancels.
  - Workers started with `setsid` survived. About 60 s later they panicked with `failed printing to stdout: Broken pipe (os error 32)`.
- **Consequence:** a runner meant to outlive the server must use its own session, as `workflow_start` does. In-call workers can rely on the group kill only at shutdown, not on Esc.

**Killing the TUI process does NOT cancel the call** [verified-experiment, n=3]:
- The daemon kept the turn running. The tool returned after 96 s and the model answered with no client attached.
- The thread unloaded 60.0 s after `task_complete`, and its MCP server got SIGTERM.
- **Re-test, `kill -HUP` on the TUI during a 90 s blocking call (n=2: daemon 0.167.1 and 0.167.2):**
  - No cancel arrived, the tool returned at 90.08 s, and the model replied with no client attached.
  - The server got SIGTERM 60.007 s and 60.009 s after `task_complete`.
- **Unload timing.** The 60 s timer runs from the later of "turn idle" and "last client gone" [verified-experiment, n=3]:
  - A TUI that quit 15 s after its turn finished saw SIGTERM 60.9 s after the disconnect.
  - Two socket-only threads were unloaded 60.1 s after their client disconnected.

### G4, async

`workflow_start`, `workflow_status` and `workflow_result` plus a detached runner (own session, journal on disk) work [verified-experiment]:
- **Survives a TUI exit.** The runner outlives TUI exit, thread unload and the MCP server's SIGTERM.
- **Survives a daemon kill.** It also outlives a daemon SIGKILL and restart (E13).

### CC `<task-notification>` analog

**Corrected by the adversarial pass. The best path for any loaded thread, idle or active, is app-server `turn/start` on the control socket with a `toolOutput`.** On an active thread it steers into the running turn and wakes `clock.sleep`. Use `codex queue` only when the thread is `notLoaded` or there is no socket [verified-experiment, both versions].

The original rule was "socket when idle, otherwise `codex queue`". Combined with "wait with `clock.sleep`" (§4 item 6), it **livelocked** in a live end-to-end run [verified-experiment, n=1, 0.167.1 TUI and daemon]:
1. `start` used `deliver=auto`, and the model called `sleep` for 120 s.
2. The runner saw `active`, chose the queue, and the sleep was not woken.
3. The model then re-slept (60 s, then 60 s), saying "the notification hasn't arrived yet". The queued item could never run, because the thread never went idle.
4. After Esc the thread was `idle` with the item still queued (paused by design, see below). It ran only after the next user turn.

The same run with `deliver=socket` woke the sleep at 19.2 s and finished in one 26 s turn.

| Delivery | Path | Start latency into an idle thread | Rendering | Wakes `clock.sleep` |
|---|---|---|---|---|
| `toolOutput` | `turn/start{toolOutput:{name:"cxu_workflow_result",…}}` over the daemon socket | 9-14 ms (n=3 on 0.167.1); 9-13 ms (n=5 on 0.167.2). Re-test: 5-8 ms (n=5, 0.167.1) and 6-12 ms (n=5, full 0.167.2) | only the assistant reply | yes (`Sleep interrupted by new input.`; n=2 original plus 6 re-test, 9-24 ms after delivery) |
| text | `turn/start` over the socket | 8-18 ms (n=3); 10-16 ms (n=5). Re-test: 5-10 ms (n=5, 0.167.1) and 6-11 ms (n=5, 0.167.2) | raw XML shown as a user bubble | yes [verified-experiment, re-test n=6, 3 per version]. The sleep returned 9-12 ms after delivery, in a single turn, so it is a steer. |
| queue | `codex queue --thread T --message M` | 31-47 ms (n=3); 32-44 ms (n=5). Re-test: 28-34 ms (n=5) and 28-45 ms (n=5) | raw XML shown as a user bubble | no: the sleep runs its full length, then the queued turn runs 5 ms after `task_complete` (n=2 original plus 6 re-test: 45.00 s "Sleep completed." each time, then a second turn) |

In all cases the model's acknowledgment finished 2.5-3.7 s after delivery (re-test: 2.44-4.04 s).

The re-test latency runs from just before the delivery call to the rollout `task_started`. The original measured from the `result.json` mtime.

Two `turn/start` details the original omitted [verified-source + verified-experiment]:
- **`retain`.** `toolOutput` also takes `retain: bool` ("Requests retention of this output in the thread's model history", `app-server-protocol/src/protocol/v2/turn.rs:157-167`).
  - It only matters for compaction, and only when the under-development feature `retain_client_tool_outputs` is on (default off; `features/src/lib.rs:2309-2313`, `core/src/compact_remote_v2.rs:533`).
  - Whether a non-retained notification survives compaction was not tested.
- **`notLoaded` threads.** `turn/start` on a `notLoaded` thread fails with `{"code": -32600, "message": "thread not found: <id>"}` [verified-experiment, n=2, one per version]. Socket delivery therefore needs the thread loaded. The fallback is `codex queue`, or `codex queue --resume` (see E10).

### Busy thread [verified-experiment, n=1 each; re-test n=4, 2 per version]

**A queue entry waits** in `thread/queue/list` while the thread is `{"type":"active"}`. It runs as the next turn.

**A socket `turn/start` on an active thread becomes a steer:** it returns the active turn id and is consumed inside the same turn. The ordering is not FIFO across the two paths (queue fired first, delivered last).

Re-test: during `sleep 20`, the queue entry was fired first and socket text 0.5 s later, n=4. Every time:
- The socket response carried the active turn id, and the text appeared in that turn at 6.9-8.9 s.
- The queue entry ran as the next turn at 26.8-33.2 s.

**Queue pause after an Esc interrupt. This is by design, not a defect** (n=2 original plus 6 re-test, both versions):
- The original saw the item stuck for 82 s on 0.167.1 and for over 60 s on 0.167.2, even though `thread/read` says `idle`.
- In the re-test, queue length stayed 1 and status `idle` for the whole 30 s watch (10 samples), with no turns started. This held for all 6 runs.
- It drains only after some other turn completes. In the re-test that was 3.0-3.1 s after a socket text turn.
- **Cause:** the queue's idle hook ignores the `Interrupted` cause (`ext/queue/src/service.rs:477`, `:551`) [verified-source].
- **This is intended upstream behaviour.** Upstream tests it: `ext/queue/tests/queue_service.rs:481` `interrupted_turns_pause_queued_messages_but_failed_turns_drain_them` [verified-source]. The user's Esc pauses queued input until the user acts again.

A socket or auto delivery right after an interrupt works immediately and unsticks the queue.

### Thread-id discovery [verified-experiment]

These are all the same id:
- the MCP `_meta.threadId`;
- `$CODEX_THREAD_ID` in the shell tool;
- the hook `session_id` in SessionStart and UserPromptSubmit.

The 0.167.2 run returned `01a1d29c-277e-7fe0-874f-b052ccc6b966` from all of them.

The re-test confirmed this [verified-experiment]:
- `_meta.threadId` equals `$CODEX_THREAD_ID` on 0.167.1 and 0.167.2 threads.
- The hook `session_id` equals the exec `thread_id` equals `$CODEX_THREAD_ID` (n=2 `codex exec` runs with my own hooks and `--dangerously-bypass-hook-trust`).
- **New:** `CODEX_THREAD_ID` is **not** set in the hook process environment. Hooks must read `session_id` from their stdin JSON.

`_meta` keys are `callId, itemId, progressToken, sessionId, threadId, windowId, x-codex-turn-metadata`; `codex_version` reported `0.167.2` under the 0.167.2 daemon.

**For sub-agents**, `_meta.threadId` is the child and `sessionId` is the root.

**`thread/loaded/list` returns bare ids.** It cannot tell which TUI owns which thread when several TUIs share a daemon. So route by `_meta.threadId`.

### Worker transports [verified-experiment, n=3 per transport, 10 parallel agents]

| Metric (median) | `codex exec --json` | threads on one stdio `codex app-server` |
|---|---|---|
| Wall time | 4.61 s | 4.32 s |
| Thread-start latency | 0.37 s | 0.10 s |
| Peak RSS | about 1.7 GB | about 0.22 GB |
| Input tokens | 85,280 | 84,580 |

Both transports enforced the output schema (10/10).

**Adversarial re-test** with my own bench (`bin/bench.py`, 10 parallel trivial schema tasks, n=3 per transport on 0.167.1 plus n=1 on 0.167.2) [verified-experiment]:

| Metric | `codex exec --json` | stdio `codex app-server` threads |
|---|---|---|
| Wall time | 4.27 / 8.85 / 4.81 s, median 4.81. The 8.85 s run had one slow worker. | 3.71 / 4.06 / 3.74 s, median 3.74 |
| Thread-start latency (median) | 0.364 s | 0.136 s |
| Peak RSS | 1688-1712 MB | 244-247 MB |
| Input tokens per agent | 8,531 | 8,531 |
| 0.167.2 (n=1) | 4.38 s, 0.439 s start, 1742 MB | 4.03 s, 0.122 s start, 258 MB |

Same shape as the original. The ratios come out at about **7x** RSS and about **2.7x** start latency, against the original's 8x and 3.7x.

### G6, parity [verified-experiment]

**Every measured behaviour above reproduced on a 0.167.2 daemon:**
- with the user's real mix (TUI 0.167.1 against daemon 0.167.2);
- with a full 0.167.2 TUI plus CLI;
- covering the blocking call over 10 minutes, the Esc cancel, all three delivery modes, sleep wake (and no wake for queue), the queue pause after interrupt, and `_meta`.
- The adversarial re-test reproduced each of these on both versions with my own server and harness. It also covered the TUI SIGHUP, the busy-thread ordering, `thread not found` on `notLoaded`, and `codex queue --resume`. See the Verification section.

**Daemon socket keying.** The socket is keyed by CODEX_HOME (`sha256(realpath)`), so scratch homes never touch the user's daemon (E1).

**Managed-daemon-only behaviour, which is new for G6:**
- **Graceful drain on restart.** The managed daemon drains running turns on SIGTERM, saves `app-server-daemon/loaded-threads.json` (including the interrupted turn), and is SIGKILLed after `shutdown_grace_seconds` (default 60, max 300) during an update restart.
- **What the restart does to the call.** A blocking MCP call is cut. Its server sees stdin EOF.
- **Automatic resume.** On restart the thread is restored, the TUI reconnects, and a `daemon_recovery` turn starts by itself: "The server restarted and interrupted the previous turn. Continue the unfinished work…".
- **The model re-ran the whole workflow.** This was n=1 and is a duplicate cost.
- **The async runner was unaffected.** Its queued notification was delivered 7 ms after the recovered turn completed.

---

## 2. Experiments

Common harness (the per-experiment commands below build on it):
- Prompts were typed into the TUI with `tmux send-keys -t <session> -l '<prompt>'` followed by `Enter`.
- Completion was detected by polling `tmux capture-pane` for "Worked for" after the prompt line.
- Server-side truth is the JSONL log `logs/orch-*.log`, written by the prototype for every request, cancel, kill and reply.

### E1. Daemon socket is keyed by CODEX_HOME (precondition for every scratch daemon)

- **Goal:** make sure a scratch home gets its own daemon and never reaches the user's.
- **Source** [verified-source]:
  - `app-server-transport/src/transport/unix_socket.rs:355-366`: `$CODEX_HOME/app-server-control/app-server-control.sock` is a symlink to `/tmp/codex-daemon-<uid>/<sha256(realpath(app-server-control) + "/app-server-control.sock")>`.
- **Experiment** [verified-experiment, n=3 homes]:
  - **Scratch homes.** Each one's readlink equals the computed hash: tui1 gives `360c32ee…` and tui2 gives `1e4fbeed33cdaf8728b79cfa5028ddaf4b9d8a4a3f0f32334edee4290243f9d5`. tui3 is distinct, at `072b24fb…`.
  - **User's home.** The computed `712bbf6b…` matched its readlink. This was compared by readlink only; no connection was made.
- **Result:** confirmed. Scratch daemons are isolated.

### E2. Where the MCP server lives and what it receives

- **Goal:** learn the host process, the environment, `_meta` and process lifetime.
- **Command:** in the TUI, `Call the cxu whoami tool with note "R2". Then run \`echo TID=$CODEX_THREAD_ID\`…`.
- **Output** (0.167.2 daemon, TUI 0.167.1):
  ```
  • Ran echo TID=$CODEX_THREAD_ID
    └ TID=01a1d29c-277e-7fe0-874f-b052ccc6b966
  • meta.threadId=01a1d29c-277e-7fe0-874f-b052ccc6b966
  ['callId', 'itemId', 'progressToken', 'sessionId', 'threadId', 'windowId', 'x-codex-turn-metadata'] 01a1d29c-277e-7fe0-874f-b052ccc6b966 0.167.2
  ```
- **Process tree** (`ps -eo pid,ppid,pgid,args`). The orchestrator's parent is the scratch daemon, and the orchestrator has its own pgid:
  ```
  303060 303059 303059 …/0.167.2…/codex app-server --listen unix://
  303320 303060 303320 python3 -I /tmp/cxu-scratch-mcp-driver/proto/cxu_orch.py   (tui2 thread)
  311370 303060 311370 python3 -I …/cxu_orch.py                                    (tui2b thread)
  331121 303060 331121 python3 -I …/cxu_orch.py                                    (tui2c thread, 0.167.2 TUI)
  ```
- **Environment:** the server's env is a whitelist plus the `env` table: `CXU_LOG, CXU_TUI_HOME, CXU_WORKER_HOME, HOME, LANG, LOGNAME, PATH, SHELL, TERM, USER`.
- **n:** 3 threads on 0.167.2 and 3 on 0.167.1, plus 1 sub-agent and 1 `/new` thread.
- **Result** [verified-experiment + verified-source]:
  - **Host.** The daemon hosts MCP servers. With `--no-daemon`, the TUI process hosts them instead (E14).
  - **One process per thread.** Every thread gets its own server process, including sub-agent children and `/new` threads. Legacy connections are private (`codex-mcp/src/connection_pool.rs:1-5`).
  - **So run state must live on disk,** not in server memory.
  - **Sub-agent `_meta`.** For a sub-agent, `_meta.threadId` is the child (`01a1d298-4e71…`), `sessionId` is the root (`01a1d295-c0b3…`), and `thread_source` is `"subagent"`.

### E3. Blocking call of 10 minutes or more in the real TUI

- **Goal:** prove a call longer than 600 s completes and measure the UX.
- **Command:** `Call the cxu workflow_run tool with workflow="review" and args={"pad_sec": 620}. When it returns, reply with its status, duration_ms and the number of agents only.`
- **Workflow:**
  - **Research.** Three research agents each `sleep` for `pad_sec` in the shell and then review `repo/`:
    - bugs: sol / low;
    - tests: luna / medium;
    - api: sol / medium.
  - **Plan.** One plan agent.
  - **Critique.** Two critics (sol and luna).
  - **Verify.** One verify agent.
  - All seven are `codex exec --json --output-schema` workers in `homes/worker`, read-only sandbox.
- **Output** (0.167.2 daemon, TUI 0.167.1, tmux `cxu-mcp-driver-tui2`):
  ```
  • Called cxu.workflow_run
    └ {"run_id": "blk-d10a894f", "status": "completed", "duration_ms": 661865, "usage": {"agents": 7, "done": 7, "error": 0, "input_tokens": 544663, "output_tok…
  • status: completed
    duration_ms: 661865
    agents: 7
    Worked for 11m 7s • 15:07
  ```
- **n=2:**
  - 0.167.1 `blk-a2d6ff74` with `pad_sec` 560: tool 599.2 s, turn 10m 6s, 486,976 / 3,643 tokens;
  - 0.167.2 run as above.
- **During the 0.167.1 run** (pane capture `logs/b1-pane.log`):
  - The status line read `Calling cxu.workflow_run … Working (8m 55s • esc to interrupt)`.
  - A message typed mid-call was listed under "Messages to be submitted after next tool call (press esc to interrupt and send immediately)".
  - That message was honoured after the call returned (the reply ended with the requested marker word ZEBRA).
- **Result:** G4 blocking works up to at least 11 minutes with `tool_timeout_sec = 3600`.
  - The UI shows only a spinner and the elapsed time. MCP progress notifications are not surfaced [verified-source, see TL;DR].
  - The input box stays usable and queues input for after the tool call.

### E4. Esc during a blocking call

- **Goal:** find out whether Esc reaches the server and what happens to workers.
- **Command:** `workflow_run` with `review` and `pad_sec` 300. After about 45 s, `tmux send-keys -t cxu-mcp-driver-tui2c Escape`.
- **Output** (0.167.2 daemon, TUI 0.167.2). Esc was sent at 15:05:23.164:
  ```
  {"t": 1794535523.171, "kind": "recv", "method": "notifications/cancelled", "params": {"requestId": 3, "reason": "MCP request cancelled by caller"}}
  {"t": 1794535523.172, "kind": "cancel_handled", "requestId": 3, "found": true, "killed": [335745, 335744, 335743]}
  {"t": 1794535523.178, "kind": "blocking_cancelled_no_reply", "id": 3, "run": "blk-0b4fb193"}
  pgid 335745: 0   pgid 335744: 0   pgid 335743: 0
  • Failed cxu.workflow_run
    └ Error: interrupted
  ■ Conversation interrupted - use /feedback if something went wrong
  ```
- **The 0.167.1 run:**
  - `notifications/cancelled {"requestId":4,…}` arrived 5 ms after Esc (14:39:49.483 to .488).
  - pgids `[243384, 243385, 243386]` were killed, and none remained.
- **Negative control** (0.167.1, n=1): with `CXU_IGNORE_CANCEL=1` in the server env:
  - The log showed `cancel_handled … killed: []`.
  - The three workers kept running about 100 s past Esc, to completion: run 126 s, 69,737 input tokens.
  - The late reply was dropped by Codex with no error.
- **Source:** `rmcp-client/src/request_cancellation.rs:85-126` (`RequestCancellation::OnDrop` sends `notifications/cancelled` when the call future is dropped) [verified-source].
- **Result:** Esc reaches the server within 5-10 ms on both versions (n=10 including the re-test). Cleaning up workers on cancel is the server's job. If the server ignores the cancel, its children are orphans that keep spending tokens.
  - Codex only kills the server's process group when it shuts the server down (TL;DR, `stdio_server_launcher.rs:640-664`), not on cancel.

### E5. TUI killed during a blocking call (daemon-attached)

- **Goal:** see what happens when the user closes the terminal mid-call.
- **Command:** `kill -HUP <tui pid>` during `workflow_run` `pad`. The pid was found through `/proc/<pid>/environ` CODEX_HOME.
- **Output** (0.167.1, n=1):
  - **No cancel.** The orchestrator got no `notifications/cancelled`.
  - **The call finished.** The tool returned after 96 s, and the model replied `PAD-DONE` with no client attached (rollout `task_complete`).
  - **Then cleanup.** 60.0 s after `task_complete` the thread unloaded, and the server logged `server_signal sig 15` at 14:46:13.96.
- **Source:** `core/src/config/mod.rs:4146` (`thread_unload_delay_secs`, default 60) [verified-source].
- **Re-test (n=2, daemon 0.167.1 and 0.167.2, `nap` 90 s):** the same result. No cancel, the tool returned at 90.08 s, the model replied `NAP-DONE`, and SIGTERM came 60.007 s and 60.009 s after `task_complete`.
- **Result:** with a daemon, a blocking call outlives the TUI. The result lands in the rollout and is visible on `codex resume`.

### E6. Completion-notification latency into an idle TUI thread

- **Goal:** measure each delivery path.
- **Command:**
  ```
  python3 -I scripts/notify_lat.py /tmp/cxu-scratch-mcp-driver/homes/tui2 01a1d29e-fe4e-74a0-8a6d-1310382ea866 queue,socket,tooloutput 3
  ```
  - The script runs the detached runner exactly as `workflow_start` would: `pad` with n=1, secs=0.
  - Latency = rollout `task_started` minus the `result.json` mtime.
- **Output** (0.167.2 daemon, TUI 0.167.1, `logs/notify_lat_0167_2.out`):
  ```
  {"mode": "queue",      "rep": 0, "start_latency_s": 0.044, "reply_done_s": 2.73}
  {"mode": "socket",     "rep": 0, "start_latency_s": 0.01,  "reply_done_s": 2.85}
  {"mode": "tooloutput", "rep": 0, "start_latency_s": 0.011, "reply_done_s": 2.54}
  {"mode": "queue",      "rep": 1, "start_latency_s": 0.037, "reply_done_s": 2.72}
  {"mode": "socket",     "rep": 1, "start_latency_s": 0.012, "reply_done_s": 2.67}
  {"mode": "tooloutput", "rep": 1, "start_latency_s": 0.01,  "reply_done_s": 2.53}
  {"mode": "queue",      "rep": 2, "start_latency_s": 0.032, "reply_done_s": 2.62}
  {"mode": "socket",     "rep": 2, "start_latency_s": 0.01,  "reply_done_s": 2.54}
  {"mode": "tooloutput", "rep": 2, "start_latency_s": 0.009, "reply_done_s": 2.46}
  ```
- **0.167.1** (`logs/notify_lat.out`, n=3 per mode):
  - queue: 0.034 / 0.031 / 0.047 s;
  - socket: 0.010 / 0.008 / 0.018 s;
  - tooloutput: 0.009 / 0.009 / 0.014 s.
- **0.167.2 TUI + 0.167.2 CLI** (`CXU_CODEX_BIN=<0.167.2 bin>`, `logs/notify_lat_tui0167_2.out`, n=2 per mode):
  - queue: 0.043 / 0.035 s;
  - socket: 0.013 / 0.016 s;
  - tooloutput: 0.011 / 0.013 s.
- **Rendering** (pane capture):
  - Queue and socket-text notifications show as a user bubble: `› [SYSTEM NOTIFICATION - NOT USER INPUT] <task-notification><task-id>lat-queue-05af9f</task-id>…`.
  - A toolOutput notification shows only the assistant line: `• Workflow lat-tooloutput-e2d571 completed successfully: 1 agent finished, with no errors.`
  - The rollout stores toolOutput as `function_call_output` with `name: "cxu_workflow_result"`.
- **Result:** all three paths start a turn in under 50 ms on both versions. The model handles the notification without prompting. toolOutput gives the cleanest CC-like UX.

### E7. Notification while the thread is busy

- **Goal:** see how each path behaves when the target thread is in a turn.
- **Command:** a shell turn `sleep 45`. During it: `fire.py … queue`, then `fire.py … socket`, then `qlist.py` (`thread/read` plus `thread/queue/list`).
- **Output** (0.167.1, n=1):
  - **Status.** `status: {"type":"active"}`, and the queue entry is listed.
  - **Socket.** The socket `turn/start` response carried the active turn id, so it was a steer. It was rendered after the shell command, in the same turn.
  - **Queue.** The queue entry ran as the next turn, 5 ms after `task_complete`.
- **Result:**
  - The queue is FIFO after the active turn.
  - The socket path steers into the active turn.
  - Mixing them reorders delivery: queue fired first, delivered last.

### E8. Does a notification wake `clock.sleep`?

- **Goal:** find out whether a model that is "waiting" with the sleep tool can be woken, the way CC wakes on a task notification.
- **Command:** `Use the clock sleep tool with duration_ms=600000 and nothing else…`. After about 15 s: `fire.py homes/tui2 <tid> socket tooloutput`.
- **Output** (0.167.2 daemon):
  ```
  status: {"type": "active", "activeFlags": []}
  • SLEPT
    Wall time: 16.9941 seconds
    Sleep interrupted by new input.
  ```
  The rollout shows the sleep's `function_call_output`, then 5 ms later `function_call_output name=cxu_workflow_result` in the same turn.
- **Queue control:** `duration_ms=60000`, then `fire.py … queue` at about 12 s:
  ```
  • SLEPT2
    Wall time: 60.0063 seconds
    Sleep completed.
  › [SYSTEM NOTIFICATION - NOT USER INPUT] <task-notification><task-id>fire-queue-42dbc6</task-id>…
  ```
- **n:**
  - socket toolOutput wake: 2 (0.167.1 woke at 10.44 s; 0.167.2 at 16.99 s);
  - queue no-wake: 2 on 0.167.1 (queue and auto, since auto picked queue because the thread was active), plus 1 on 0.167.2.
- **Source:** `core/src/tools/handlers/sleep.rs:150` (the sleep ends early only on new input for the active turn) [verified-source].
- **Re-test** (`bin/wake.py`, `duration_ms=45000`, fired 10.0 s into the sleep, 3 reps × 3 modes × 2 versions):
  - Socket text woke 6/6 and toolOutput woke 6/6, each with `Sleep interrupted by new input.` 9-24 ms after delivery, in one turn.
  - Queue woke 0/6, with `Wall time: 45.00 s … Sleep completed.` and then a second turn.
- **Result:** "sleep until notified" works only with socket delivery, text or toolOutput. Queue delivery waits for the sleep to time out.
  - So a runner that queues while the thread is active livelocks a model told to sleep until notified (TL;DR).

### E9. Queue delivery after an Esc interrupt

- **Goal:** check the queue path in the most common real-world state, right after the user pressed Esc.
- **Command:** `Run \`sleep 40\` in the shell, then reply DONE40.` Esc after 10 s, then `fire.py … queue`, then `qlist.py` every 10 s.
- **Output** (0.167.2):
  ```
  t+10s status: {"type": "idle"} queue: {"data": [{"id": "01a1d2a3-5330-…", …
  …
  t+60s status: {"type": "idle"} queue: {"data": [{"id": "01a1d2a3-5330-…", …
  ```
- **Unstick:** `fire.py … auto` saw idle and used the socket. That turn ran, then the stuck queue item drained (pane: `fire-auto-a75e60` reply, `DONE40`, `fire-queue-a7ea7a` reply; queue then empty).
- **n=2:** 0.167.1 was stuck for 82 s; 0.167.2 was stuck for over 60 s at the time of the unstick.
- **Re-test, n=6** (`bin/qesc.py`, 3 per version):
  - Each run was `sleep 30`, then Esc at +4 s, then queue delivery.
  - Queue length stayed 1 and status `idle` for 30 s, with 0 turns.
  - A socket text turn then ran, and the queued item drained 3.0-3.1 s later.
- **Source:** `ext/queue/src/service.rs:477` (`wake_if_loaded` skips `AgentStatus::Interrupted`) and `:551` (`on_thread_idle` returns on `ThreadIdleCause::Interrupted`) [verified-source].
  - The pause is deliberate and covered by `ext/queue/tests/queue_service.rs:481` (`interrupted_turns_pause_queued_messages_but_failed_turns_drain_them`) [verified-source].
- **Result:** the queue is not a reliable sole delivery path. That is because Esc pauses it by design, not because of a bug. Prefer the socket whenever the thread is loaded.

### E10. Async run surviving TUI exit and resume

- **Goal:** check that background runs survive the user leaving, and that the notification arrives when they come back.
- **Command:** `workflow_start` (`pad`, `notify=auto`), then `kill -HUP <tui pid>`. Later, `codex resume 01a1d295-c0b3-7bd3-bd52-6099eb0f8439`.
- **Output** (0.167.1, n=1):
  1. The thread unloaded and the MCP server got SIGTERM about 60 s after exit. The detached runner (own session) kept going.
  2. At t=106 s, `auto` read `notLoaded`, chose the queue, and the entry persisted.
  3. On `codex resume`, the notification turn ran and the queue emptied.
- **Re-test (0.167.1, n=1):** `start` with `fan`, 90 s and `auto`, then `kill -HUP` of the TUI.
  - The server got SIGTERM, and the setsid runner survived.
  - At 96 s it saw `notLoaded` and queued (`Queued message 01a1d2f5-…`).
  - `codex resume <tid>` in a new TUI ran the notification turn within 4 s.
- **Missing from the original: `codex queue --resume`.** The flag makes the CLI resume a `notLoaded` thread on the local daemon after queueing (`tui/src/session_queue_commands.rs:143-183`) [verified-source].
  - Live [verified-experiment, n=3: two on 0.167.1, one on 0.167.2]: the daemon loaded the thread and ran the queued turn **headless**, with no TUI attached. The reply was correct, and the turn completed 2.6-3 s after the command.
  - So a runner can choose between "deliver on next resume" (plain queue) and "deliver now, headless" (`--resume`). The headless option spends a model turn the user may never look at.
- **Result:** a durable "deliver on next resume" path exists. The queue is the right fallback when the thread is not loaded.

### E11. Thread-id discovery

- **Hooks:** `homes/hook` has `hooks.json` running my `scripts/hook_tid.py` on SessionStart and UserPromptSubmit. It was run with `codex exec --dangerously-bypass-hook-trust`, which is allowed because the hooks are my own. `logs/hook_tid.jsonl`:
  ```
  {"event": "SessionStart", "session_id": "01a1d29b-7bfb-7a92-8fba-8a5575b515e3", "turn_id": null}
  {"event": "UserPromptSubmit", "session_id": "01a1d29b-7bfb-7a92-8fba-8a5575b515e3", "turn_id": "01a1d29b-7c13-70c2-9691-78e441208a37"}
  ```
  The `session_id` equals the exec `thread.started.thread_id`, which equals `$CODEX_THREAD_ID` (n=2 runs logged). The first hook run timed out at 120 s with no log, unexplained (possibly first-run init of a fresh home).
  - **Re-test** with my own hook script (n=2): `session_id` equals `thread_id` equals the shell's `$CODEX_THREAD_ID`, and the hook's own env has no `CODEX_THREAD_ID`.
  - The hang also reproduced. The first two runs on a fresh hook home hung past 150 s, before even the SessionStart hook ran. With `< /dev/null` the runs finished in seconds.
  - Exec prints `Reading additional input from stdin...`, so an inherited open stdin is the likely cause [inferred].
- **Env and `_meta`:** see E2. n=7 threads across versions all matched.
- **`thread/loaded/list`:** returns `{'data': ['01a1d286-2c20-7b43-8003-125d4ecf703d'], …}`, ids only. `thread/list` adds status and `source: "vscode"`, which is the same for every TUI.
- **Result:**
  - `_meta.threadId` is the routing key for an MCP-hosted runtime.
  - `$CODEX_THREAD_ID` is the key for shell-launched helpers.
  - Hooks give the same id plus `turn_id`.
  - The loaded list alone is ambiguous with several TUIs on one daemon.

### E12. Worker transport: `codex exec` vs app-server threads

- **Command:** `python3 -I scripts/bench.py 10 3`. Exec and appserver alternate. Each run is 10 trivial schema agents.
- **Output** (`logs/bench10.log`):
  ```
  exec n=3 wall median 4.61 thread_start median-of-medians 0.37 max-lat median 0.46 peak_rss_mb median 1700 input_tokens median 85280
  appserver n=3 wall median 4.32 thread_start median-of-medians 0.10 max-lat median 0.19 peak_rss_mb median 222 input_tokens median 84580
  ```
  - Walls: exec 4.61 / 4.32 / 5.08 s; appserver 4.80 / 4.32 / 3.54 s.
  - Exec's first (cold) run had a 0.73 s thread-start latency.
  - Process count: 18-22 for exec, 4-12 for appserver.
  - Schema: 10/10 ok for both.
- **Appserver transport details:**
  - one `codex app-server` (stdio) per run;
  - per agent, `thread/start{cwd, sandbox, approvalPolicy:"never", ephemeral:true, model}`, then `turn/start{input, outputSchema, effort}`, then wait for `turn/completed`;
  - usage from `thread/tokenUsage/updated`.
- **Result:**
  - Same token cost and similar wall time.
  - App-server threads use about 7-8x less memory and start about 2.7-3.7x faster. The lower figures are from the adversarial re-test (TL;DR, n=3 per transport).
  - Exec is simpler, and it isolates crashes per agent.

### E13. Managed-daemon restart during a blocking call and an async run (G6)

- **Goal:** find out what an auto-update restart of the managed daemon does to codex-ultra runs.
- **Source** [verified-source]:
  - **How the daemon stops a server.** `app-server-daemon/src/backend/pid.rs:172-250` (`stop_with_grace`) sends SIGTERM, then SIGKILL after `shutdown_grace_seconds`. The default is 60 and the max 300 (`app-server-daemon/src/settings.rs:15-16`).
  - **Single pid, not the group.** For the app server the kill targets the pid, not the process group (`pid.rs:441-456`).
  - **Drain.** On the first signal the server drains: it rejects new client turns and waits for running turns (`app-server/src/lib.rs:256-316`).
  - **Managed-only recovery.** With `--managed-daemon` it also snapshots loaded threads and restores them on start (`lib.rs:998-1080`, `daemon_thread_recovery.rs`).
  - **Continuation turn.** Interrupted turns get a continuation turn (`request_processors/daemon_continuation.rs:88-94`, `turn_trigger: "daemon_recovery"`).
  - **TUI reconnect.** The TUI reconnects for up to 120 s (`tui/src/app/reconnect.rs:1-3, 63`).
- **Setup:**
  - Scratch daemon `CODEX_HOME=homes/tui3 <0.167.2 bin> app-server --listen unix:// --managed-daemon` (the real one adds `--analytics-default-enabled`).
  - TUI 0.167.1 running `codex resume 01a1d286-…`.
  - A blocking `workflow_run` `pad` with n=2, secs=150.
  - Plus `fire.py homes/tui3 <tid> auto x 100`, an async run in the same thread.
- **Steps and output** (n=1):
  1. **SIGTERM at 15:10:57.9** (blocking call running).
     - The TUI kept "Working".
     - `thread/read` still answered `active`.
     - The snapshot was written at once:
       ```
       ["01a1d286-2c20-7b43-8003-125d4ecf703d","codex-interrupted-v1:{\"interrupted\":{\"01a1d286-…\":{\"turn_id\":\"01a1d2ab-b2ce-…\",…}}}"]
       ```
  2. **SIGKILL at 15:11:58.5** (grace expired).
     - The orchestrator logged `{"kind": "server_stdin_eof", "inflight": [2]}` and killed its two workers. Its pids were gone.
     - The detached runner (370595) and its worker survived.
     - TUI: `◦ Reconnecting to server…`.
  3. **Restart at 15:12:14.9** (same flags).
     - `thread/loaded/list` returned `['01a1d286-…']` and the status was `active` within 12 s.
     - The TUI reconnected. Rollout:
       ```
       02:12:15.121 turn_aborted {"turn_id": "01a1d2ab-b2ce-…", "reason": "interrupted"}
       02:12:15.131 task_started {"turn_id": "01a1d2ad-4c98-…"}
       02:12:15.151 user-item "<codex_internal_context source=\"daemon_recovery\">\nThe server restarted and interrupted the previous turn. Continue the unfinished work from the saved conversation. Check the current state before repeating actions that may already have completed.\n"
       ```
     - The model inspected the run directory, called `workflow_status` and `ps`, and concluded "The interrupted run has no result, and its processes have stopped. I'll restart the requested workflow."
     - It ran a fresh `workflow_run` (`blk-80befeb2`: 158,645 ms, 87,722 input tokens). The killed run `blk-d5b234e4` has no `result.json`.
  4. **Async notification.** The runner's `auto` saw `active` and queued at 15:12:28 (`Queued message 01a1d2ad-82a8-…`). The recovered turn completed at 02:15:18.113, and the notification turn started at 02:15:18.120 and was answered.
- **Result:**
  - **Blocking calls longer than the grace period** are cut by an update restart. Codex then auto-continues the turn, and a typical model re-runs the work, paying twice.
  - **Async runs survive and still notify.**
  - **No reachable daemon:** the CLI `codex queue` uses its own embedded server (`tui/src/session_archive_commands.rs:225-330`) [verified-source]; observed in E14.
  - **Reachable daemon:** `codex queue` reuses the daemon, unless one of the exclusions in `tui/src/daemon_startup.rs:88-124` applies. Those are `-c`/`--enable`/`--disable` overrides (except a few TUI or feature booleans), a profile or custom loader, `--strict-config` and `--dangerously-bypass-hook-trust`.
    - Any exclusion selects the embedded server, and then the command refuses: `Error: cannot queue through an embedded app server while a local app-server daemon is running; remove configuration overrides or use --remote` (`tui/src/session_queue_commands.rs:47-57`).
    - Verified live [n=1, 0.167.1, scratch daemon]: `codex queue -c 'model_reasoning_effort="low"' …` gave rc=1 in 75 ms, and nothing was queued.
    - `--no-daemon` is rejected outright (`session_queue_commands.rs:39-42`) [verified-source].

### E14. `--no-daemon` TUI

- **Command:** `CODEX_HOME=homes/tui4 codex --no-daemon`, then whoami, then `fire.py homes/tui4 <tid> auto`.
- **Output** (0.167.1, n=1):
  - No `app-server-control/` directory, so there is no socket.
  - The MCP server's parent is the TUI process (`389624 codex --no-daemon`).
  - The first `auto` attempt crashed the prototype's status probe (`FileNotFoundError` on the socket). It is now fixed to fall back to the queue.
  - With the fix, `codex queue` worked (`Queued message 01a1d2b2-58be-…`), and the TUI's in-process queue watcher started the turn 4.55 s after `result.json`, consistent with its 10 s poll.
- **Result:**
  - Without a daemon there is no socket path. The queue still works, at seconds of latency.
  - On TUI exit the MCP server dies with the TUI, now [verified-experiment, n=2 `--no-daemon` homes, 0.167.1]:
    - `/quit` sent the server SIGTERM 0.44 s and 0.87 s later.
    - Codex also signals the server's process group, so in-group workers die (TL;DR).
    - The detached runner, in its own session, survives as in E10.

---

## 3. Prototype

**Path:** `/tmp/cxu-scratch-mcp-driver/proto/cxu_orch.py` (590 lines, Python stdlib only).
**Helpers:** `/tmp/cxu-scratch-mcp-driver/scripts/` (`mkhome.py`, `wsrpc.py`, `bench.py`, `notify_lat.py`, `fire.py`, `qlist.py`, `panecap.sh`, `hook_tid.py`).
**Runs:** journals and results are in `/tmp/cxu-scratch-mcp-driver/runs/*/`.

### How to run

1. **Create homes:**
   - `python3 -I scripts/mkhome.py homes/worker`
   - `python3 -I scripts/mkhome.py homes/tuiN homes/mcp-tuiN.toml`
2. **Start a scratch daemon:** `CODEX_HOME=homes/tuiN codex app-server --listen unix://`.
3. **Start a TUI:** in `repo/`, run `CODEX_HOME=homes/tuiN codex`.
4. **Ask for a workflow in the TUI**, for example: `Call the cxu workflow_run tool with workflow="review" …` or `… workflow_start … notify="auto" tool_output=true`.

Standalone uses:
- `python3 -I proto/cxu_orch.py --bench exec|appserver N` runs a benchmark.
- `--runner RUN_DIR` is the detached runner entry point.

### Pieces

**`agent(run, name, prompt, schema, model, effort, sandbox, worktree, transport, retries=1)`** is the CC `agent()` analog:
- per-agent model, effort and sandbox;
- optional `git worktree add --detach` into the run dir;
- `--output-schema` enforcement, plus a JSON parse and required-key check with one retry;
- returns `None` on failure;
- journals `agent_start`, `spawn`, `thread_started` and `agent_end` to `journal.jsonl`.

**Transports:**
- `exec`: `codex exec --json --skip-git-repo-check -s … -C … -m … -c model_reasoning_effort=… --output-schema …`, each in its own session/process group;
- `appserver`: threads on one private stdio `codex app-server` per run.

**`parallel(run, specs, limit=10)`** is a barrier.

**Workflows:**
- `review`: 3 research agents, then plan, then 2 critics, then verify;
- `pad`: sleep agents used for timing;
- `bench`.

**MCP tools:**

| Tool | Behaviour |
|---|---|
| `workflow_run` | Blocking and in-server. It registers the request id so that `notifications/cancelled`, SIGTERM or stdin EOF kill all worker process groups. |
| `workflow_start` | Writes `spec.json` with `thread_id` taken from `_meta.threadId`. It spawns the detached runner (`start_new_session=True`). |
| `workflow_status`, `workflow_result`, `workflow_cancel` | Disk-backed, so any thread's server process can answer. `workflow_cancel` sends SIGTERM to the runner. |
| `whoami` | Diagnostics. |

**Notification** (`notify()`) uses CC-shaped text:
```
[SYSTEM NOTIFICATION - NOT USER INPUT] <task-notification><task-id>…</task-id><status>…</status><summary>…</summary><output-file>…/result.json</output-file><result>…(8000-char cap)</result><usage>agent_count=… agents_done=… agents_error=… input_tokens=… output_tokens=… duration_ms=…</usage></task-notification> Briefly tell the user the workflow outcome.
```

Delivery modes:
- `socket`: `turn/start` text, or `toolOutput` when `tool_output` is set;
- `queue`: `codex queue --thread T --message M`;
- `auto`: `thread/read`; idle means socket, anything else (or no socket) means queue;
- `none`.

### What it proves

1. **A zero-dependency MCP server can host CC-style workflows** (typed agents, parallel barrier, journal) inside the user's TUI, for over 11 minutes.
2. **Cancel and kill can be made correct.**
3. **Async runs can notify the exact calling thread** in about 10 ms, survive TUI exit and daemon restart, and fall back to a durable queue.

### Known limits

- **Blocking runs are not re-attachable** after a daemon restart (E13).
- **`auto` has a race.** It reads status and then delivers, so a thread that turns busy in between gets a steer instead of a queued turn.
- **`auto` livelocks with "wait with `clock.sleep`"** [verified-experiment, n=1; adversarial pass]. While the model sleeps the thread is `active`, so `auto` queues, and a queue delivery never wakes the sleep. The model keeps re-sleeping. `auto` should steer over the socket whenever the thread is loaded, and queue only when it is `notLoaded` or there is no socket.
- **No progress reporting** reaches the UI.

---

## 4. Implications for the architecture choice

| Option | Fits | Breaks on |
|---|---|---|
| **Code-mode in-session** (reports 06, 09, 10) | Lowest friction. No extra process. | Long runs block the turn. Code-mode host residency limits. No detached survival. Esc kills it. Daemon restart cuts it. |
| **MCP-hosted, blocking** (`workflow_run`) | Native tool UX. `_meta.threadId` routing. Esc cancel works. | Spinner only, no progress. Holds the turn for the whole run. Cut by an update restart after 60-300 s, and then re-run by the `daemon_recovery` continuation (E13). One server process per thread, so no shared memory. |
| **MCP-hosted, async + notification** (`workflow_start` + detached runner + socket/queue) | CC background-task semantics. Survives Esc, TUI exit, unload and daemon restart (E5, E10, E13). Notification about 10 ms and wakes sleep (E6, E8). | Needs the daemon socket for best UX (none under `--no-daemon`). The queue fallback pauses after an Esc, by design (E9), and must not be used for an active thread that is waiting in `sleep` (livelock, TL;DR). Each notification costs a model turn. |
| **External driver** (an app-server client outside the TUI, report 05) | Full control. Not tied to a thread's lifetime. | Not "inside" the user's session. It must still inject results into the TUI thread, through the same socket or queue paths. |

**Recommendation: a hybrid** [inferred from E3-E14]:
1. **Entry point:** the MCP server, registered as `[mcp_servers.<name>]` with `tool_timeout_sec` of about 3600 and `default_tools_approval_mode = "approve"`. The server is only a thin front end.
2. **Execution:** always in a detached runner with an on-disk journal, keyed by run id. Even "blocking" mode should be start plus wait, with an idempotency key: on a cancel or stdin EOF the wait returns or dies, but the run continues or is cancelled explicitly. A `daemon_recovery` continuation can then re-attach instead of re-running.
3. **Workers:** app-server threads on a private stdio app-server per run, as the default for fan-out (about 7-8x less RAM, faster start). Keep `codex exec` as a fallback for isolation.
4. **Completion** (corrected by the adversarial pass):
   - **Loaded thread, idle or active:** socket `turn/start` with `toolOutput`.
     - Idle gives a new turn with CC-like rendering.
     - Active gives a steer into the running turn, which wakes `clock.sleep`.
     - The original said "Active thread: `codex queue`". Together with item 6 that livelocked live, because a queued item never wakes the sleep and never runs while the model keeps sleeping (TL;DR).
     - Strict ordering against other queued input is lost when steering. That is acceptable for a notification.
   - **NotLoaded thread** (socket `turn/start` returns `thread not found`) **or no socket:** `codex queue`. It is delivered on the next resume or by the in-process watcher.
     - Alternatively, `codex queue --resume` delivers headless right away (E10). The user then sees the result only on resume.
   - **Unstick:** after an Esc the queue pauses by design (E9).
     - Add a retry for queued items still pending: re-check after about 15 s and, when the thread is loaded, re-deliver over the socket while dropping the queued copy (`thread/queue/*`).
     - Do not "fix" the pause itself. It is the user's Esc.
5. **Cancellation:** the server must handle `notifications/cancelled` (blocking mode) and `workflow_cancel` (async), and must kill worker process groups.
   - Codex will not do it on cancel (E4).
   - At server shutdown Codex SIGTERMs, then SIGKILLs, only the server's own process group. Workers in their own session survive that, which is wanted for the detached runner and unwanted for in-call workers.
6. **Making it a standing mode:**
   - **Registration:** one MCP server entry plus instructions (skill or AGENTS text) telling the model to use `workflow_start` for anything long and to wait with `clock.sleep` until the notification arrives. Hooks are optional, since the id comes from `_meta`; trust and bootstrap are covered in report 12.
     - The sleep-wait is only safe if active-thread delivery is a socket steer (item 4).
   - **Tuning:** `thread_unload_delay_secs` is a lever for how long an idle thread stays loaded for socket delivery.
   - **Update restarts:** `shutdown_grace_seconds` (max 300) is a lever for blocking calls during an update restart.
7. **Production safety** [inferred]:
   - **Real daemon socket.** Socket delivery means codex-ultra connects to the user's real daemon socket. It must target only the thread id it was called from, recorded at `workflow_start`.
   - **Queue on a busy daemon.** It must never start an embedded server against a live home; `codex queue` already refuses while a daemon is reachable.
     - Precisely: plain `codex queue` reuses the reachable daemon. It refuses (rc=1) only when an override such as `-c`, a profile, `--strict-config` or `--dangerously-bypass-hook-trust` would force an embedded server [verified-experiment n=1 + verified-source, E13].
     - So the runner must call `codex queue` with no config flags.

---

## 5. Open questions

1. **Shared MCP server per daemon.** `mcp_2026_07_28` (an under-development feature, default off) lets a local stdio server that negotiates protocol 2026-07-28 be shared across chats (`codex-mcp/src/connection_pool.rs:1-5, 559`). This could give one orchestrator process per daemon. Not tested.
2. **Live progress display.** MCP `notifications/progress` from a stdio server is only logged [verified-source]. Is there any supported way to show live progress during a blocking call (for example, MCP elicitation or `item/mcpToolCall/progress` in a later version)? Not tested live.
3. **The real update path.** The real managed update (`app-server daemon pid-update-loop`, `--analytics-default-enabled`, settings-driven grace) was emulated with SIGTERM plus SIGKILL after 60 s on a `--managed-daemon` scratch daemon, not exercised. Does the TUI's 120 s reconnect window always cover a real update?
4. **Stability of `toolOutput`.** `turn/start` with `toolOutput` creates a `function_call_output` with no matching call. Is this a stable, supported contract, and does it behave the same on the OpenAI direct provider (G8)?
5. **Queue paused after interrupt** (E9). **Answered by the adversarial pass:** it is intended. Upstream tests it (`ext/queue/tests/queue_service.rs:481`, `interrupted_turns_pause_queued_messages_but_failed_turns_drain_them`). Do not report it as a bug; design around it (§4 item 4).
6. **Mapping TUIs to threads.** With several TUIs on one daemon, nothing maps a TUI to a thread other than the `_meta.threadId` captured at call time. If the user switches threads (`/new`, resume picker), should notifications follow the session root (`_meta.sessionId`) or the exact thread?
7. **Notification cost.** Each notification is a full model turn, about 2.5 s and the whole cached context. Should multiple completions be batched when many runs finish together?
8. **Small sample sizes.** n is small for E5, E7, E10, E13 and E14 (n=1). The busy-thread ordering and the daemon-recovery re-run behaviour, which depends on the model, need more trials.
   - The adversarial pass raised the n for several experiments: E5 to n=3, E7 to n=5, E10 to n=2 and E14's server-dies-with-TUI to n=2.
   - **E13 (managed-daemon restart and `daemon_recovery` re-run) is still n=1** and was not re-tested.

---

## Verification (adversarial pass)

Date: 2026-11-13. The verifier worked independently of the original author.

**Setup:**
- Scratch root: `/tmp/cxu-scratch-verify-mcp-driver/`.
- I wrote my own MCP server, `bin/vorch.py` (stdlib), with tools `run`, `start`, `status`, `result`, `cancel` and `probe`, and workflows `audit`, `fan` and `nap`. I also wrote my own clients: `bin/ws.py` (WebSocket JSON-RPC over the control socket) and `bin/deliver.py`. The original prototype and scripts were not used.
- Every home was built by my `bin/mkhome.py`. It copies `~/.codex/config.toml`, strips `[mcp_servers*]` and `[hooks*]`, asserts `memories = false`, and does not copy `hooks.json`.
- **Daemons:**
  - `d1` and `n1`: 0.167.1 scratch daemons.
  - `d2` and `n2`: 0.167.2 scratch daemons. `n2` also ran a 0.167.2 TUI and CLI.
- **`--no-daemon` homes:** `t60`, `ig`, `igp` and `pg`.
- **Exec homes:** `dflt` and `hk`.
- tmux sessions were named `cxu-vmcp-*`. Nothing in `~/.codex` was edited, and the user's daemon was never connected to.

**Precondition.** Before any scratch daemon was used, I checked that the socket is keyed by CODEX_HOME. In each of 3 scratch homes the readlink of `app-server-control/app-server-control.sock` equalled the `sha256` path computed from `unix_socket.rs:355-366`. The user's home was compared by readlink only.

| # | Claim | Verdict | Evidence (n) |
|---|---|---|---|
| 1 | Daemon socket keyed by CODEX_HOME (E1) | confirmed | readlink equals computed hash for 3 scratch homes; daemons isolated |
| 2 | 10+ min blocking call works in a daemon-attached TUI (E3) | confirmed | n=2: `blk-74e778` 623.6 s / "Worked for 10m 29s" (0.167.1); `blk-41d09d` 666.0 s / "11m 11s" (0.167.2 daemon); 6/6 agents each |
| 3 | Default `tool_timeout_sec` is 300 s | confirmed (now live) | `codex exec` with no override: `timed out awaiting tools/call after 300s`; `notifications/cancelled` at +300.0 s; SIGTERM +2.4 s. Control with `tool_timeout_sec = 60` timed out at 60 s (n=1 each) |
| 4 | Mid-call typed input is held, then honoured | confirmed | n=1: marker OKAPI honoured after a 10 min call |
| 5 | No progress shown in the TUI | confirmed (now live) | n=1: 6 `notifications/progress` with `_meta.progressToken`; the pane showed only the spinner; the rollout has no progress text |
| 6 | Esc delivers `notifications/cancelled` "within about 5 ms" | **corrected** to 5-10 ms | n=6: 5.5 / 10.2 / 5.8 ms (0.167.1), 9.0 / 8.9 / 7.3 ms (0.167.2); controls 6.2 and 10.2 ms; reason `MCP request cancelled by caller` |
| 7 | "Codex does not kill the server's children" | **corrected** (qualified) | True on cancel. At server shutdown Codex `killpg`s the server's process group, with SIGTERM, 2 s grace, then SIGKILL (`stdio_server_launcher.rs:355, 640-664`). Live n=1 per variant: in-group workers died on `/quit` even though the server ignores cancels; `setsid` workers survived, then hit `Broken pipe` about 60 s later |
| 8 | Ignore-cancel leaves orphans that keep spending | confirmed | n=1: ran 42 s past Esc to completion, 123,274 input tokens; the late reply was dropped silently |
| 9 | Killing the TUI does not cancel; thread unloads 60 s after `task_complete` | confirmed, refined | n=2 `kill -HUP` (0.167.1 and 0.167.2 daemons): tool returned 90.08 s, headless reply, SIGTERM 60.007 / 60.009 s after `task_complete`. The timer runs from the later of idle and last client gone (n=3: 60.9 s, 60.1 s, 60.1 s after disconnect) |
| 10 | Notification start latency into an idle thread is under 50 ms, socket about 10 ms (E6) | confirmed | `bin/lat.py`, n=5 per mode per version (30 total): socket 5-11 ms, toolOutput 5-12 ms, queue 28-45 ms; reply done 2.44-4.04 s |
| 11 | Rendering: toolOutput shows only the assistant line, text and queue show a user bubble | confirmed | pane captures from the latency runs |
| 12 | Sleep wake: toolOutput yes, text "[inferred]", queue no (E8) | confirmed; text **upgraded** to verified | `bin/wake.py` n=18: socket text 6/6 and toolOutput 6/6 woke 9-24 ms after delivery in the same turn; queue 0/6 (full 45.00 s, then a new turn) |
| 13 | Busy thread: socket steers, queue runs next, not FIFO (E7) | confirmed | `bin/busy.py` n=4: socket response carried the active turn id, text in the active turn at 6.9-8.9 s; queue (fired 0.5 s earlier) in the next turn at 26.8-33.2 s |
| 14 | Queue "stuck" after Esc is a "defect" / "upstream bug" (E9, OQ5) | behaviour confirmed; **label corrected** | `bin/qesc.py` n=6: queue length 1 and `idle` for 30 s with no turns; drained 3.0-3.1 s after a socket turn. Intended upstream: `ext/queue/tests/queue_service.rs:481` `interrupted_turns_pause_queued_messages_but_failed_turns_drain_them` |
| 15 | Recommendation: active thread gets `codex queue`, and the model waits with `clock.sleep` (§4 items 4 and 6) | **corrected** (livelock) | n=1 end to end (0.167.1): `auto` saw `active` and queued; the 120 s sleep was not woken; the model re-slept 60 s, then 60 s; still queued after Esc until a user turn. Same flow with `deliver=socket`: woke at 19.2 s, one 26 s turn |
| 16 | Async run survives TUI exit; delivered on next resume (E10) | confirmed; **fact added** | n=1: runner delivered at 96 s via the queue after SIGHUP; `codex resume` ran it within 4 s. Added: `codex queue --resume` runs the turn headless on the daemon, 2.6-3 s, n=3 (2 × 0.167.1, 1 × 0.167.2) |
| 17 | `codex queue` "already refuses while a daemon is reachable" (§4 item 7) | confirmed, made precise | Plain `codex queue` reuses the daemon (all queue runs above). With `-c model_reasoning_effort="low"`: rc=1 in 75 ms, `cannot queue through an embedded app server while a local app-server daemon is running…` (n=1). Source: `session_queue_commands.rs:39-57`, `daemon_startup.rs:88-124` |
| 18 | `_meta.threadId` equals `$CODEX_THREAD_ID` equals hook `session_id` (E2, E11) | confirmed; **fact added** | `_meta` on both versions; hooks n=2 exec runs. Added: `CODEX_THREAD_ID` is absent from the hook env. The original's unexplained first-run hook timeout reproduced (2 of 2 hung over 150 s); with `< /dev/null` the runs worked, so stdin is the likely cause [inferred] |
| 19 | App-server threads use 8x less RAM and start 3.7x faster (E12) | **corrected** to about 7x and 2.7x (same shape) | `bin/bench.py` n=3 per transport (0.167.1) plus n=1 each (0.167.2): RSS 1688-1742 vs 244-258 MB; start median 0.364 vs 0.136 s; wall median 4.81 vs 3.74 s; 8,531 input tokens per agent for both; 10/10 schema ok |
| 20 | `--no-daemon`: the MCP server dies with the TUI "[inferred]" (E14) | confirmed (now live) | n=2: SIGTERM 0.44 s and 0.87 s after `/quit` |
| 21 | (added) socket `turn/start` on a `notLoaded` thread | new fact | n=2 (one per version): `{"code": -32600, "message": "thread not found: <id>"}` |
| 22 | (added) `toolOutput.retain` | new fact [verified-source] | `app-server-protocol/src/protocol/v2/turn.rs:157-167`. Only affects compaction under the default-off `retain_client_tool_outputs` feature |

**Not re-tested, so unverifiable here:**
- **E13, managed-daemon restart.** This covers the drain, the snapshot, the `daemon_recovery` continuation, the model re-running the workflow, and the async notification after recovery. It is still n=1 from the original.
- **Sub-agent `_meta`.** The claim is that `threadId` is the child and `sessionId` the root.
- **`thread/loaded/list` ambiguity** with several TUIs on one daemon.
- **E14's in-process queue watcher** latency (4.55 s, 10 s poll).
- **`mcp_2026_07_28` shared server**, and whether a non-retained `toolOutput` survives compaction.

**Key commands** (all run from the scratch root, with `CODEX_HOME` pointing at a scratch home):
```
python3 -I bin/lat.py   homes/n1 <tid> socket,tooloutput,queue 5 [<0.167.2 bin>]
python3 -I bin/wake.py  homes/n1 <tid> cxu-vmcp-n1 socket,tooloutput,queue 3
python3 -I bin/qesc.py  homes/n1 <tid> cxu-vmcp-n1 3
python3 -I bin/busy.py  homes/n1 <tid> cxu-vmcp-n1 2
python3 -I bin/esc.py   cxu-vmcp-n1 logs/vorch-n1.log 3
python3 -I bin/bench.py exec|app 10 <bin>
python3 -I bin/qresume.py homes/d2 <0.167.2 bin>
CODEX_HOME=$PWD/homes/n1 codex queue -c 'model_reasoning_effort="low"' --thread <tid> --message …
```

**Overall:** the measurements in this report hold up. Latencies, the timeout, the cancel path, the TUI-kill behaviour, sleep wake, busy-thread ordering and the transport shape all reproduced on both versions, mostly at higher n. The corrections are:
- **The recommended delivery policy.** "Queue when active" plus "sleep until notified" livelocks.
- **Two mislabels.** The queue pause after Esc is intended, not a bug. The "Codex never kills children" reading is wrong, because Codex kills the server's process group at shutdown.
- **Small numeric drift:** Esc 5-10 ms, and about 7x / 2.7x for the transport ratios.
