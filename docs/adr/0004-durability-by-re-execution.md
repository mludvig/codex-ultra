# 0004. Durability by re-execution, not survival

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
- SIGKILL destroys in-flight children.
- The daemon_recovery turn re-ran the workflow in only 2/5 runs.
- Resuming with the same runId reused completed children 5/5 (report 15 P1b-P1d).
- After Esc, vanilla re-entry spawned 2 duplicates per run (about 117k tokens wasted), while the adopt order spawned 0 (report 15 P2, n=2 per path).
- Re-spawning a deterministic name fails with "already exists" (design A X1/X3).
- With a 300 s grace, the drain finished the cell with no loss (n=2). The default 60 s grace was SIGKILLed 5/5.

## Decision
Every `agent()` call is designed to be re-run:
- Results are written to a result file before the final message.
- Prompts say "check what is already done first".
- Task names are `<slug≤20>_<sha256(runId|key)[:6]>_<n>`.

Re-entry reconciles in the tested order **file → running → completed → followup → spawn**, and journals `adopted{key,agentId,name,via}`. The thread's last unfinished run is adopted automatically through `threads/<CODEX_THREAD_ID>.json`.

codex-ultra recommends daemon `shutdown_grace_seconds = 300` but never sets it, because it is a user-owned daemon setting.

## Consequences
- A SIGKILL kills every in-flight child, not one stage (report 15 P1b, 5/5). Completed lanes are reused; each lost lane is followed up at about 108.7k tokens (ADR 0005).
- Root restart overhead stays at 130-273k tokens (report 15).

Alternatives considered:
- **Surviving via a detached host:** deferred (ADR 0001).
- **Vanilla re-spawn on resume: rejected.** It produces duplicates after Esc.
