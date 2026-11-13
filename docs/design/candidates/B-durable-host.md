# Candidate B: durable host engine

Status: candidate (angle B). Date: 2026-11-13. Built against Codex 0.167.1 with Bedrock `global.openai.gpt-6.1-sol`.

Evidence grades:
- `[verified-experiment]`: a report section, or Appendix A E-B1 to E-B6 (run in `/tmp/cxu-scratch-design-B-durable-host/`).
- `[verified-source]`: a file:line under `/tmp/cxu-src/codex/codex-rs` (v0.167.1).
- `[inferred]`: not yet tested.

Decisions the user should confirm are marked **[confirm]** and collected in §12.

## 0. Summary

Each workflow is a detached, journaled run of a runner process, `cxu-run`.
- **Launch.** A thin stdio MCP server, `cxu-mcp`, launches the runner with setsid, outside any tool sandbox.
- **Workers.** Ephemeral threads on a private stdio `codex app-server` that the run owns. They use a dedicated worker CODEX_HOME with no MCP servers, no hooks and no collaboration tools.
- **Root model.** It calls `workflow_start/wait/status/steer/cancel/result/list`.
- **Completion.** A CC-style `<task-notification>` arrives over the daemon socket as `turn/start{toolOutput}`. If the thread is unloaded, `codex queue` delivers it instead.
- **CC scripts.** They run unmodified in a frozen `node:vm` realm, with CC-identical cache keys.
- **Discipline is enforced in code**, not prose:
  - an evidence-union claim schema;
  - an auditor that checks every "verified" claim against the worker's own `commandExecution` stream and the file system;
  - a Gate that the runtime appends: independent verifiers that re-run the experiments, plus a completeness critic.
- **Standing mode.** A plugin (hooks, skill, MCP server) whose hook trust is computed offline.

B is the only shape found that survives Esc, TUI exit and the daily daemon auto-update (report 11 E10/E13). It also uses no UnderDevelopment features.

## 1. Components

| # | Component | Size | Why it must exist |
|---|---|---|---|
| C1 | `cxu-mcp`, a stdio MCP thin client (node) | ~350 LOC | The only surface the model sees. It is stateless, so Codex's one-process-per-thread model costs nothing. |
| C2 | `cxu-run`, a detached runner (node) | ~900 | Owns one run: the vm host, agent/parallel/pipeline, journal and resume, delivery. |
| C3 | App-server worker client | ~200 | Starts one private `codex app-server` per run; workers are its threads. |
| C4 | Auditor + Gate | ~300 | Discipline by construction (§5). |
| C5 | `ultra_hook.py` (python) | ~300 | Mode cadence, toggles and the run digest. A port of the verified report-12 prototype. |
| C6 | `SKILL.md` + the `cxu.*` stdlib | ~17 KB + ~250 | The authoring reference and the discipline patterns (§4). |
| C7 | `cxu` CLI (node) | ~250 | watch/runs/show, install/uninstall/doctor, eval. |

There are no other moving parts:
- no daemon of our own (a runner lives for one run, then exits);
- no database (plain files plus flock);
- no code-mode.

## 2. Execution engine (item 1)

### 2.1 Where scripts run

1. On `workflow_start`, `cxu-mcp` writes `runs/<id>/{run.json,script.js,args.json}`.
2. It spawns `node cxu-run.mjs <dir>` with `detached:true`, which gives the runner a new session.
3. On shutdown, Codex kills only the MCP server's process group (`rmcp-client/src/stdio_server_launcher.rs:355,640-664`), and the daemon kills a single pid (`pid.rs:441-456`).
4. So the runner outlives the MCP server, the TUI and the daemon [verified-experiment, report 11 E10, E13].

Worker sandboxes also work. The runner descends from the unsandboxed MCP server, so the daemon dir has mode 0700 and the sandbox builds. Report 13 V8 ran an MCP-hosted inner read-only sandbox 4/4 [verified-experiment].

**State** lives outside `~/.codex` and outside the hashed plugin cache, under `~/.local/state/codex-ultra/<sha256(realpath CODEX_HOME)[:12]>/`:
- `runs/<id>/` holds:
  - `run.json`: spec, status, pid+starttime, root threadId, idempotency key;
  - `journal.jsonl`, in CC format;
  - `agents/<n>-<label>.jsonl`: the raw worker item stream;
  - `claims.jsonl`, `inbox/`, `result.json`, `notification.txt`, `delivered`, `acked`, `worktrees/`.
- `index/<threadId>.json`
- `slots/*.lock`
- `worker-home/`
- `doctor.json`
- `preconditions/<repo>.jsonl`

### 2.2 CC scripts run unmodified

- **Meta.** `export const meta = <literal>` is found by a compile-only shortest-prefix search (`new vm.Script('('+lit+')')`, never executed). The literal is then evaluated in an empty realm with code generation off.
- **Body.** `export` is stripped and the body runs as `(async function(){'use strict'; …})()`, so top-level await and return work.
- **Realm.** `vm.createContext({}, {codeGeneration:{strings:false,wasm:false}})`.
  - Intrinsics are frozen.
  - `Date.now`, `Math.random` and `new Date()` throw (report 01 §1-2 semantics).
  - Globals: `agent, parallel, pipeline, workflow` (one nesting level), `phase, log, console, budget, args, setTimeout, clearTimeout`, plus B's `cxu`.

E-B5 ran an unmodified CC-format script [verified-experiment]:
- a meta literal with `}` inside a string parsed correctly;
- parallel and pipeline worked;
- `Date.now` was blocked;
- `new Function` raised EvalError;
- prototype mutation raised TypeError.

Full API parity is [inferred] until the M0 differential suite passes. The `new Date()` shim is not written yet.

### 2.3 agent()

Each call runs this sequence:
1. Take a run slot and a global slot (§7).
2. `thread/start{cwd, sandbox, approvalPolicy:"never", ephemeral:true, model?}`.
3. `turn/start{input:[harness frame + prompt], outputSchema?, effort?}`.
4. Stream items into `agents/<n>.jsonl` until `turn/completed`, split by threadId (report 11 pattern; E-B1).

Server requests such as request_user_input get `decline`. The only valid answers are accept, acceptForSession, decline and cancel (report 13).

- **Sandbox (D5).** Default `read-only`, cwd = the repo. `isolation:'worktree'` gives `workspace-write` in a `git worktree add --detach` with the uncommitted diff applied. The worktree is pruned at run end.
- **Model aliases (D4) [confirm].** `opus/sonnet/haiku` map to the user's model at effort `xhigh/high/low`. Other strings pass through.
- **Worker home.**
  - It is regenerated per run from the user's `config.toml`, so model and provider changes carry over.
  - Removed: `mcp_servers`, `hooks`, `plugins`, `marketplaces` and `hooks.state`.
  - Added: `memories=false`, `[agents] enabled=false` and `approval_policy="never"`.
  - Trusted projects are copied over.
- **Workers are leaves by config.** `[agents] enabled=false` removes every `collaboration.*` tool [verified-experiment E-B4 n=2; `core/src/config/mod.rs:4108-4112`, `core/src/tools/spec_plan.rs:735-748`]. `[features] multi_agent=false` does not (E-B4).
- **No thread cap.**
  - 10 parallel workers ran on one private app-server (report 11).
  - That is above `DEFAULT_AGENT_MAX_THREADS=Some(6)` (`core/src/config/mod.rs:260`).
  - The reason: `reserve_spawn_slot` applies the cap only to collab spawns (`core/src/agent/registry.rs:98-110`) [verified-experiment + verified-source].
- **Fresh-home race.** Concurrent app-servers on a fresh CODEX_HOME failed 3/4 with `failed to initialize sqlite state runtime`. On an initialized home all 4/4 started [verified-experiment E-B3].
  - The installer therefore initializes `worker-home` once, sequentially.
  - On that error, the runner retries the spawn under `flock(worker-home/.init.lock)`.

### 2.4 Schemas, journal, resume, budget

- **Schemas.**
  - `outputSchema` is passed to the provider only as an accelerator. For OpenAI it is strictified: all properties required, `additionalProperties:false`, optional becomes nullable.
  - The runner always re-validates with its own validator (from `runtime.js`).
  - On failure it sends a repair turn on the same thread: `[structured-output-enforce] <errors>`. After 5 failed repairs, `agent()` returns `null` (CC semantics, report 01).
  - So correctness never depends on the provider's schema support.
  - Bedrock honoured an `anyOf` evidence union [verified-experiment E-B1 n=1]. Direct OpenAI (G8) is [inferred].
- **Journal and resume.** These parts are ported from `runtime.js`:
  - the journal;
  - the cache key `"v2:"+sha256(prev\0prompt\0canon(opts))` over `[schema, model, effort, isolation, agentType, disallowedTools, bashCommandClamp]`;
  - lane forks;
  - longest-prefix resume.

  The offline suite passed 20/20. Against CC, sha256 showed 0 mismatches in 209 samples and lane keys 0 mismatches in 350 checks [verified-experiment E-B6]. `workflow_start{resume_from}` replays the unchanged prefix.
- **Budget.** `budget` exposes CC-compatible read-only counters: input tokens, output tokens, agents and wall time. The hard cap is 1000 agents per run.

## 3. Standing mode (item 2)

The plugin is `codex-ultra@codex-ultra`, served from a local marketplace at `~/.local/share/codex-ultra/marketplace`. It contains:
- `hooks/hooks.json` + `ultra_hook.py`;
- `skills/ultra/SKILL.md`;
- `.mcp.json`: `{"mcpServers":{"cxu":{"command":"node","args":["<abs>/engine/current/cxu-mcp.mjs"],"env_vars":["CODEX_HOME"],"tool_timeout_sec":1800,"default_tools_approval_mode":"approve"}}}`.

Plugin entries deserialize into the full `McpServerConfig` (`codex-mcp/src/plugin_config.rs:~184`). `env_vars` (`config/src/mcp_types.rs:399`) is needed because the MCP env whitelist omits CODEX_HOME (`rmcp-client/src/utils.rs:163-175`) [verified-source].

**D2: engine code lives outside the plugin**, in `~/.local/share/codex-ultra/engine/<ver>/` with a `current` symlink.
- Engine updates do not change the plugin content hash, so hook trust survives them.
- Running runners keep their pinned directory. This matters because a plugin update deletes the old cache dir (report 12 E9).

| When | Channel | Injected text |
|---|---|---|
| SessionStart startup/clear/fork/compact, mode on | hook additionalContext with `additionalContextLimit=0` (report 12 E11: needed for the 17.5 KB skill) | FULL, the skill (once per context window), and a digest of active/unread runs for this thread |
| SessionStart resume | hook | only the unread-runs digest (history is intact) |
| UserPromptSubmit | hook | SPARSE every 10 prompts **[confirm]**; EXIT once after off; KEYWORD turns the mode on for one turn on `ultracode` (CC's quote- and path-aware matcher); a one-line digest while a result is unacked |
| typed `ultra on\|off\|status\|default on\|off\|runs\|stop <id>` | UPS `block` with a reason | costs 0 model tokens (report 12 E9); `runs` shows the progress table; `stop` writes `inbox/cancel` |
| SubagentStart | hook | CHILD: "You are a sub-agent: do not call cxu workflow tools; return evidence-graded findings." |
| workers | runtime harness frame only | `[Workflow harness — computed task]` plus the evidence contract; the worker home has no hooks, MCP or plugins |
| always | MCP tool descriptions | the opt-in rule: use only when the user asks or ultra mode is on |

FULL reads roughly: "Ultra mode is on: optimise for the most exhaustive, correct answer; token cost is not a constraint. On substantive tasks:
1. scout inline with real commands;
2. then `workflow_start` (it runs in the background; end your turn and you will be notified);
3. then act on the Gate verdict and the critic's gaps.

Work solo only on conversational or trivial turns."

SPARSE and EXIT mirror CC (report 02). FULL is wrapped in `<multi_agent_mode>` and the skill in `<ultra_orchestration_reference>` (report 12 prototype).

- **Persistent vs one-turn.**
  - `ultra default on|off` is persistent (`PLUGIN_DATA/default`).
  - `ultra on|off` applies to the root session.
  - The `ultracode` keyword applies to one turn.
  - Profiles and `developer_instructions` were rejected: they detach the TUI from the daemon and leak into children (reports 04, 12).
- **Child isolation.** Hook context reached 0 of 1,398 child requests (report 14). Workers get nothing from the user's home.
- **agentmemory coexistence.**
  - It is a separate plugin source.
  - The memory-consolidation agent is filtered out: transcript_path is null and the cwd basename is `memories`/`memories_v2` [verified-experiment report 12 E10].
  - The installer only appends its own `[hooks.state]` rows and diff-asserts that no other line changed.
  - Workers never load agentmemory.
- **Trust without `--dangerously-bypass-hook-trust`.**
  - The installer computes `trusted_hash` and `trusted_content_hash` with the report-12 algorithms (reproduced 13/13 and 6/6).
  - It writes `[hooks.state."codex-ultra@codex-ultra:hooks/hooks.json:<event>:<i>:<j>"]`.
  - A self-check is mandatory. An untrusted plugin's skill still loads, so a broken install *looks* on (report 12 E9).

## 4. Workflow authoring: skill and stdlib (item 3)

`skills/ultra/SKILL.md` is ≤17.5 KB. It is our own text, modelled on CC's ~17 KB workflow-authoring skill (reports 01-02). Sections:
1. When to use it, and the mode rules.
2. The API: CC-compatible `agent/parallel/pipeline/workflow/phase/log/budget/args`, plus B extensions: `cxu.*`, `opts.isolation`, `meta.discipline`, the `scout` parameter, `resume_from`, `plan_only`.
3. Gotchas:
   - a failed agent returns `null`, and `parallel` yields nulls;
   - no Date or random;
   - after an edit, the cache re-runs only from the change onward;
   - workers are read-only leaves with no MCP;
   - prompts must be self-contained.
4. The evidence contract.
5. Quality patterns, with code.
6. Chained single-phase recipes: Understand, Design, Review, Research, Migrate.
7. Background etiquette: end the turn after start, read the Gate, then steer, cancel or resume.
8. Two worked examples.

The stdlib global `cxu` (~250 LOC) is built entirely on `agent()`, so everything it does is journaled and resumable.
- `cxu.CLAIMS`: the evidence-union schema (§5).
- `cxu.scout(task,{n:3})`: three read-only scouts with distinct lenses (code map, tests/build, history/docs). They return CLAIMS, which are merged and deduplicated.
- `cxu.verify(claims,{batch:5})`: independent verifiers.
  - Each gets a fresh worktree and only the claim text; the author's command and output are withheld.
  - Each is told to refute first and must run commands. Effort is xhigh.
- `cxu.critic(task,result,ledger)` returns `{verdict:complete|incomplete, gaps:[{gap,why,next_step}]}`.
- `cxu.untilDry(roundFn,{maxRounds:6,key})` repeats until a round adds nothing new (deduplicated by key against everything seen). It returns `{items,rounds,exhausted}` and never caps silently.
- `cxu.judgePanel(cands,{judges:3,rubric})`: independent judges. The majority wins and dissent is recorded.
- `cxu.precondition(name,cmd)`: a check that is re-run between phases (§5).

```js
const facts = await cxu.scout(args.task)
const plan  = await agent(`Plan: ${args.task}\nFacts: ${JSON.stringify(facts)}`, {schema: PLAN})
const found = await cxu.untilDry(seen => agent(`Find defects not in ${JSON.stringify(seen)}`, {schema: cxu.CLAIMS}))
return {plan, findings: found.items}   // runtime appends the Gate (verify + critic)
```

## 5. Discipline by construction (item 4)

**`cxu.CLAIMS`** is an array of `anyOf` members keyed by `grade`. Every member has `additionalProperties:false` and all fields required:
- `verified-experiment {id,claim,command,output,exit_code}`
- `verified-source {id,claim,file,line,quote}`
- `inferred {id,claim,why_not_verified,check}`

**Auditor.** It is deterministic and runs after every agent turn whose output contains CLAIMS.
- **`verified-experiment`** — the auditor:
  1. unwraps `/bin/bash -lc <arg>`, quoting-aware (E-B1 shows the claimed command arrives re-quoted inside the wrapper);
  2. requires a `commandExecution` item in *this worker's* stream with the same inner command;
  3. requires the claimed `output` to be a substring of `aggregatedOutput`;
  4. requires `exitCode == exit_code`.

  E-B1 showed these fields exist and the cross-check matched [verified-experiment; `app-server-protocol/src/protocol/v2/item.rs:354-389`].
- **`verified-source`** — it reads `file:line±2` and requires the quote. E-B1 matched.
- **On failure:**
  1. one repair turn: "c3 cites a command you did not run / output differs: run it or downgrade";
  2. if that fails, the claim is auto-downgraded to `inferred` with `why_not_verified:"audit-failed"`.
- Every outcome goes to the `claims.jsonl` ledger.

**Gate.** The runtime appends it after the script returns. It can only be skipped with `meta.discipline:'off'`, and that marks the notification `UNGATED`.
1. **Extract.** If the result has no CLAIMS, an extractor agent rewrites it as claims. Every `verified-*` claim needs an `evidence_ref` to a ledger entry; otherwise it becomes `inferred`.
2. **Re-check.** All `verified-source` claims are re-checked deterministically. Every `verified-experiment` claim goes through `cxu.verify`. Nothing is sampled; any truncation is counted and reported. A verifier with zero `commandExecution` items is forced to `inconclusive`.
3. **Critic.** `cxu.critic(args.task || meta.description, result, ledger)`.
4. **Status.** One of `completed | completed-with-refutations | incomplete | replan-needed | failed | cancelled`. The counts and gaps go into the notification.

**Re-plan.**
- `cxu.precondition` checks re-run between phases via `codex sandbox -c sandbox_mode='"read-only"' -- sh -c <cmd>` (5 s timeout).
- If a value flips, the remaining phases are aborted with `replan-needed` and a diff.
- `inferred` claims that carry a `check` go to `preconditions/<repo>.jsonl`. The next `workflow_start` re-runs them and reports "now satisfied — re-plan".

**Scout first [confirm].**
- `workflow_start` requires `scout:{commands[],observations[]}`.
- The server checks that each listed command appears as executed in the root thread's rollout (`$CODEX_HOME/sessions/**/rollout-*-<threadId>.jsonl`, read-only). The rollout format is [inferred]; test it in M2.
- An empty or unmatched scout is rejected with "scout first".

**Safe experiments (D6).**
- Workers are read-only by default, and writers work in worktrees.
- The engine never writes the user's tree. The root model applies diffs under the user's own approvals, so there is no `workflow_apply`.

**Confirm the plan.**
- `plan_only:true` returns the parsed meta/phases without running anything.
- Optionally, `[mcp_servers.cxu.tools.workflow_start] approval_mode="prompt"` (`config/src/mcp_types.rs:29-35,87`) turns every start into a confirmation dialog. Default off **[confirm]**.

## 6. Background, notification, progress, steering (item 5)

**Start mode.** `workflow_start` returns `{run_id, mode}`:
- `mode:"notify"` (the model ends its turn) when the daemon socket exists and `thread/read(threadId)` succeeds;
- otherwise `mode:"wait"` (exec, a detached TUI, or no daemon), and the model calls `workflow_wait`, which blocks for up to ~25 min while holding a lease heartbeat.

**Idempotency.** The key is `sha256(threadId, script, args)`.
- If a matching run is `running`, the call **attaches** to it. This covers the `daemon_recovery` re-call: report 11 E13 saw the model re-issue the tool, n=1.
- If the match completed less than 15 min ago and was never acked, the call returns its result.
- Otherwise a new run starts.

**Delivery** happens once, at run end, following report 11's corrected rule [verified-experiment]:

| Root thread | Action |
|---|---|
| a `workflow_wait` is attached (lease under 5 s old) | the wait returns the result |
| loaded (idle **or** active) | socket `turn/start{threadId, toolOutput:{name:"cxu_workflow_result", output}}`; it takes 5-14 ms and wakes `clock.sleep`; on an active turn it steers in |
| `notLoaded` (-32600) | `codex queue --thread T --message M` with no config flags (`session_queue_commands.rs:39-57`), delivered on resume |
| no socket | nothing; the result stays available via `workflow_result` |

Report 11 also showed that "auto-queue when active" livelocks, so that branch was deliberately left out.

**Exactly-once.**
- An O_EXCL `delivered` marker guards each delivery.
- `acked` is set by `workflow_result`. Until then, the UPS and SessionStart hooks repeat a one-line digest.
- The digest covers an Esc'd notification turn, a queue paused after Esc (`ext/queue/src/service.rs:477,551`), and a non-retained toolOutput lost at compaction.

**Format.** `[SYSTEM NOTIFICATION - NOT USER INPUT]` followed by `<task-notification><task-id/><status/><summary/><result/><gate/><gaps/><usage/></task-notification>`. The result is capped at 8000 chars and XML-escaped (report 01).

**Progress.** MCP progress is never rendered (`logging_client_handler.rs:63-71`). B provides three substitutes:
- (a) `ultra runs`: a typed hook block that costs 0 tokens and returns instantly.
- (b) `cxu watch [run]`: a tmux-pane live tail of the journals, the analog of `/workflows`.
- (c) **Optional [confirm]:** the runner sets the root thread name to `⟳ <wf> 3/7 Verify` with `thread/name/set` and restores the original name at the end.
  - The method is stable (`app-server-protocol/src/protocol/common.rs:620`), and the TUI handles `ThreadNameUpdated` (`tui/src/chatwidget/protocol.rs:66`).
  - The user's status_line shows thread-name.
  - Whether the name actually renders is [inferred]. Test it in M2, and drop the feature if it fails.

**Steering.**
- `workflow_steer{run_id,message,label?}` writes to `inbox/`.
- The runner calls `turn/steer{threadId,input,expectedTurnId}` on live worker turns. In E-B2 this took 22 ms and the worker obeyed [verified-experiment n=1].
- It also appends the note to all later prompts. That creates new cache keys, which is intended.
- **Structural changes:** `workflow_cancel`, edit the script, then `workflow_start{resume_from}`. The prefix replays from cache.

## 7. Durability, recursion, sandbox, concurrency (items 6-7)

| Event | Behaviour | Grade |
|---|---|---|
| Esc during `workflow_wait` | `notifications/cancelled` arrives in 5-10 ms; only the wait ends, and the run notifies later | verified-experiment (11) |
| Esc during a notification turn | stays unacked; the digest resurfaces it | inferred |
| TUI exit | the thread unloads after 60 s (`core/src/config/mod.rs:4146`); the run continues and is delivered via queue on resume | verified-experiment (11 E10) |
| daemon restart or auto-update | the MCP server is killed, but the setsid runner survives; the `daemon_recovery` turn re-calls start, which attaches | runner: verified-experiment (11 E13, n=1); attach: inferred |
| compaction | SessionStart `compact` re-injects FULL, the skill and the digest | re-injection: verified-experiment (12, 14); digest: inferred |
| guardian circuit breaker | not reachable: the cxu tools are `approve` and workers use `never`, so nothing is reviewed | inferred (09 G10) |
| orphaned runner or worker | pid+starttime liveness check, so a dead unfinished run becomes `crashed` and can be resumed from the journal; `cxu doctor --reap` kills stray app-server groups and prunes worktrees; whether the app-server exits on stdin EOF is untested (M1) | inferred |

**Recursion.** Four guards:
1. Workers have no collaboration tools (E-B4) and no MCP.
2. `cxu-mcp` refuses calls where `_meta.threadId != sessionId`, i.e. from a native sub-agent (report 11).
3. `workflow()` nests one level, with at most 1000 agents.
4. The CHILD text (prose only).

**Approvals.**
- Workers get `approvalPolicy:"never"` with an explicit sandbox. Under auto_review, exec silently drops Never (`exec/src/lib.rs:786-818`; report 13).

**Nested sandbox (report 13).**
- This is safe by construction, because only the MCP server launches the engine.
- `cxu run` from a shell first stats `/tmp/codex-daemon-$UID`. A mode other than 0700 (000 inside bwrap) means it is inside a Codex shell, so it refuses and says to use a plain terminal.

**Concurrency (D3) [confirm].**
- Each run has a semaphore of 8. Report 09 measured 8, 12 and 16 as unthrottled on Bedrock. CC's formula `min(16,max(2,cpus-2))` would give 4 here, but workers are I/O-bound.
- A global cap of 16 is enforced with `flock` on `slots/*.lock`.
- Excess calls **queue**, as in CC. The fails-over-cap behaviour applies only to collab `spawn_agent`, which B never uses.

## 8. Packaging, install, upgrade, uninstall (item 8)

**Real-home install (needs user consent)** has six steps:
1. `node bin/cxu.mjs install --dry-run` prints every path and TOML line it would add.
2. The engine is copied to `~/.local/share/codex-ultra/engine/<ver>`, and the marketplace is generated.
3. `codex plugin marketplace add ~/.local/share/codex-ultra/marketplace`, then `codex plugin add codex-ultra@codex-ultra`.
4. `~/.codex/config.toml` is backed up. Only the computed `[hooks.state]` rows are appended, and a diff asserts that nothing else changed.
5. `worker-home` is generated and initialized once, sequentially (E-B3).
6. Self-check:
   - `codex exec --json 'ultra status'` must return a 0-token block;
   - `hooks/list` must show the cxu hooks trusted and the agentmemory hooks unchanged;
   - a one-worker schema smoke run must pass;
   - then the user runs `/new` or restarts the TUI.

**Upgrade resilience.**
- On `initialize`, `cxu-mcp` compares the codex version with `doctor.json`. The version comes from the realpath of `/proc/$PPID/exe`, which points into the release dir.
- If the version changed, it spawns `cxu doctor --quick` detached. The doctor runs:
  - (a) a surface check of every method and field B sends against `codex app-server generate-json-schema` (report 13);
  - (b) a trust-hash recompute against the `hooks/list` currentHash;
  - (c) a worker smoke run.
- If any check fails, a `degraded` banner appears in tool results, in `ultra status` and in the digest.
- CI checks the surface against stored schemas for 0.167.1, 0.167.2 and 0.168.0, plus a weekly job against the latest release.
- A codex-ultra plugin update rewrites `trusted_content_hash` and then runs the self-check. Without that step, the TUI shows "plugin contents changed" and exec silently skips the hooks (report 12 E9).

**Uninstall.**
1. `cxu uninstall` lists live runs, which can be cancelled or left to finish.
2. `codex plugin remove codex-ultra@codex-ultra`, then `codex plugin marketplace remove codex-ultra`.
3. Our `[hooks.state]` keys are deleted (after a backup).
4. `rm -rf ~/.local/share/codex-ultra`; with `--purge`, also `~/.local/state/codex-ultra`.
5. Verify that `ultra status` now reaches the model and that agentmemory is unchanged.

## 9. Testing (item 9)

**Offline** (`node --test`, no model calls):
- the vm host: meta parsing, strict mode, frozen realm, determinism bans, codegen off;
- the ported 20-check runtime suite plus CC differential cache-key vectors;
- the validator/repair loop against a **replay stub app-server** fed the recorded `logs/A.jsonl` and `logs/B.jsonl`;
- the auditor, on genuine streams and on tampered ones: fabricated command, altered output, wrong exit code, re-quoting;
- the delivery table against a fake socket;
- idempotent attach;
- `kill -9` of the runner followed by resume;
- the hook state machine (report 12 E5 cases);
- trust-hash vectors;
- the surface snapshot check.

**Live smoke** runs in a scratch home with a scratch daemon, whose sha256 socket key is verified before use. The TUI runs in tmux, and every run is time-boxed.

| Test | What it checks |
|---|---|
| S1 | schema + audit (E-B1) |
| S2 | steering (E-B2) |
| S3 | background run with socket notification |
| S4 | Esc during wait |
| S5 | TUI exit, then queue on resume |
| S6 | managed daemon restart mid-run, n≥3 (lifts E13 above n=1) |
| S7 | compaction digest |
| S8 | plugin update and re-trust |
| S9 | thread-name render |
| S10 | everything on 0.168.0 |

**Quality eval** (`cxu eval`). This is the decisive test, because no quality gain has been shown yet.
- **Arms:**
  - A0: solo, mode off;
  - A1: B mode;
  - A2: B mode with `discipline:'off'`, an ablation that isolates the Gate;
  - A3: CC ultracode via `claude-aws`, as an external reference.

  All arms share the same model, effort and scratch home. Only the toggle differs, which removes report 14 §5's arm confound.
- **Tasks (all with ground truth):**
  - 8 seeded-bug repos with hidden tests (metric: hidden pass rate);
  - 6 reviews with seeded defects (metric: recall and precision);
  - 6 Codex-source questions with file:line answer keys (metric: accuracy).

  The **false-verified rate** is also measured: the share of claims graded verified that the grader refutes.
- **Method:**
  - n=3 runs per task per arm;
  - deterministic graders, with an arm-blind LLM judge only for prose ties;
  - paired bootstrap 95% CI.
- **Pre-registered gate.** A1 must beat A0 by at least 10 points on the primary metric, with a CI that excludes 0, and must also have a lower false-verified rate. Otherwise there is no real install.
- Cost and time are recorded but not optimised.

## 10. Milestones (item 10)

| M | Deliverable | Verify |
|---|---|---|
| M0 | vm host + ported runtime core + replay transport; `cxu run` | `node --test` passes: an unmodified CC sample script, the cache-key vectors, the 20 runtime checks |
| M1 | real workers: app-server client, worker home, schema + repair, journal/resume, worktrees, slots | S1, S2; 20 parallel agents with at most 8 concurrent; `kill -9` then resume shows cache hits; orphan test |
| M2 | `cxu-mcp`, detached start, idempotent attach, delivery, digest, `cxu watch`, thread-name | S3-S7 and S9 pass in a scratch daemon + TUI |
| M3 | auditor, ledger, extractor, Gate, preconditions, scout check | offline tamper suite; a live seeded run where the author is told to claim "tests pass" and the Gate refutes it |
| M4 | plugin: hook, skill, stdlib, trust, install/uninstall into a *scratch* home | report 12 cadence tests; the diff after install then uninstall is empty; an agentmemory stand-in coexists; S8 |
| M5 | eval harness + first measurement | report with CIs against the pre-registered gate |
| M6 | real-home install (consent), doctor, upgrade watch | self-check passes; after the next daily auto-update, `doctor.json` shows a passing re-check |

Size: ~2.2k LOC node, ~300 python, a 17 KB skill, ~1.5k LOC tests, plus eval fixtures. Roughly 2-3 weeks of agent work.

## 11. Fresh vs prior art; given up; prose-only (item 11)

**Fresh.** None of this is in the five-month-plus-old prior art (report 13), or in CC:
1. A detached runner hosted by the MCP server, which notifies the live TUI via `toolOutput`. Prior-art CLIs run nested in shells and hit the Linux nested-sandbox failure.
2. Workers as private app-server threads. They use about 7x less RAM than exec (report 11), can be steered mid-turn (E-B2), and their item stream doubles as an **evidence oracle**.
3. Claims are audited against the commands that actually ran, and the Gate is appended by the runtime. CC's quality patterns are prose in a skill.
4. Workers are leaves by config (E-B4).
5. Plugin hooks are trusted offline.
6. CC scripts run unmodified, with CC-identical keys.

We learned these from report 13 but wrote our own code; nothing is vendored:
- strictify + repair (ultracodex);
- prefix resume (pi);
- `--plan` dry run (scasella), which became `plan_only`.

**Rejected:**
- `--code-mode-host`. It only relocates the V8 cell executor over gRPC for one app-server (`app-server/src/code_mode_host.rs:8-37`), B has no cells, and the user's daemon flags belong to the updater. Kept as a future experiment.
- Code-mode cells as the engine: they die on Esc or restart (report 14).
- `codex exec` workers: more RAM, and Never is dropped.

**Given up:**
- Workers do not appear in the TUI agents view, which lists daemon threads (`tui/src/app/agents_overview_discovery.rs:33-92`). Substitutes: `cxu watch`, `ultra runs`, the thread name.
- No in-transcript streaming of script output.
- Results reach the root only at the end, or via `status`.
- Production delivery needs the user's daemon socket (consent).
- ChatGPT-login worker auth (`auth.json` in the worker home) is unsolved.
- Notifications can steer into an active turn.

**Still prose-only:**
- the quality of the scout's observations;
- whether the extractor is faithful to the result;
- whether the root acts on critic gaps;
- whether the user actually reviews the plan;
- how often the mode actually triggers;
- verifier rubber-stamping (mitigated: independence plus commands are mandatory);
- echo fabrication, e.g. `echo 'tests pass'` (only partly caught: the Gate's independent re-run is the real defence).

## 12. Decisions (ADR candidates; the user should confirm those marked)

| D | Decision | Rationale | Alternative rejected |
|---|---|---|---|
| D1 | Node for engine, MCP server and CLI; Python only for the hook | `node:vm` realm (E-B5); the JS runtime core is proven (E-B6); the hook command is part of the trust hash | Python (no JS realm); Rust (slow to build, no gain) |
| D2 | Engine outside the plugin, versioned dirs | stable plugin hash; running runners keep their code across updates | engine inside the plugin cache (deleted on update) |
| D3 **[confirm]** | 8 per run, 16 global, excess queues | Bedrock unthrottled at 8-16 (report 09); I/O-bound | CC's cpus-2 = 4 (too slow) |
| D4 **[confirm]** | CC model aliases map to effort tiers on the user's model | one provider/model is configured | separate models per alias |
| D5 | read-only by default; writers in worktrees; Gate verifiers always in fresh worktrees | safe isolated experiments | workspace-write on the user's tree |
| D6 | no `workflow_apply`; the root applies diffs under the user's approvals | keeps the user in the loop | auto-apply |
| D7 | Gate on by default; `discipline:'off'` marks UNGATED | discipline by construction | an opt-in stdlib only |
| D8 **[confirm]** | production delivery connects to the user's daemon socket, for that thread only | the only push path into a live TUI (report 11) | wait-only (blocks; no background) |
| D9 **[confirm]** | thread-name progress, off if M2 fails | the only always-visible TUI surface | none |
| D10 **[confirm]** | `approval_mode="prompt"` on start, default off | prompts on every start are friction; `plan_only` exists | always prompt |
| D11 **[confirm]** | the scout gate rejects starts with no matched scout commands | principle 2 by construction | prose only |
| D12 **[confirm]** | SPARSE every 10 prompts; result cap 8000 chars | close to CC cadence (report 02) | each turn (cost/noise) |

## Appendix A: experiments for this design

These are scratch-only, on Codex 0.167.1, with a private stdio app-server on a scratch CODEX_HOME. The scratch home was built by `mkhome.py`: no mcp_servers or hooks, memories off. No daemon socket was created or used.

**E-B1: evidence union + item-stream audit.** `python3 -I bin/probe.py A` gave status `completed`.
- The stream contained `{"command":"/bin/bash -lc \"python3 -B -c 'from calc import add; print(add(2, 3))'\"","exitCode":0,"aggregatedOutput":"-1\n"}`.
- The final JSON matched the anyOf union, with 3 claims (experiment/source/inferred).
- The audit printed `AUDIT exp claim command found in stream: True | output matches: True` and `AUDIT src claim quote at line: True`.
- n=1.

**E-B2: steering a live worker turn.** `python3 -I bin/probe.py B`. The turn was `sleep 20; echo first-done`, with `turn/steer` sent after 6 s.
- The steer returned `steer ok in 22 ms: {'turnId': …}`.
- The commands run were `["/bin/bash -lc 'sleep 20; echo first-done'", "/bin/bash -lc 'echo STEERED-OK'"]`.
- `STEERED-OK in final: True`.
- n=1.

**E-B3: concurrent app-servers.** `bin/multi.py` ran 4 concurrent `initialize`+`thread/start`.
- Initialized home: 4/4 ok, in 0.21-0.22 s.
- Fresh home: 1/4 ok, and 3/4 failed with `Error: failed to initialize sqlite state runtime`.

**E-B4: collaboration tool gating.** `bin/tools.py` asked the model to list its function tools.
- Default home: `collaboration.spawn_agent/wait_agent/send_message/list_agents/interrupt_agent/followup_task` are present.
- `[features] multi_agent=false`: still present (n=1).
- `[agents] enabled=false`: none present (n=2).

**E-B5: CC script in the vm host.** `node vm/host.mjs vm/cc_script.js` (re-run while writing this doc) produced:
- `META {"name":"review-pair","description":"two reviewers then a judge } tricky",…}`;
- 2 reviews, piped results for both lanes, `agent calls 6`;
- `"det":"Date.now blocked: nondeterministic: Date.now"`;
- `"gen":"codegen blocked: EvalError"`;
- `"frozen":"frozen: TypeError"`.

**E-B6: runtime core under node.** `node rt/unit.mjs` (re-run while writing this doc) printed:
- `sha256 samples 209 mismatches 0`;
- `lane-key checks 350 mismatches 0 result mismatches 0`;
- `PASS 20 FAIL 0`.
