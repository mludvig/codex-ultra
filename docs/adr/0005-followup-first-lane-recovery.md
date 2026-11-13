# 0005. Follow-up first when recovering lost lanes after a restart

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
After a daemon restart there are two ways to recover an absent child (report 15 P1d/P1e, n=2 runs, 4 lanes):
- **`followup_task`:** keeps the child's identity and context. It cost about 108.7k tokens per lane, because the old exec session is gone ("Unknown process id").
- **Re-spawn:** about 81.8k per lane, including 23.2k of lost work.

## Decision
Reconciliation sends one follow-up with the CONTINUE prompt to an absent or interrupted child. It re-spawns as `n+1` only if that follow-up fails or produces no result file.

## Consequences
- This costs about 33% more tokens per lost lane.
- In exchange there is one code path, and the child knows about its own half-done edits. That benefit is [inferred].
- This is flagged for user confirmation, because judge 3 leaned towards re-spawn.

Alternative considered:
- **Re-spawn read-only lanes, follow up write lanes: rejected for v1.** It means two code paths and more live tests, for a token saving the objective does not prioritise.
