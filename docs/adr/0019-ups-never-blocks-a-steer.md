# 0019. UserPromptSubmit never blocks a steer

- Status: Accepted (2026-11-14). "Only a new turn may be blocked" is superseded by ADR 0021 (2026-11-16): UPS now never blocks.
- Date: 2026-11-14

## Context
- PLAN §4 answers `ultra on|off|status` with a UPS block, which costs 0 tokens. Report 12 verified this for a prompt that starts a turn.
- A steer is sent while a turn is running, and it runs UPS with that turn's `turn_id`. Blocking it ends the running turn: the turn completes about 80 ms later with no Stop hook and no further model request, and the steer text never reaches the model. The cell is left alive (ADR 0018). The cause is the pending-input loop: `if run_hooks_and_record_inputs(..., PersistContext::SteeredUserInput).await? { break; }` (`core/src/session/turn.rs:555-565`, 0.167.1 source). Seen on 0.167.1, 0.167.2 and 0.168.0 (report 19, `probe_m2.py`).

## Decision
- The hook treats a UPS whose `turn_id` it has already seen as a steer, and never blocks it.
- A toggle or `ultra status` sent as a steer passes through with additionalContext (the banner text). The model acks it and re-waits on the cell.
- Only a prompt that starts a turn (a new `turn_id`) may be blocked at 0 tokens.

## Consequences
- A mid-run `ultra status` costs one model request rather than 0 tokens. It is answered by the model, not by a banner.
- The hook keeps a small set of seen `turn_id`s per session in PLUGIN_DATA.

Alternatives considered:
- **Block and rely on the Stop guard: rejected.** No Stop hook fires on this path, so the run would be orphaned with no guard.
- **Ignore toggles during a run: rejected.** The user would get no answer at all, and a toggle typed mid-run would be lost.
