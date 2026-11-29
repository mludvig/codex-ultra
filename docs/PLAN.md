# codex-ultra: implementation plan

Status: **Accepted**, 2026-11-14 (proposed 2026-11-13; user decisions in §11). Merges design candidates A, B, C and the judges' verdicts: a
slimmed A with grafts from B and C. Tags: `[verified-experiment]` cites a
report and section (e.g. `15 P2` = `docs/research/15-*.md`); `[verified-source]` cites a Codex
rust-v0.167.1 file:line; `[inferred]` has not been verified. Corrections from the plan critique are
logged in [design/plan-critique.md](design/plan-critique.md); "plan critique" in a tag cites its
0.168.0 mock-model probes.

## 1. Goal

The goal comes from [OBJECTIVE.md](OBJECTIVE.md): a standing, opt-in Codex **mode** that reproduces
Claude Code dynamic workflows and ultracode. It runs a self-correcting loop (research → plan →
adversarial critique → verification → implementation → review) with many sub-agents under
deterministic control flow. The 7 discipline principles are enforced **by construction** wherever
code can enforce them. Quality comes before token cost. Prior art is learn-only (report 13):
nothing is forked, vendored or executed.

**Fresh approaches compared with the prior art (5+ months old):**
1. A config-level 30-minute yield, instead of prompting cells to block (14 E-A).
2. Mode text carried by hooks, which never reaches children (0/1,352, report 16).
3. Deterministic task names used as idempotency keys for adopting orphans (15 P2).
4. Every claim audited against the child's own rollout (C E2).
5. A gate appended by the runtime around a freely model-written script.
6. Hot enablement with no daemon restart (15 P3).
7. No external engine, so the nested-sandbox failure never arises (13).

## 2. Decisions

| # | Decision | ADR |
|---|---|---|
| D1 | v1 runs in-session: one blocking code-mode cell drives native V2 children. The background host is deferred | [0001](adr/0001-in-session-code-mode-engine.md) |
| D2 | Feature-route code mode plus `default_exec_yield_time_ms = 1800000`, with the no-pragma sentence | [0002](adr/0002-feature-route-code-mode-and-long-yield.md) |
| D3 | One canonical, versioned `cxu.js`, installed outside the hashed plugin dir | [0003](adr/0003-canonical-runtime-outside-plugin.md) |
| D4 | Durability by re-execution: result files, deterministic names, adopt order file → running → completed → followup → spawn | [0004](adr/0004-durability-by-re-execution.md) |
| D5 | Lost lanes after a restart: follow-up first, re-spawn as fallback | [0005](adr/0005-followup-first-lane-recovery.md) |
| D6 | Standing mode from plugin hooks carrying the report-16 v2 text. No skill for the mode (an explicit refine skill since D17) | [0006](adr/0006-standing-mode-via-plugin-hooks.md) |
| D7 | One PreToolUse spawn handler: lever B, plus the root-spawn rule while the mode is on | [0007](adr/0007-spawn-control-in-pretooluse.md) |
| D8 | anyOf claims audited at SubagentStop against the child rollout. Flow fails open, grade fails closed | [0008](adr/0008-audited-evidence-claims.md) |
| D9 | Runtime-appended gate: scout → fn → verifiers given claim text only → critic loop. Skipping it stamps UNGATED | [0009](adr/0009-runtime-appended-gate.md) |
| D10 | Explicit status set, monotonic time, `paused` on auth failure, no blind respawn | [0010](adr/0010-explicit-run-status-and-monotonic-time.md) |
| D11 | Run state in `/tmp/codex-ultra-$UID/`; since ADR 0023 runs per project, the registry per home, a write probe and 7-day pruning | [0011](adr/0011-run-state-under-tmp.md), [0023](adr/0023-runs-per-project-fail-fast-read-only.md) |
| D12 | Root Stop guard, restart rule and resume line for unfinished runs | [0012](adr/0012-stop-guard-and-restart-rule.md) |
| D13 | `writes:true` needs a new user turn before `confirmed:true` is accepted | [0013](adr/0013-plan-confirmation-by-user-turn.md) |
| D14 | Opt-in until a pre-registered eval with an ablation shows a gain | [0014](adr/0014-opt-in-until-eval.md) |
| D15 | Doctor and surface check per Codex version; the runtime self-checks | [0015](adr/0015-doctor-and-surface-check.md) |
| D16 | ~~Worker escalation guard~~ **rejected** by the user (2026-11-14): worker escalations use Codex's normal approval flow | [0016](adr/0016-worker-escalation-guard.md) |
| D17 | `$codex-ultra:refine`: an explicit skill for a fixed plan → lens critique → implement → 3-round review loop in the runtime; stops only for the user's decisions, taken from the hook | [0025](adr/0025-refine-skill.md) |

**Code convention:** wherever a decision lands at a specific place in the code, that place carries a
one-line pointer to its ADR. Examples: `// ADR-0004: adopt order; do not reorder` above `reconcile()`
in `cxu.js`; `# ADR-0007` above the spawn handler in `cxu_hook.py`.

## 3. Architecture

```
user: prompt | steer | "ultra ..."
        v
+-- Codex root thread (user's daemon or CLI) ----------------------------+
| cxu_hook.py (plugin hooks, stdlib Python)                              |
|   SessionStart{startup,clear,fork,compact} -> FULL ; {resume} -> dedupe |
|   UserPromptSubmit -> toggles (0 tok) | ultracode | SPARSE/10 | EXIT   |
|   PreToolUse[collaborationspawn_agent] -> lever B + root-spawn rule    |
|   SubagentStart -> CHILD + agents/<id> ; SubagentStop -> claim audit   |
|   Stop -> unfinished-run guard (once per epoch)                        |
| root model writes ONE exec cell (no pragma) -> V8 code-mode cell       |
|   blocks <=30 min; a steer yields it and the model re-waits            |
|   cxu.js: scout -> fn (model-authored) -> Gate (verifiers) -> critic   |
|           journal | deterministic names | adopt | status | ledger      |
|      v tools.collaboration__{spawn_agent,list_agents,followup_task,..} |
| native V2 children: user sandbox, fork_turns "none", CHILD text,       |
|   write out/<task>.out + claims; verifiers get claim text only         |
+------------------------------------------------------------------------+
state   /tmp/codex-ultra-$UID/<repoKey>/<runId>/ ; registry .../.<sha256(realpath CODEX_HOME)[:12]>/ (ADR 0023)
runtime ${XDG_DATA_HOME:-~/.local/share}/codex-ultra/runtime/<ver>/cxu.js + current (ADR 0003)
```

| Component | Size | Evidence |
|---|---|---|
| `runtime/cxu.js`: engine (§3.1), grown from `runtime-adopt.js` (adopt suite 5/5) and `runtime.js` (unit 20/20); `refine()` since ADR 0025 | ≤1100 LOC (ADR 0025; was ≤900) | loader/API [verified-experiment 10, 16]; adopt [verified-experiment 15 P2]; Gate [inferred] |
| `marketplace/plugins/codex-ultra/hooks/cxu_hook.py`: 6 events (§3.2), grown from report 16's hook | ≤500 LOC | SessionStart/UPS/SubagentStart [verified-experiment 12, 16, 19]; lever B [verified-experiment 15, 19]; audit [verified-experiment C E2 n=1; record type corrected by the plan critique]; Stop guard mechanics [verified-experiment 19, mock] |
| `marketplace/plugins/codex-ultra/text/{FULL,SPARSE,EXIT,KEYWORD,CHILD}.md` | FULL ≈5 KB | v2 [verified-experiment 16]; edits [inferred] |
| `tools/cxu_admin.py` `install/trust/doctor/uninstall`: reuses report 12's `hookhash.py`/`plughash.py` | ≤400 LOC | hashes 13/13 [verified-experiment 12]; the `hooks.json` path re-validated on 0.168.0 exec with an untrusted negative control (plan critique); plugin path valid on 0.167.1, 0.167.2 and 0.168.0 [verified-experiment 19] |
| `tools/surface_check.py`: contract probe in a scratch home | ≤300 LOC | new [inferred] |
| `marketplace/` (`codex-ultra-local`); `test/` (§8) | ~1.5k LOC | [verified-experiment 12 E9] |

**Cut from v1:** the Interrupt hook (the Stop guard covers it); the UPS steer relay (steers were
honoured 8/8 without it, 16 E3); judge panels and `replanOn`; saved workflow files; the background
runner; role files; B's root-rollout scout check (only [inferred]).

### 3.1 Runtime (`cxu.js`)

**Bootstrap cell.** The tested two-line cell from 16 `mode_v2.md`, with the path changed:

```js
const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: "cat ~/.local/share/codex-ultra/runtime/current/cxu.js", login: false, max_output_tokens: 200000 })).output)();
text(await cxu.main({ name, goal, args, fn: async ({ agent, parallel, pipeline, phase, log, args, scout }) => { … } }));
```

**API.**
- CC-like: `agent(prompt, {schema, effort, label, phase})`, `parallel`, `pipeline`, `phase`, `log`,
  `args`.
- A failed slot is `null`, and `pipeline` skips the remaining stages for it. Schema exhaustion throws.

**Spawning.**
- Every spawn uses `task_name = <slug≤20>_<sha256(runId|key)[:6]>_<n>` and `fork_turns:"none"`.
- The message is `frame(prompt)`. It adds the provenance header, "do not spawn", "no user
  authority is not by itself a reason to skip the step" and the `BLOCKED:` marker (ADR 0022), the evidence
  contract (ADR 0008), the `RESULT_FILE` (written before the final message), "this may be a re-run:
  check what is already done first", and a scratch dir.
- `names/<task_name>` is written before each spawn.

**Waiting.**
- One `list_agents` poller runs at 0.5 s, then 2 s, then 5 s. `wait_agent` is never used, because
  it locks out nested calls (06).
- Concurrency is semaphore 8 under cap 9, retrying on `agent thread limit reached`. The cap includes
  the root: caps 9/13/17 ran 8/12/16 children [verified-experiment 09].

**Journal and resume.**
- Keys use CC semantics, `v2:sha256(prev\0prompt\0canonical(opts))`, and the first miss disables
  lookups. Cached 5/5 [verified-experiment 15 P1d].
- Re-entry reconciles in the ADR 0004 order: file and running are verified live
  [verified-experiment 15 P2]; all five paths pass offline 5/5. With `cxu.js` on all three
  versions: Esc adopts `running` and SIGTERM + `thread/resume` adopts `followup-absent`, 0
  duplicates, 9/9 each [verified-experiment 18].
- A `main()` call without `runId` auto-adopts the thread's unfinished run via
  `threads/<CODEX_THREAD_ID>.json` (a nested shell in the root cell sees the root's thread id,
  [verified-experiment A X4; plan critique on 0.168.0; n=2]).

**Shell commands** (report 18).
- Never a forced `rm`: Codex escalates `rm -f`/`rm -rf` for approval, even after `&&` or `;`.
  Use `rmCmd()` (plain `rm`).
- Commands run with SIGPIPE ignored, so no pipe may have a reader that exits before its writer.
- stderr is merged into the output in no stable order; reads are framed.

**Status and budget.**
- ADR 0010 statuses. Timeouts use the poll-tick heartbeat: cells have no `performance` global.
- Defaults: `maxAgents 64`, `wallMs 1.74M` (29 min, below the 30-min yield; ADR 0010), `maxRounds 3`.
- Every cap breach is listed in `result.caps`, never applied silently.

**Gate (ADR 0009).**
- The scout runs with n=1.
- One verifier per producing agent, split above 12 claims.
- The critic returns `{gaps[], replan, done}`, with at most 8 gap workers per round.
- **`verified-*`** needs the author's audit to pass **and** a verifier's own audited evidence
  confirming it. `corrected` takes the verifier's version. `refuted` is removed and listed.
  `unverifiable` and `inconclusive` become `inferred`.
- A verifier that touches `claims.jsonl` or another agent's `out/` is `inconclusive`. The audit
  enforces this.

**Outputs.**
- Files: `claims.jsonl`, `report.md` (findings by grade, refutations, gaps, caps) and `result.json`.
- The model sees at most 3,000 characters: `{runId, status, ungated, counts, failures, caps, gaps,
  reportPath}`.
- `main()` fails fast with "run cxu_admin.py doctor" if the `collaboration__*` tools are missing.

### 3.2 Hook (`cxu_hook.py`) and mode texts

| Event (matcher) | Behaviour | Evidence |
|---|---|---|
| SessionStart {startup,clear,fork,compact} | If the mode is on: FULL with `additionalContextLimit: 0`, plus one line for an unfinished run. The version line moved to `cxu_admin.py doctor` | 13/13 re-injected; 63/63 requests with exactly 1 FULL [verified-experiment 16 E2]; with the shipped FULL on the real model, 16/16 re-injected and 40/40 root requests with exactly 1 FULL [verified-experiment 20] |
| SessionStart {resume} | Skip if `<!-- cxu:full v1 -->` is present since the last compaction | 27/27 [verified-experiment 16]; 6/6 `exec resume` turns added no second copy [verified-experiment 20] |
| UserPromptSubmit | Never blocks (ADR 0021): a toggle passes through with its banner for the model to relay (1 request). `ultra resume/cancel` pass through. `ultracode` keyword (quote- and path-aware). SPARSE every 10, EXIT once. ≤1 injection per `turn_id`. A steer is never blocked (ADR 0019). Skips children, guardian and memory agents. `lastUserPromptAt` moves to M8 (ADR 0013) | [verified-experiment 12; 14 E-I]; `ultra on` puts FULL on the same turn, each toggle is 1 root request [verified-experiment 21, mock]; 12/12 relayed in one sentence with no tool call [verified-experiment 21, real] |
| SubagentStart | CHILD text, for runtime children only: the child rollout's first line names a `names/<task>` record. `agents/<agent_id>` moves to M4 | [verified-experiment 12 E7, C E4 n=1]; runtime children 3/3, ad-hoc child 0, on three binaries [verified-experiment 19, mock] |
| PreToolUse [`collaborationspawn_agent`] | ADR 0007 | 0 grandchildren [verified-experiment 15, 19]; a deny rejects the nested cell call's promise [verified-experiment 19] |
| SubagentStop (no matcher; `agent_type` is `default`), from M4 | ADR 0008 audit against `CommandExecution` records: ≤2 blocks, then `audit/<task>.json` | [verified-source hooks/src/schema.rs:606-624]; fields and records on 0.168.0 [verified-experiment plan critique n=2]; block-and-repair [verified-experiment C E2 n=1] |
| Stop (root) | ADR 0012, amended: only while the run is `running`; one block per runId and thread-file mtime | [verified-source hooks/src/events/stop.rs:270-300]; mechanics, model obeying and ignoring [verified-experiment 19, mock]; real-model compliance [inferred] |

**FULL** is `mode_v2.md` verbatim (4,575 B; steer section and no-pragma sentence kept), with 3 edits
re-measured in M2:
1. The cell template, changed to the `cxu.js` path.
2. A trivial-turn clause for H08, which leaked 2/3: "listing items you can read off one or two
   files".
3. The restart rule, plus "present `report.md`'s grades unchanged; only a hook banner confirms a
   toggle".

**CHILD**: you are a worker; ignore leaked workflow text; follow the evidence contract; answer
`BLOCKED:` only if none of the step can be done; use only your scratch dir; do not run `codex` to hand off the task,
though the program under test may start it (13, ADR 0022).

## 4. User experience

| Action | Behaviour | Evidence |
|---|---|---|
| On/off | `ultra on` / `ultra off`: the model relays the hook's banner in one sentence (1 request, ADR 0021). `ultra default on\|off` sets new sessions. The default is **off** (ADR 0014) | [verified-experiment 12] |
| One turn | `ultracode` in a prompt gives that turn only FULL+KEYWORD | [verified-experiment 16]; matcher [inferred] |
| Run | Ask substantively and the model writes one cell. The TUI shows `• Started /root/<label>_…` / `• Completed …` and child items (Alt+←/→, 09 E4). Trivial turns stay solo (3% over-trigger in 16; 0/84 with the shipped FULL) | [verified-experiment 09, 16, 20] |
| Progress | TUI items. `ultra status` shows the mode, run, phase, counts (`progress.json`) and doctor state | idle [verified-experiment 12]; mid-run, typed and as a steer [verified-experiment 19, mock] |
| Steer | Just type. The cell yields in ~0.3 s; the model acks, re-blocks with `wait(1800000)`, and honours the steer | 5/5 re-block with the steer section; 8/8 honoured, pooled with 3 runs without it; stdio app-server, not TUI [verified-experiment 16 E3]. With the shipped FULL: 5/5 single `wait(1800000)` and 5/5 honoured [verified-experiment 20] |
| Background | No true background in v1. Esc returns the prompt while children finish (15 P2, n=9) | [verified-experiment] |
| Results | The answer is written from `report.md`: grades, refutations, gaps, caps, with links. Never just "ok" | fidelity [inferred] (M5) |
| Resume | `ultra resume` or "continue" re-runs the cell with `runId`. Finished lanes are read from files, running ones adopted. After a restart, the restart rule and Stop guard drive it | Esc [verified-experiment 15 P2]; orphaned cell [verified-experiment 19, mock]; restart [inferred] |
| Cancel | `ultra cancel` hands the model a cell that runs `cxu.cancel(runId)`: the run is marked cancelled and its children interrupted | [verified-experiment 19, mock: 3/3 children stopped] |
| Hooks down | `cxu_admin.py doctor`. An `ultra status` reply without the hook's facts (default, run ID) hints the hooks are untrusted, but a model can invent them (ADR 0021) | role-play when untrusted [verified-experiment 12] |

## 5. Discipline: by construction vs prose

| Principle | By construction | Prose-only remainder |
|---|---|---|
| 1. No guessing; evidence grades | anyOf claims; SubagentStop audit against the child rollout's `CommandExecution` records (command equality, output substring, exit code, quote at `file:line±3`); unaudited means downgraded; `report.md` generated from the ledger | untagged root prose; whether a command tests the claim; root keeping grades (M5; if below 95%, add C's Stop honesty check) |
| 2. Scout first | runtime-owned scout before `fn`; its `work_items` become critic obligations | `fn` using the scout facts |
| 3. Independent adversarial verification | claim text only; `fork_turns:"none"` (runtime and PreToolUse); private scratch; the verdict needs the verifier's own audited evidence; 0 commands or ledger access means inconclusive; every claim logged confirmed/corrected/refuted/unverifiable/inconclusive | how adversarial the verifier is |
| 4. Completeness critic | mandatory critic; gaps become the next round (≤3); leftover gaps give `incomplete` | critic thoroughness |
| 5. Re-plan on changed preconditions | refuted scout facts dropped before `fn`; critic `replan` gives `replan-needed`; `writes`: a refuted plan assumption re-runs the planner (≤2) | the model re-authoring `fn`; steers |
| 6. Safe, isolated experiments | per-agent scratch dirs; no nested `codex`; lever B; tests only in scratch homes | workers using scratch; root edits; worker escalations judged by the normal approval flow (user decision, ADR 0016 rejected) |
| 7. Stay in the loop; confirm the plan | `awaiting_confirmation` plus the new-user-turn check (ADR 0013), from M8 only; steers preempt the cell | until M8, all of it (ADR 0013); ad-hoc root edits; reading a reply as approval |

Whether a turn gets a workflow at all is prose: 3% borderline over-trigger (2/72 pooled; 2/36 on the
held-out set), 100% of substantive turns (16; toy repo, n=50). With the shipped FULL: borderline 0/84
(Wilson 0-4.4%), substantive 50/50 (92.9-100%) (20; same repo).

## 6. Durability and safety

| Failure mode | Behaviour | Evidence |
|---|---|---|
| Steer | Yield in ~0.3 s, ack, re-block; the run continues | [verified-experiment 16 E3 5/5; 15 P3; 20 5/5 with the shipped FULL] |
| Esc | Cell dies, children finish; re-entry adopts via file (R≈9-10 s) or running (R≈80 s); 0 duplicates | [verified-experiment 15 P2 n=2 each]; 0.168.0 TUI untested |
| Daemon update, drain within grace | Cell finishes, rc 0, no recovery turn | [verified-experiment 15 P1, 300 s, n=2] |
| Daemon update past grace (SIGKILL) | In-flight children die; completed lanes reused; lost lanes revived by follow-up (~108.7k tokens/lane). Recovery turn re-ran the workflow only 2/5, hence the restart rule and Stop guard | kill/reuse [verified-experiment 15 P1 5/5]; rule and guard [inferred] |
| Turn ends while the cell is alive | Nested calls stall; each completes only while a later turn is active, and a `wait` on the cell lets it run. The Stop guard blocks once. If the model ignores that, `ultra resume` adopts the run and the old cell halts `superseded` (ADR 0018); `ultra cancel` stops it | [verified-experiment 19: `probe_stall`; `m2_live`, mock] |
| Compaction | FULL re-injected; state on disk | [verified-experiment 16 13/13; 20 16/16, real model]; compaction while a cell runs not seen [inferred: no root request to trigger it] |
| Host suspend | Poll-tick heartbeat: each tick adds at most 30 s | failure [verified-experiment 16]; no `performance` global [verified-source, plan critique]; fix [inferred] (M1 unit test) |
| Credential expiry | Children error and the runtime writes `paused`. The root's own next request fails too, so the user sees it after re-auth via the resume line or `ultra status`; resume by `runId` | child 401 → `paused`, root 401 → turn `failed` [verified-experiment 18, mock]; Bedrock missing/invalid-credential strings match `AUTH_RE` [verified-experiment 18]; a real expiry untested |
| Guardian breaker on a child | The child is interrupted, not the root: one CONTINUE follow-up, then `degraded` | [verified-experiment 15 P3 4/4]; [verified-source ext/guardian-reviewer/src/review.rs:224] |
| Over-trigger | 3% of borderline turns (2/72; CI 1-10%); 2-9x tokens. With the shipped FULL: 0/84 (CI 0-4.4%) | [verified-experiment 16 E4; 20] |
| Plugin update or untrusted hooks | Mode silently off, model may role-play; doctor detects it; re-trust with `t`. Runtime-only updates need no re-trust | [verified-experiment 12 E9] |
| Invalid `hooks.json`; feature-stage change on auto-update | All its hooks disabled (we validate our file); doctor flags the version and self-check fails fast | [verified-experiment 14 E-I, E-H] |
| Code-mode host OOM | All cells die; payloads on disk, previews ≤2 KB | [inferred from 06] |
| TUI exit mid-cell | Managed daemon: the turn and cell keep running with no client, the thread unloads 60 s after the turn ends, and `codex resume` shows the result. `--no-daemon`: the TUI hosts the cell, so exit kills it; re-entry adopts as after Esc | [inferred from 11 (TUI kill during a blocking MCP call, n=3+2; unload timer; E14)]; untested with a cell (M6) |
| Reboot | `/tmp` state lost; start fresh | accepted (ADR 0011) |
| Destructive worker escalation | Normal approval flow: the guardian or the user decides. **Accepted risk** (user decision, 2026-11-14) | [verified-experiment 13 V3: guardian approved `rm -rf .git` 2/2] |

**Honest statement.**
- v1 survives steers, Esc, compaction, and updates that drain within grace. Suspend survival is
  [inferred] until M1/M6.
- A SIGKILL kills every in-flight child (15 P1b). Completed lanes are reused; each lost lane is
  followed up (~108.7k tokens), on top of 130-273k root restart overhead.
- Reboots and CC-style background notification are not covered.
- `shutdown_grace_seconds` (≤300, daemon `settings.json`; [verified-source
  app-server-daemon/src/settings.rs:15-16,40-43]) is user-owned and only recommended (ADR 0004).

## 7. Packaging

**Real-home install requires explicit user consent (M7).** The user runs each step after rehearsing
in a scratch home.
1. Preflight (read-only): `codex --version`, then `python3 -I tools/surface_check.py --bin
   ~/.local/bin/codex --bin <each daemon release bin>`. It runs only in a scratch CODEX_HOME, with
   its socket hash asserted not to be the user's.
2. `cp ~/.codex/config.toml ~/.codex/config.toml.cxu-bak-$(date +%s)`.
3. `python3 -I tools/cxu_admin.py install` prints a diff; `--apply`:
   - copies the runtime to `${XDG_DATA_HOME:-~/.local/share}/codex-ultra/runtime/<ver>/` (with
     `current` and a manifest);
   - inserts a `# >>> codex-ultra` … `# <<< codex-ultra` block before the first table (ADR 0020),
     containing `[features.code_mode]`
     (`enabled`, `default_exec_yield_time_ms = 1800000`) and `[features.multi_agent_v2]`
     (`enabled = true`, `non_code_mode_only = false`, `max_concurrent_threads_per_session = 9`,
     and the `root_agent_usage_hint_text`/`multi_agent_mode_hint_text` from the tested
     `mkhome.py`). `enabled = true` is required: without it the version comes from the model
     catalog (`core/src/config/mod.rs:1707-1714`). The research homes omitted it and got V2 only
     because `gpt-6.1-sol` is `v2` in `models-manager/models.json`; a model with no catalog
     entry got `multi_agent_v1` on 0.168.0 (plan critique);
   - refuses if either table exists, printing the keys to merge instead;
   - validates with `tomllib` and is idempotent.
4. `codex plugin marketplace add <repo>/marketplace`, then `codex plugin add
   codex-ultra@codex-ultra-local` [verified-experiment 12 E9].
5. Open a new TUI: in the "Hooks need review" dialog, inspect and press `t`; that is the consent.
   Exec-only use can instead run `cxu_admin.py trust --apply`, which shows a diff and makes a backup
   first; its hashes are valid on 0.167.1, 0.167.2 and 0.168.0 (report 19).
6. `ultra status` should show the instant banner. Then run `cxu_admin.py doctor`, `ultra on`, and a
   small task.
7. Optional: the user sets `shutdown_grace_seconds = 300`.

**Coexistence with agentmemory:**
- We never touch `~/.codex/hooks.json`. Our hooks come from a separate plugin source (12).
- The only matcher is PreToolUse `collaborationspawn_agent`. SubagentStart/Stop and Stop are
  matcher-less, filter in code, and fire rarely.
- agentmemory's PostToolUse is matcher-less and sync, and a matcher-less PostToolUse fires on nested
  cell calls, `collaborationlist_agents` polls and the runtime's own `exec_command` calls included
  [verified-experiment plan critique, 19]. The adaptive poll sets the rate: about 120 calls a minute
  for 10 s after a spawn, 30 a minute to 60 s, then 12 a minute [verified-experiment 19, stand-in].
  agentmemory's own per-call time is not measured; M7 checks it on the real home.
- Both plugins inject at SessionStart/UPS, and neither suppresses the other [verified-experiment 19, `probe_m2`].
- `memories` stays untouched, and hooks skip the memory-consolidation agent.

**Upgrade resilience (ADR 0015):**
- The journal records the runtime version, and a mismatch is a miss.
- A plugin update needs re-trust, which the doctor detects. Runtime-only updates do not.
- `surface_check` runs on each new binary.

**Uninstall:**
1. `codex plugin remove codex-ultra@codex-ultra-local`.
2. `codex plugin marketplace remove codex-ultra-local`.
3. `cxu_admin.py uninstall --apply`: removes the managed block and our `[hooks.state]` rows, with a
   backup.
4. `rm -rf ${XDG_DATA_HOME:-~/.local/share}/codex-ultra /tmp/codex-ultra-$UID`.

Verify: a diff against the pre-install backup shows only the user's own edits.

## 8. Testing and evaluation

**Offline contract tests** (no model, every change):

- **`node --test 'test/unit/*.test.mjs'`** ports the 20+5 prototype checks and adds:
  - a status matrix (7/7 failed agents never give `completed`);
  - a simulated suspend gap;
  - auth error → `paused`;
  - interrupted child → one follow-up, no respawn;
  - verifier prompts containing no author `command`/`output`/`quote`;
  - 0-command and ledger-reading verifiers → `inconclusive`;
  - critic bounds;
  - the UNGATED stamp;
  - version mismatch → miss;
  - name determinism.
- **`pytest test/contract`** runs golden hook stdin→stdout cases for:
  - every event and toggle;
  - the keyword matcher;
  - `turn_id` dedupe and the resume marker;
  - guardian and memory filters;
  - lever B and the root rule;
  - the SubagentStop audit on C E2/E3 rollouts and synthetic fabrications;
  - the Stop guard firing once per epoch;
  - `hooks.json` validity;
  - hash calculators against the report-12 fixtures;
  - installer idempotence and refusal;
  - a byte-identical uninstall round trip.

**Live smoke tests.**
- Scratch homes only (`mkhome.py`: no `[mcp_servers]`/hooks, memories off) under `/tmp/cxu-scratch-*`;
  socket hash asserted before every connect.
- Time-boxed; monotonic clocks; events filtered by root `threadId` (14, 16).

| Test | Pass |
|---|---|
| Esc → adopt | 0 duplicate spawns, n≥3 |
| SIGTERM mid-cell (60 s grace) → resume | cached lanes reused, no duplicate names, n≥3 |
| Steer with the real FULL | ≥4/5 single `wait(1800000)`; honoured 5/5 |
| Compaction | 1 FULL per request after compaction, n≥3 |
| Over-trigger (16's B/H/G sets plus enumeration prompts) | borderline ≤10%, substantive ≥95% |
| Long audit (T02-style) | 0 pragmas, n≥5 |
| Lever B | 0 grandchildren |
| SubagentStop fabrication | blocked, then repaired or downgraded, ≥8/10 |
| Stop guard in a recovery turn | resumed or reported, n≥3 |

**Quality eval: an explicit hypothesis, not a known result.**

The hypotheses:
- **H1:** gated mode beats solo on recall, on tasks where solo recall is below 70%.
- **H2:** the gates lower the false-verified rate compared with UNGATED.

Rounds 1-2 never showed a gain: 10/10 at ceiling (12).

Method:
- `test/eval/PREREG.md` is committed before any arm runs.
- **Arms:** S (solo, mode off), U (`discipline:'off'`) and G (gated). Same model and effort.
- **Task classes:**
  1. Seeded-bug repos (5-8 defects), scored on recall and precision by `file:line±3` plus defect
     id.
  2. Codex-source questions with known `file:line` answers, scored on accuracy and false-verified
     rate.
  3. "Find all X", scored on recall.
- **Ground truth** is held out; a blind judge is used only for ambiguous matches.
- **Also reported:** tokens, wall time and grade fidelity.
- **Statistics:** paired bootstrap, 95% CI.

Ship rules (ADR 0014):
- Default-on only if G−S recall is ≥+10 pp with the CI excluding 0, and precision is at most 5 pp
  worse.
- A gate stays only if it beats U on false-verified rate or recall.
- Otherwise simplify.

## 9. Milestones

Each milestone ends with its verify step green and ADR comments in its code.

**Order (user decision, 2026-11-14):** M0 → M1 → M2 → M4 → M8 → M6 → M7 → M3 → M5. The eval no
longer gates features; it decides default-on and which gates stay (ADR 0014). Running the evals
after the real-home install is a planning choice: the mode stays off by default until M5.

| M | Deliverable | Verify | Consent |
|---|---|---|---|
| **M0** | `surface_check.py`; scratch harness (`mkhome.py`, stdio driver, socket-hash assert) | `python3 -I tools/surface_check.py --bin ~/.local/bin/codex --bin …/0.168.0-…/bin/codex` all PASS, including the nested-call hook names and payloads (`Bash` `{command}`, `collaborationspawn_agent`), the SubagentStop fields, `CommandExecution` records in child rollouts, no `performance` global (all seen once on 0.168.0 by the plan critique), and the `collaboration` namespace present under the managed block (without `enabled = true` a model with no catalog `multi_agent_version` got `multi_agent_v1`, plan critique); results recorded in `docs/research/` | no |
| **M1** | `cxu.js` core: API, journal, names, adopt, poller, statuses, monotonic time, pause, self-check (no gate) | `node --test 'test/unit/*.test.mjs'` green, including a heartbeat test with a faked `Date.now()` jump; live Esc → adopt with 0 duplicates, n=3; SIGTERM → resume reuses lanes, n=3; a 12-child fan-out completes | no |
| **M2** | Plugin and hook (SessionStart, UPS, SubagentStart, lever B plus the root rule, Stop guard); FULL with 3 edits; `cxu_admin --home <scratch>` | `pytest test/contract` green; toggles at usage 0/0; steer ≥4/5; compaction n≥3; over-trigger ≤10% / substantive ≥95%; 0 grandchildren; plugin trust hashes valid on 0.168.0; mid-run `ultra status` shows phase and counts; agentmemory stand-in PostToolUse calls counted per run. **Smallest useful product:** `CODEX_HOME=<scratch> codex` | no |
| **M3** | Eval harness plus **pilot** S vs U, class 1, 6 tasks × 2 reps | solo recall <70%; U−S delta and CI recorded; continue/rethink decision written down | no |
| **M4** | Discipline layer: claims, audit, scout, Gate, critic, ledger, `report.md` | planted false "tests pass" refuted or downgraded ≥9/10; planted wrong quote fails 10/10; a claim whose command ran inside an exec cell passes the audit; 0-command verifier `inconclusive`; UNGATED stamp | no |
| **M5** | Full eval: 3 classes × ≥10 tasks × S/U/G | PREREG metrics with CIs; ship and gate-keep decisions; grade fidelity ≥95%, otherwise add the Stop honesty check | no |
| **M6** | Durability on 0.168.0+, TUI against a scratch managed daemon | n≥5 each: Esc, SIGTERM at 60 s, Stop guard in a recovery turn, TUI exit; 300 s grace n=2 | no |
| **M7** | **Real-home install** (§7) | `doctor` green; `ultra status` relays the banner; one real task; agentmemory still logs; uninstall rehearsed | **YES**: config edit, trust `t`, `~/.local/share`, grace |
| **M8** | `writes:true`: planner, plan critique, `awaiting_confirmation`, implementers on disjoint files, review. Built after M4; not gated by the eval (user decision, 2026-11-14) | stops at `awaiting_confirmation`; same-turn `confirmed:true` refused; a new turn reuses the journal; a verifier runs the tests | yes (real repos) |
| (v2) | Background host (B's runner plus socket delivery) | only if M5 shows value; n≥3 restart survival | **yes** (sockets) |

## 10. Risks and open questions

| Risk | Grade | Mitigation |
|---|---|---|
| Quality gain over solo unproven | [verified-experiment 12: at ceiling] | M3, M5; opt-in |
| `code_mode`/`instant_interrupt` UnderDevelopment; the daemon auto-updates ~daily | [verified-source stages; verified-experiment 14 E-H] | doctor, surface check, self-check |
| SIGKILL past grace loses in-flight work; restart overhead 130-273k tokens | [verified-experiment 15 P1] | re-execution; grace advice |
| Restart rule and Stop guard compliance in recovery turns | guard mechanics [verified-experiment 19, mock]; model compliance [inferred]: the M2 real-model runs never hit the guard (20) | M6 |
| SubagentStop audit is n=1, 0.167.1 exec; `aggregated_output` truncation for large outputs | [verified-experiment C E2 n=1]; truncation [inferred] | M0, M4 (fails closed) |
| agentmemory PostToolUse cost on nested calls; mid-run `ultra status` | firing, call rate and mid-run status [verified-experiment 19, stand-in]; agentmemory's per-call time [inferred] | M7 |
| Plugin trust hashes on 0.168.0 | [verified-experiment 19: valid on three binaries, offline and TUI writers] | doctor re-checks |
| TUI Esc and exit on 0.168.0 | untested | M6 |
| OpenAI direct provider (G8) | untested | out of scope |
| FULL edits shift over-trigger | [verified-experiment 20: borderline 0/84, substantive 50/50 after the 3 edits] | re-run `m2_real.py over` after any FULL edit |
| Echo fabrication passes the audit; verifiers not adversarial enough | [inferred] | only a verifier's re-run confirms; M4, M5 |
| 30-min yield hits non-workflow cells even with the mode off | [inferred from 16] | documented; Esc or steer |
| Heartbeat timeouts across a real suspend | [inferred] | M1 unit test; M6 |
| Runs longer than 29 min return `incomplete` and need "continue" | decided (ADR 0010) | §11 item 8 |
| Spawn messages encrypted on Bedrock | [verified-experiment C E1] | bind via `task_name` and `names/` |
| `fn` ignores scout work items | [inferred] | critic obligations |

**Open questions:** is the feature-route warning acceptable long-term? Worktrees for M8? Does M5 justify a background host?

## 11. Choices to confirm

Decided here, not given. **User decisions, 2026-11-14:** item 5 (global block) and item 25 (no
background mode in v1) confirmed; item 18 changed (normal approval flow); M8 no longer waits for
the eval (§9). The remaining items were accepted as proposed.

1. **Names:** `codex-ultra`, `cxu.js`, `cxu_hook.py`, `cxu_admin.py`, `surface_check.py`,
   `codex-ultra-local`, marker `<!-- cxu:full v1 -->`.
2. **Toggles** `ultra on|off|status|default on|off|resume|cancel`, keyword `ultracode`.
3. **Default off** until M5.
4. **Cadence:** SPARSE every 10 prompts, EXIT once.
5. **Feature route,** with its warning and global effects even when the mode is off: code mode, a
   30-min yield, and the hint texts.
6. **Yield** of 1800000 ms.
7. **Concurrency:** cap 9 with semaphore 8 (8 was the tested value).
8. **Budget:** `maxAgents 64`; 29 min (`wallMs` below the 30-min yield, ADR 0010); 3 critic rounds; ≤8 gap workers per round; scout n=1; 1
   verifier per producer, split above 12 claims; ≤3,000 characters to the model.
9. **Audit:** ≤2 blocks, a ±3-line quote window, downgrade when unaudited.
10. **Verifier effort** `xhigh` if exposed, otherwise inherited.
11. **Stop guard:** once per run per interruption epoch.
12. **Lane recovery:** follow-up first (ADR 0005).
13. **Interrupted child:** one CONTINUE follow-up, then a named failure.
14. **Auth errors:** `paused`.
15. **Locations:** state in `/tmp` (lost at reboot); runtime in `~/.local/share/codex-ultra/`.
16. **UNGATED** only via `discipline:'off'`, which FULL does not mention.
17. **Root-spawn rule** while the mode is on.
18. **Escalations:** workers use Codex's normal approval flow; no guard (user decision; ADR 0016
    rejected).
19. **Isolation:** scratch dirs, not worktrees, in v1.
20. **API:** CC-like; no unmodified CC scripts, no vm realm.
21. **FULL:** v2 plus the 3 edits.
22. **Grace:** recommend 300 s, applied by the user.
23. **Eval:** thresholds ≥10 pp, CI excluding 0, precision −5 pp; solo below 70%; pilot 6×2; full
    3×≥10×3; fidelity ≥95%.
24. **Root edits** allowed while the mode is on.
25. **No background mode** in v1.
26. **Trust bootstrap:** TUI `t` first.
27. **Cuts:** the Interrupt hook, steer relay, saved workflows, judge panels, role files, and the
    `tools`/`Math`/`Date` shadowing (plan critique: unverified, and a non-deterministic prompt is
    already a safe journal miss).
28. **Matcher-less** SubagentStop, filtered by `agents/<id>`.
29. **Principle 7 is prose-only until M8** (ADR 0013), including in read-only workflows whose children
    can still edit under `workspace-write`.
30. **`[features.multi_agent_v2] enabled = true`** in the managed block, forcing V2 for every
    model rather than relying on the catalog (plan critique).
