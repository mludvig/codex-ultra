# 14 - Round-2 completeness critique (G1-G10)

Round 2, 2026-11-13. This critique reads 08 (gaps) and the round-2 reports 09-13, including their
Verification sections. It answers each gap, lists contradictions, and re-tests the claims that
decide the architecture. The new experiments concentrate on what round 2 left open: the long yield,
the mode-text channel, config pickup without a restart, and steering a blocked cell.

**Binaries.** All were run against scratch homes only.
- **B1:** Codex CLI 0.167.1 (`codex` on PATH).
- **B2:** the managed 0.167.2 binary,
  `~/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex`.
- **B3:** 0.168.0, `.../releases/0.168.0-x86_64-unknown-linux-musl/bin/codex`. **The user's
  managed daemon auto-updated itself from 0.167.2 to 0.168.0 during this session** (E-H), so B3 is
  now what the user's TUI talks to. Key results were re-checked on it.

**Other setup.**
- **Model:** `global.openai.gpt-6.1-sol` on Bedrock.
- **Source:** `/tmp/cxu-src/codex/codex-rs` (tag rust-v0.167.1), read-only. Paths below are
  relative to it.
- **Scratch root:** `/tmp/cxu-scratch-critic2/`, written `$C`.
- **Safety.** The user's daemon (pids 1824 and 708063, sockets `471d08f8…` and `712bbf6b…`) was
  only observed with `ps`, `ls` and `readlink /proc/<pid>/exe`. Nothing connected to it, and
  nothing in `~/.codex` was edited. The one scratch daemon (E-E) was started only after its socket
  path was asserted to be the hash of its own scratch home, and it was stopped afterwards.
- **Cleanup check.** At the end: no process with a `cxu-scratch-critic2` path remained, `tmux ls`
  showed no `cxu-critic2-*` session, and there was no `5545775c…` socket in `/tmp/codex-daemon-1000/`.
- **Tags:** `[verified-experiment]`, `[verified-source]`, `[inferred]`. `n` is the number of
  independent runs.

---

## 1. TL;DR

### Per-gap answers

| Gap | Status | Direct answer | Evidence |
|---|---|---|---|
| **G1** code mode outside exec | **closed** | Works in the TUI and app-server on B1/B2. Long cells yield at 31 s by default, and `wait` resumes them across turns. Nested calls stall while the thread is idle (09). Esc kills the cell but not the spawned children (09). New here: a blocked pragma-less cell in a `--no-daemon` B2 TUI can be steered, and the steer yields it at the instant of the steer (E-G). | 09 [verified-experiment n=3]; E-G TUI [verified-experiment n=1] |
| **G2** bootstrap reliability | **closed** (caveats) | **Compliance:** 10 measured 60/60 and 30/30, plus 30/30 after compaction. Here the hook channel started a workflow in 21/21 substantive runs and 0 child requests saw the mode text. **The "real G2 problem" (the yield) is solved by config, not prompting.** With `[features.code_mode] default_exec_yield_time_ms = 1800000` and no pragma, every workflow cell blocked through the whole workflow in 13/13 runs (B1 9, B2 3, B3 1), with 0 `wait`s and 0 `yield_control()` calls. With the pragma in the mode text it was 7/8; the 8th added `yield_control()` and used 18x the root tokens. **Caveats:** over-triggering on borderline-trivial prompts is about 20% (10, n=10); the arms differ in more than one variable (E-A); hook-channel compaction was not re-tested here. | E-A [verified-experiment n=21]; 10 [verified-experiment] |
| **G3** `followup_task` on an evicted child | **closed** | It reloads the child from its rollout with its history intact. Failures are capacity, not reachability (10, n=2 per binary). Not re-tested here. | 10 [verified-experiment n=2] |
| **G4** long MCP calls | **closed** (n caveat) | A 10-11 minute blocking call works in a daemon-attached TUI (n=4). Esc cancels. The async design (start + detached runner + socket notification) works. An update restart cuts a blocking call, and the `daemon_recovery` turn re-ran the workflow (still n=1). | 11 [verified-experiment] |
| **G5** parent context under fan-out | **closed** | Growth is linear, about 84 tokens per extra child in file mode and about 490 verbose (10). Here a 43-child workflow (hp_T01) cost the root only 5 requests and 115,283 input tokens. | 10 [verified-experiment n=7]; E-A [verified-experiment n=1] |
| **G6** daemon parity | **partial** | Parity holds between B1 and B2 (09, 11, 12, and E-A/D/E/F/G here). New here: a scratch `--managed-daemon` picks up hooks and features per new thread but needs a restart for the catalog (E-E). **But the target moved: the user's daemon is now 0.168.0**, which auto-updated at 17:40:24 today. The config default yield, feature-route pickup, steer preemption and one blocked HN workflow re-checked fine on B3, n=1 each. The real daemon itself was never contacted (by rule), and a daemon restart in the middle of a code-mode cell is untested. | E-E, E-H [verified-experiment] |
| **G7** hook trust without bypass | **partial** | Offline-computed `[hooks.state]` hashes make hooks run with no dialog and no bypass. They matched 13/13 rows plus 9/9 odd variants on both binaries, and the user's 6/6 real agentmemory rows (12). This was done in scratch homes and a scratch daemon only. It was not installed into the real home (forbidden here), and the plugin-update re-trust path is only partly covered. | 12 [verified-experiment] |
| **G8** OpenAI direct provider | **open** | Not testable: Bedrock only. Strict schemas, `encrypted_function_args`, `toolOutput` turn/start and code-mode behaviour on OpenAI are all unverified. | - |
| **G9** recursion control | **closed** | Lever A (catalog `multi_agent_version: null`) is deterministic only if every catalog entry is nulled, or if the runtime never passes a v2 `model` override. Lever B (PreToolUse deny when `agent_id` is set) and lever C (subagent instructions) gave 0 grandchildren (09, verifier). | 09 [verified-experiment] |
| **G10** approvals in code mode | **closed** | Under `auto_review`, in-workspace writes need no review. Escalations are reviewed in parallel (median 2.7 s, 0 denials). Hazard: the guardian circuit breaker is per turn (09). Not re-tested here. | 09 [verified-experiment] |

### What this critique adds

1. **The long yield is a config key, not a prompt problem.**
   - `[features.code_mode] default_exec_yield_time_ms` is applied when the model writes no pragma
     (`core/src/tools/code_mode/mod.rs:144`, `get_or_insert`). It also renders into the `exec`
     description as "Defaults to N ms" [verified-source].
   - Report 06 documented the key (06:135, 06:264), but report 10 never used it and fought the
     yield through prompt text instead.
   - Here: 13/13 workflow runs blocked with no pragma, including cells of 998 s and 1,039 s
     [verified-experiment].
   - The model can still shorten the yield, with a pragma or `yield_control()`. There is no minimum
     clamp [verified-source].
2. **Blocking does not cost steering.** `instant_interrupt` (UnderDevelopment, default on,
   `features/src/lib.rs:1317`) preempts the blocked cell, and also a `wait`, at the moment a steer
   arrives.
   - It was within 0.1 s in app-server runs on B1, B2 and B3, and in the TUI on B2. With the
     feature off, the steer waited the whole 60 s until the cell ended. [verified-experiment, n=1
     per arm per binary]
   - In two real workflows, the steer yielded the cell at +60.1 s. The workflow then finished in
     the background, and the final answer honoured the steer, including the correct sub-agent
     count, 7 in each [verified-experiment, n=2].
   - **The cost:** after the steer, the model polled with 1-10 s `wait`s. Root input was 5.0x
     (T03) and 3.2x (T06) that of the unsteered runs.
3. **There is a restart-free standing-mode route.**
   - `[features.code_mode] enabled = true` added to config.toml is picked up by the next new thread
     in the same app-server process. The `exec`/`wait` tool JSON and the base instructions are
     byte-identical to the catalog route. [verified-experiment, B1, B2, B3, n=1 each]
   - The price is one warning per thread: "Code Mode is enabled in configuration, but model … does
     not advertise Code Mode support".
   - The catalog route has no warning, but needs a daemon or app-server restart: the catalog is
     cached per process (`app-server/src/model_catalog.rs:64-105`) [verified-experiment E-D/E-E +
     verified-source].
4. **The hook channel does not leak the mode to children.**
   - 0 of 1,398 child requests in 220 children contained the mode text.
   - Children fire no SessionStart and no UserPromptSubmit; SubagentStart fires once per spawn.
   - Compare 10, where `developer_instructions`, `AGENTS.md` and the skill reached 28/28 children.
     [verified-experiment]
5. **Three traps for implementers** [verified-experiment]:
   - an invalid `hooks.json` silently disables every hook in it;
   - UPS re-fires on every steer, so injected text is duplicated;
   - a broad PreToolUse matcher fires on every runtime poll: 8,892 `list_agents` calls in 16
     sessions.

   Two harness traps also bit this critique. The trace's `source_js` has the pragma line
   stripped. And child threads' `turn/completed` events arrive on the root's connection.

---

## 2. Experiments

Common harness (`$C/bin/run.sh`):
```
cd $W && CODEX_HOME=$H CODEX_ROLLOUT_TRACE_ROOT=$OUT/trace timeout $TMO $BIN exec --skip-git-repo-check \
  -s workspace-write --json --dangerously-bypass-hook-trust -c suppress_unstable_features_warning=true \
  -c model_catalog_json="\"$C/catalogs/cm.json\"" "$PROMPT"
```
- **Homes.** `$C/bin/mkhome.py DEST ARM [extra.toml]` builds each scratch home. It copies
  `~/.codex/config.toml`, strips `[mcp_servers.*]` and `[hooks.*]`, sets `memories = false`, and
  adds 10's `[features.multi_agent_v2]` settings (`non_code_mode_only = false`, 8 threads, and the
  collaboration hint texts). It trusts `$C/repo` and the per-run workdirs, and writes **my own**
  `hooks.json`. That file registers SessionStart, UserPromptSubmit, SubagentStart, PreToolUse and
  Stop to `$C/hooks/mode_hook.py`.
- **The hook.** It logs every event, and on UPS emits
  `{"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":<mode file>}}`.
  `--dangerously-bypass-hook-trust` was used only for this hook. App-server threads get the same
  effect from thread/start `config: {"bypass_hook_trust": true}`, because the global flag does not
  reach them (`app-server/src/config_manager.rs:696-700`) [verified-source + experiment].
- **Inputs.** `$C/catalogs/cm.json` is the bundled catalog with sol `tool_mode: "code_mode"`. The
  repo is 10's tasktrack. The prompts are in `$C/mode/tasks.json`: T00 is trivial, T01-T10 are
  substantive (audit, fixes plus tests, cache bug, timezone check, production readiness).
- **Analysis.** `$C/bin/cells.py RUN…` reads the rollout trace. It takes the pragma from the
  model's raw `custom_tool_call.input`, because the trace's `source_js` has it stripped (E-I).

### E0. Control: does the config default apply to a pragma-less cell?

**Goal.** Check that `default_exec_yield_time_ms` replaces the 30 s default
(`DEFAULT_CODE_MODE_EXEC_YIELD_TIME_MS = 30_000`, `core/src/config/mod.rs:1220`) when the model
writes no pragma.

**Setup.** Prompt P1 asks for a 40 s pragma-less cell. `homes/hn` = mkhome plus `hn.extra.toml`:
```toml
[features.code_mode]
default_exec_yield_time_ms = 1800000
```

| Run | Binary | Description says | Cell | `wait` calls |
|---|---|---|---|---|
| hn_P1 | B1 | "Defaults to 1800000 ms" | `completed` at 40,133 ms | 0 |
| log_P1 | B1, no `[features.code_mode]` | "Defaults to 30000 ms" | `yielded` at 31,002 ms | 1 |
| hn_P1_v168 | B3 | "Defaults to 1800000 ms" | `completed` at 40,145 ms | 0 |

**Result.** The config key works and is a pure config lever. Also, `wait` defaults to its own
constant, 10 s (`code-mode-protocol/src/runtime.rs:16`), which no config changes.
[verified-experiment n=1 per row; verified-source]

### E-A. Compliance and yield with the hook channel, config default vs pragma

**Goal.** Under real tasks, delivered by a UPS hook, does the root (1) start a workflow, (2) keep
the cell blocked, and (3) keep the mode away from children?

**Arms.**
- **HN** (`homes/hn`, and `homes/hn2` on B2): the config default of 1800000. The mode text
  (`$C/mode/mode_hn.md`, 3,581 B) has no pragma and says: "Do not add an `// @exec:` pragma line to
  a workflow cell and never call `yield_control()` in it: this session's default exec yield is
  configured so that the cell waits for the whole workflow and returns its result in one response."
- **HP** (`homes/hp`): the 30 s default. The mode text (`mode_hp.md`, 3,431 B) puts
  `// @exec: {"yield_time_ms": 1800000, "max_output_tokens": 8000}` in the cell template.
- **Confound.** HP's text lacks the explicit `yield_control()` prohibition, so the two arms differ in
  two variables. The yield_control result below cannot be attributed to the pragma alone.

Command: `P=4 bin/batch.sh "hn:T01 hp:T01 … hn:T08 hp:T08"` (xargs -P over `run.sh`), then
`python3 -I bin/cells.py <runs>`.

| Run | Bin | Secs | WF cells | Pragma (raw input) | First WF cell | Root `wait` | Children | Root reqs | Root input tokens |
|---|---|---|---|---|---|---|---|---|---|
| hn_T00 (trivial) | B1 | 12.7 | 0 | - | - | 0 | 0 | 4 | 37,892 |
| hn_T01 | B1 | 638.5 | 1 | none | completed 547,840 ms | 0 | 25 | 7 | 178,214 |
| hn_T02 | B1 | 1149.6 | 1 | none | completed 998,315 ms | 0 | 18 | 10 | 217,576 |
| hn_T03 | B1 | 218.8 | 1 | none | completed 177,318 ms | 0 | 6 | 4 | 70,897 |
| hn_T04 | B1 | 170.7 | 1 | none | completed 151,604 ms | 0 | 5 | 3 | 45,139 |
| hn_T05 | B1 | 262.7 | 1 | none | completed 210,635 ms | 0 | 7 | 5 | 104,275 |
| hn_T06 | B1 | 381.2 | 1 | none | completed 299,144 ms | 0 | 8 | 7 | 128,812 |
| hn_T07 | B1 | 362.6 | 1 | none | completed 309,131 ms | 0 | 8 | 4 | 80,622 |
| hn_T08 | B1 | 366.8 | 1 | none | completed 324,270 ms | 0 | 6 | 4 | 66,957 |
| hn_T10 | B1 | 1123.0 | 1 | none | completed 1,039,155 ms | 0 | 18 | 8 | 153,289 |
| hn2_T03 | B2 | 201.9 | 1 | none | completed 158,316 ms | 0 | 5 | 7 | 105,782 |
| hn2_T06 | B2 | 205.3 | 1 | none | completed 174,935 ms | 0 | 6 | 4 | 71,188 |
| hn2_T09 | B2 | 282.8 | 1 | none | completed 230,393 ms | 0 | 5 | 4 | 74,772 |
| hp_T01 | B1 | 867.6 | 1 | 1800000 | completed 797,516 ms | 0 | 43 | 5 | 115,283 |
| hp_T02 | B1 | 1500 (rc=124) | 1 | 1800000 **+ `yield_control()`** | **yielded at 469 ms** | **50** | 17 | **114** | **4,011,064** |
| hp_T03 | B1 | 275.6 | 1 | 1800000 | completed 231,782 ms | 0 | 8 | 5 | 111,523 |
| hp_T04 | B1 | 151.0 | 1 | 1800000 | completed 125,875 ms | 0 | 4 | 3 | 43,709 |
| hp_T05 | B1 | 224.6 | 1 | 1800000 | completed 149,809 ms | 0 | 5 | 6 | 95,032 |
| hp_T06 | B1 | 405.5 | 1 | 1800000 | completed 368,953 ms | 0 | 7 | 3 | 65,510 |
| hp_T07 | B1 | 328.9 | 1 | 1800000 | completed 281,463 ms | 0 | 8 | 4 | 64,197 |
| hp_T08 | B1 | 408.5 | 1 | 1800000 | completed 344,413 ms | 0 | 7 | 4 | 82,436 |
| hn_T04_v168 | B3 | 203.0 | 1 | none | completed 183,988 ms | 0 | 4 | 3 | 43,673 |

**Results** [verified-experiment]:
- **Workflow started:** 21/21 substantive runs (HN 13, HP 8). The trivial T00 stayed solo (1/1)
  and answered "port 8077" in 12.7 s.
  - 0 native `spawn_agent` calls outside the runtime, and 0 root `yield_control()` in HN.
  - 220 children in total. **0 of their 1,398 requests contained the mode text.**
- **Yield, HN (config default, no pragma):** **13/13** runs blocked through the whole workflow
  (B1 9/9, B2 3/3, B3 1/1). Every workflow cell was pragma-less.
  - The longest cells were 998 s and 1,039 s, more than 16 minutes in one tool call.
  - Root input tokens: median 104,275 on B1 (range 45-218 K).
- **Yield, HP (pragma in the mode text):** the pragma was kept in 8/8 and the cell blocked in 7/8.
  - hp_T02 added `yield_control()`. It made 114 root requests and used 4.01 M root input before the
    1,500 s harness timeout. The same task in HN used 10 requests and 217,576 tokens: **18.4x** on
    one task pair.
  - This is a better pragma-retention rate than 10's message channels (26/40). The cause is not
    isolated: the channel, the wording and n all differ [inferred].
- **Fan-out cost (G5).** The largest fan-out, hp_T01 with 43 children, cost the root 5 requests and
  115 K input. That is consistent with 10's file-mode figures.

### E-B / E-C. Hook-event accounting (PreToolUse scope, child leak)

**Goal.** Which events fire where, under a real runtime?

**Command.** Aggregate `$C/homes/<arm>/hooklog.jsonl` by event and by `agent_id` presence.

```
hn  sessions 16 {('PreToolUse','child'): 1100, ('PreToolUse','root'): 9669, ('SessionStart','root'): 16,
                 ('Stop','root'): 14, ('SubagentStart','child'): 121, ('UserPromptSubmit','root'): 20}
    PTU tools {('root','collaborationlist_agents'): 8892, ('child','Bash'): 1042, ('root','Bash'): 655,
               ('root','collaborationspawn_agent'): 121, ...}
hp  sessions 8  {... ('SessionStart','root'): 8, ('SubagentStart','child'): 99, ('UserPromptSubmit','root'): 8}
hn2 sessions 3  {... ('SessionStart','root'): 3, ('SubagentStart','child'): 16, ('UserPromptSubmit','root'): 3}
```

**Results** [verified-experiment, B1 + B2]:
- **Children** fire no SessionStart and no UserPromptSubmit. SubagentStart fires once per spawn:
  121 = 121 root `spawn_agent` PTUs.
- **Child PreToolUse** carries `agent_id`. Root nested PTU has none.
- **PreToolUse never fires for `exec`/`wait` themselves** (`registry.rs:168-177`,
  `wait_handler.rs:233-239`), only for the nested calls inside the cell. So a hook cannot see or
  veto a workflow cell. It can only veto the cell's nested calls [verified-source + experiment].
- **UPS fires on steers.** UPS 20 = 16 sessions + 4 steers (the E-G workflow runs). So
  `additionalContext` is re-injected on every steer.
- **Stop.** 14 = 16 sessions minus 2 runs killed by the first, buggy steer harness.
- **PreToolUse load.** The runtime's `list_agents` poll fired PTU 8,892 times in 16 sessions. A
  codex-ultra PreToolUse hook (for example, G9 lever B) must use a narrow matcher, or it spawns a
  process per poll.

### E-D. Stdio app-server: what is picked up without a restart?

**Goal.** For a standing mode inside a long-lived daemon: which edits reach existing threads, new
threads, or only a restarted process?

**Setup.** `$C/bin/live.py BIN` on `homes/live`:
1. Thread A, turn 1.
2. Edit `config.toml`: prepend `model_catalog_json = ".../cm.json"` and append
   `[features.code_mode] default_exec_yield_time_ms = 1800000`. Edit `hooks.json`: set
   `CXU_MODE=mode_hn.md`.
3. Thread A, turn 2; then a new thread B; restart the app-server; then thread C.
4. Edit the default to 600000; then a new thread D.

Analysis: `bin/live_an.py runs/live`.

| Step | `exec` tool | Exec default | Mode developer item |
|---|---|---|---|
| A turn 1 (before edit) | no | - | no |
| A turn 2 (same thread, after edit) | no | - | **no** |
| B (new thread, same process) | **no** | - | **yes** |
| C (after restart) | yes | 1800000 | yes |
| D (new thread, default edited to 600000) | yes | **600000** | yes |

**Result.** B1 (`runs/live`) and B2 (`runs/live_b2`) are identical [verified-experiment, n=1 per
binary]:
- **Existing threads** keep their hook config.
- **New threads** pick up hooks.json and `[features.code_mode]` keys. Each thread/start re-runs
  `load_with_overrides` (`app-server/src/request_processors/thread_processor.rs:1458`)
  [verified-source].
- **The model catalog** is picked up only after a restart. It is cached per process
  (`app-server/src/model_catalog.rs:64-105`) and reloaded only on account invalidation
  [verified-source].

### E-E. Scratch managed daemon: same question, with the real daemon code path

**Goal.** Check E-D on `--managed-daemon` over its WebSocket-on-UDS control socket.

**Command.** `$C/bin/dmn.py B2`. The script refuses to run unless
`readlink(homes/dmn/app-server-control/app-server-control.sock)` equals
`/tmp/codex-daemon-1000/sha256(<that path>)` = `5545775c…b096`, and is not one of the two user
hashes. That check uses `app-server-transport/src/transport/unix_socket.rs:354-368`.

**Output** (`logs/dmn_b2.log`):
```
daemon 1 pid 691072 socket -> /tmp/codex-daemon-1000/5545775c6d28fb46a38dc02d85ac85a7e9da43fb01cb16e57283a94a95e3b096 expected True
thread A ... completed True
edited config.toml + hooks.json
thread B ... completed True
daemon 1 exited 0
daemon 2 pid 691516 socket -> ...5545775c... expected True
thread C ... completed True
```

| Thread | `exec` | Default | Mode |
|---|---|---|---|
| A | no | - | no |
| B (after edit, same daemon) | no | - | yes |
| C (after SIGTERM + restart) | yes | 1800000 | yes |

**Result.** The daemon code path behaves like stdio app-server [verified-experiment, n=1, B2]. The
socket was gone after exit.

**Accuracy of a TUI source comment.** `tui/src/daemon_startup.rs:139` says "File settings and
defaults belong to the daemon until it restarts". That holds for the catalog only. Hooks and
features follow the next new thread.

TUI attach rules [verified-source `tui/src/daemon_startup.rs:61-124`]. These make the TUI detach
from the daemon: `--no-daemon`, `--profile`, a non-boolean `-c`, `--dangerously-bypass-hook-trust`
and `--strict-config`. Config.toml content does not. So a standing mode must live in config.toml,
hooks or a plugin, never in launch flags, or the TUI loses its daemon.

### E-F. Feature route: code mode enabled without a restart (new)

**Goal.** Can code mode itself, not just its tuning, be turned on for the next thread with no
restart? `requested_tool_mode` falls back to `Feature::CodeMode` when the catalog entry has no
`tool_mode` (`core/src/tools/mod.rs:66-76`) [verified-source].

**Command.** `$C/bin/feat.py BIN LABEL` on `homes/feat`, which has no catalog and no code mode:
1. Thread A ("Reply with exactly: OK-A").
2. Append to config.toml:
   ```toml
   [features.code_mode]
   enabled = true
   default_exec_yield_time_ms = 1800000
   ```
3. Thread B on the same process.
4. Restore config.toml.

Analysis: `bin/live_an.py runs/feat_<label>`, and `bin/reqdiff.py` against the catalog route's
thread C of E-D.

```
01a1d345-c144 None    ['exec_command','write_stdin',...,'update_goal']             # A: 11 tools
01a1d345-cbef 1800000 ['exec','wait','exec_command','write_stdin',...,'update_goal'] # B: 13 tools
rpc.jsonl: {"method":"warning","params":{"threadId":"01a1d345-cbef-…","message":"Code Mode is enabled in configuration,
  but model `global.openai.gpt-6.1-sol` does not advertise Code Mode support. This may degrade model performance. …"}}
reqdiff (feature B vs catalog C): tool exec same 3996 3996; tool wait same 1391 1391; every other tool same;
  base-instructions developer item 22163 vs 22163 bytes
```

**Result** [verified-experiment, n=1 each on B1, B2 and B3, all identical]:
- The feature route is picked up by the next new thread with no restart.
- The request is identical to the catalog route's: same tool set, and byte-identical `exec`/`wait`
  JSON.
- The only cost is one `warning` notification per thread. 09 saw it land in the TUI F2 panel.

### E-G. Steering a blocked cell (InstantInterrupt)

**Goal.** A blocked cell holds the turn for the whole workflow. Is user input then deferred until
it finishes (the trade-off assumed when choosing "block")?

**Source** [verified-source]:
- `core/src/session/mod.rs:4309-4313` creates a `preempt` token when `Feature::InstantInterrupt`
  is on ("Preempt responses and yield foreground code-mode observations on new user input",
  UnderDevelopment, `default_enabled: true`).
- `core/src/session/input_queue.rs:314-326` `watch_user_input` cancels it on pending user input.
- It is passed to `exec` (`core/src/tools/code_mode/mod.rs:145-152`) and to `wait`
  (`wait_handler.rs:148`).

**App-server runs.** `$C/bin/steer.py BIN LABEL on|off`, stdio app-server on `homes/live`
(default 600000):
- the prompt asks for one pragma-less cell doing a 90 s `setTimeout`, then `echo steer-cell-done`;
- at +30 s it sends `turn/steer {threadId, expectedTurnId, input:"Steer: also include the word
  BANANA in your final answer."}`;
- arm `off` sets thread/start `config: {"features.instant_interrupt": false}`.

Analysis: `bin/steer_an.py`.

| Run | Bin | Steer at | Cell initial response | Cell ended | Root calls after | Final |
|---|---|---|---|---|---|---|
| on1 | B1 | 30.0 s | **yielded 30.0 s** | 94.6 s | wait ×2 | "steer-cell-done … BANANA" |
| off1 | B1 | 30.4 s | completed 94.6 s | 94.6 s | none | "steer-cell-done … BANANA" |
| on2b | B2 | 30.3 s | **yielded 30.3 s** | 93.9 s | wait ×1 | same |
| off2b | B2 | 30.0 s | completed 93.2 s | 93.2 s | none | same |
| on3 | B3 | 30.4 s | **yielded 30.4 s** | 96.0 s | wait ×3 | same |

**Steer during a long `wait`.** `bin/steer_wait.py` asks for a pragma `yield_time_ms: 2000` cell
of 120 s, then `wait(yield_time_ms: 600000)`, and steers at +40 s.

| Run | `wait(600000)` started | Returned | Next waits | Final |
|---|---|---|---|---|
| steerw_v1 (B1) | 11.6 s | **40.1 s** (steer 40.1 s) | 60000, 60000 | "steer-cell-done. BANANA" |
| steerw_b2 (B2) | 11.5 s | **40.1 s** (steer 40.1 s) | 50000, 50000 | same |

**TUI.** `$C/bin/tui_steer.sh B2 b2` runs a tmux 200x50 session
`CODEX_HOME=homes/tui codex --no-daemon --dangerously-bypass-hook-trust` (default 600000). It types
the same prompt, then the steer at +31 s. Trace: `4.6 code_cell_started`,
`31.0 code_cell_initial_response yielded`, `94.7 code_cell_ended completed`. The pane ends with
`• Ran echo steer-cell-done … • It printed steer-cell-done. BANANA`.

**Real workflows.** `$C/bin/steer_wf.py codex wfa T03 hn_P2 60` and `wfb T06 hn_P3 60`, on
`homes/hn`, steer at +60 s with "…also include the word BANANA and the number of sub-agents the
workflow ran". Root tokens come from `bin/tok.py`.

| Run | Cell 1 | Workflow | Root calls after steer | Root reqs / input | Unsteered baseline | Final |
|---|---|---|---|---|---|---|
| wfa (T03) | yielded 60.1 s | completed in background at 250.3 s, 7 children | 15 `wait` (1 s and 10 s), 3 `exec_command` (reading `.cxu/runs/*/out`, `git diff`) | 21 / 357,775 | hn_T03: 4 / 70,897 (**5.0x**) | "…BANANA — the workflow ran **7 sub-agents**" |
| wfb (T06) | yielded 60.1 s | completed at 350.9 s, 7 children | 23 `wait` | 26 / 410,687 | hn_T06: 6 / 128,812 (**3.2x**) | "BANANA. The workflow ran **7 sub-agents**" |

**Results** [verified-experiment; n=1 per arm per binary, n=2 workflows]:
- **A steer preempts a blocked `exec` or a long `wait` within 0.1 s**, on B1, B2 and B3. With the
  feature off, the steer is held until the cell completes, then honoured.
- The cell keeps running after the yield. The workflow completes, because the turn stays active,
  so nested calls keep dispatching (compare 09's idle-thread stall).
- **After the steer the model drops back into polling.** It made no attempt to re-block with a
  long `wait`, which costs 3-5x the root tokens. The mode text could tell it to resume with
  `wait({cell_id, yield_time_ms: 1800000})`. That is untested; a later steer would still preempt
  it [inferred from the steer-during-`wait` rows].
- The first workflow-steer attempt (`runs/steer_wf?_bad`) mis-reported "turn completed at +70 s".
  A child thread's `turn/completed` arrives on the same connection, and the harness then killed
  the app-server mid-workflow. Fixed by filtering on the root `threadId` (E-I).

### E-H. Version drift: the user's daemon auto-updated during this session

**Observation (passive).** `ls --time-style=full-iso ~/.codex/packages/app-server-daemon/releases/`
and `readlink /proc/<pid>/exe`:
```
0.167.2-x86_64-unknown-linux-musl   2026-11-12 12:31:03
0.168.0-x86_64-unknown-linux-musl   2026-11-13 17:40:24
1824   …/0.168.0-…/bin/codex app-server daemon pid-update-loop   (started Nov 12 15:24, re-exec'd)
708063 …/0.168.0-…/bin/codex app-server --listen unix:// --analytics-default-enabled --managed-daemon  (started Nov 13 17:40:24)
/tmp/codex-daemon-1000/712bbf6b… recreated 17:40:25, 471d08f8… recreated 17:40:28
```
Report 12 saw 0.167.1 auto-update to 0.167.2. This is a second auto-update in about two days. So
codex-ultra will be exercised against versions nobody tested, and the daemon restarts underneath
running sessions (11 E13: turns drained, blocking calls cut, then a `daemon_recovery` turn)
[verified-experiment, passive, n=1].

**Re-checks on B3 (0.168.0), scratch homes only:**

| Check | Result |
|---|---|
| E0 config default, pragma-less 40 s cell (`hn_P1_v168`) | completed at 40,145 ms, 0 waits |
| E-F feature-route pickup (`feat_v168`) | A has no exec; B has exec + wait, default 1800000, 1 warning |
| E-G steer preemption (`steer_on3`) | yielded at 30.4 s, the steer instant |
| E-A HN workflow T04 (`hn_T04_v168`) | no pragma, cell completed at 183,988 ms (blocked), 0 waits, 4 children, 0/28 child requests with mode text, root 3 requests / 43,673 input (B1 hn_T04: 3 / 45,139) |

### E-I. Incidental findings and harness traps

- **Invalid hooks.json disables every hook silently** [verified-experiment, n=2: B1 `dmn_bug_v1`,
  B2 `dmn_bug_b2`].
  - A truncated (empty) `homes/dmn/hooks.json` produced only a hooks/list warning,
    `failed to parse hooks config …/hooks.json: EOF while parsing a value at line 1 column 0`.
  - The turns completed normally with no mode text. With the file repaired, `dmn_b2` listed all 5
    hooks.
  - Whether the TUI surfaces this warning prominently was not checked.
  - A codex-ultra installer must validate the JSON it writes and check hooks/list afterwards. Any
    tool or user that corrupts the shared file also silently turns off agentmemory's hooks.
- **The trace strips the pragma.** `code_cell_started.source_js` has the `// @exec:` line removed.
  Only the model's `custom_tool_call.input` has it.
  - My first analysis therefore counted hp_T01 as pragma-less, yet it blocked for 797 s with a 30 s
    default.
  - Any analysis of pragma compliance must read the raw input. Report 10's counts come from the
    raw input (it reports rewritten values such as `1000`), so they are unaffected [inferred].
- **App-server client traps:**
  - Child threads emit `turn/completed` and items on the root's connection, so filter on `threadId`.
  - `select()` on the pipe followed by buffered `readline()` loses lines already in Python's buffer.
    This is what caused an apparent 0.167.2 "turn never completed" (`live_b2` step A2, which really
    completed about 2.5 s after the edit). Use a reader thread.
- **`codex app-server --code-mode-host <URL>`** ("Connect to a remote code-mode host instead of
  starting a local host") exists in `codex app-server --help` on B1 and B3. 06:72 says the host
  "is found only by file location … No config or env override exists". That is true for the TUI
  and exec, but not for app-server [verified-experiment]. It was not exercised.
- **Process model.** Every `codex exec` and app-server run spawned its own
  `…/standalone/releases/0.167.1-…/bin/codex-code-mode-host` child, seen in `ps` [verified-experiment].

---

## 3. Prototype

**Where:** `/tmp/cxu-scratch-critic2/`. Everything here is scratch; nothing was installed.

| Piece | Path | What it is |
|---|---|---|
| Runtime | `proto/runtime.js` | Copy of report 10's CC-compatible runtime (agent / parallel / pipeline / phase / journal / resultFiles), loaded by the one-line `exec_command cat` + `AsyncFunction` loader. |
| Mode text | `mode/mode_hn.md` | The standing-mode instructions. They contain the cell template with no pragma and the explicit "no pragma, no `yield_control()`" rule. A sub-agent preamble tells children to ignore it. |
| Hook | `hooks/mode_hook.py` | One command hook for all events. It logs to `$CXU_LOG`, and on UPS injects `$CXU_MODE` as `additionalContext`. |
| Home builder | `bin/mkhome.py DEST ARM [extra.toml]` | Scratch home: user config minus MCP and hooks, `memories=false`, multi_agent_v2 code-mode settings, trusted workdirs, own hooks.json. |
| Config | `homes/hn.extra.toml` | `[features.code_mode] default_exec_yield_time_ms = 1800000`. Use it with `catalogs/cm.json` (catalog route), or add `enabled = true` (feature route). |
| Clients | `bin/run.sh`, `bin/batch.sh`, `bin/live.py`, `bin/dmn.py`, `bin/feat.py`, `bin/steer.py`, `bin/steer_wait.py`, `bin/steer_wf.py`, `bin/tui_steer.sh` | exec harness; stdio and managed-daemon config-pickup probes; steer probes (app-server, TUI via tmux, real workflow). |
| Analysis | `bin/cells.py`, `bin/live_an.py`, `bin/reqdiff.py`, `bin/steer_an.py`, `bin/tok.py` | Trace readers. They take the pragma from raw model input, and attribute root/child by `agent_path`. |

**How to run:**
```
C=/tmp/cxu-scratch-critic2
python3 -I $C/bin/mkhome.py $C/homes/hn hn $C/homes/hn.extra.toml
ARM=hn TASK=T03 $C/bin/run.sh                          # one standing-mode workflow run (exec)
python3 -I $C/bin/cells.py hn_T03                       # blocked? pragma? children? leak? tokens
python3 -I $C/bin/steer_wf.py codex demo T03 hn_P2 60   # same task, steered at +60 s, over app-server
python3 -I $C/bin/steer_an.py demo
```

**What it proves:**
1. A standing mode built from **one UPS hook, one config key and code mode** runs real CC-style
   workflows on every substantive prompt (21/21). The cell stays blocked for up to 17 minutes
   without any pragma (13/13), and the mode never reaches children (0/1,398).
2. The user can still steer mid-workflow, and the steer is honoured without losing the workflow.
3. All of these config edits take effect on the next new thread of a running daemon, with no
   restart, if code mode is enabled by the feature route: the hook, the yield default and code
   mode itself.

**Limits:**
- UPS injects the full 3.6 KB mode text on every prompt and every steer. 12's design is the right
  shape: full text from SessionStart once per context window, then sparse UPS reminders.
- The prototype has no toggle and no trust bootstrap. 12 covers both.

---

## 4. Implications for the architecture choice

**What the round-2 evidence now settles:**
- **In-session code mode (a) is viable as the default.** Its two blocking problems are solved by
  configuration, not by model compliance:
  - the yield: `default_exec_yield_time_ms` (E0, E-A);
  - turn hostage: `instant_interrupt` steering (E-G).

  Its remaining weaknesses are those 11 lists:
  - Esc kills the cell (the children survive);
  - a daemon restart or update cuts it, which E-H shows really happens;
  - there is no detached survival;
  - nested calls stall on an idle thread, so an un-blocked, yielded design needs a turn running.
- **The MCP/app-server-hosted runtime (b)** is the only option that survives Esc, TUI exit and
  daemon restarts, and it has CC-like background notifications (11).
  - Costs: one server per thread, spinner-only progress, the socket/queue delivery matrix, and an
    `outputSchema`/`toolOutput` contract that is untested on OpenAI (G8).
  - A shell-launched engine also cannot sandbox its workers (13), so (b) must be MCP-hosted, not
    shell-nested.
- **An external driver (c)** gives full control, but it is outside the user's session. It fits CI
  or headless batch only.

**Recommended:** a hybrid (d) [inferred from E-A through E-H plus 09-13]:
1. **Default path: in-session code-mode runtime.**
   - Enable it with `[features.code_mode] enabled = true` and `default_exec_yield_time_ms` (for
     example 1800000) in config.toml.
     - The feature route needs no restart and produces the same request as the catalog route, at
       the cost of a per-thread warning.
     - The catalog route needs a daemon restart and is silent.
     - Choose by whether the warning is acceptable.
   - Load the runtime with 10's loader (b).
   - Deliver the mode text with hooks, per 12: full text on SessionStart (startup, resume, clear,
     compact), toggles and sparse reminders on UPS. Hooks do not leak to children (E-B/C), whereas
     `developer_instructions`, `AGENTS.md` and skills do (10).
   - Tell the model never to write a pragma or `yield_control()`, and after a steer to resume with
     `wait({yield_time_ms: <large>})`.
2. **Background path: an MCP server** from the same plugin (`workflow_start` + detached journaled
   runner + socket notification, per 11). Use it for runs the user wants to survive Esc, TUI exit
   or daemon updates, and for runs longer than the yield cap.
3. **Standing-mode mechanism.**
   - Ship it as a plugin, with hooks plus a skill plus the MCP server, and trusted hashes computed
     offline (12).
   - Put the config keys in `config.toml`, never in launch flags, so the TUI keeps its daemon
     (E-E).
   - Changes apply from the next new thread. Only a catalog change needs
     `codex app-server daemon restart`.
4. **Guards.**
   - Validate hooks.json after writing it (E-I).
   - Keep codex-ultra's PreToolUse matcher narrow (E-B).
   - Use G9 lever B or C for recursion. Do not rely on lever A alone (09).
   - Pin a version check, because the daemon auto-updates (E-H).

**Risks that remain in the recommended path:**
- `instant_interrupt` is UnderDevelopment, so its default or behaviour may change in any
  auto-update.
- `default_exec_yield_time_ms` applies to *every* pragma-less cell in the session, not only
  workflow cells. A non-workflow cell that hangs will block the turn for up to 30 minutes unless the
  user steers or presses Esc [inferred from source].
- Steering turns a blocked workflow back into a polling one (3-5x root tokens) unless the mode text
  fixes the re-wait.

---

## 5. Remaining open questions

1. **G8 (OpenAI direct provider).** Strict tool schemas, plaintext function args, code-mode
   `exec` and `toolOutput` turn/start are all untested off Bedrock.
2. **Real-home install (G7 and G6).** The plugin with computed trust hashes has never been installed
   into the user's real home and exercised against the real 0.168.0 daemon alongside agentmemory.
   That needs the user's consent.
3. **Daemon restart or auto-update mid-cell.** What happens to a blocked code-mode cell, and do its
   children survive or get re-run by `daemon_recovery`? 11 E13 covers only MCP calls, n=1.
4. **Re-blocking after a steer.** Will the model follow a "resume with a long `wait`" instruction?
   Measure tokens and compliance with n≥5.
5. **Hook channel under compaction.** 12 reports that SessionStart{compact} re-injection survives
   compaction. This critique's UPS-only prototype was not compaction-tested, and 10's "compaction
   does not change this" applies to per-request-prefix channels only.
6. **Arm confound in E-A.** Is `yield_control()` avoidance due to the config default or to the
   explicit prohibition? Run HN-text-without-prohibition and HP-text-with-prohibition, n≥10 each.
7. **Over-trigger rate with the hook channel.** Only 1 trivial prompt was tested here. 10 measured
   about 20% (CI 6-51%) on other channels.
8. **Quality.** No experiment in rounds 1-2 shows that workflow answers are better than solo
   answers on the same task. Every metric so far is compliance and cost.
9. **`instant_interrupt` stability, and `--code-mode-host <URL>`.** Track the former across
   auto-updates. The latter is an unexplored hosting option: a shared remote host could outlive
   daemon restarts.
10. **0.168.0 coverage.** Only E0, E-F, E-G and one E-A run were re-checked on B3. The G3, G4, G9
    and G10 results from 09-13 have not been re-run on 0.168.0.
