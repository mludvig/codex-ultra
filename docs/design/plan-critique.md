# Plan critique: docs/PLAN.md and docs/adr/0001-0016

Date: 2026-11-13. Adversarial review of the merged plan, with fixes applied in place.

## Method

- Opened the cited research report for each load-bearing claim. Source citations use the
  rust-v0.167.1 tree (`codex-rs/`), as the plan does.
- Ran live probes with the installed 0.168.0 binary
  (`~/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex exec`).
  They used scratch CODEX_HOMEs under `/tmp/cxu-scratch-plancritic/home/`; each socket hash was
  checked against the user's before use.
- The model was a stdlib Responses SSE mock on loopback (`bin/mock.py`), because Bedrock SSO was
  expired and was not refreshed. The mock scripts the root and child tool calls, so these probes
  test **mechanics only** (tool names, hook payloads, rollout records, sandbox). They say nothing
  about model behaviour. Sample sizes are n=1-2.
- Scripts are in `/tmp/cxu-scratch-plancritic/bin/`:
  - `mkhome.py`: user config minus `[mcp_servers]` and hooks, `memories=false`, mock provider,
    code mode, `[features.multi_agent_v2] enabled=true`;
  - `hooklog.py`: logs each hook payload; on PermissionRequest it denies with `CXU-PROBE-DENY`;
  - `mock.py`.

| Home | Setup | Purpose |
|---|---|---|
| h1 | 8 logging hooks, trusted | Root cell probes globals, a 200 ms sleep, a nested echo and `CODEX_THREAD_ID`. It spawns `probe_child_a1b2c3_1` (`fork_turns:"none"`), which runs a cell (nested echo, `/tmp` write, `/dev/shm` write, 0700 dir, escalation), then a direct `exec_command`. |
| h2 untrusted | Probe hooks, no trust rows | Negative control: 0 hook files written; escalations went to the guardian (13 model requests). |
| h2 trusted | Same hooks; trust rows from `hookhash.py --toml` | Hooks: PreToolUse `exec_command`, `Bash` and `collaborationspawn_agent`; matcher-less PermissionRequest; SubagentStop `default`. |
| h3 | `[features.multi_agent_v2]` without `enabled` | Which multi-agent tools are present. |

Logs are in `/tmp/cxu-scratch-plancritic/logs/` (`m1`-`m3`, `run*.jsonl`) and in each home's
`*.jsonl`.

## Checked claims

Grades: **C** = confirmed, **X** = corrected (fixed in place), **U** = unverifiable here.

| # | Claim (where) | Grade | How checked |
|---|---|---|---|
| 1 | A PreToolUse handler matching `exec_command` can deny worker escalations (ADR 0016, D16, §3.2) | X | Shell calls reach PreToolUse as `Bash` with only `{command}`, and there is no escalation field (`hook_names.rs:53-56`, `exec_command.rs:337-347`). Live h2: the `exec_command` matcher fired 0 times, `Bash` 6 times. ADR 0016 is rewritten to a matcher-less **PermissionRequest** hook, which runs before the guardian and whose deny wins (`core/src/tools/approvals.rs:594-618`). Live n=2: the child request carried `agent_id`, the root request had none. The deny was honoured as `Rejected(CXU-PROBE-DENY…)`, and no guardian request was made. |
| 2 | The SubagentStop audit can match claims against `function_call` records (ADR 0008, §5 P1/P3) | X | In the h1 child rollout, a command run inside a cell appears only as an `event_msg` `item_completed` `CommandExecution` record. That record has `command=["/bin/bash","-c",cmd]`, `aggregated_output` and `exit_code`. Only direct calls also produce a `function_call`. The audit now uses `CommandExecution`. Without this fix, every verifier working in cells would be inconclusive. |
| 3 | Timeouts use `performance.now()` (ADR 0010, §3.1) | X | Live: `typeof performance === "undefined"` in a cell on 0.168.0. Source agrees (`code-mode-runtime/src/service_tests.rs:1367-1478`), and `setTimeout` is backed by tokio (`timers.rs:43`). Timeouts are now a poll-tick heartbeat capped at 30 s per tick. Behaviour across a real suspend is U. |
| 4 | Default `wallMs` is 3,600,000 (ADR 0010, §11.8) | X | The cell yields at `default_exec_yield_time_ms` = 1,800,000, and FULL's re-wait rule covers only steers (`mode_v2.md:35-38`). A longer budget yields with no rule to re-wait. Changed to 1,740,000, returning `incomplete`; ADR 0002 consequence added. |
| 5 | A SIGKILL loses at most the in-flight stage (§6, ADR 0004) | X | Report 15 P1b, 5/5: every in-flight child dies, completed lanes are reused, and lost lanes are followed up at about 108.7k tokens each. The statement was rewritten. |
| 6 | Whether the root counts toward the thread cap is [inferred] (§3.1) | X | It is verified: report 09:151-153, and `effective_agent_max_threads` uses `saturating_sub(1)` (`core/src/config/mod.rs:1716-1730`). |
| 7 | After TUI exit the thread unloads about 60 s later (§6) | X | Report 11:90-99: the turn keeps running with no client, and unload happens 60 s after the later of turn idle and last client gone. `--no-daemon` makes the TUI the host (E14). With a cell this is still untested (M6). |
| 8 | Auth errors pause the run and the user sees `paused` (ADR 0010, §6) | X (partly U) | Tagged [inferred]: the auth error strings are unverified. Added that the root's own next request fails too, so the user sees the state through the resume line or `ultra status`. |
| 9 | Interrupted children are caused by the guardian breaker (ADR 0010, §6) | X | The breaker counts only guardian denials (`ext/guardian-reviewer/src/review.rs:224`). The ADR 0016 hook denies before the guardian, so it does not feed the breaker. Absent children after a restart are a separate case (ADR 0005). |
| 10 | Principle 7 is enforced by `awaiting_confirmation` (§5, ADR 0013) | X | Only `writes:true` workflows are gated, and only from M8. Children of other workflows can edit under `workspace-write`, so P7 is prose-only until M8. Documented in §5, ADR 0013 and §11.29. |
| 11 | The managed `[features.multi_agent_v2]` block, without `enabled`, gives V2 (§7 step 3, ADR 0002) | X | Live h3: without `enabled = true`, the tools were `multi_agent_v1` with no `collaboration` namespace; h1 with it had `collaboration`. In source, `multi_agent_version_for_model` falls back to the model catalog (`core/src/config/mod.rs:1687-1714`), and the feature defaults off (`features/src/lib.rs:1601-1605`). The research homes worked without it only because `gpt-6.1-sol` is `v2` in `models-manager/models.json`. Added `enabled = true`, an M0 check, an ADR 0015 check and §11.30. |
| 12 | The root spawn reaches PreToolUse as `collaborationspawn_agent` with `{task_name, message, fork_turns}` and no `agent_id` (ADR 0007) | C | Live h2: `pre_spawn.jsonl` had 1 entry with that shape. Consistent with reports 09 and 15. |
| 13 | A nested shell in the root cell sees the root's `CODEX_THREAD_ID` (§3.1) | C | Live h1 and h2: `echo tid=$CODEX_THREAD_ID` printed the root session id, n=2. Children were not probed. |
| 14 | SubagentStop has `agent_type` `default` without roles, plus `agent_transcript_path`, `last_assistant_message` and `stop_hook_active`; Stop has `stop_hook_active` (ADR 0008) | C | Live h1/h2: the `default` matcher fired once. This led to the matcher-less choice in §11.28. |
| 15 | agentmemory's PostToolUse fires on nested calls (§7 coexistence) | C | `~/.codex/hooks.json` (read only) has a matcher-less, synchronous PostToolUse handler. In h1 a matcher-less PostToolUse fired for cell-nested `Bash` calls (2 root, 2 child) and for the `collaboration*` calls. The per-run cost is not measured (M2). |
| 16 | Trust hashes computed for `hooks.json` work on 0.168.0 (§7, judges' must-fix) | C | h2 trusted fired every probe hook; the untrusted negative control fired 0. |
| 17 | Children can write `/tmp` and create 0700 dirs there (ADR 0011) | C | Live h1, n=3 writes. `/dev/shm` does not discriminate, because bwrap gives a private `/dev`. |
| 18 | Daemon grace defaults to 60 s, maximum 300 s (§6, ADR 0004) | C | `app-server-daemon/src/settings.rs:15-16,40-43`. |
| 19 | Esc re-entry adoption with 0 duplicates; drain within grace (15 P2, P1c, P1d) | C | Re-read report 15; the numbers match. |
| 20 | FULL is `mode_v2.md` (4,575 B), and the re-wait rule covers steers only | C | `wc -c`, and read lines 35-38. |
| 21 | Steer re-block 5/5 (§4, §6) | C, caveat | Report 16 E3: 5/5. The "8/8 honoured" figure is pooled, and both are app-server, not TUI. Caveat added to §4. |
| 22 | 3% borderline over-trigger (§5, §6) | C, caveat | Report 16 E4: 2/72 pooled and 2/36 held out, on a toy repo. Caveat added. |
| 23 | 0.168.0 ships a native `codex doctor [--json]` (ADR 0015) | C | `codex doctor --help` on 0.168.0. The ADR now says to call it rather than duplicate it. |
| 24 | The plugin content-hash trust path still works on 0.168.0 (§7 step 5) | U | Only `hooks.json` hashes were re-validated. This is an M2 verify step. |
| 25 | The model follows the restart rule and the Stop guard; FULL edits; over-trigger with real models | U | Needs a live model; Bedrock was expired. These stay [inferred] or keep their report numbers. |
| 26 | The heartbeat survives a host suspend | U | Needs a real suspend. Gated by the M1 faked `Date.now` jump test and M6. |
| 27 | `aggregated_output` truncation does not break the audit | U | [inferred]. It fails closed (unaudited). M0/M4. |
| 28 | SubagentStop block-and-repair on 0.168.0 | U | Only report C E2, n=1, on 0.167.1. |
| 29 | README says 20% over-trigger | U (out of scope) | `README.md:79` is stale (the numbers are now 39% then 3%). That file is outside this task's edit paths, so it is not fixed. |
| 30 | `tools`/`Math`/`Date` shadowing makes prompts deterministic (§3.1) | U, cut | Not verified anywhere. A non-deterministic prompt already causes a safe journal miss, and the root-spawn rule stays as the backstop. Removed (§11.27). |

## Principle grades

| Principle | Grade | Why | Fixed in place |
|---|---|---|---|
| 1. No guessing; evidence grades | partial | The claim audit was blind to cell-nested commands, so by construction it would have downgraded every cell-working child. Root prose is untagged. | Audit now uses `CommandExecution` (ADR 0008, §3.2, §5, M0/M4). |
| 2. Scout first | pass | The runtime runs the scout before `fn`, and its `work_items` become critic obligations. Using the scout facts is prose. | none needed |
| 3. Independent adversarial verification | partial | Claim-only prompts, `fork_turns:"none"` and audited evidence are by construction. The "0 commands means inconclusive" rule depended on the broken audit. How adversarial the verifier is remains prose. | Via the ADR 0008 fix. |
| 4. Completeness critic | partial | The critic is mandatory, and leftover gaps give `incomplete`. Thoroughness is prose. | none |
| 5. Re-plan on changed preconditions | partial | There is a `replan-needed` status, and refuted scout facts are dropped. Re-authoring `fn` is prose. | none |
| 6. Safe, isolated experiments | partial (was fail) | The escalation guard was dead by construction, because the matcher never fires. Whether workers use scratch, and root edits, are prose. | ADR 0016 rewritten to PermissionRequest; verified n=2. |
| 7. Stay in the loop; confirm the plan | partial | Steers preempt by construction. Confirmation is gated only for `writes:true`, and only from M8. | Documented as prose-only until M8 (§5, ADR 0013, §11.29). |

## Simplicity cuts

Applied:
- the `tools`/`Math`/`Date` shadowing (unverified and unnecessary; see claim 30);
- the `performance.now()` branch (it does not exist);
- the doctor's duplicated install, config and auth checks, now delegated to native `codex doctor`.

Recommended, not applied (the user should decide):
- `ultra cancel` should only mark the run cancelled for the hook to act on, and drop the `cxu.cancel`
  plumbing.
- Defer the SPARSE re-injection cadence. It was never exercised behaviourally, and FULL is
  re-injected at compaction anyway.
- Consider folding `completed-with-refutations` into `completed` plus the ledger counts.

## Fixes applied

- **ADR 0016:** rewritten from PreToolUse `exec_command` to a matcher-less PermissionRequest deny for
  `agents/<id>` threads. It records the payload and output format, approval-path order, the cost and
  the coverage gaps.
- **ADR 0008:** the audit uses `CommandExecution` records; a matcher-less SubagentStop; a truncation
  consequence.
- **ADR 0010:** a poll-tick heartbeat; `wallMs` 1,740,000; `paused` tagged [inferred]; the
  interrupted vs absent children split; hook denials do not feed the breaker; new rejected
  alternatives.
- **ADR 0004:** a SIGKILL kills every in-flight child.
- **ADR 0007:** the root spawn payload is confirmed.
- **ADR 0011:** `/tmp` 0700 confirmed on 0.168.0; escalations are denied by the ADR 0016 guard.
- **ADR 0013:** P7 is prose-only until M8, including read-only workflows.
- **ADR 0015:** the surface check covers the SubagentStop and CommandExecution records, the
  PermissionRequest deny, and the collaboration namespace with `enabled = true`; it calls native
  `codex doctor`.
- **ADR 0002:** `[features.multi_agent_v2] enabled = true`; a yield consequence for `wallMs`.
- **PLAN.md:**
  - the status line and a link to this file;
  - D16, the §3 diagram and the component rows;
  - §3.1 (cap includes the root, `CODEX_THREAD_ID`, heartbeat, `wallMs`, shadowing removed);
  - §3.2 hook rows;
  - §4 and §5 caveats, plus the P1, P6 and P7 rows;
  - §6: suspend, credentials, breaker, over-trigger, TUI exit and destructive-escalation rows, and
    the honest statement;
  - §7: coexistence and the `enabled = true` installer key with its rationale;
  - §8: the escalation contract test and live test;
  - §9 M0/M1/M2/M4 verify steps (hook names and payloads, PermissionRequest, CommandExecution, no
    `performance`, the collaboration namespace, a faked `Date.now` jump test, plugin trust hashes,
    agentmemory count, cell-nested audit);
  - §10 risks;
  - §11 items 8, 18 and 27, and new items 28-30.

## Remaining issues

1. All live evidence here is mock-model mechanics at n=1-2 on 0.168.0 `exec`. The judges' n≥5 in a
   TUI against a scratch daemon is still owed, at M0/M6.
2. The PermissionRequest guard also blocks a worker's legitimate escalations, network approvals and
   approval-needing MCP calls. MCP elicitation takes a separate guardian path
   (`session/mcp.rs:926`) and is not covered (§11.18).
3. Plugin content-hash trust on 0.168.0 is unvalidated (M2).
4. Suspend behaviour, auth-error strings, TUI exit with a live cell, `aggregated_output` truncation,
   and SubagentStop block-and-repair on 0.168.0 are all unverified.
5. Model-behaviour claims (restart rule, Stop guard, over-trigger, FULL edits) rest on reports 14-16
   and were not re-run.
6. The installer says to take the hint texts "from the tested `mkhome.py`", but the three research
   homes use different texts. Choose one and pin it verbatim; the `critic2` text matches the
   poll-`list_agents` rule.
7. `README.md:79` still says 20% over-trigger (outside the edit paths).
8. P6 and P7 still have large prose-only remainders: workers using scratch, and ad-hoc root edits.

## Verdict

The architecture holds, but two safety and evidence mechanisms were dead by construction:
- the escalation guard, whose matcher never fires;
- the claim audit, which was blind to cell-nested commands.

Two configuration and timing errors would also have bitten in production:
- V2 is not forced on;
- `wallMs` exceeded the yield.

All four are fixed in place, and the two mechanisms have mock-model live evidence. The plan is
ready for M0 once the user confirms §11 items 8, 18 and 27-30. M0 must reproduce these probes at
n≥5, including in a TUI.
