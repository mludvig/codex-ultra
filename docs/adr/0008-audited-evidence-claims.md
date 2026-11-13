# 0008. Evidence claims audited against the child's own rollout

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
Self-reported grades are the weakest link. Design A's G1 and G3 checked only shape and self-report.
- **SubagentStop** receives `agent_transcript_path`, `agent_id` and `last_assistant_message`, and it can block (`hooks/src/schema.rs:606-624`, `hooks/src/events/stop.rs:283-300`, [verified-source]).
- **Design C E2/E3:** the child rollout held the exec command and its output in plaintext. A block made the child re-run the command (n=1; rollout completeness checked on 4 children).
- **Design B E-B1:** Bedrock honoured an `anyOf` claim union (n=1).

## Decision
Every agent result is wrapped as `{result, claims}`. `claims` uses B's `anyOf` union:
- `verified-experiment {command, output, exit_code}`
- `verified-source {file, line, quote}`
- `inferred {why_not_verified, check}`

The SubagentStop handler has no matcher. Without roles, `agent_type` is `default`. The handler acts only on children with an `agents/<agent_id>` record, and audits each claim against the child's own rollout:
- a `verified-experiment` command must equal `command[2]` of an `event_msg` `item_completed` record with `item.type == "CommandExecution"` in that rollout. Such a record's `command` is `["/bin/bash", "-c" | "-lc", cmd]`.
  - These records cover commands run inside exec cells as well as direct `exec_command` calls.
  - `function_call` records cover direct calls only, so a child that works in cells would have every claim unaudited.
  - This was seen on 0.168.0 (plan critique, mock model, n=2).
- its output must be a substring of that record's `aggregated_output`, and its `exit_code` must match;
- a `verified-source` quote must appear within `file:line±3`.

On failure the handler blocks, at most twice, with per-claim errors. It then writes `audit/<task_name>.json`. The runtime downgrades to `inferred` (`unaudited`) any `verified-*` claim that lacks a passing audit record.

## Consequences
- Flow fails open: a broken hook never stalls a child. Grades fail closed.
- A Codex rollout-format change shows up as "everything unaudited", and the doctor probe catches it (ADR 0015).
- Whether `aggregated_output` is truncated for large outputs is [inferred]. If it is, the substring check fails and the claim is downgraded (fail closed).
- An "echo" fabrication passes this audit. It does not pass the gate, because only a verifier's independent re-run confirms a claim (ADR 0009).

Alternatives considered:
- **The runtime reads rollouts itself: rejected.** It would have to locate the files, and it cannot make the child fix a claim within the same turn.
- **B's app-server item stream: rejected.** That stream exists only in B's host.
- **Shape-only checks: rejected.** They do not detect invented output.
