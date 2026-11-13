# 0012. Root Stop guard and restart rule for unfinished runs

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
- The daemon_recovery turn re-ran the workflow in only 2/5 runs (report 15 P1c).
- A turn that ends while its cell is still alive stalls nested calls (report 09).
- Stop hooks can block with a reason, and they expose `stop_hook_active` (`hooks/src/schema.rs:600`, `hooks/src/events/stop.rs:283-300`, [verified-source]).

## Decision
**Restart rule.** FULL gains one rule: after "The server restarted and interrupted the previous turn", re-run the last workflow cell with its `runId`.

**Stop guard.** A root Stop handler blocks once per run per interruption epoch. It fires when the thread's run is unfinished and not cancelled, and tells the model to either re-run the run or tell the user it is paused (`ultra resume` / `ultra cancel`).

**Resume line.** SessionStart{resume} appends one line naming any unfinished run.

## Consequences
- An interruption costs at most one extra model turn.
- The once-per-epoch cap and `stop_hook_active` prevent loops.
- Behaviour in a live recovery turn stays [inferred] until M6.

Alternatives considered:
- **The recovery prompt alone: rejected.** It worked 2/5.
- **The Interrupt hook: rejected.** It is verified from source only, and is one more handler.
- **Background notification: rejected for v1.** It belongs to the deferred host.
