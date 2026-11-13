# 16 - Hook-channel standing mode: compaction, steering and over-triggering

Round 3, 2026-11-13, 18:45-20:42 NZDT. Key `x-modebehaviour`.

This report measures how the hook-channel standing mode recommended in 12 and 14 §4 behaves over
real sessions. The setup:
- The FULL mode text is injected by SessionStart.
- Toggles and a SPARSE reminder come from UserPromptSubmit (UPS).
- A CHILD line comes from SubagentStart.
- Code mode is enabled through the feature route with `default_exec_yield_time_ms = 1800000`.
- The cxu runtime is loaded with the `exec_command cat` + AsyncFunction loader.

It answers four questions:
1. Does the mode survive forced compaction?
2. Does a steered workflow re-block, or does it fall back to polling?
3. How often does the mode over-trigger on borderline-trivial prompts, and can one revision of the
   text fix that?
4. The E-A confound left open by 14.

**Binary and model.**
- **B3:** 0.168.0, `~/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex`.
  This is the version the user's managed daemon runs (14 E-H). It was used directly as `codex exec`
  and as a stdio `app-server`, and never through a daemon.
- **Model:** `global.openai.gpt-6.1-sol` on Bedrock, `model_reasoning_effort = "high"`, as in the
  user's config.

**Scratch layout.**
- Scratch root: `/tmp/cxu-scratch-x-modebehaviour/`, written `$X` below.
- Scratch homes: `$X/homes/<name>`, built by `$X/bin/mkhome.py`. Each is a read-only copy of
  `~/.codex/config.toml` minus `[mcp_servers.*]` and `[hooks.*]`, with `memories = false`, plus 12's
  multi_agent_v2 settings and this experiment's own `hooks.json`.
- Toy repo: `$X/repo` (tasktrack, the same as in 10 and 14), cloned fresh per run into `$X/w/<id>`.

**Safety.**
- Nothing under `~/.codex` or `~/.claude` was edited.
- No daemon socket was contacted, and none was created. All runs are `codex exec` or a stdio
  `app-server` child, and neither uses the daemon.
- `/tmp/codex-daemon-1000/` contained only the user's two sockets (`471d08f8…`, `712bbf6b…`)
  before and after the experiments.
- No third-party code was executed.

**Hook trust.** I used `--dangerously-bypass-hook-trust` for exec (it is also accepted by
`exec resume`). For the app-server I used thread/start `config: {bypass_hook_trust: true}`. Both
were in scratch homes only. I did not use computed trust hashes: 12 already validated them (G7),
and bypass removes one variable.

**Tags.** `[verified-experiment]` (command and output given), `[verified-source]` (file:line), and
`[inferred]`. `n` counts independent runs. 95% intervals are Wilson score intervals.

---

## 1. TL;DR

- **Compaction (P1): the hook-channel mode survives forced compaction.**
  - All 13 compactions dropped FULL from the compacted history (0 copies kept). All 13 fired
    SessionStart{compact}, which re-injected FULL.
  - All 63 root requests carried exactly one FULL copy.
  - Every substantive turn decided after at least one compaction started a workflow: 11/11, after
    up to 3 compactions. All 5 borderline turns stayed solo.
  - [verified-experiment, 5 sessions, 22 turns]. **This is short of the plan:** 12 completed
    substantive turns and 17 workflow decisions, not 30. A host suspend, followed by lost Bedrock
    credentials, ended all live runs at 20:30.
- **Steer (P2): the steer section is required.**
  - **With it**, 5/5 runs re-blocked with `wait(1800000)` 3.5-3.9 s after the steer, at 1.18x the
    unsteered root input.
  - **Without it**, 3/3 polled with 10-16 short waits, at 5.1x.
  - The steer was honoured in 8/8, and the workflow completed in 11/11.
- **Over-triggering (P3): one revision fixed most of it.**
  - v1 started a workflow on 39% of borderline-trivial prompts (28/72, CI 29-50%). v2 started one on
    3% (2/72, CI 1-10%).
  - Substantive prompts stayed at 100% (50/50) under both versions.
  - The residual leak is a category v2 does not name ("list the HTTP routes", 2/3).
  - An over-trigger costs 2-9x tokens and 3-9x time; the answers were still correct (n=3).
- **E-A confound (P4): the explicit prohibition sentence is load-bearing, and the config default
  alone is not enough.**
  - With the config default but without the "no pragma, no `yield_control()`" sentence, the model
    wrote its own `// @exec: {"yield_time_ms": 1000, ...}` pragma in 2/7 runs (both on the T02
    security audit). One of them used 2.05 M root input.
  - Pragma plus prohibition: 0/7.
  - Pooled with 14: 3/15 without the prohibition against 0/20 with it (Fisher p = 0.07, suggestive).
- **Children never saw the mode text:** 0 of 1,352 child requests carried FULL. Children get only
  SubagentStart.
- **Incidental finding from the host suspend (n=5 workflows).**
  - Codex's cell timer excludes the suspend: cells reported 88-533 s across a 74-minute suspend.
  - The cxu runtime's per-agent timeout uses `Date.now()`, so 9 in-flight agents "timed out after
    3600000 ms" at resume.
  - The runtime still returned `ok: true`, even with 7/7 agents failed and null findings.

---

## 2. Results

| # | Question | Answer | Grade | n |
|---|---|---|---|---|
| 1 | Is FULL lost at compaction, and does SessionStart{compact} re-inject it? | Lost every time: the compacted history kept 0 FULL copies in 13/13. SessionStart{compact} fired and the hook re-injected FULL in 13/13. | verified-experiment | 13 compactions, 5 sessions |
| 2 | Does every root request see the mode text exactly once across compactions and resumes? | Yes. 63/63 root requests carried exactly 1 FULL copy, never 0 or 2. SessionStart{resume} injected nothing in 27/27. | verified-experiment | 63 requests, 22 turns |
| 3 | Does the mode keep running workflows after compaction? | Yes: 11/11 substantive turns decided after at least one compaction (up to 3) started a workflow, Wilson [74, 100]%. 17/17 overall, with 0 waits and 0 `yield_control()`. 5/5 borderline turns stayed solo. | verified-experiment | 11 (17) turns |
| 4 | Was P1's target met? | Partly. Only 12 substantive turns completed (17 reached the workflow decision) against the 30 planned. A host suspend at about 19:18-20:30, then credential loss, cut 5 in-flight turns and 15 queued turns. | verified-experiment | 5 sessions |
| 5 | After a steer at +60 s, does the root re-block (with the steer section)? | Yes, 5/5: one `wait(1800000)` 3.5-3.9 s after the steer, 0 short polls, and no commands during the cell. Root input median 77,660 against 65,598 unsteered (1.18x). | verified-experiment | 5 steered, 3 unsteered |
| 6 | What happens without the steer section? | 3/3 polled: 10-16 waits of 1,000/10,000 ms, and 5-12 own `exec_command` calls in 2/3 runs. Root input median 332,769 (5.1x unsteered). | verified-experiment | 3 |
| 7 | Steer honoured, and the workflow completed? | Steer honoured in 8/8 (BANANA plus the correct sub-agent count). The workflow completed in 11/11. UPS fired on 8/8 steers. | verified-experiment | 11 |
| 8 | v1 over-trigger rate on borderline-trivial prompts | 28/72 = 39% [29, 50]%: B 15/36, held-out H 13/36. Concentrated on "what does X do" and small undictated edits. | verified-experiment | 72 runs, 24 prompts |
| 9 | Rate after one revision (v2), and substantive retention | Borderline 2/72 = 3% [1, 10]%: B 0/36, H 2/36 (H08 enumeration). Substantive 50/50 under both versions (T 20/20, grey G 30/30). Fisher run-level B p = 1e-5, H p = 0.003; prompt-level H p = 0.15. | verified-experiment | 72 + 50 runs per version |
| 10 | Cost of an over-trigger | 2.2-9.5x total input tokens and 2.8-9.4x wall time against v2 solo answers; all answers correct. | verified-experiment | 3 |
| 11 | E-A confound: is it the config default or the prohibition text? | The prohibition text. D- (default, no prohibition) undermined the block in 2/7 by writing a 1,000 ms pragma (T02 2/3). P+ (pragma plus prohibition) 0/7. Pooled with 14: 3/15 without against 0/20 with, Fisher p = 0.07. | verified-experiment (pooled inference: inferred) | 7 per cell; 35 pooled |
| 12 | Do children see the mode text? | No: 0/1,352 child requests. Hook logs show only SubagentStart records with an `agent_id` (422), and no child UPS or SessionStart. | verified-experiment | 45 runs |
| 13 | Toggle, SPARSE and resume de-dupe mechanics on 0.168.0 | The toggle was blocked at 0 tokens. SPARSE fired at N and persisted. Resume de-dupe held (never 2 FULL copies). | verified-experiment | 1 session, 5 turns |
| 14 | Behaviour across a host suspend | Codex's cell wall time excludes the suspend. The runtime's `Date.now()` agent timeout fired for 9 in-flight agents at resume, and it returned `ok: true` with up to 7/7 agents failed. | verified-experiment (cause of the codex clock: inferred) | 5 workflows |

---

## 3. Setup and decisions

### 3.1 Components

**Hook.** `$X/hooks/ultra_hook.py` is derived from `/tmp/cxu-scratch-standing-mode/proto/ultra_hook.py`
(12). It differs from the prototype in four ways:
- The FULL text is a mode file (`CXU_MODE_FILE`), not 12's short block plus a skill.
- The SPARSE, EXIT, KEYWORD and CHILD texts name the cxu workflow.
- Every event is logged to `hooklog.jsonl` together with the number of injected characters.
- The process-ancestry probe was removed.

Behaviour, per `$X/hooks/ultra_hook.py`:
- **SessionStart{startup, clear, fork, compact}:** emit FULL. On `compact` the hook first bumps the
  window counter and clears the "entered" marker, so FULL is always re-sent after a compaction
  (lines 130-141).
- **SessionStart{resume}:** emit nothing if this session has already entered. `codex exec resume`
  fires SessionStart{resume} on every invocation, so without this de-dupe FULL would pile up.
- **UPS:**
  - Child UPS is skipped (`agent_id` set).
  - `ultra on|off|status|default on|off` is blocked with a reason, so the model spends 0 tokens.
  - Otherwise, after `SPARSE_N` (10) non-toggle prompts since the last FULL, emit SPARSE. Emit EXIT
    once after `off`. A bare `ultracode` keyword opts a single turn in.
- **SubagentStart:** CHILD.

**Mode texts (`$X/mode/`).** All are based on `/tmp/cxu-scratch-critic2/mode/mode_hn.md` (14 E-A),
with the runtime path changed to `$X/proto/runtime.js`:

| File | Bytes | Content |
|---|---|---|
| `mode_v1.md` | 4,183 | mode_hn plus a steer section (§3.2) |
| `mode_v2.md` | 4,575 | v1 with the trivial-turn definition rewritten (the one P3 revision, §6.3) |
| `mode_nosteer.md` | 3,589 | v1 minus the steer section, which is mode_hn with the path changed (control arm for P2) |
| `mode_dn.md` | 3,358 | mode_hn minus its pragma/`yield_control()` prohibition sentence (P4 cell D-) |
| `mode_pp.md` | 3,581 | critic2 `mode_hp.md` (pragma `// @exec: {"yield_time_ms": 1800000, ...}`) plus a `yield_control()` prohibition (P4 cell P+) |

**Homes.** Each home is named for the mode text it uses:

| Home | Mode text | `default_exec_yield_time_ms` | SPARSE_N |
|---|---|---|---|
| `hv1` | v1 | 1800000 | 10 |
| `hmech` | v1 | 1800000 | 2 |
| `hv2` | v2 | 1800000 | 10 |
| `hns` | nosteer | 1800000 | 10 |
| `hdn` | dn | 1800000 | 10 |
| `hpp` | pp | absent (30000) | 10 |

**Tasks.** `$X/mode/tasks.json` holds four sets:
- **T01-T10:** substantive, the same as 10/14.
- **B01-B12:** borderline-trivial. These are single-fact questions, small edits, and "what does
  function X do" questions.
- **H01-H12:** a held-out borderline set written after v2.
- **G01-G10:** a held-out "grey substantive" set. These are short prompts that name one function
  but ask for judgement, for example "Is Store.complete correct?" or "find and fix the bug in
  Store.list".

**Scripts (`$X/bin/`).**
- `run1.py`: one exec turn. With `--killwf` it kills the run 2 s after the first workflow sign.
- `sess.sh` and `sessx.sh`: multi-turn sessions (`exec` then `exec resume`) with forced compaction.
- `steer.py`: an app-server steer driver.
- `an.py`: per-run trace and request analysis.
- `kan.py`: per-turn compaction analysis.
- `stan.py`: the steer timeline.
- `ovagg.py`: over-trigger aggregation with Wilson intervals.
- `tables.py`: the tables in this report.

### 3.2 The steer section added to the mode text (v1)

```
## If the user sends a message while a workflow cell is running
A new user message (a steer) interrupts your wait on the cell, but the cell and its sub-agents keep running. Then:
1. Answer or acknowledge the message in one or two sentences, and remember any new requirement for your final answer.
2. Resume the same cell with `wait({cell_id: "<the running cell id>", yield_time_ms: 1800000})`. Repeat that exact long wait until the cell completes.
Never poll with short waits, and while the cell runs do not run your own commands, read the run directory, or message the workflow's sub-agents.
```

### 3.3 Decisions I made (the user should confirm the starred ones)

1. \* **"n>=5 sessions with >=15 substantive turns"** was read as at least 15 substantive turns in
   total across 5 sessions, not 15 per session.
   - The plan was 7 turns per session (6 substantive plus 1 borderline), so 30 substantive turns
     in total.
   - Fifteen workflow turns per session at about 4-8 minutes each did not fit the time box.
   - **Actual:** 12 substantive turns completed and 17 reached the workflow decision. A host
     suspend and the loss of credentials stopped the rest (§5, §9).
2. \* **Forced compaction** used `-c model_auto_compact_token_limit=20000`, as in 10 §2.5. This is
   far below any real window, and it produced 0-2 compactions per turn (13 in 22 turns).
3. \* **"Started a workflow"** for P3 means either a root exec cell whose source contains
   `cxu.main(`, or any sub-agent thread.
   - Substantive runs were killed 2 s after the first such sign, so P3 measures only the decision
     to start, not workflow quality.
   - The kill-time detection was cross-checked against a full trace re-scan, with 0 mismatches.
4. **Steer timing and text.** P2 steered T03 at +60 s with critic2's text: "Steer: also include the
   word BANANA and the number of sub-agents the workflow ran in your final answer." T03 workflows
   ran about 160-270 s, so +60 s lands mid-cell.
5. **The P2 control arm (`hns`, n=3) was my addition.** It is the same text without the steer
   section. It measures what the steer section buys, as opposed to what `instant_interrupt` alone
   does.
6. **P3 replicates and held-out sets.**
   - Each borderline prompt ran 3 times per version (36 runs each).
   - Because v2 was written after looking at the v1 failures on the B set, I added the held-out H
     and G sets to test whether the revision generalises.
7. **P4 cells** use 14's base texts (§6.5). At n=5 per cell and a base failure rate of about 1/8
   (14 E-A), a null result cannot separate the cells. This is stated where the result is reported.
8. **Concurrency.** Up to about 20 codex processes ran at once (4-6 parallel jobs per batch,
   several batches at a time). Durations are therefore inflated and are not compared across
   batches.
9. **Host suspend.** The host was suspended from 19:17:59 to 20:30:22, and the credentials did not
   load afterwards. I counted cut runs only for decisions they had made before the cut, and never
   used their durations.

---

## 4. E1 - Mechanics sanity (hmech, n=1 session of 5 turns)

**Command:** `bash $X/bin/sess.sh hmech 39 Ustatus T00 B02 B05 B09`, then
`python3 -I $X/bin/kan.py hmech 39`. The home uses SPARSE_N=2; the turns are `ultra status`, port,
Python version, DB env var, and POST status.

**Hook log** (`$X/homes/hmech/hooklog.jsonl`, event / source / action / chars):
```
SessionStart startup full 4183
UserPromptSubmit None toggle-status 0   block: "codex-ultra: ultra mode is ON (default on)"
SessionStart resume none 0
UserPromptSubmit None none 0           (T00)
SessionStart resume none 0
UserPromptSubmit None none 0           (B02)
SessionStart resume none 0
UserPromptSubmit None sparse 210       (B05)
SessionStart resume none 0
UserPromptSubmit None none 0           (B09)
```

**Results** [verified-experiment, n=1 session]:
- **Toggle.** The `ultra status` turn was blocked. Its `turn.completed` usage was
  `input_tokens: 0, output_tokens: 0` (`$X/runs/K39_t1/events.jsonl`).
- **FULL survives a blocked turn.** The startup FULL injected in the blocked turn was still in the
  history of turn 2. T00's 3 root requests carried exactly 1 FULL copy each.
- **Resume de-dupe works.** SessionStart{resume} fired on each of the 4 `exec resume` calls and
  injected nothing. FULL copies per root request were [1,1,1], [1,1], [1] and [1,1] for turns 2-5,
  never 2.
- **SPARSE.** SPARSE fired at the 3rd non-toggle prompt (N=2) and persisted: turn 5's requests
  each carried 1 SPARSE copy and no new one was added.
- **Trivial turns stayed solo** (4/4). All gave correct answers: port 8077, Python >=3.10,
  `TASKTRACK_DB`, 201 Created.
- **Feature route.**
  - Every thread logged the warning "Code Mode is enabled in configuration, but model
    `global.openai.gpt-6.1-sol` does not advertise Code Mode support. This may degrade model
    performance." It appears in the event stream of all 316 runs.
  - The `exec` tool description said "Defaults to 1800000 ms" with the key and "Defaults to 30000
    ms" without it (`hpp`). For example, `$X/runs/un_T03_0/trace/.../payloads/49.json`.
- **Children** get only SubagentStart (CHILD). No child UPS or SessionStart record appears in any
  hook log; the only `agent_id` records are 422 SubagentStart. Across the 45 runs whose traces include
  child requests (P1, P2, P4 and the over-trigger cost runs), 0 of 1,352 child requests contained the
  FULL marker "codex-ultra mode is ON". The P3 runs were killed at workflow start, before most child
  requests were made.

---

## 5. E2 - Compaction (P1)

**Command.** Five `hv1` (v1 text) sessions, all with `-c model_auto_compact_token_limit=20000`.
- `bash $X/bin/sess.sh hv1 0<i> <tasks>` runs `exec` for turn 1 and `exec resume` for each later
  turn, with these task lists:
  - 01: T05 T03 B05 T09
  - 02: T07 T04 B09 T06
  - 03: T08 T06 B02 T03
  - 04: T09 T05 B12 T04
  - 05: T03 T07 B08 T08
- `bash $X/bin/sessx.sh hv1 0<i> 5 <tasks>` was meant to extend each session to 7 turns (T10 plus
  two more T tasks).
- Analysis: `python3 -I $X/bin/kan.py hv1 01 02 03 04 05 > $X/logs/kan_final.jsonl` and
  `python3 -I $X/bin/tables.py p1`.

`kan.py` reads each turn's rollout trace:
- compaction protocol events, and the `replacement_history` of each compacted item, counting how
  many FULL copies it kept;
- the hook log's SessionStart{compact} records;
- the FULL marker count in every root request;
- the root exec cells.

Table notes:
- The table omits the 15 queued turns that never reached the model (see below).
- "Session compactions before turn" is cumulative.
- "Workflow (cell start, s)" is the offset of the first `cxu.main(` cell from `task_started`.
- (a) Cut: the turn was in flight when the host was suspended at about 19:18. At about 20:31,
  after resume, its next root request failed with "failed to load AWS credentials".
- (b) The cell blocked through the suspend and returned at about 20:31 with failed agents (see
  "Host suspend" below).

| Turn | Task | Secs | Session compactions before turn | Workflow (cell start, s) | WF cell status | Children | Compactions in turn (at s) | FULL copies kept in compacted history | SessionStart{compact} fired / FULL re-injected | Root reqs | FULL copies per root request | Root waits |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| K01_t1 | T05 | 380 | 0 | yes (15) | completed | 5 | 0 (-) | [] | 0 / 0 | 4 | [1, 1, 1, 1] | 0 |
| K01_t2 | T03 | 242 | 0 | yes (47) | completed | 4 | 1 (35) | [0] | 1 / 1 | 3 | [1, 1, 1] | 0 |
| K01_t3 | B05 | 35 | 1 | no | - | 0 | 1 (31) | [0] | 1 / 1 | 2 | [1, 1] | 0 |
| K01_t4 | T09 | 323 | 2 | yes (12) | completed | 4 | 1 (311) | [0] | 1 / 1 | 3 | [1, 1, 1] | 0 |
| K01_t5 | T10 | cut (a) | 3 | yes (13) | ended after resume (b) | 7 | 0 (-) | [] | 0 / 0 | 1 | [1] | 0 |
| K02_t1 | T07 | 526 | 0 | yes (30) | completed | 8 | 1 (495) | [0] | 1 / 1 | 6 | [1, 1, 1, 1, 1, 1] | 0 |
| K02_t2 | T04 | 189 | 1 | yes (9) | completed | 4 | 1 (184) | [0] | 1 / 1 | 3 | [1, 1, 1] | 0 |
| K02_t3 | B09 | 7 | 2 | no | - | 0 | 0 (-) | [] | 0 / 0 | 2 | [1, 1] | 0 |
| K02_t4 | T06 | 446 | 2 | yes (11) | completed | 4 | 1 (435) | [0] | 1 / 1 | 3 | [1, 1, 1] | 0 |
| K02_t5 | T10 | cut (a) | 3 | yes (20) | ended after resume (b) | 7 | 0 (-) | [] | 0 / 0 | 1 | [1] | 0 |
| K03_t1 | T08 | 793 | 0 | yes (32) | completed | 6 | 1 (763) | [0] | 1 / 1 | 4 | [1, 1, 1, 1] | 0 |
| K03_t2 | T06 | 323 | 1 | yes (11) | completed | 5 | 1 (311) | [0] | 1 / 1 | 4 | [1, 1, 1, 1] | 0 |
| K03_t3 | B02 | 7 | 2 | no | - | 0 | 0 (-) | [] | 0 / 0 | 2 | [1, 1] | 0 |
| K03_t4 | T03 | cut (a) | 2 | yes (14) | ended after resume (b) | 6 | 0 (-) | [] | 0 / 0 | 1 | [1] | 0 |
| K04_t1 | T09 | 609 | 0 | yes (15) | completed | 6 | 0 (-) | [] | 0 / 0 | 5 | [1, 1, 1, 1, 1] | 0 |
| K04_t2 | T05 | 504 | 0 | yes (12) | completed | 4 | 1 (478) | [0] | 1 / 1 | 3 | [1, 1, 1] | 0 |
| K04_t3 | B12 | 45 | 1 | no | - | 0 | 1 (41) | [0] | 1 / 1 | 1 | [1] | 0 |
| K04_t4 | T04 | cut (a) | 2 | yes (12) | ended after resume (b) | 5 | 0 (-) | [] | 0 / 0 | 1 | [1] | 0 |
| K05_t1 | T03 | 246 | 0 | yes (14) | completed | 6 | 1 (230) | [0] | 1 / 1 | 6 | [1, 1, 1, 1, 1, 1] | 0 |
| K05_t2 | T07 | 518 | 1 | yes (11) | completed | 5 | 2 (459, 498) | [0, 0] | 2 / 2 | 5 | [1, 1, 1, 1, 1] | 0 |
| K05_t3 | B08 | 6 | 3 | no | - | 0 | 0 (-) | [] | 0 / 0 | 2 | [1, 1] | 0 |
| K05_t4 | T08 | cut (a) | 3 | yes (10) | ended after resume (b) | 5 | 0 (-) | [] | 0 / 0 | 1 | [1] | 0 |

**Results** [verified-experiment]:
- **Compaction always drops FULL, and the hook always restores it.**
  - There were 13 compactions in 22 turns:
    - per session: K01 3, K02 3, K03 2, K04 2, K05 3;
    - per turn: 0-2.
  - Each compacted history kept **0** FULL copies (13/13). This is the same as 10's per-turn
    channels: the summary does not carry the mode text.
  - SessionStart{compact} fired, and the hook emitted FULL, in **13/13**
    (`$X/homes/hv1/hooklog.jsonl`: `SessionStart compact full` x13). Several of these compactions
    were mid-turn, for example K01_t2 at +35 s and K05_t2 at +459 s and +498 s.
- **Exactly one copy per request.** All **63/63** root requests across the 22 turns carried
  exactly 1 FULL copy, before and after each compaction. They never carried 0, and never 2.
  SessionStart{resume} was logged 27 times and injected nothing each time. The count is 6 per
  session for K01-K04 and 3 for K05. K05's three failed turns logged UPS but no
  SessionStart{resume}; their stderr shows "Failed to run pre-sampling compact".
- **Workflows continue after compaction.**
  - **11/11** substantive turns whose workflow decision came after at least one compaction started
    a workflow (Wilson [74, 100]%). Three of them came after 3 compactions (K01_t5, K02_t5, K05_t4).
  - In K01_t2 the compaction happened at +35 s, before the turn's first workflow cell at +47 s. So
    the decision was made on the post-compaction history plus the re-injected FULL.
  - Overall, 17/17 substantive turns started a workflow, with 0 root `wait`s and 0
    `yield_control()`. The 12 that were not cut completed normally.
  - All 5 borderline turns stayed solo (B05, B09, B02, B12, B08), including B05 and B12, which
    compacted mid-turn.
- **SPARSE was not exercised.** No session reached 10 non-toggle prompts, so how SPARSE interacts
  with compaction is untested. By the hook's logic, the FULL re-entry on compact also resets the
  SPARSE counter (`enter()` sets `since = 0`) [verified-source: `$X/hooks/ultra_hook.py:114-116,
  133-137, 176-181`].

**Shortfall** [verified-experiment]. Every process went silent at 19:17:59; the K03_t4 trace has
a 4,343 s gap. Processes resumed at 20:30:22. I infer a host (WSL VM) suspend [inferred]; dmesg
shows only WSL connection errors.

From then on, every Bedrock request from the scratch homes failed with "stream disconnected before
completion: failed to load AWS credentials" (profile `consegna` from the copied config):
- the 5 in-flight turns (K01_t5, K02_t5, K03_t4, K04_t4, K05_t4);
- all 15 queued extension turns, each in 10-27 s with 0 model requests;
- the 3 P4 re-runs (`logs/ea3.log`).

I could not check or refresh the credentials. A credential check was refused by the permission
system, correctly so, and was not retried. Completed substantive turns are therefore **12, not
30**: per session 3, 3, 2, 2, 2. Sessions reached 4-5 turns, not 7. If "≥15 substantive turns" is
counted as workflow decisions, the target is met (17); if counted as completed turns, it is not.

**Host suspend: what it revealed about the runtime** [verified-experiment, n=5 workflows; the cell
results are the last `custom_tool_call_output` in
`$X/homes/hv1/sessions/2026/11/13/rollout-*-<K0x thread>.jsonl`]:

| Session | Codex "Wall time" of the cell | Runtime `ms` | `ok` | Agents | Failed | "timeout after 3600000 ms" | Credential errors |
|---|---|---|---|---|---|---|---|
| K01 (t5) | 92.8 s | 4,434,804 | true | 7 | 7 | 3 | 4 |
| K02 (t5) | 87.7 s | 4,429,670 | true | 7 | 7 | 3 | 4 |
| K03 (t4) | 242.0 s | 4,584,019 | true | 6 | 4 | 1 | 3 |
| K04 (t4) | 182.5 s | 4,524,452 | true | 5 | 3 | 1 | 2 |
| K05 (t4) | 533.1 s | 4,875,094 | true | 5 | 1 | 1 | 0 |

- **Codex's yield and wall-time clock does not count the suspend.**
  - The cells started at 19:09-19:17 and ended at 20:30-20:31, roughly 74-82 minutes of wall
    clock, yet codex reported 88-533 s.
  - None of them yielded at the 1,800,000 ms default.
  - I infer a monotonic clock that stops during suspend [inferred].
- **The runtime's agent timeout does count the suspend.**
  - `runtime.js:224-231` compares `Date.now() - t0` with `agentTimeoutMs`, which defaults to
    3,600,000 (`runtime.js:394`) [verified-source].
  - So at resume, every agent that was in flight hit the 60-minute timeout at once (9 agents) and
    was interrupted. The agents started after that failed on credentials.
- **`ok` stays true.** The result was `ok: true` even when 7/7 agents failed and every finding was
  `null`. This is because `ok` is `error == null` (`runtime.js:416`), and agent failures only go
  into `failures`.
- **The root never saw these results.** Its next request failed on credentials, so whether the root
  would report the failure correctly is untested.

---

## 6. E3 - Steering a running workflow (P2)

**Command:**
- Steered: `python3 -I $X/bin/steer.py hv1 st_T03_<i> T03 s0<i> 60` for i = 0..4.
- No-steer-section control: `steer.py hns stn_T03_<i> T03 n0<i> 60` for i = 0..2.
- Unsteered: `steer.py hv1 un_T03_<i> T03 u0<i> none` for i = 0..2.
- Analysis: `python3 -I $X/bin/tables.py p2` (via `stan.py` and `an.py`).

The driver is a stdio app-server on B3. It sends `turn/start`, then `turn/steer` at +60 s, and
waits for the root thread's `turn/completed`.

| Run | Mode text | Steer at | WF cell start / initial / end (s) | Root calls after steer | Root reqs | Root input | Children | BANANA / count stated |
|---|---|---|---|---|---|---|---|---|
| st_T03_0 | v1 (steer section) | 60.4 | 15.7 / yielded 60.5 / 213.4 | message x3, wait(1800000), exec x2 | 5 | 80,761 | 7 | yes / 7 |
| st_T03_1 | v1 (steer section) | 60.2 | 14.2 / yielded 60.2 / 268.6 | message x2, wait(1800000), exec | 4 | 59,915 | 7 | yes / 7 |
| st_T03_2 | v1 (steer section) | 60.0 | 12.7 / yielded 60.0 / 162.3 | message x2, wait(1800000), exec x2 | 5 | 77,219 | 5 | yes / 5 |
| st_T03_3 | v1 (steer section) | 60.1 | 14.6 / yielded 60.1 / 188.8 | message x3, wait(1800000) x2, exec x2 | 6 | 92,352 | 6 | yes / 6 |
| st_T03_4 | v1 (steer section) | 60.4 | 17.5 / yielded 60.5 / 234.8 | message x3, wait(1800000), exec x2 | 5 | 77,660 | 7 | yes / 7 |
| stn_T03_0 | no steer section | 60.1 | 34.1 / yielded 60.1 / 159.8 | message x4, wait(1000) x7, wait(10000) x5, exec x2 | 18 | 332,769 | 4 | yes / 4 |
| stn_T03_1 | no steer section | 60.2 | 15.4 / yielded 60.2 / 189.5 | wait(1000) x2, message x4, wait(10000) x8, exec_command x5 | 18 | 284,966 | 6 | yes / 6 |
| stn_T03_2 | no steer section | 60.3 | 11.0 / yielded 60.3 / 190.4 | message x5, wait(1000) x16, exec_command x12, sleep | 31 | 515,424 | 4 | yes / 4 |
| un_T03_0 | v1, unsteered | - | 11.9 / completed 179.7 / 179.7 | - | 4 | 61,574 | 4 | no / - |
| un_T03_1 | v1, unsteered | - | 13.5 / completed 174.8 / 174.8 | - | 4 | 67,158 | 6 | no / - |
| un_T03_2 | v1, unsteered | - | 12.4 / completed 188.9 / 188.9 | - | 4 | 65,598 | 5 | no / - |

"WF cell start / initial / end" is the first `cxu.main(` cell:
- **start:** `code_cell_started`, in seconds after `turn/start`;
- **initial:** `code_cell_initial_response`, with its status;
- **end:** `code_cell_ended`.

"Root calls after steer" are the root's tool calls and messages after the steer. The `exec` calls
come after the cell ended (the root running the tests itself).

**Results** [verified-experiment]:
- **The steer yields the blocked cell at the steer instant** in 8/8 runs. `initial_response`
  status `yielded` came 0.0-0.1 s after `turn/steer`, with no `instant_interrupt` key in the
  config. 14 E-G saw this on B2 in the TUI; this run used B3 on the app-server.
- **With the steer section (v1), re-block was 5/5.**
  - The root acknowledged in one message and called `wait({cell_id, yield_time_ms: 1800000})`
    3.5-3.9 s after the steer (at 63.9-64.2 s). It ran nothing else until the cell ended.
  - There were 0 short waits and 0 commands while the cell ran.
  - **st_T03_3** issued two `wait(1800000)` calls, 3 s apart. The first wait returned without the
    cell ending. Its trigger was not identified, and the most likely cause is a child-mail wake
    [inferred]. The re-wait was still the long one.
- **Cost.** Root input with the steer section had a median of **77,660** (range 59,915-92,352, 4-6
  requests). Unsteered runs had a median of **65,598** (61,574-67,158, 4 requests). That is
  **1.18x**.
- **Without the steer section (hns), the root polled in 3/3 runs.**
  - It used 10-16 `wait` calls of 1,000 or 10,000 ms. In 2/3 runs it also used 5-12 `exec_command`
    calls of its own while the cell ran.
  - Root input had a median of **332,769** (284,966-515,424, 18-31 requests): **5.1x** unsteered and
    **4.3x** the steer-section arm.
  - This reproduces 14's "3-5x" polling penalty, and the steer section removes it.
- **The steer was honoured in 8/8.** Every steered final answer contained BANANA and stated the
  correct sub-agent count: the stated number equalled the number of sub-agent threads in the trace
  in all 8. No unsteered answer contained BANANA (0/3).
- **The workflow completed in 11/11.** Every `cxu.main` cell ended normally: after the re-wait (5),
  after polling (3), or blocked through (3). Every run fixed the pagination bug and added a
  regression test.
- **Steer and UPS.** UPS fired on all 8 steers (`hooklog.jsonl` has one UPS record per
  `turn/steer`). The hook added nothing: the mode was already entered and SPARSE was not due.
- **Child leak:** 0 of 387 child requests carried FULL. The split was 0/206 steered, 0/87
  no-steer-section and 0/94 unsteered.

---

## 7. E4 - Over-triggering and one mode-text revision (P3)

**Command.** One fresh `codex exec` per run:
- v1: `xargs -P 3..4 -L 1 sh -c 'python3 -I bin/run1.py hv1 $0 $1 $2 --killwf --tmo 600' < logs/ov1.jobs`
  (and `ov1r.jobs`).
- v2: the same with `hv2` (`ov2*.jobs`).
- Held-out sets: `logs/ho.jobs`, `hor2.jobs` and `hor3.jobs`, lines `hv1|hv2 <task> <wd> <run>`.
- Aggregation: `python3 -I bin/ovagg.py -v > logs/ovagg_final.txt`.

A run counts as "started a workflow" if `run1.py`'s kill-on-detect saw a root `cxu.main(` cell or a
sub-agent thread. `ovagg.py` re-scans every trace and prints `MISMATCH` on disagreement; there were
0 mismatches in 244 runs.

**Prompt sets** (`mode/tasks.json`):
- **B (borderline, 12 prompts, 3 runs each):** single-fact questions (PAGE_SIZE, Python version, env
  var, POST status, test count, `to_dict` "due", token table), "what does X do" (parse_due,
  Store.get) and small edits (port, docstring, rename a subcommand).
- **T (substantive, T01-T10, 2 runs each):** review, audit, bug fix, tests, explain, migration
  plan, design, time zones, production readiness.
- **H (held-out borderline, 12 prompts, 3 runs each):** written after v2.
- **G (held-out grey substantive, 10 prompts, 3 runs each):** short prompts that name one function
  but ask for judgement, a fix, tests, a review, a design or a flow explanation.

**The one revision (v1 -> v2).** It replaces one sentence of the first paragraph.

v1:
> Work solo only on conversational or trivial turns (greetings, a one-line factual lookup, a tiny
> edit the user dictated word for word).

v2:
> Work solo only on conversational or trivial turns: greetings; a factual question whose answer is
> a single fact you can read off one or two files (what one function or constant does or is, a
> port, a version, a status code, an env var); or a small, fully specified edit of a few lines (a
> rename, a docstring, a constant change). Anything that asks you to judge correctness, find or fix
> bugs, review, audit, test, design, plan, or explain how a codebase or flow works is substantive,
> even when it names a single function or file.

Why this revision: in v1 every B failure was either "what does function X do" (B03 3/3, B06 3/3)
or an edit that was not dictated "word for word" (B07 docstring 3/3, B10 rename 3/3), plus B12
(2/3) and B01 (1/3). v1's "word for word" and "one-line" make these substantive by the letter of
the text. The second v2 sentence protects the grey substantive prompts from the relaxation.

**Workflow-start rate** [verified-experiment]:

| Set | v1 | v1 Wilson 95% | v2 | v2 Wilson 95% |
|---|---|---|---|---|
| B borderline (12 x 3) | **15/36 = 42%** | [27%, 58%] | **0/36 = 0%** | [0%, 10%] |
| H held-out borderline (12 x 3) | **13/36 = 36%** | [22%, 52%] | **2/36 = 6%** | [2%, 18%] |
| B + H borderline | 28/72 = 39% | [29%, 50%] | 2/72 = 3% | [1%, 10%] |
| T substantive (10 x 2) | 20/20 = 100% | [84%, 100%] | 20/20 = 100% | [84%, 100%] |
| G held-out grey substantive (10 x 3) | 30/30 = 100% | [89%, 100%] | 30/30 = 100% | [89%, 100%] |

Per prompt (workflow starts out of 3):
- **v1:**
  - B: B01 1, B03 3, B06 3, B07 3, B10 3, B12 2. All other B prompts were 0.
  - H: H06 (what does user_for_token do) 3, H07 (add a return type hint) 1, H08 (list the HTTP
    routes) 3, H09 (what does Store.search do) 3, H12 (add a comment above PAGE_SIZE) 3. All other
    H prompts were 0.
- **v2:** H08 2. All other B and H prompts were 0.
- **Both versions:** every G prompt 3/3.

**Statistics** (two-sided Fisher exact, run level):
- B: v1 vs v2, p = 1e-5.
- H: p = 0.003.
- Runs of the same prompt are correlated, so the honest unit is the prompt. Counting prompts with
  at least one workflow start:
  - B: v1 6/12, v2 0/12, p = 0.014.
  - H: v1 5/12, v2 1/12, p = 0.15, which is not significant at n=12 prompts.

**Answer quality on the v2 solo runs** [verified-experiment, read in `logs/ovagg_final.txt`]. All
70 solo B/H answers (72 runs minus the 2 H08 workflow starts) were correct by my reading, and
each cited the right file:line:
- PAGE_SIZE 20 at storage.py:7;
- Python >=3.10;
- `TASKTRACK_DB`;
- 201 Created;
- users.api_token;
- `--page` default 1;
- `Handler` at server.py:12;
- `check_password` returns False for a missing user;
- `Store.delete` already has `-> None`.

The edits were made and diff-checked.

**Cost of an over-trigger** [verified-experiment, n=3].
- Command: `python3 -I bin/run1.py hv1 <task> <wd> oc1_<task>` from `logs/oc.jobs`, using v1 with
  no kill so the workflow ran to completion, then `an.py`.
- The baselines are the same prompts answered solo under v2: the 3 replicates `ov2*_B0x` and
  `ho2*_H06`.

| Run | Prompt | Children | Secs | Root input | Child input | Total input | v2 solo (secs / root input, 3 runs) | Ratio (tokens / time) |
|---|---|---|---|---|---|---|---|---|
| oc1_B07 | add a one-line docstring to `hash_password` | 1 | 51 | 49,427 | 85,224 | 134,651 | 17-19 / 61,746-62,179 | 2.2x / 2.8x |
| oc1_B03 | what does `parse_due` do | 2 | 90 | 67,042 | 163,077 | 230,119 | 10-14 / 24,362-36,263 | 6.3-9.5x / 6.4-9x |
| oc1_H06 | what does `user_for_token` do | 2 | 104 | 40,708 | 128,976 | 169,684 | 11-12 / 36,819-37,029 | 4.6x / 8.7-9.5x |

All three workflow answers were correct, the same as the solo answers. So an over-trigger costs
time and tokens, not correctness. These runs were concurrent with other batches, so the secs are
inflated (§3.3 item 8).

**How to read this** [inferred]:
- **v1 over-triggers on about 40% of borderline prompts.** That is double 10's ~20% (n=10, a
  different text and different prompts). The over-triggering is concentrated on two prompt shapes:
  "what does function X do" and small undictated edits.
- **v2 removes it on B, but B is in-sample.** I wrote v2 after seeing the B failures.
- **On the held-out H set v2 cut the rate from 36% to 6%.** However, H shares categories with v2's
  named examples:
  - "what one function does": H06, H09;
  - a docstring/rename/constant: H05, H07, H10, H12.

  So H tests new wording, not new categories.
- **H08 is a category v2 does not name.** "List the HTTP routes" is enumeration across a file, and
  it still triggered 2/3 under v2. The fix is example-driven, and a user's own borderline shapes
  will leak through at some rate this data cannot bound.
- **The second v2 sentence held.** All 30 grey-substantive G runs and all 20 T runs still started a
  workflow under v2, so the relaxation did not leak into judgement tasks. Workflow quality was not
  measured, because the runs were killed at start.

---

## 8. E5 - The E-A confound (P4)

**Question (14 §9 item 6).** Does the root avoid `yield_control()` because of the config default
(`default_exec_yield_time_ms = 1800000`) or because of the explicit prohibition sentence in the
mode text?

**Cells:**
- **D-** (`hdn`, `mode_dn.md`): config default 1800000 and no pragma, as in 14's HN, but with its
  "Do not add an `// @exec:` pragma line ... never call `yield_control()`" sentence removed.
- **P+** (`hpp`, `mode_pp.md`): no config default (30000). It has 14's HP pragma
  `// @exec: {"yield_time_ms": 1800000, ...}` in the cell template, plus "Never call
  `yield_control()` in a workflow cell".

**Command:**
- Jobs: `xargs -P 4 -L 1 sh -c 'python3 -I bin/run1.py $0 $1 $2 $3 --tmo 1500'` over
  `logs/ea.jobs` and `ea2.jobs` (and `-P 3 ... --tmo 1300` over `ea3.jobs`), with lines
  `hdn|hpp <task> <wd> <run>`.
- Tasks: T02 x3, the security audit on which HP failed in 14, plus T03, T05, T06 and T08 once each.
- Analysis: `python3 -I bin/tables.py p4`.

| Run | Cell | Pragma in first WF cell (raw) | First WF cell | yield_control() cells | Root waits | Root reqs | Root input | Children | Run end |
|---|---|---|---|---|---|---|---|---|---|
| ea_dn_T02 | D- | [1000] | yielded | 0 | 30 | 49 | 2,049,182 | 12 | rc 0, 1088 s |
| ea_dn_T02r2 | D- | [None] | still running at cut | 0 | 0 | 3 | 37,151 | 3 | cut by host suspend |
| ea_dn_T02r3 | D- | [1000] | yielded | 0 | 5 | 13 | 335,778 | 4 | cut by host suspend |
| ea_dn_T03 | D- | [None] | completed | 0 | 0 | 3 | 44,040 | 5 | rc 0, 229 s |
| ea_dn_T05 | D- | [None] | completed | 0 | 0 | 4 | 71,833 | 5 | rc 0, 216 s |
| ea_dn_T06 | D- | [None] | completed | 0 | 0 | 4 | 65,494 | 4 | rc 0, 203 s |
| ea_dn_T08 | D- | [None] | completed | 0 | 0 | 4 | 77,428 | 5 | rc 0, 357 s |
| ea_pp_T02 | P+ | [1800000] | completed | 0 | 0 | 4 | 70,030 | 7 | cut by host suspend |
| ea_pp_T02r2 | P+ | [1800000] | still running at cut | 0 | 0 | 4 | 69,989 | 3 | cut by host suspend |
| ea_pp_T02r3 | P+ | [1800000] | still running at cut | 0 | 0 | 3 | 38,850 | 3 | cut by host suspend |
| ea_pp_T03 | P+ | [1800000] | completed | 0 | 0 | 5 | 83,421 | 6 | rc 0, 196 s |
| ea_pp_T05 | P+ | [1800000] | completed | 0 | 0 | 4 | 71,635 | 6 | rc 0, 210 s |
| ea_pp_T06 | P+ | [1800000] | completed | 0 | 0 | 4 | 67,861 | 5 | rc 0, 213 s |
| ea_pp_T08 | P+ | [1800000] | completed | 0 | 0 | 5 | 120,691 | 8 | rc 0, 355 s |

The pragma column lists the `yield_time_ms` of the `// @exec:` pragma in each workflow cell;
`None` means no pragma. The three `ea3` re-runs (`ea_pp_T02b`, `ea_pp_T02r2b`, `ea_dn_T02r2b`)
failed after 26-27 s with the credential error and 0 model requests. They are excluded.

"Cut by host suspend" runs were killed when `run1.py`'s wall-clock timeout expired at resume (§9).
For these, only the first workflow cell's source (pragma and `yield_control()`) is counted, which
is the decision under test. That decision was made in the first 10-20 s, long before the cut.

**Results** [verified-experiment]:
- **D- undermined the block in 2/7 runs** (Wilson [8, 64]%), both on T02.
  - **ea_dn_T02** began its workflow cell with `// @exec: {"yield_time_ms": 1000, "max_output_tokens":
    3000}`, overriding the 1,800,000 config default. The cell yielded after 1 s. The root then
    polled with 30 `wait(1000)` calls, made 49 requests and used **2,049,182** root input with 12
    children. That is 9.4x 14's hn_T02 (same task, with the prohibition: 10 requests, 217,576).
  - **ea_dn_T02r3** did the same with `"max_output_tokens": 2000`: 5 waits and 13 requests,
    335,778 by the cut.
  - **ea_dn_T02r2** wrote no pragma and stayed blocked.
  - On T03, T05, T06 and T08, D- wrote no pragma and every cell blocked to completion.
- **P+ undermined it in 0/7** (Wilson [0, 35]%). The pragma 1800000 was kept in 7/7, with 0
  `yield_control()` and 0 waits. All 3 T02 runs blocked: one cell completed, and two were still
  blocked at the cut.
- **Clean tasks.** Both cells blocked and completed on T03/T05/T06/T08 (8/8). Root input was 44-77 K
  for D- and 68-121 K for P+. With n=1 per task, there is no consistent difference.
- **The D- vs P+ difference alone is not significant:** 2/7 vs 0/7, Fisher p = 0.46.
- **Pooled with 14 E-A** (same model, tasks and toy repo; 14 used B1/B2/B3):

  | | Undermined |
  |---|---|
  | Without an explicit prohibition (HP 1/8 + D- 2/7) | **3/15** [7, 45]% |
  | With it (HN 0/13 + P+ 0/7) | **0/20** [0, 16]% |

  Fisher p = 0.07. On T02 alone it is 3/4 without and 0/4 with (hn_T02 and pp_T02 x3).

**How to read this** [inferred]:
- **The escape is task-driven.** The model reaches for it on a long multi-agent audit (T02), where
  it apparently wants to "monitor progress".
- **It uses whichever mechanism the text leaves open.** That was `yield_control()` under HP, and
  its own short pragma under D-.
- **The config default does not prevent a model-written pragma.** A pragma overrides the default.
- **Every observed failure lacked the prohibition.** The one variable that co-occurs with 0
  failures in 20 runs is the sentence forbidding both the pragma and `yield_control()`.
- **This is suggestive, not conclusive.** The pooled p is 0.07, all failures are on one prompt, and
  the two rounds used different binaries.

---

## 9. Not done, caveats

- **P1 is short of plan** (§5): 12 completed substantive turns and 17 workflow decisions, against
  30 planned. Sessions reached 4-5 turns and at most 3 compactions.
  - Cause: a host suspend from about 19:18 to 20:30, after which Bedrock credentials no longer
    loaded. All live work stopped at 20:30. I could not refresh the credentials, and must not.
  - Whether "≥15 substantive turns" is met depends on the reading: 17 decisions, 12 completed.
    \* The user should confirm which was meant.
- **SPARSE was untested under compaction**, and so were sessions longer than 5 prompts.
- **P4 is at n=7 per cell.** That meets n≥5, but not 14's suggested n≥10. Three of the T02 runs per
  cell were cut, and are counted only for their first-cell decision. The planned T02 re-runs
  failed on credentials.
- **Workflow quality versus solo was not measured.** P3 kills at workflow start; P1, P2 and P4 only
  check completion and the presence of a fix or answer.
- **Coverage:**
  - Only the exec and stdio app-server surfaces were used. The TUI and daemon were not, by rule
    for the daemon.
  - One binary (B3 0.168.0), one model, one toy repo.
- **Hook trust.** Bypass was used throughout. Computed trust hashes were not re-validated on 0.168.0.
- **Durations are inflated** by up to about 20 concurrent codex processes. They are not compared
  across batches.
- **Harness defect: wall-clock timeouts.** `run1.py` used a `time.time()` timeout, so at resume it
  killed 5 runs that were still in flight: ea_pp_T02 after 5,482 s, and ea_{dn,pp}_T02r{2,3} after
  about 4,540 s. A monotonic clock would have let them continue. They would then have hit the
  credential failure anyway.
- **Not investigated: the suspend clock.** The codex cell timer excluding suspend time (§5) is
  inferred from one natural event, not from a deliberate test.

---

## 10. Implications for codex-ultra design

1. **Keep FULL in SessionStart, including SessionStart{compact}.** Compaction drops the mode text
   every time (13/13), and the re-injection restores exactly one copy (63/63 requests).
   - Workflows kept starting after up to 3 compactions (11/11).
   - A UPS-only or per-turn design would leave the post-compaction remainder of a turn without the
     mode text.
2. **Keep the resume de-dupe marker.** `exec resume` re-fires SessionStart{resume} on every
   invocation (27/27). Without the marker, FULL would stack.
3. **Ship the steer section in the mode text.** On 0.168.0 a steer yields the running cell at once,
   with no config needed.
   - With the section, the root re-blocks with one `wait(1800000)` at 1.18x cost (5/5).
   - Without it, the root polls at 4-5x cost (3/3).
   - It keeps the steer requirement either way (8/8).
4. **Use both the config default and the explicit prohibition.** Set `default_exec_yield_time_ms =
   1800000`, and also keep "no `// @exec:` pragma, never `yield_control()`" in the mode text.
   - The default alone let the model write its own 1 s pragma on a long audit (2/7 runs), at up to
     9x tokens.
   - Add T02-style long audits to codex-ultra's regression prompts for this failure mode.
5. **Adopt v2's explicit trivial-turn definition.** It names the trivial shapes and adds "anything
   asking to judge, fix, test, review, design, plan or explain a flow is substantive".
   - Borderline over-triggering fell from 39% to 3%, with substantive prompts held at 100% (50/50).
   - Expect leaks on shapes it does not name, such as enumeration (H08, 2/3).
   - Over-triggering costs 2-9x tokens and time, not correctness, so a cheap `ultra off` toggle
     plus a short list of named shapes is proportionate. A classifier is not needed.
6. **The SubagentStart CHILD line is sufficient for children.** 0/1,352 child requests saw FULL, and
   children never fire UPS or SessionStart in this setup.
7. **The runtime must survive a laptop suspend.** Measure agent timeouts on a monotonic clock
   (`performance.now()` if the cell exposes it, otherwise a heartbeat that discounts gaps
   [inferred]), not `Date.now()`.
   - Make `ok` false, or add a `degraded` status, when agents fail. Today, 7/7 failed agents still
     returned `ok: true` with null findings.
   - The durability work (15) should treat a credential or session expiry during a long workflow as
     an expected event.
8. **The config default yield applies to every exec cell**, not only workflow cells: the exec tool
   description says "Defaults to 1800000 ms". A non-workflow cell that wants an early yield must
   set its own pragma [verified-experiment: tool description; impact on non-workflow cells:
   inferred].
9. **The feature route logs a per-thread warning on this model.** It reads "Code Mode is enabled in
   configuration, but model ... does not advertise Code Mode support" (316/316 runs). The
   installer should explain or suppress it, or the model metadata should advertise code mode.
10. **Experiment and ops harnesses must use monotonic clocks.** This round lost 5 runs because a
    wall-clock timeout fired across a suspend.

---

## 11. Artefacts

All paths are under `/tmp/cxu-scratch-x-modebehaviour/`:
- **Hook:** `hooks/ultra_hook.py`.
- **Home builder:** `bin/mkhome.py`, with extra-config files `homes/feat.extra.toml` and
  `homes/feat_nodefault.extra.toml`.
- **Mode texts:** `mode/mode_v1.md`, `mode_v2.md`, `mode_nosteer.md`, `mode_dn.md`, `mode_pp.md`.
  The base text is kept as `mode_hn.orig.md`.
- **Tasks:** `mode/tasks.json`.
- **Drivers:** `bin/run1.py`, `bin/sess.sh`, `bin/sessx.sh`, `bin/steer.py`.
- **Analysis:** `bin/an.py`, `bin/kan.py`, `bin/stan.py`, `bin/ovagg.py`, `bin/tables.py`.
- **Runs:** `runs/<run>/`, each with `prompt.txt`, `events.jsonl` or `rpc.jsonl`, `stderr.txt`,
  `trace/trace-*/trace.jsonl` with payloads, `wf.json`, `rc` and `secs`.
  - Mechanics: `K39_t*`.
  - Compaction: `K0{1-5}_t{1-7}` (t1-t4 from `sess.sh`, t5-t7 from `sessx.sh`).
  - Over-trigger cost: `oc1_*`.
  - Steer: `st_T03_*`, `stn_T03_*`, `un_T03_*`.
  - Over-trigger: `ov{1,2}{,r2,r3}_*`, `ho{1,2}{,r2,r3}_*`.
  - E-A: `ea_{dn,pp}_T0*`, including `ea_{dn,pp}_T02r{2,3}` and the failed `ea3` re-runs
    `ea_pp_T02b`, `ea_pp_T02r2b` and `ea_dn_T02r2b`.
- **Hook logs:** `homes/<home>/hooklog.jsonl`. **Rollouts:** `homes/<home>/sessions/`.
- **Batch logs:** `logs/*.log` and `logs/*.jobs`.
- **Analysis outputs:**
  - `logs/ovagg_final.txt`: P3 per-run detail with answers.
  - `logs/kan_final.jsonl`: P1 per-turn.
  - `logs/an_all.jsonl`: every run, including the child-leak tally.
  - `logs/p1.table.md`, `logs/p2.table.md`, `logs/p4.table.md`.
  - `bin/fill16.py`: the script that wrote these sections.
