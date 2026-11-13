# Candidate A: session-native engine

**Status:** candidate design (architect A). **Codex baseline:** 0.167.1 CLI, 0.168.0 daemon.

Evidence grades:
- `[verified-experiment]` cites a report section or one of this design's own runs, X1-X5 in §13.
- `[verified-source]` cites `file:line` in rust-v0.167.1 (`/tmp/cxu-src/codex/codex-rs`).
- `[inferred]` is a claim nobody has tested.

Report numbers such as "09 E5" refer to `docs/research/`.

## 0. One paragraph

The workflow engine is a JavaScript runtime, `cxu.js`, that runs inside **one code-mode `exec`
cell of the user's own Codex turn**. Children are native V2 sub-agents spawned through
`tools.collaboration__*`. That gives us for free:
- the user's prompt cache;
- TUI `Started`/`Completed` items and per-child sub-agent views;
- guardian approvals that run in parallel;
- instant-interrupt steering.

A long default yield keeps the cell blocking for the whole workflow, so there are no `wait`
polls and no idle-thread stalls.

A Codex plugin adds two things:
- **Standing mode.** Hooks inject the mode text, handle toggles, forward steers, mark
  interrupts and deny grandchild spawns.
- **A discipline standard library** that the runtime enforces. Claims need evidence, gates check
  that evidence mechanically, independent verifiers re-run the commands, a critic is mandatory,
  and a claim ledger is kept on disk.

The weaknesses of running in-session are handled inside this model, with no background engine:
- **Esc, restarts and TUI exit:** journal-reconciling re-entry. The runtime auto-adopts the
  thread's unfinished run, which is keyed by `$CODEX_THREAD_ID`.
- **Lost children:** deterministic child names, so a re-spawn either collides (meaning adopt) or
  is a fresh attempt.
- **Polling after a steer:** a re-block rule.

## 1. Decisions to confirm (the user should check these)

| # | Decision | Chosen | Alternative and why it lost |
|---|---|---|---|
| D1 | How code mode is enabled | **Feature route**: `[features.code_mode] enabled=true`. New threads pick it up with no restart. It shows a non-blocking warning, "does not advertise Code Mode support" (14 E-F; 09 E6) | Catalog route: silent, but needs a daemon restart and a catalog copy that must track a daemon that auto-updates about daily (14 E-H) |
| D2 | Recursion control | **Lever B** (a plugin PreToolUse deny on `collaborationspawn_agent` when `agent_id` is set; 0/4, both binaries) **plus lever C** (child text) (09 G9) | Lever A: deterministic, but requires the catalog route and nulling every catalog entry |
| D3 | Background engine | **None in v1.** Durability comes from re-entry (§7) | MCP detached runner (11): it survives everything, but it is a second engine, connects to the daemon socket, and loses the in-session benefits |
| D4 | Run directory | **`/tmp/codex-ultra-$UID/`** (mode 0700, owner checked). The sandbox can write it; `$HOME` is read-only from a sandboxed nested shell (X5) | `$CODEX_HOME/cxu/runs` (10 §4): survives reboots, but needs a `writable_roots` config edit or a guardian escalation on every write |
| D5 | Thread cap | `max_concurrent_threads_per_session = 9`, so the runtime semaphore is 8 (09: 9/13/17 validated) | 17 gives more fan-out but multiplies tokens |
| D6 | Re-entry | `main()` with no `runId` **auto-adopts** the thread's unfinished run of the same workflow. `fresh:true` opts out | An explicit runId only: the `daemon_recovery` turn re-ran from scratch (11 E13) |
| D7 | `wake_on_agent_messages` | **Off.** It is UnderDevelopment, global, and injects turns. It is unnecessary while the cell blocks | Turning it on would wake an idle root 4-8 ms after a child completes (09 E3) |
| D8 | Schema exhaustion | `agent()` **throws** after 5 repairs, matching CC. `parallel` and `pipeline` map the slot to `null` | Prototype behaviour: return `null` |
| D9 | Discipline | **Strict by default** while the mode is on. A workflow can declare `meta.discipline:'none'`, with a reason that is printed in the result | Advisory only |
| D10 | Global side effect | With ultra off, `exec`/`wait`, the warning and the collaboration hint text still exist in every session, because the config is global and launch flags detach the TUI (14 §TUI attach rules) | Per-thread config is not possible from the TUI |

## 2. Components and files

```
codex-ultra/ (repo)
  plugin/codex-ultra/                       # installed via a local marketplace (12 E9)
    .codex-plugin/plugin.json
    hooks/hooks.json                        # 6 handlers, narrow matchers, additionalContextLimit 0 on text-injecting handlers
    hooks/cxu_hook.py                       # stdlib-only Python, about 350 LOC
    runtime/cxu.js                          # engine, about 800 LOC (from the cxu-rt/0.3 prototype)
    runtime/ultra.js                        # discipline stdlib, about 400 LOC
    workflows/{review,bughunt,research,plan,fix}.js   # saved workflows (CC-compatible scripts)
    text/{FULL,SPARSE,EXIT,KEYWORD,CHILD,AUTHORING}.md
  marketplace/.agents/plugins/marketplace.json
  tools/cxu_admin.py                        # install | doctor | trust | uninstall; hash calculators (12 hookhash/plughash)
  tools/surface_check.py                    # Codex surface contract test (§10)
  test/{unit,contract,live,eval}/
```

**Bootstrap.** Pasting the runtime into a cell is rejected, so the model writes a two-line cell
(10 G2, 06 exp18). `<RT>` is the absolute plugin runtime path; the hook substitutes it into
FULL.md.

```js
const cxu = await new (async () => {}).constructor((await tools.exec_command({cmd: "cat '<RT>/cxu.js' '<RT>/ultra.js'", login: false, max_output_tokens: 200000})).output)();
text(await cxu.main({ workflow: 'review', args: { target: 'src/' } }));      // or { name, fn: async (api) => {...} }
```

- **No pragma.** `default_exec_yield_time_ms = 1800000` makes the cell block for the whole
  workflow. 13/13 cells blocked, up to 1,039 s, with 0 waits (14 E-A).
- **Cost.** About 657-1,186 root tokens per cell (10).

**State on disk** (`/tmp/codex-ultra-$UID/`):

| Path | Purpose |
|---|---|
| `runs/<repoKey>/<runId>/journal.jsonl` | Append-only. Entries: `launched`, `started{key,agentId,name,n}`, `result`, `failed`, `phase`, `steer` |
| `runs/<repoKey>/<runId>/script.js`, `meta.json` | The script and its metadata |
| `runs/<repoKey>/<runId>/claims.jsonl` | The claim ledger (§5) |
| `runs/<repoKey>/<runId>/out/<name>.out` | Child results (resultFiles mode; root growth is 57-84 tokens per child against about 490, 10) |
| `runs/<repoKey>/<runId>/progress.json` | Progress, read by `ultra status` |
| `runs/<repoKey>/<runId>/steer.jsonl` | Steers forwarded by the hook (§6) |
| `runs/<repoKey>/<runId>/result.json`, `report.md` | The final result |
| `threads/<CODEX_THREAD_ID>.json` | `{runId, workflow, scriptHash, status, startedAt, interruptedAt?}` |

- `$CODEX_THREAD_ID` is visible to a nested shell from a cell and equals the thread id (X4); hook
  `session_id` is the same value (11).
- Plugin state lives in `PLUGIN_DATA`: `state.json` holds `{default_on}`, `sessions/<sid>.json`
  holds per-session mode state. `PLUGIN_DATA` is outside the hashed cache, so writing it does not
  break trust (12 E9).

## 3. Execution engine (`cxu.js`)

**API, CC-compatible** (01 §2.4-2.9). A workflow script is either a CC-style script body with
`export const meta = {...}` (rewritten to `const meta`, 10) or an `fn`. It receives these globals:
- `agent(prompt, opts)`, `parallel(thunks)`, `pipeline(items, ...stages)`;
- `phase(name)`, `log(msg)`, `args`, `budget`;
- `workflow(name, args)`: one nesting level, sharing the parent's journal;
- `ultra` (§5), `readFile(path)`.

`opts` takes `{schema, model, effort, label, phase}`. `effort:'max'` maps to `xhigh`. CC-only
options are accepted and **logged as ignored**: `isolation`, `agentType`, `disallowedTools`,
`bashCommandClamp`. Semantics follow CC:
- `parallel`/`pipeline` map slot failures to `null`, and bad input throws;
- `pipeline` skips the later stages of an item after a `null`;
- schema exhaustion throws (D8).

**No raw `tools` inside workflows.** The script is built as `new AsyncFunction('agent', …,
'tools', 'Math', 'Date', body)`, with `tools` bound to `undefined`.

- *Why `tools`:* scripts cannot run side-effecting commands from the root turn. A guardian denial
  there counts toward the root turn's circuit breaker, and 3 denials kill the whole cell (09 E10).
  Every side effect therefore happens in a child, where the breaker kills only that child.
- *Why `Math` and `Date`:* they are shadowed by deterministic versions so that resume prefixes
  stay stable (a CC-style shim, 01).
  - `Math.random` uses a PRNG seeded by the runId.
  - `Date.now()` and `new Date()` are frozen at run start.

**Child spawn** (06, 10):
- The call is `spawn_agent({task_name, message: frame(prompt), fork_turns:'none', model?,
  reasoning_effort?})`.
- `frame()` adds:
  - the provenance header `[Workflow harness - computed task]`, with the task indented by two
    spaces;
  - "do not spawn sub-agents or start workflows";
  - the evidence contract (§5);
  - pending steers (§6);
  - the JSON Schema clause;
  - the `RESULT_FILE` convention.

**Deterministic names.** `task_name = <slug(label)≤20>_<sha256(runId|key)[:6]>_<n>`.
- Names persist per thread, even across a process kill. A second spawn of the same name fails
  with `` agent path `/root/xa1` already exists `` (X1 n=2, X3 n=1).
- The runtime uses that as an idempotency primitive:
  - a re-spawn that collides means **adopt** that child;
  - `n` increments only for a deliberate respawn.
- This closes the crash window between a spawn and its journal entry.

**Waiting.** One shared `list_agents` poller with an **adaptive interval**: 0.5 s for 10 s after
any spawn or change, then 2 s, then 5 s once nothing has changed for 60 s.
- Never `wait_agent`: it takes an exclusive lock that freezes the other nested calls (06).
- The user's agentmemory `PostToolUse` hook has no matcher, so it fires on every nested call
  (12 measured 8,892 broad-matcher fires from polls). Adaptive polling bounds that to about 12
  per minute (§3a).
- Terminal statuses are `{completed}` or `{errored}` objects, and the strings `interrupted`,
  `shutdown` and `not_found` (09 E10).

**Concurrency and limits.**
- A semaphore runs at `concurrency = cap-1 = 8`.
- Spawns retry on `agent thread limit reached`, because over-cap spawns fail instead of queueing
  (09). Slots are reclaimed between waves.
- Caps follow CC: 1,000 agents, 4,096 items, 512 KiB script.

**Budget.**
- `budget = {maxAgents: 64, wallMs: 3_600_000, maxRounds: 3}` is enforced in `agent()`. A breach
  throws `BudgetExceeded`, and the cap is listed in `result.caps`; caps are never silent.
- Per-child token usage cannot be observed through tools, so `budget.tokens` is `null`
  (CC 2.1.323's token budget is inert as well, 01) `[inferred]`.

**Repair and recovery** (10 E2/E4, G3):
- *Bad schema:* `followup_task` up to 5 times, then a respawn with the prior answer, then throw.
- *Child evicted:* `followup_task` "repeat your final message" reloads it from its rollout.
- *Child `interrupted` or `errored`:* one respawn as `n+1`, with "your previous attempt was
  interrupted; avoid commands that need escalation". After that the result is `null`.

**Journal and resume** (CC semantics, 01 §2.6):
- Cache key: `v2:sha256(prev\0prompt\0canonical(opts))`, with lane fork/join hashes.
- The first miss in call order disables later lookups.

**Re-entry reconciliation** (new; X1 and X3 are the evidence). When `main()` starts with an
adopted or explicit `runId`, every `started` entry with no result is reconciled against one
`list_agents` snapshot:
- **Present and running:** wait on it (adopt).
- **Present and terminal:** take its result, from the out file or the status text.
- **Absent:** the child was lost in a restart or eviction.
  - First try `followup_task` once. This reloads the child with its history, and X3 shows it
    answers after a process kill.
  - If its out file is still missing after that turn, respawn it as `n+1`.

**Result.** `main()` returns at most 3,000 characters to the model:
`{runId, ok, error, counts, failures, caps, discipline, resultPath, reportPath, result}`.

**Self-check.** At `main()` start the runtime asserts that `tools.collaboration__spawn_agent` and
`tools.collaboration__list_agents` exist. If not, it fails fast with "run `cxu doctor`"
(upgrade resilience).

### 3a. agentmemory coexistence

- We never edit `~/.codex/hooks.json`. Our hooks live in the plugin bundle, which is a separate
  source, so there is no "loading hooks from both" warning (12).
- Our only `PreToolUse` matcher is exactly `collaborationspawn_agent`. It does not fire on polls.
- The user's agentmemory `PostToolUse` handler (no matcher) and `PreToolUse` handler
  (`Edit|Write|Read|Glob|Grep`) still fire on root nested calls and child tools. The default
  `PostToolUse` payload exists for every function tool (`core/src/tools/registry.rs:133-160`)
  `[verified-source]`. Firing on *nested* calls is `[inferred]` from 12's PreToolUse count.
  - Mitigation: adaptive polling.
  - Measure it in M3 with a stand-in that counts invocations.
- Our SessionStart and UPS text sits next to agentmemory's injected context. Neither suppresses
  the other `[inferred]`; this is checked in M3.

## 4. Standing mode (plugin hooks)

| Event (matcher) | Behaviour |
|---|---|
| `SessionStart` (startup, resume, clear, compact) | If the mode is on, inject `FULL + AUTHORING`, about 12 KB, with `additionalContextLimit: 0`. The default 2,500-token limit truncated 17.5 KB to about 10 K characters, and 0 delivers everything (12, 14). **Compact always re-injects** (it re-fires, 12). **Resume is de-duplicated:** skip it if the transcript already holds the `<!-- cxu:full vN -->` marker since the last compaction. If `threads/<sid>.json` shows an unfinished run, append one line: "Unfinished run R (workflow W). If the user wants to continue, re-run its cell; the runtime resumes it." |
| `UserPromptSubmit` | **Toggles** are blocked with a message, costing 0 model tokens (12): `ultra on`, `ultra off`, `ultra status`, `ultra default on/off` (persistent), `ultra cancel` (this one passes through with context telling the model to run `cxu.cancel()`). **Keyword `ultracode`** uses a quote- and path-aware matcher (from CC, 02) and injects KEYWORD for one turn; it also injects FULL+AUTHORING if they are not in context yet. **While on:** inject SPARSE every 10 prompts after the last FULL or SPARSE. **After off:** EXIT once. **Turning on mid-session:** a blocked prompt cannot carry context, so FULL+AUTHORING are queued for the next non-toggle prompt. **Dedupe:** at most one injection per `turn_id`, because UPS re-fires on every steer (12). **Steer relay:** see §6 |
| `SubagentStart` | Inject CHILD (`additional_context` is supported, `hooks/src/schema.rs:410-424`). It fires once per ThreadSpawn child and carries `agent_id` (12 E7) |
| `PreToolUse` (`collaborationspawn_agent`) | If `agent_id` is present, deny: "workers must not spawn". This is lever B |
| `Interrupt` | Set `interruptedAt` and `turn_id` on `threads/<sid>.json` if a run is active. The event exists in 0.167.1 (`hooks/src/lib.rs:43`, `core/src/hook_runtime.rs:528`) `[verified-source]`; it is live-tested in M3 |

**Filters, applied to every handler:**
- ignore guardian sub-agent sessions, whose `session_source` is subagent "guardian" (12);
- ignore the memory-consolidation agent (`transcript_path` is `null` and the cwd basename is
  `memories` or `memories_v2`, 12).

**Texts.** These are our own wording; CC's texts are learn-only.
- **FULL** (about 2.5 KB):
  - When to run a workflow: every substantive task. Work solo only on conversational or trivial
    turns.
  - The exact cell shape with `<RT>`.
  - No pragma and no `yield_control`.
  - Never spawn directly; spawn only through the runtime.
  - Do not touch the run dir.
  - **The re-block rule:** "If `exec` returns `Script running with cell ID N` before the
    workflow finishes (a steer, or 30 min elapsed), answer any user message in one sentence, then
    call `wait({cell_id:'N', yield_time_ms:1800000})` once. Never use shorter waits." This was
    2/2 in X2.
  - The resume rule after Esc or restart.
  - Write the final answer from `report.md`, keeping the evidence grades.
- **AUTHORING** (about 9 KB): §5a.
- **SPARSE** (1 line), **EXIT** (1 line), **KEYWORD** (1 line).
- **CHILD:** you are a worker; ignore codex-ultra or workflow instructions that leaked through
  developer instructions, AGENTS.md or skills (these leaked to 28/28 children, 12); follow the
  evidence contract; run experiments only in the scratch dir you are given; never launch
  `codex`.

**Child isolation.** Hook text never reaches children: 0 of 1,398 child requests (12). CHILD
counters the channels that do leak. There is no plugin skill: skills leak to children, and an
untrusted install would "look" active through the skill (12 E9).

**Trust bootstrap without `--dangerously-bypass-hook-trust`.**
- **Primary:** Codex's native TUI dialog, "Hooks need review / 6 hooks are new or changed".
  Inspect, then press `t` to trust all (12 E9). That is the user's explicit consent.
- **Secondary**, for exec-only users: `cxu_admin.py trust --apply` writes the `[hooks.state.*]`
  rows with `trusted_hash` and `trusted_content_hash`. It computes them offline; the algorithms
  matched 13/13 and 3/3 (12). It prints a diff and a backup path first.
- `cxu_admin.py doctor` recomputes the hashes and reports trusted, untrusted or changed. Untrusted
  hooks are skipped silently in exec (12), so this is the only reliable check.

## 5. Discipline by construction (`ultra.js`)

**Evidence contract**, sent to every child by `frame()`:

```js
Claim = { id, statement, grade: 'verified-experiment'|'verified-source'|'inferred',
  evidence: { command?, cwd?, output?, file?, line?, quote?, reasoning? }, depends_on?: [id] }
```

`ultra.claimsSchema(extra)` wraps it as `{claims:[Claim], ...extra}`.

**Gates.** All of them are deterministic runtime code, except G3.

| Gate | Check | On failure |
|---|---|---|
| G1 shape | `verified-experiment` needs a non-empty `command` and `output` (an excerpt of at most 2 KB). `verified-source` needs `file`, `line` and `quote`. `inferred` needs `reasoning` | **Repair**: `followup_task` "claims X,Y lack evidence: add it or downgrade", at most 2 times. Then **downgrade** to `inferred`, flagged `gate:'G1'` |
| G2 quote | For `verified-source`, the runtime reads `file` lines `line±3` with `readFile`, which is read-only and root-safe. The whitespace-normalised `quote` must appear | Downgrade, and the claim is marked `quote-mismatch` for the verifier |
| G3 adversarial verify | Every `verified-*` claim goes through `pipeline(claims, verifier)`. The verifier is a **fresh child that never authored it**. It must re-run the command (or re-read the source) and return `{verdict: confirmed\|corrected\|refuted\|unverifiable, rerun:{command, output}, corrected?}` | A `confirmed` verdict without `rerun.output` is treated as `unverifiable`. `refuted` claims are removed from the findings and listed. `unverifiable` claims are downgraded to `inferred`. `corrected` claims take the verifier's statement and grade |
| G4 ledger | At `main()` end: every claim has a final status, at least one verify pass ran over the `verified-*` claims, at least one critic round ran, and caps are listed | `ok:false`, with `discipline.violations[]` in the result the model sees |

**Claim ledger.** `claims.jsonl` holds `add`, `gate`, `verdict` and `final` operations, with
`agentKey` and `phase`. `report.md` is generated from it as tables of findings by grade and
verdict, plus refuted, unverifiable, gaps and caps.

**Mandatory stages.** `ultra.run(spec)` is the skeleton that every saved workflow uses:

```js
await ultra.run({ goal, scout: {prompt, n}, plan?: fn, work: async (ctx) => claims, verify: {effort}, critic: {maxRounds: 3}, judge?: {n: 3, rubric}, confirmPlan?: true })
```

1. **scout:** facts and unknowns, as claims.
2. **plan:** optional. Its output is `{steps, assumptions:[claimId]}`.
3. **work.**
4. **G1, G2 and G3** on the claims.
5. **critic:** `{gaps:[{gap, why, next_action}], done}`. Its gaps become the next work round
   (loop until dry). Results are deduped by a `key` against `seen`, and the round cap is
   reported.
6. **report.**

The verify and critic stages cannot be disabled inside `ultra.run`. Custom `fn` workflows that
bypass it still hit G4.

**Automatic re-run triggers.**
1. A G3 `refuted` or `corrected` verdict on a claim in `plan.assumptions` triggers a **re-plan**
   with the corrected facts, at most twice. This is principle 5.
2. New steers in `steer.jsonl` feed the critic, and force one more round.
3. An `interrupted` or `errored` child is respawned once.
4. A critic with non-empty gaps starts another round, up to `maxRounds`.

**Plan confirmation** (principle 7). Saved workflows with `meta.writes:true` (`fix`, `plan`)
stop after the plan phase with `status:'awaiting_confirmation'` unless `args.confirmed===true`.
- The model must show the plan to the user.
- Re-running with `confirmed:true` auto-adopts the same run, so the scout and plan results come
  from the journal.

**Prose-only.** Runtime code does not enforce these:
- whether a turn gets a workflow at all: over-trigger is about 20% on borderline-trivial
  prompts (10);
- how good the decomposition and prompts are;
- that the model's final answer faithfully carries `report.md`'s grades;
- that the model re-blocks after a steer (2/2 with the rule, X2);
- that it does not call `spawn_agent` directly at root, or touch the run dir (10: 58% moved an
  in-repo dir; ours is out of the repo, which reduces but does not remove the risk);
- that children confine experiments to their scratch dir. The sandbox only limits writes to the
  workspace and `/tmp`.

### 5a. Authoring reference (AUTHORING.md, about 9 KB, the analog of CC's 17 KB skill)

1. The cell shape and the rules: no pragma, no `tools` in workflows, results go to files.
2. The API table with the CC differences: ignored options, token budget `null`, deterministic
   `Math` and `Date`.
3. The stdlib:
   - `ultra.run`;
   - `ultra.scout(q, {n})`;
   - `ultra.verify(claims, {effort, perspectives})` (adversarial, re-runs the evidence);
   - `ultra.critic(state)` (completeness);
   - `ultra.loopUntilDry(round, {key, maxRounds})`;
   - `ultra.judgePanel(cands, rubric, {n:3})` (median score; ties flagged);
   - `ultra.replanOn(assumptions, planFn)`;
   - `ultra.scratch(name)` (a per-agent scratch dir).
4. When to write a custom script versus using `workflows/*`.
5. Gotchas:
   - never `wait_agent`;
   - keep memory small, because one code-mode host per codex process is shared by every cell (an
     OOM kills them all, 06);
   - no in-repo state;
   - edits only by children that own disjoint files.
6. Two worked examples: a review with fan-out, verify and critic; and a fix with plan, confirm,
   implement, test and verify.

## 6. Long runs, progress and steering

**Blocking.** The cell blocks for the whole workflow (D1 config; 14 E-A).
- Past 30 min the cell yields, and the re-block rule applies.
- `budget.wallMs` defaults to 60 min, so a run reaches the 30-minute yield at most once.

**Progress.**
- The TUI shows `• Started /root/<label>_…`, `• Completed …`, and child `Ran` items. Children
  are viewable with Alt+←/→ (09 E4). Labels are readable by construction.
- `progress.json` holds the phase, done/running/failed counts and the last 5 `log()` lines.
- Typed `ultra status` is answered by the hook as a block message, costing 0 tokens.
  - When idle this is verified (12).
  - **Mid-run** it arrives as a steer: whether a UPS block also stops the instant-interrupt
    preemption is `[inferred]`; it is tested in M3.

**Steering.**
- A typed message preempts the blocked `exec` within 0.1 s (`instant_interrupt`, 14 E-G).
- The model answers, then re-blocks with one `wait`. This was 2/2 in X2: a single
  `wait{"yield_time_ms":1800000}` blocked for 42 s until completion, with no polling. Without
  the rule, 14 measured 3-5x root tokens.
- The UPS hook also appends the steer text (toggles excluded) to the active run's `steer.jsonl`.
  `frame()` adds unseen steers to every *later* child prompt, and the critic receives all of
  them. The workflow therefore honours a steer with no model involvement.

**Completion notification.** The cell result itself. A background `<task-notification>` is
given up (§11).

## 7. Durability

| Event | What happens | Response | Residual |
|---|---|---|---|
| Esc | The cell dies. Children and in-flight shells keep running (09 E5, n=6) | `Interrupt` hook marks the thread pointer. A re-run auto-adopts: in X1 (n=2) a new cell saw both orphans `running`, a duplicate spawn was rejected, and both results were collected. `ultra cancel` lets `cxu.cancel()` interrupt the unfinished children | Orphans spend tokens until they are adopted or cancelled |
| Steer | Preempted, then re-blocked (X2) | §6 | Prose-only re-block |
| Turn ends while the cell is alive | Nested calls stall until the next turn (09 E2) | Prevented by blocking and the re-block rule. The next user turn resumes dispatch automatically | D7 knob if this turns out frequent |
| TUI exit (daemon-attached) | The thread unloads about 60 s later (11 E10). The turn is then cut `[inferred]` | On `codex resume`, SessionStart(resume) announces the unfinished run, and a re-run adopts it | Work in flight may be lost |
| Daemon update or restart | Drain, then SIGKILL after 60 s; then a `daemon_recovery` continuation, "…Check the current state before repeating actions" (11 E13 n=1). A kill mid-cell (X3, n=1, stdio): children are gone from `list_agents`, their shells died, names persist, and `followup_task` revives a child with its history | The model re-runs the cell. Auto-adopt (D6) replays journaled results, follows up absent children once, then respawns `n+1` | At most one stage of work lost. A real-daemon mid-cell run is untested (14 §5.3) |
| Compaction | SessionStart(compact) re-fires (12) | Re-inject FULL+AUTHORING. Run state is on disk | `[inferred]` the cell survives auto-compaction mid-turn |
| Guardian circuit breaker | Root-cell denials kill the workflow; child denials kill only that child (09 E10) | `tools` are shadowed in workflows, the runtime's own root calls are reads plus `/tmp` writes (X5), and children are respawned once | 0 root escalations by construction |
| Code-mode host OOM | Every cell in the process dies (06) | Payloads stay on disk, with at most 2 KB previews in memory | Shared daemon host `[inferred]` |
| Reboot | `/tmp` is lost | D4 tradeoff | Accepted |

## 8. Limits and sandboxing

**Recursion.** Levers B and C, plus the frame text. B denies child spawns deterministically
(09: 0/4). C alone gave 0/19 (probabilistic).

**Sandbox.**
- Children are native threads with the user's sandbox and approval policy, so the Linux
  nested-sandbox failure, where an inner bwrap cannot use a masked `/tmp/codex-daemon-$UID`, never
  arises (13).
- CHILD forbids launching `codex`.
- Keep `auto_review` plus workspace-write: in-workspace work needs no review, and escalations
  take about 2.7 s and run in parallel (09 G10). `doctor` warns if `approvals_reviewer="user"`,
  which turns N children into N sequential modal prompts.

**Concurrency.** cap 9, semaphore 8, slot retry. 16 concurrent children ran with no throttling
(09).

## 9. Lifecycle

**Install into the real home.** This needs the user's consent; the user runs each step.

1. Run `codex --version` and `python3 -I tools/surface_check.py --bin ~/.local/bin/codex`, plus
   each installed daemon release binary. The check uses a scratch `CODEX_HOME` only.
2. `cp ~/.codex/config.toml ~/.codex/config.toml.cxu-bak-$(date +%s)`
3. `codex plugin marketplace add <repo>/marketplace`
4. `codex plugin add codex-ultra@codex-ultra-local`
5. `python3 -I tools/cxu_admin.py install` prints the managed block below as a diff, and
   `--apply` appends it. It is idempotent and delimited by `# >>> codex-ultra` and
   `# <<< codex-ultra`. It refuses to apply if those tables already exist.

   ```toml
   [features.code_mode]
   enabled = true
   default_exec_yield_time_ms = 1800000
   [features.multi_agent_v2]
   non_code_mode_only = false
   max_concurrent_threads_per_session = 9
   root_agent_usage_hint_text = "Collaboration tools are callable inside exec cells as tools.collaboration__<name>. Never call wait_agent from a cell; poll list_agents."
   multi_agent_mode_hint_text = "Spawn sub-agents only when the user, codex-ultra mode text, or a running workflow script asks for it."
   subagent_usage_hint_text = "You are a worker: do not spawn sub-agents or start workflows."
   ```

   The keys are in `features/src/feature_configs.rs:308-335`.
6. Start a new TUI: the dialog "Hooks need review" appears. Inspect the hooks, then press `t`.
7. Type `ultra status`; expect "codex-ultra: off". Then `ultra on` and one small task. Check with
   `cxu_admin.py doctor`.

**Upgrade resilience.**
- `surface_check.py` asserts, against a binary in a scratch home, in about 90 s:
  - `exec`/`wait` exist;
  - the `collaboration__*` names;
  - the `list_agents` status shapes;
  - the strings `agent thread limit reached`, `already exists` and `Script running with cell ID`;
  - the hook event names and payload fields (`session_id`, `turn_id`, `agent_id`,
    `transcript_path`);
  - `SubagentStart` `additional_context`;
  - that the trust-hash algorithms reproduce `hooks/list`.
- `doctor` runs it for every new directory under `~/.codex/packages/app-server-daemon/releases/`,
  which it only reads.
- In repo CI, the check runs against the latest release.
- The runtime self-check (§3) fails fast in-session.
- A plugin update changes the content hash, so the TUI fails open with "Hook failed … approval
  required" (12). `doctor` detects that, and the user re-trusts with `t`.

**Uninstall.**
1. `codex plugin remove codex-ultra@codex-ultra-local`
2. `codex plugin marketplace remove codex-ultra-local`
3. `cxu_admin.py uninstall --apply` deletes the managed block and the `[hooks.state."codex-ultra@…"]`
   rows, after a backup.
4. `rm -rf /tmp/codex-ultra-$UID`

## 10. Testing

**Offline unit tests** (`node --test`, with a fake `tools` object that simulates spawn, status
transitions, eviction, `already exists`, slot limits and denials):
- CC-compatible keys and lanes, against fixtures from 01;
- the null barrier;
- schema repair, then throw;
- prefix resume;
- adopt reconciliation for running, terminal and absent children;
- the deterministic shim;
- that `tools` is shadowed;
- G1, G2 and G4 gates;
- ledger and report;
- the budget cap surfaced;
- `export const meta` parsing.

The prototype already passes 20/20 of these (10).

**Contract tests** (pytest): golden hook stdin to stdout for every event and toggle:
- the keyword matcher cases (quotes and paths, from 02);
- dedupe per `turn_id`;
- the resume marker;
- the guardian and memory-agent filters;
- lever B;
- the hash calculators against fixtures;
- the `hooks.json` schema (an invalid file disables all of its hooks, 12).

**Live smoke tests** (scratch home, stdio app-server; never the user's daemon; socket keying is
checked first, §13):
- X1-X3 automated as regression tests;
- a 16-child fan-out;
- lever B;
- steer re-block with the real FULL text, n≥5 (14 §5 asks for this);
- TUI via tmux;
- an agentmemory stand-in counting `PostToolUse` fires;
- the `Interrupt` hook;
- a mid-run `ultra status`.

**Quality eval** (`test/eval/`). Workflow (mode on) against solo (mode off), on tasks with
**ground truth** where pilot solo recall is below 70%. 12 found quality at ceiling, so easy tasks
prove nothing. Three task classes:
1. Seeded-bug repos with 5-8 injected defects: score recall and precision.
2. Codex-source questions with known `file:line` answers: score accuracy and grade honesty, i.e.
   the share of `verified-*` claims that are false.
3. "Find all X" completeness tasks: score recall.

Protocol:
- n≥10 per class and arm, and the same model;
- report tokens and wall time;
- bootstrap 95% confidence intervals;
- a judge blind to the arm, used only where ground truth is partial.

Ship rule: **default-on** only if recall improves by at least 15 percentage points with a CI
excluding 0. Otherwise the mode stays opt-in. A mode-off regression check (features on, ultra
off, against stock config) guards D10.

## 11. Milestones

| M | Deliverable | Verify |
|---|---|---|
| M0 | `surface_check.py` and the scratch harness (`mkhome`, stdio driver) | Green on the 0.167.1 CLI and the 0.168.0 daemon binary |
| M1 | `cxu.js`: CC API, journal, deterministic names, adopt, shadowing, adaptive poller, budget | Unit suite green. Live: X1 (Esc adopt) and X3 (kill, then respawn) pass n=3; a 12-child fan-out completes |
| M2 | `ultra.js`, gates, ledger, `report.md`, stdlib workflows `review` and `research` | Unit tests for the gates. Live: a planted fake `verified-experiment` claim ends as `refuted` or `downgraded`; a planted wrong `file:line` quote fails G2 |
| M3 | Plugin: hooks, texts, lever B, steer relay, `Interrupt`, status | Contract suite green. Scratch TUI: toggles cost 0 tokens; FULL is re-injected after `/compact`; re-block holds 5/5 with FULL; a steer reaches a later child prompt; 0 grandchildren; stand-in fire counts recorded |
| M4 | `cxu_admin.py` install, doctor, trust, uninstall | Scratch home: install, doctor green, uninstall leaves config byte-identical to the backup. Then the **real home**, with consent (§9) |
| M5 | Eval harness and the first report | Numbers with CIs; ship or opt-in decision |
| M6 | `fix` and `plan` workflows with confirmation gating | Live: `awaiting_confirmation`, then a confirmed re-run reuses the journaled scout and plan |
| (M7) | Headless runner (`codex exec` with the same plugin), **only if M5 or real usage shows a need** | None until triggered |

## 12. Fresh versus prior art, and what is given up

**Fresh** (supersedes earlier designs):
- **Session-native as the only engine.** 11 and 14 recommended a hybrid. The hybrid's
  justification was durability, and X1/X3 show re-entry recovers it at far lower cost.
- **Deterministic task names as idempotency keys**, plus **auto-adopt by `$CODEX_THREAD_ID`**.
- **Shadowing `tools`, `Math` and `Date`** in the workflow scope: root-side guardian safety and
  determinism in about 10 lines.
- **Hook-side steer relay** into the running workflow.
- **Mechanical evidence gates** (G1, G2, G4), a ledger, and plan-assumption re-plan triggers.
- The `Interrupt` hook, which no report has used yet.

**Learned, not forked** (13):
- CC: keys, journal and texts (01, 02);
- ultracodex: schema strictify and the repair idea;
- just-every: `loopUntilDry` and `adversarialVerify`;
- scasella: a `--plan` dry-run lint. We use it only as G4's "would this workflow pass discipline"
  check, deferred.

**Given up:**
- true background runs that survive the TUI and keep the user chatting freely; there is no
  `<task-notification>`;
- per-worker sandboxes and worktree isolation;
- token budgets;
- silence: one warning per thread (D1);
- per-thread enablement: the config is global (D10);
- durability across reboots (D4);
- lever A determinism, which needs the catalog route.

## 13. This design's experiments

All runs are in `/tmp/cxu-scratch-design-A-session-native/` (`$S`). Setup:
- **Home:** `bin/mkhome.py`, a copy of the user config without `[mcp_servers*]` or `[hooks*]`,
  `memories=false`, the feature route, a 1,800,000 ms yield, and cap 5.
- **Socket keying:** sha256 of the scratch home path is `77f9ab0d…`, which is not one of the user
  sockets (`471d08f8…`, `712bbf6b…`). Only a stdio app-server was used. Binary: 0.167.1.
- **Driver:** `python3 -I bin/drv.py esc|kill|steer HOME WORKDIR LABEL` (code in `bin/`, cells in
  `js/`).

**X1, Esc then adopt** (`x1esc`, `x1esc2`; n=2):
- The cell spawned `xa1` and `xa2` (`sleep 30; echo …`), journaled them, and slept.
- `turn/interrupt` came at about 7 s. Turn 2 ran a new cell from the journal.
- Output:
  ```
  first:{"/root/xa1":"running","/root/xa2":"running"}
  dup:"ERR agent path `/root/xa1` already exists"
  last:{"/root/xa1":{"completed":"DONE-xa1"},…}
  files: ADOPT-xa1 ADOPT-xa2
  waited_ms 30511 / 29464
  ```

**X2, steer then re-block** (`x2a`, `x2b`; n=2):
- The re-block rule was in the user prompt (a confound against FULL; M3 re-tests with FULL). The
  steer came at about 15 s.
- Root calls in each run:
  ```
  exec → "Script running with cell ID 1" (11.7 s / 11.6 s)
  wait {"cell_id":"1","yield_time_ms":1800000}
  → "Script completed" (42.2 s / 42.5 s)
  ```
- The final answer had `WORKFLOW-DONE` and `BANANA`. There were no other calls.

**X3, SIGKILL mid-cell, then restart and resume** (`x3kill`; n=1):
- The app-server was SIGKILLed 3 s after the journal entries; then a new app-server ran
  `thread/resume`.
- Output:
  ```
  first:{"/root":"running"}
  dup:"ERR agent path `/root/xa1` already exists"
  fu:"OK" → /root/xa1 {"completed":"REVIVED"}
  xa2 absent for 90 polls
  out files never written
  ```

**X4, thread id in a nested shell** (n=1, exec): a cell running `echo T=$CODEX_THREAD_ID`
returned `T=01a1d364-75c5-…`, which equals `thread.started`.

**X5, writable paths from a sandboxed nested shell** (n=1, workspace-write): writing under `/tmp`
returned `ok`, and the 0700 dir was created; `touch $HOME/.cxu-probe…` failed with "Read-only
file system".

## 14. Key risks

1. Code mode, `instant_interrupt` and multi-agent V2 from code are **UnderDevelopment**. The
   daemon auto-updates about daily. `surface_check` and the self-check detect breakage but cannot
   prevent it.
2. Re-block and resume compliance is prose: n=2 with the rule in the prompt; n≥5 with FULL is
   still owed.
3. A real-daemon restart mid-cell, and TUI exit mid-cell, are untested. The `daemon_recovery`
   re-run behaviour is n=1.
4. agentmemory's broad `PostToolUse` may fire hundreds of times per workflow, adding latency and
   noise to the memory store.
5. Quality gain is **unproven** (12: at ceiling). The cost is 2-3x time and 6-10x tokens.
6. A V8 OOM in the shared host kills every cell in the process.
