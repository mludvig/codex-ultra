# 0010. Explicit run status, monotonic time, pause on credentials, no blind respawn

- Status: Proposed
- Date: 2026-11-13

## Context
- The prototype returned `ok:true` with 7/7 agents failed, because `ok = error==null` (`runtime.js:416`).
- Its `Date.now()` timeouts fired for 9 agents after a host suspend, and credentials then expired (report 16).
- The guardian circuit breaker interrupts only the child turn, after 3 consecutive denials (report 15, 4/4).

## Decision
**Status.** Every result carries one `status`, plus an `ungated` flag. The statuses are:
- `completed`
- `completed-with-refutations`
- `incomplete`
- `degraded`
- `replan-needed`
- `awaiting_confirmation`
- `paused`
- `failed`
- `cancelled`

**Timeouts.** A heartbeat on the poll tick adds `min(Date.now() delta, 30 s)` per tick to the elapsed time, so a suspend adds at most 30 s.
- Cells have no `performance` global (`code-mode-runtime/src/service_tests.rs:1367-1478`, [verified-source]; `typeof performance === "undefined"` on 0.168.0, plan critique).
- `setTimeout` is backed by `tokio::time::sleep` (`code-mode-runtime/src/runtime/timers.rs:43`, [verified-source]), so the tick itself is monotonic.
- That this holds across a real suspend is [inferred] until M1/M6.

**Wall budget.** The default `wallMs` is 1,740,000 (29 min), below the 1,800,000 ms default yield (ADR 0002).
- A run that reaches it returns `incomplete` with the cap listed.
- Running children keep going and are adopted when the user continues by `runId` (ADR 0004).
- This keeps a long run from yielding the cell with no re-wait rule, because FULL's re-wait rule covers only steers.

**Credential and auth errors.** They pause the run: no new spawns, and status `paused` in `result.json`. The run resumes by `runId`.
- This is [inferred]. The error strings that mark an auth failure are unverified.
- The root's own next model request fails too, so the user mostly sees `paused` through the resume line and `ultra status`.

**Interrupted children.** A child that `list_agents` shows as `interrupted` gets one CONTINUE follow-up telling it to avoid actions that need approval. It is never respawned blindly.
- A child that is absent after a restart is not covered by this rule; ADR 0005 handles it.
- The ADR 0016 hook denies before the guardian, so its denials do not feed the breaker (`core/src/tools/approvals.rs:594-618`; `ext/guardian-reviewer/src/review.rs:224`). An interrupted codex-ultra child is therefore mostly a user interrupt or an MCP-elicitation denial.

## Consequences
A failed run can no longer be presented as a success. After a suspend or a re-auth, resuming means re-running the same cell.

Alternatives considered:
- **A boolean `ok`: rejected.** It hid failures.
- **Wall-clock timeouts: rejected.** They fired across a suspend.
- **`performance.now()`: rejected.** It does not exist in cells.
- **`wallMs` 60 min, with FULL's re-wait rule widened to any yield: rejected for v1.** It needs a FULL edit and re-measured compliance, whereas the cap works by construction.
- **Respawning on interrupt: rejected.** It repeats the same denials.
