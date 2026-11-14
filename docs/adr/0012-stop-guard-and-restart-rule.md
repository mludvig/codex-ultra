# 0012. Root Stop guard and restart rule for unfinished runs

- Status: Accepted (2026-11-14); amended 2026-11-14 (M2, see below)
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

## Amendment (M2, 2026-11-14)
- The guard fires only while the run is `running`. A `paused` or `incomplete` run has already ended its cell and told the model why; telling the model to re-run it at every turn end would repeat the same failure. The resume line and `ultra status` cover those runs.
- The epoch is the runId plus the thread file's mtime. The runtime rewrites that file whenever a cell takes the run, so a resumed run that is orphaned again gets one more block.
- Live on a mock model, three binaries (report 19), the reason reaches the model as a user-role `<hook_prompt>` message, XML-escaped. So the reason holds no `<`, `>` or `&`.
  - When the model waits on the cell, the run completes in the same turn.
  - When it ignores the block, the second Stop passes and the run stays `running` for `ultra resume`.
