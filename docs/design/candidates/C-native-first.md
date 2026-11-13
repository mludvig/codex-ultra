# Candidate C: native-first, minimal custom runtime

**Key:** C-native-first. **Status:** candidate (challenger). **Date:** 2026-11-13.
**Baseline:** Codex 0.167.1 on Bedrock `gpt-6.1-sol`. The user's daemon is now 0.168.0.

**Grades.**
- `[verified-experiment]` cites a report section or experiment E1-E4 (§14).
- `[verified-source]` cites a file and line under `/tmp/cxu-src/codex/codex-rs`.
- `[inferred]` has not been tested.

## 0. Thesis

**The model is the scheduler; hooks are the type system.**

Candidates built on reports 10 and 11 build a JS or MCP runtime. Report 12 E8 shows prompting alone already makes Codex orchestrate (5/5 runs with the mode on, 0/5 off). What it does not fix is the *shape* of the orchestration: the reviewer→verifier→critic skeleton appeared in 0/8 runs.

C keeps native V2 sub-agents (03 §2.3) and user roles. It adds one Python hook script that keeps a ledger only hooks write, and gates on it at three points:
- **spawn** (PreToolUse);
- **child finish** (SubagentStop): schema plus an audit of the evidence against the child's own rollout;
- **root finish** (Stop): barrier, coverage, verification, critic.

There is no JS runtime, no MCP server and no external process.

The four mechanisms this rests on, which the reports had left `[inferred]`, were confirmed live this session (§14):
- spawn arguments are plaintext and can be gated;
- the role name reaches SubagentStop;
- the child's exec commands and outputs can be audited at SubagentStop time, and a block makes the child genuinely re-run them;
- denying a spawn with the cached result gives journal-like idempotency.

## 1. Moving parts

Each part is listed with the reason it exists.

| Part | Why it exists |
|---|---|
| **Plugin `codex-ultra`** (local marketplace): `hooks/hooks.json`, `bin/cxu_hook.py`, `skills/ultra/`, `roles/`, `schemas/` | One installable unit. A plugin hook source avoids the "loading hooks from both" warning next to agentmemory's `hooks.json` (12 E4) `[verified-experiment]`. |
| **`cxu_hook.py`** (stdlib Python, about 900 lines), dispatching on `hook_event_name` | The entire custom runtime: mode state machine (port of 12's `ultra_hook.py`), ledger, gates, audit. It runs as a host process, outside the model's sandbox. |
| **8 roles**: `cxu_{scout,researcher,reviewer,verifier,critic,planner,judge,implementer}` | They make gating possible. SubagentStart/Stop `agent_type` equals the role name (`core/src/hook_runtime.rs:1095-1101`; matcher `hooks/src/events/stop.rs:63`) `[verified-source]`, seen live as `cxu_verifier` (E1-E4). The role card (`developer_instructions`) reaches only the child (E2 rollout). No model pin, because cross-model spawns fail on Bedrock (03 §2.6); effort only. |
| **Ledger**: `$PLUGIN_DATA/runs/<root_sid>/<run>/{state.json, events.jsonl, results/<task>.json, briefs/}` | Plays the role of CC's journal. Writes take an `fcntl` lock (3 SubagentStops landed within 0.6 s in E3). |
| **Skill `ultra`** (about 8 KB) | The analog of CC's 17 KB authoring skill, shorter because the gates carry the discipline. |
| **`tools/`**: `install.py`, `hookhash.py`, `plughash.py`, `doctor.py`, `surfacecheck.py` | Trust without bypass (12 E2/E9), upgrade, self-check. |

**Hook events used: 6 of 14.**
- `SessionStart` (`startup|resume|clear|compact|fork`)
- `UserPromptSubmit`
- `PreToolUse` (matcher exactly `collaborationspawn_agent`; a broad matcher fired 8,892 times on `list_agents` polls, 14 E-B)
- `SubagentStart`
- `SubagentStop` (matcher: the 8 role names)
- `Stop`

## 2. Execution engine (item 1)

| CC (01) | Native-first equivalent | Grade |
|---|---|---|
| `agent(prompt,{schema})` | `spawn_agent{task_name, agent_type:cxu_*, fork_turns, message}`; per-role schema enforced at SubagentStop | E1-E4 `[verified-experiment]` |
| StructuredOutput retry ≤5, then reject | SubagentStop `decision:block` with exact errors, at most 3 times, then recorded `invalid` (CC's `null`). Codex sets no cap (`turn.rs:752-788`) | E2 `[verified-experiment n=1]` |
| `parallel` | N spawns in one response, serialized at about 30 ms each (E3), then `wait` | `[verified-experiment]` |
| barrier / `pipeline` | Order *between* phases is checked at spawn: PreToolUse denies `v_x` before `x` has a result, and so on. The final barrier is at Stop: every started child must be terminal. Order *within* a phase is the model's choice. | E2 `[verified-experiment n=1]` |
| journal / resume | `results/<task_name>.json` plus **cache-by-deny**: re-spawning a task with a valid result is denied, and the reason carries the result or its path. In E4 the root reused it and spawned only the missing task. | E4 `[verified-experiment n=1]` |
| budget (inert in CC, 01) | Round, Stop-block and concurrency caps | design |
| CC script compatibility | Given up (§12) | n/a |

**Binding without reading messages.** On Bedrock, the spawn `message` is encrypted both in the PreToolUse input and in the child rollout (`pv_…`, `encrypted_content`) (E1, E4). Hooks therefore never rely on task text.
- `task_name`, `agent_type` and `fork_turns` are plaintext (E1).
- The child rollout's line-1 `session_meta` already carries `agent_path:"/root/v_d"` when SubagentStart fires (E4). The `agent_id`↔`task_name` binding is therefore exact.

**Briefs come from the hook, not the model.** SubagentStart `additionalContext` reaches the child (12 E7) `[verified-experiment]`. The hook injects:
- the scout's work item, for a researcher;
- the claim texts only, with no author commands or outputs, for a verifier;
- the user's original prompt (recorded in plaintext by UPS) plus a ledger digest, for a critic or judge.

Briefs over the 2,500-token spill limit go to `briefs/<task>.md`, and only the path is injected.

## 3. Standing mode (item 2)

This ports 12's state machine (12 E5/E6) `[verified-experiment]`, with per-session state in `$PLUGIN_DATA/sessions/<sid>.json`.

- **Toggles.**
  - Persistent: `ultra on|off|status`, `ultra default on|off` and `$ultra on`, blocked by UPS at 0 model tokens.
  - `[tui.presets]` on `alt-u` (12 E6).
  - One turn: the `ultracode` keyword, with CC's quote/path-aware matcher (02 §1).
  - New: `ultra bg` (background run), `ultra stop` (abort the run), `ultra ledger` (run table, 0 tokens).
- **Injected text.**
  - SessionStart `startup|clear|fork|compact`: FULL text, plus the skill once per window.
  - `compact` also gets a **ledger digest**, because compaction drops child FINAL_ANSWERs (10 G5) while the ledger survives.
  - `resume` is de-duplicated.
  - UPS: SPARSE every 10 prompts, EXIT once, and, when a run is open, a status line of at most 1 KB (pending children, unmet obligations).
- **Child isolation.** Hook context reached 0/1,398 child requests, and children fire no SessionStart or UPS (14 E-B) `[verified-experiment]`. Mode text is therefore never placed in `developer_instructions` or AGENTS.md, which leak to children (04, 08). A child sees only its role card and its brief.
- **agentmemory coexistence.** `~/.codex/hooks.json` is untouched. The plugin source is separate (12 E4). Hooks skip the memory-consolidation agent: `transcript_path` null, cwd `memories*` (12 E10).
- **Trust without bypass.** The installer writes `[hooks.state."codex-ultra@<mkt>:hooks/hooks.json:<event>:0:0"]` rows with `trusted_hash` and `trusted_content_hash`, from `hookhash.py`/`plughash.py` (13/13 and 3/3 matched, 12 E2/E9) `[verified-experiment]`.

## 4. Workflow authoring (item 3)

The **skill `ultra`** covers:
- when to stay solo;
- the roles and the task-name conventions that PreToolUse enforces:

  | Role | Task name |
  |---|---|
  | scout | `scout[_n]` |
  | researcher / reviewer | `w_<item>` / `rev_<item>` |
  | verifier | `v_<task>` |
  | critic | `crit_<round>` or `crit_plan_<n>` |
  | judge | `j_<q>_<k>` |
  | planner | `plan_<n>` |
  | implementer | `impl_<n>` |

- how to read gate reasons, each of which ends with "allowed next: …", so the gate doubles as the phase helper;
- claim tags in final answers, `[verified-experiment c:w_auth/c2]`;
- the patterns below.

**Standard pattern library** (prose recipe plus hook-enforced invariant):

| Pattern | Enforced by the hook |
|---|---|
| **Scout**: `cxu_scout` (fork `all` allowed) returns `work_items[{id,question,priority}]` and `preconditions[]` | No other cxu spawn is allowed until a valid scout result exists |
| **Fan-out**: `w_<id>` per item, in parallel | Every `must` item has a valid result before Stop |
| **Adversarial verify with independent re-experiment**: `v_<task>` per worker result | `fork_turns:"none"` forced; hook-built brief; `own_evidence` must come from the verifier's *own* transcript; every load-bearing claim gets `confirmed`, `corrected` or `unverifiable` |
| **Completeness critic**: `crit_<r>`, fork `none` | Required after the last verifier; its `gaps[]` become new `w_` items |
| **Loop-until-dry** | Repeats until the critic returns `gaps:[]`, or for at most 3 rounds |
| **Judge panel**: `j_<q>_{1..3}`, fork `none`, the same brief | The hook computes the majority; a tie becomes `unverifiable` |
| **Plan checkpoint**: `plan_n` → `crit_plan_n` → the turn ends | Stop forces `awaiting_user`; `impl_*` is denied until a new user turn (a new UPS `turn_id`) |
| **Re-plan on a precondition change** | A `corrected` verdict marks claims that list it in `depends_on` as `stale`. A plan whose `relies_on` includes a stale claim blocks `impl_*` until `plan_{n+1}` |
| **Implement → verify** | One `impl_n` at a time, then `v_impl_n` runs the tests before Stop |

## 5. Discipline by construction (item 4)

**Schemas.** `schemas/` is checked by a stdlib validator. Each result must be at most 4 KB, because every FINAL_ANSWER lands verbatim in root history (10 G5). The common claim is:

```
{id, text, load_bearing, grade: verified-experiment|verified-source|inferred,
 command?, output_excerpt?, file?, line?, quote?, test_if_not_verified?, depends_on?:[ref]}
```

Each role adds its own fields:
- scout: `work_items`, `preconditions`
- verifier: `checked[{ref, verdict, corrected_text?, own_evidence}]`
- critic: `gaps[]`
- planner: `steps[{id, action, relies_on[], verify{command, expect}}]`
- judge: `choice`, `rationale`
- implementer: `changes[]`, `claims[]`

**The evidence audit** (SubagentStop) reads the child's `agent_transcript_path`.
- **`verified-experiment`:** `command` must be a substring of an `exec_command` `cmd` that *this* child ran, and `output_excerpt` a substring of that call's output. At SubagentStop the rollout is complete (well-formed last line) and the exec call and its output are plaintext (E2/E3, 4 children) `[verified-experiment]`.
- **`verified-source`:** `quote` must appear within `file` at `line ± 3`.
- **`inferred`:** needs `test_if_not_verified`.
- On failure the hook blocks with per-claim errors: "run it now and quote it verbatim, or downgrade". In E2 the child re-ran the command, fixed its excerpt, and was accepted on attempt 2 `[verified-experiment n=1]`.

**Root Stop invariants** apply only while a run is open (from the first cxu spawn).
1. **Barrier:** every started child is `valid`, `invalid` or `aborted`. `aborted` is read from a `turn_aborted` tail in the child's rollout.
2. **Coverage:** every `must` item and critic gap has a valid worker result.
3. **Verification:** every load-bearing claim has a verdict, and no claim is `stale`.
4. **Critic:** a critic has run after the last verifier, and its gaps are empty or the round cap is reached.
5. **Checkpoint:** a plan with no implementer yet ends the turn at `awaiting_user`.
6. **Honesty:** each `[verified-* c:<ref>]` tag in the final answer must match the ledger grade and a `confirmed` verdict.

After 12 blocks in one turn the hook allows the stop with a `systemMessage` and marks the run `stalled`. The next UPS re-injects the obligations.

| Principle (OBJECTIVE) | By construction | Prose only |
|---|---|---|
| 1. No guessing | Per-claim grade; command/output audit against the child's own transcript; quote at file:line; `inferred` needs a test; honesty check | Untagged root prose; whether a command really tests the claim; the `load_bearing` flag |
| 2. Scout first | Non-scout spawns denied before a scout result exists; with the mode on, non-cxu spawns are denied (D3) | Whether the model orchestrates at all; scout quality |
| 3. Independent verification | Forced `fork_turns:"none"` (E1); hook-built brief; own-transcript evidence; coverage; verdict log | The adversarial stance. The verifier could read ledger files. The encrypted root message could leak author evidence |
| 4. Completeness critic | Required at Stop; gaps become obligations; 3-round bound | How thorough the critic is |
| 5. Re-plan | Staleness propagation; plan lock | The model declares the dependencies |
| 6. Safe experiments | workspace-write; no nested engine; per-task scratch dir `/tmp/cxu-<run>/<task>/` injected | Actually using it; no `exec_command` hook (D8) |
| 7. Confirm the plan | Turn ends after plan + critique; implementer locked until the user replies | Reading the reply as approval; direct root edits are ungated |

## 6. Background runs, notification, progress, steering (item 5)

- **Foreground (the default).** The Stop barrier keeps the root in its turn until every child is terminal. In E2 the root's early "SPAWNED" was blocked; it called `wait` and then answered.
- **`ultra bg`.**
  - The barrier is deferred and the root may end its turn. Children outlive the turn (09 E5).
  - Completion is delivered in one of three ways:
    - **(a)** Opt-in `[features] wake_on_agent_messages=true` (UnderDevelopment, shows a warning) woke the idle root 4-8 ms after a child finished, n=3 (09 E3) `[verified-experiment]`. The gates then apply to the woken turn.
    - **(b)** Default: UPS on the user's next prompt injects "bg run R: 6/8 done".
    - **(c)** Later and optional: the last SubagentStop runs `codex queue --thread <root_sid> --message …`, which took 28-47 ms (11 §1). Running it from a hook is `[inferred]`.
- **Progress.**
  - Native TUI spawn rows (09 E4).
  - `ultra ledger` at 0 tokens.
  - Gate reasons in the transcript.
  - The child's audit loop is invisible to the root (E2).
- **Steering.**
  - A steer lands between root tool calls.
  - `instant_interrupt` (default on) preempts a `wait` within 0.1 s (14 §1.2) `[verified-experiment]`.
  - The root can then `send_message`, `followup_task` or `interrupt_agent`.
  - There is no "blocked cell turns into polling" cost (3-5x root tokens in code mode, 14 E-G).
  - `ultra stop` makes the root interrupt its agents and denies further spawns in the run.

## 7. Durability, recursion, sandbox, concurrency (items 6, 7)

| Event | Behaviour | Grade |
|---|---|---|
| Esc | Root turn killed; children keep running (09 E5). SubagentStop keeps recording results; the next UPS injects status. | survive `[verified-experiment]`; recording `[inferred]` (A10) |
| TUI exit / resume | The daemon finishes the turn and unloads the thread after 60 s (11). SessionStart `resume` injects the digest, and cache-by-deny prevents re-runs. | `[inferred]` |
| Daemon restart (about daily) | Turns drained, SIGKILL after 60 s, then a `daemon_recovery` turn (11 E13), where the model re-ran everything. Here completed tasks are denied with their cached results (E4) and only the missing ones re-spawn. Killed children show as started-without-result. | parts `[verified-experiment]`; combined `[inferred]` |
| Compaction | FINAL_ANSWERs are dropped (10). SessionStart `compact` re-fires (12 E3) and re-injects the digest. | firing `[verified-experiment]` |
| Guardian circuit breaker | A child breaker interrupts only that child (09 E10). It is marked `aborted`, and Stop needs a re-task or an explicit `unverifiable`. Hook denies do not feed the breaker, which lives entirely in `ext/guardian-reviewer/src/` (`reporting.rs:163`). | `[verified-experiment]`, `[verified-source]` |
| Orphans | Bounded by the thread cap. `ultra stop` interrupts them; late results are logged and ignored. | `[inferred]` |
| Hook crash | Fails **open** with a loud `systemMessage` (D10). | `[inferred]` |

- **Recursion.** PreToolUse denies `collaborationspawn_agent` when the caller `agent_id` is a cxu child. This is lever B: 0/4 grandchildren (09 E7). The role cards say "never spawn" (lever C, 0/10). V2 has no depth cap of its own (03).
- **Sandbox and approvals.** Children inherit `workspace-write` plus `auto_review`. C never runs a nested `codex`, so the Linux nested-sandbox failure (13 E7/E11) cannot occur. The role cards forbid `codex exec` in shells. Exec-based tests must pass `approval_policy="never"` explicitly (13).
- **Concurrency.** `[features.multi_agent_v2] max_concurrent_threads_per_session = 9` gives 8 children, because the root counts (D5; 03 §2.9). Over-cap spawns fail at once with "agent thread limit reached" and do not queue (09 E8). The skill says to `wait` and retry, since completed children are evicted LRU.

## 8. Packaging, install, upgrade, uninstall (item 8)

**Layout.**

```
codex-ultra/
  .agents/plugins/marketplace.json
  plugins/codex-ultra/
    .codex-plugin/plugin.json
    hooks/hooks.json
    bin/cxu_hook.py
    skills/ultra/
    roles/*.toml
    schemas/
  tools/
  tests/
  eval/
```

**Real-home install** (needs the user's consent; the user runs it).
1. `python3 -I tools/install.py --dry-run` prints every planned change.
2. `codex plugin marketplace add <repo>`, then `codex plugin add codex-ultra@codex-ultra-local` (the 12 E9 flow).
3. `install.py`:
   - backs up `~/.codex/config.toml` to `config.toml.cxu-bak-<ts>`;
   - appends 6 `[hooks.state."codex-ultra@codex-ultra-local:hooks/hooks.json:<event>:0:0"]` rows (`trusted_hash` + `trusted_content_hash`) computed against the installed cache dir;
   - adds `max_concurrent_threads_per_session = 9` unless the user has already set it;
   - copies the roles to `~/.codex/agents/codex-ultra/` (scanned recursively, `agent-roles/src/loader.rs:75-78`) `[verified-source]`;
   - validates every file it writes, because an invalid hooks file silently disables all of its hooks (14 E-I).
4. `tools/doctor.py`:
   - checks the version matrix;
   - recomputes the hashes;
   - runs `codex exec --json "ultra status"`, which must be a UPS block with 0 model tokens. If the model answers instead, the hooks are down and the skill is role-playing the mode (12 E9). Doctor fails loudly.

**Upgrades.**
- Each `codex plugin add` changes the content hash, and the hooks fail open (12 E9). Updates therefore go only through `install.py --upgrade`, which re-hashes and runs doctor.
- **Skill tripwire:** "if an `ultra …` toggle reaches you as a prompt, the hooks are down. Say so; do not pretend."
- **`surfacecheck.py`** replays E1-E4 plus the toggles in a scratch home for each Codex release, as CI on 0.167.x, 0.168.0 and the latest. It checks:
  - the tool name;
  - the payload fields;
  - `session_meta.agent_path`;
  - the `exec_command` record shape;
  - deny delivery;
  - block repair.
- At runtime, an unknown shape makes the hook fail open with a `systemMessage`.

**Uninstall.** `install.py --uninstall` removes:
- the plugin (subcommand name `[inferred]`; check `codex plugin --help`);
- its own `[hooks.state]` rows and added keys (diffed against its install record);
- `~/.codex/agents/codex-ultra/`.

Ledgers are kept unless `--purge` is given.

## 9. Testing (item 9)

1. **Offline** (pytest). Fixtures are payloads and rollouts recorded in E1-E4, plus synthetic ones. Coverage:
   - schemas and the audit (normalisation, missing output, code fences);
   - the staleness graph;
   - each PreToolUse rule and each Stop invariant, with their caps;
   - the 30-case mode table from 12;
   - the hash calculators against 12's known values.
2. **Live smoke**, about 30 s each, in a scratch `CODEX_HOME` built by `mkhome.py` (config copied without `[mcp_servers]`/hooks, memories off) and run with `codex exec`:
   - E1-E4;
   - a recursion deny;
   - a never-satisfiable child, which must be capped and recorded `invalid`;
   - the Stop cap;
   - a TUI tmux run on a scratch daemon, after verifying that its socket is keyed by `sha256(CODEX_HOME)` (11 E1).
3. **Quality eval**, the gating milestone. No gain has been shown yet (14 §5).

   **Arms.**
   - **A:** solo.
   - **B:** mode text only (12's hooks without gates), to isolate what the gates add.
   - **C:** full native-first.
   - **D (optional):** candidate A.

   **Tasks** (24, ground truth fixed before any run):
   - **F1:** 8 seeded-bug repos (3-5 bugs plus decoys). Metrics: recall, precision, fabricated-evidence rate.
   - **F2:** 8 questions about Codex source or this machine, answered by script. Metrics: accuracy, and false `verified-*` tags, checked mechanically.
   - **F3:** 8 implement tasks with hidden tests. Metrics: pass rate, plus "stopped for approval".

   **Size:** 3 seeds, so 216 runs for A-C. Tokens and wall time are recorded.

   **Grading:** F1 and F2 by script. F3 by hidden tests plus a blinded cross-family judge (`claude-aws`). 10 trivial prompts measure over-triggering, against the 20% baseline (14).

   **Pre-registered decision:** recommend `ultra default on` only if C beats A on F1 recall and F2 accuracy (bootstrap 95% CI excluding 0) and C ≥ B.

## 10. Milestones (item 10)

| M | Deliverable | Verify |
|---|---|---|
| M0 | `surfacecheck.py` (E1-E4 automated) | Passes on 0.167.1, 0.167.2 and 0.168.0 in scratch homes |
| M1 | **Audited verifier alone**: `cxu_verifier` role plus the SubagentStop audit. Useful immediately ("spawn a cxu_verifier to check X") | Fixture tests. Live: fabricated excerpt blocked and repaired in ≥8/10 runs; a never-satisfiable child is `invalid` after 3 blocks |
| M2 | 8 roles, ledger, PreToolUse rules (order, fork, naming, cache, recursion, single implementer) | Contract tests; live E1, E4; 0 grandchildren (n=3) |
| M3 | Stop invariants and caps; `ultra ledger` | Research task n=10: scout→workers→verifiers→critic shape in ≥9/10 (baseline 0/8, 12 E8); stall cap fires |
| M4 | Standing mode, skill, plugin, install and doctor in a scratch home **without bypass** | TUI tmux: 0-token toggles; FULL on startup and compact; brief reaches the child; fake agentmemory coexists; doctor catches a re-added plugin |
| M5 | Plan checkpoint, implementer, staleness | Plan turn ends `awaiting_user`; `impl_*` denied before the reply; a `corrected` precondition forces `plan_2` |
| M6 | Durability and bg: Esc, scratch managed-daemon restart, compaction, resume, `ultra bg` + wake | n ≥ 2 each; no completed task re-run after a restart |
| M7 | Quality eval | Pre-registered report with CIs; default-on decision |
| M8 | Real-home install with consent; uninstall; release CI | doctor passes; uninstall leaves no codex-ultra residue in config |

**Size** (about 2.5-3k lines in total).

| Part | Estimate |
|---|---|
| `cxu_hook.py` | about 900 lines |
| Skill | about 8 KB |
| Roles | about 2 KB |
| tools | about 600 lines |
| tests | about 700 lines |
| eval harness | about 400 lines, plus fixtures |

Time: M0-M3 in about 4 days; through M6 in about 2 weeks. M7's cost is dominated by model tokens.

## 11. Load-bearing assumptions

| # | Claim | Grade / test |
|---|---|---|
| A1 | Spawn args are plaintext in PreToolUse; the deny reason reaches the model and it complies | `[verified-experiment E1, E3, E4]` |
| A2 | `agent_type` equals the role name, and the SubagentStop matcher selects by it | `[verified-experiment E1-E4]` + `[verified-source]` |
| A3 | The child rollout at SubagentStop holds the plaintext exec cmd and output | `[verified-experiment E2/E3]` |
| A4 | An audit block makes the child re-run and correct | `[verified-experiment E2 n=1]`. Test: n ≥ 10 with real fabrication (M1) |
| A5 | `session_meta.agent_path` exists at SubagentStart | `[verified-experiment E4 n=1]` |
| A6 | Cache-by-deny prevents re-runs | `[verified-experiment E4 n=1]`. Test: after a real `daemon_recovery` (M6) |
| A7 | The gates make the full shape reliable | `[inferred]`. Test: M3 n=10 |
| A8 | The gates improve quality over solo | `[inferred]`. Test: M7 |
| A9 | Stop and SubagentStop gating behave the same in the TUI/daemon as in exec | `[inferred]`. Test: M4 |
| A10 | SubagentStop fires for children after a root Esc or idle | `[inferred]`. Test: M6 |

## 12. Fresh vs prior art; what is given up (item 11)

**What is new.**
- Prior engines (07, 13), and candidates A and B, all build or host a scheduler. Several nest `codex exec`, which fails on Linux (13).
- Neither they nor CC *audits evidence*: CC's StructuredOutput checks only shape (01). C checks that each `verified-experiment` claim was run by that agent and that the quoted output is real.
- Also new:
  - cache-by-deny;
  - binding via `session_meta`;
  - hook-built independent briefs;
  - staleness feeding into the plan lock.
- C supersedes 12's prompt-only mode and 03's JSON-only gate.

**What is given up, and whether it matters for research→plan→critique→verify→implement loops.**

| Lost | Matters? | Recovery |
|---|---|---|
| CC script compatibility (`agent/parallel/pipeline`, saved `.claude/workflows`, `/workflows`) | Little: ultracode scripts are written per task by the model (02 §1). It matters only for saved workflows (D1). | Candidate A's runtime as a later add-on |
| Program-order barriers | Order between phases matters, and the gates enforce it. Order within a phase does not. | Covered |
| Hash-chained journal / resume | Yes, given daily restarts (11 E13). | Cache-by-deny (E4) |
| Schema retry | Yes. | 3 blocks plus the audit, which is stronger |
| Budget | No; inert in CC (01). | Caps |
| Bulk fan-out (100+ items) | Sometimes: the root issues every spawn and absorbs every answer (10 G5). | 4 KB result cap; candidate A for bulk |
| Cross-model children (Bedrock) | Minor. | Same model, different effort |
| First-class background runs | Moderate. | `ultra bg`, with wake opt-in or next-turn delivery |

## 13. Decisions (flagged for user confirmation)

- **D1.** No custom runtime and no CC-script compatibility. *Confirm saved CC workflows do not matter.*
- **D2.** Roles go in `~/.codex/agents/codex-ultra/`. Side effect: `spawn_agent` shows `agent_type` and 8 roles in every session, even with the mode off (03 §2.2).
- **D3.** With the mode on, every spawn must use a `cxu_*` role, so the gates cannot be bypassed through `default`.
- **D4.** Caps: 3 SubagentStop blocks, 12 Stop blocks per turn, 3 critic rounds, 4 KB per result.
- **D5.** 9 threads, meaning 8 children. CC uses min(16, max(2, cpus−2)) (01).
- **D6.** `wake_on_agent_messages` is off by default (UnderDevelopment warning). Background results arrive on the next user turn.
- **D7.** Goals are not used. `create_goal` is limited to explicit requests, and Esc does not stop a goal, which continues on idle (`ext/goal/src/extension.rs:170-200`) `[verified-source]`. That would fight the Stop gate.
- **D8.** No `exec_command`/`apply_patch` hooks, to keep the matcher narrow. Principle 6 is therefore partly prose.
- **D9.** Plugin packaging, with upgrades only through `install.py --upgrade`.
- **D10.** Gates fail open, loudly, on internal error.
- **D11.** Python 3 stdlib only.
- **D12.** `ultra off` closes the open run.

## 14. Experiments run for this design

**Setup.**
- Scratch dir `/tmp/cxu-scratch-design-C-native-first/`.
- `python3 -I bin/mkhome.py …/home` copies `~/.codex/config.toml` read-only, without `[mcp_servers]`/hooks, with `memories=false` and `max_concurrent_threads_per_session=4`. It adds role `agents/cxu_verifier.toml` (effort low).
- `hooks/gate.py` is attached to PreToolUse (`collaborationspawn_agent`), PostToolUse (from E3), SubagentStart, SubagentStop (`cxu_verifier`) and Stop.
- Run command: `CODEX_HOME=…/home timeout 420 codex exec --skip-git-repo-check -s workspace-write -c 'approval_policy="never"' --json --dangerously-bypass-hook-trust "$P"`.
- Bypass is used in scratch only; trust without bypass is 12 E2/E9.
- Codex 0.167.1 `exec`, so no daemon or socket was involved. Artifacts are in `out/e1…e4/`.

**Results.**
- **E1: fork gate.**
  - The PreToolUse log showed `keys:["agent_type","fork_turns","message","task_name"], agent_type:"cxu_verifier", fork_turns:"all", message:"pv_eyJ…"`.
  - The model received the deny and re-spawned 3.4 s later with `fork_turns:"none"`.
  - SubagentStart and SubagentStop both had `agent_type:"cxu_verifier"`, and the matcher fired.
  - Told to answer from memory, the child graded its claim `inferred` instead of fabricating.
- **E2: audit, repair, barrier.**
  - The root's "SPAWNED" stop was blocked: Stop logged `missing:[child]` and returned CXU-BARRIER, so the root called `wait`.
  - At SubagentStop the rollout had 22 lines, a well-formed last line, and `exec_calls:[["python3 -c \"print(6*7)\"","…Output:\n42\n"]]`.
  - The excerpt `answer: 42` was blocked as "not a substring of the real output".
  - The child **ran the command again** (2 exec calls), answered `"output_excerpt":"42"`, and was accepted with `stop_hook_active:true`.
  - The root reported only the barrier.
- **E3: three parallel spawns.** They were strictly serialized as Pre→Post→Start, about 30 ms each. SubagentStart's `transcript_path` is the child's rollout. The NEW_TASK header was not yet written at that point, but `session_meta` was present.
- **E4: binding and cache-by-deny.**
  - SubagentStart read `agent_path:"/root/v_d"`.
  - With a pre-seeded cache entry for `v_a`, that spawn was denied (no PostToolUse) and `v_d` ran fresh.
  - The final answer: `{"task":"v_a","source":"cache",…}` and `{"task":"v_d","source":"fresh run",…}`.

Each result is n=1, except rollout completeness, which covered 4 children. No processes were left running.
