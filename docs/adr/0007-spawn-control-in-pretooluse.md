# 0007. Spawn control in one PreToolUse handler

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
- **Lever B** (deny `collaborationspawn_agent` when `agent_id` is set) gave 0 grandchildren on 0.167.x and on 0.168.0 (reports 09, 15).
- **Lever A** (catalog) is deterministic only if every catalog entry is nulled.
- **Lever C** (text) is probabilistic.
- A broad PreToolUse matcher fired 8,892 times on polls (report 14).
- The spawn fields `task_name` and `fork_turns` stay plaintext even when the message is encrypted (design C E1, n=1).

## Decision
One PreToolUse handler, with the matcher exactly `collaborationspawn_agent`:
- It denies every child spawn.
- While the mode is on, it also denies a root spawn whose `task_name` does not match the runtime pattern, or whose `fork_turns` is not `"none"`.

The CHILD text remains as lever C.

## Consequences
- With the mode on, the user cannot get an ad-hoc native sub-agent without `ultra off`.
- The root rule is a backstop, not security: a model could forge a matching name.
- A root spawn from inside a cell reaches PreToolUse as `collaborationspawn_agent`, with `tool_input` `{task_name, message, fork_turns}` and no `agent_id` (reports 09, 15; plan critique on 0.168.0, n=2). The surface check re-confirms this per version.

Alternatives considered:
- **Lever A: rejected** as fragile.
- **Roles in `~/.codex/agents`: rejected.** That is a global side effect.
- **No root rule: rejected.** Verifier independence would then rest on runtime code alone, and the backstop is cheap.
