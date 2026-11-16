# 0021. Typed toggles reach the model; UserPromptSubmit never blocks

- Status: Accepted (2026-11-16). Supersedes the 0-token toggles and the banner tripwire of ADR 0006, and the "a new turn may be blocked" rule of ADR 0019.
- Date: 2026-11-16

## Context
- ADR 0006 answered `ultra on|off|status|default on|off` with a UserPromptSubmit block, which costs 0 tokens. The TUI shows every block as a red "Blocked by hook" error with the banner under it. A user read this as a fault (TUI 0.169.0).
- A blocked prompt cannot carry context, so `ultra on` had to queue FULL for the next prompt.
- A steer already passes through with the banner in additionalContext (ADR 0019), and the model relays it.

## Decision
- The hook never blocks a UserPromptSubmit. A toggle passes through with its effects (FULL on `ultra on`, EXIT on `ultra off`) and a note that holds the banner.
- A typed toggle's note says "tell the user this in one sentence and take no other action this turn". A steer's note keeps "resume waiting on it". A typed toggle must not send the model to wait on a cell left by an earlier turn (ADR 0018).
- `ultra resume` and `ultra cancel` without an unfinished run relay their banner the same way.

## Consequences
- Each toggle costs one model request.
- `ultra on` gets FULL on the same turn, not the next.
- The tripwire is weaker. The model's reply quotes hook-only facts (the default, the run ID), but a model with untrusted hooks could invent a reply that looks right. `cxu_admin.py doctor` is the real check.
- Stop is now the only hook that returns `decision: block`.

Alternatives considered:
- **Keep the block: rejected.** The user saw an error each time, and Codex gives a hook no way to restyle it.
- **One note for typed toggles and steers: rejected.** After an orphaned run, a typed `ultra status` would tell the model to wait up to 30 minutes on the old cell.
