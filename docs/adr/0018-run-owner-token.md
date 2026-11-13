# 0018. An owner token stops a cell that outlived its turn

- Status: Accepted (2026-11-14)
- Date: 2026-11-14

## Context
- A turn can end while its code-mode cell is still alive: a UPS-blocked steer ends the turn, and so does a model that acks a steer without re-waiting. The cell is not killed. Its nested tool calls stall, then run again whenever any later turn is active, and they run freely while a later turn lasts. Esc does kill the cell. Verified on 0.167.1, 0.167.2 and 0.168.0 (report 19, `probe_stall.py`).
- Adoption (ADR 0004) assumes the earlier cell is dead. A new cell that adopts the run while the old one is alive gives two drivers for one journal, the same children and the thread file.

## Decision
- `run()` claims its run by writing a fresh token to `<runDir>/owner`; `cancel()` overwrites it.
- Every later shell command of that cell starts with a check of the token, inside the same `exec_command`, so it costs no extra call. A mismatch exits 97; the cell halts as `superseded` and writes nothing more.

## Consequences
- The newest cell owns the run. `ultra cancel` now also stops a live cell of the run at its next command.
- A spawn or follow-up always comes right after a guarded write. If the old cell spawns between the claim and its next write, the new cell adopts that child through ADR 0004's "already exists, never journalled" path.
- `superseded` appears only in the old cell's own output. It is never written to disk.

Alternatives considered:
- **Prompt rule only ("`wait` on a live cell from an earlier turn"): rejected as the guard.** `wait` and `terminate` both work on an orphaned cell from a later turn (report 19), but whether the model uses them is model-dependent; it may still be added to FULL as an optimisation.
- **Lease with a heartbeat: rejected.** A stalled cell cannot renew it, and it would cost a write per tick. The token is checked only when the old cell acts.
