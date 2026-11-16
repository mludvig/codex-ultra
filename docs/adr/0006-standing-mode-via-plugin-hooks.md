# 0006. Standing mode via plugin hooks, using the report-16 v2 mode text

- Status: Accepted (2026-11-14). The 0-token toggles and the banner tripwire are superseded by ADR 0021 (2026-11-16).
- Date: 2026-11-13

## Context
**Leakage.** `developer_instructions`, `AGENTS.md` and skills leak to every child (28/28, reports 10 and 12). Hook context leaked to 0/1,398 child requests (report 14) and 0/1,352 (report 16).

**Report 16 results:**
- SessionStart{compact} re-injected FULL 13/13, with exactly one copy in 63/63 requests.
- v2's trivial-turn definition cut over-triggering from 39% to 3%, with substantive turns at 50/50.
- The steer section re-blocked 5/5 at 1.18x cost, against 5.1x when the model polled.

## Decision
A plugin with one stdlib hook, `cxu_hook.py`:
- **SessionStart{startup, clear, fork, compact}:** injects FULL with `additionalContextLimit: 0`. FULL is the v2 text verbatim, plus an enumeration clause for H08 and the restart rule (ADR 0012).
- **SessionStart{resume}:** de-duplicated by a marker.
- **UserPromptSubmit:**
  - `ultra on|off|status|default on|off` is answered at 0 tokens;
  - `ultra resume|cancel` passes through with context;
  - `ultracode` opts a single turn in;
  - SPARSE is injected every 10 prompts, EXIT once after `off`;
  - at most one injection per `turn_id`.
- **SubagentStart:** injects CHILD.
- No skill.

## Consequences
- If the hooks are untrusted the mode is silently off (report 12 E9). `ultra status` doubles as the tripwire: a model reply instead of the instant banner means the hooks are down.
- The enumeration clause is an untested edit and must be re-measured.

Alternatives considered:
- **`developer_instructions`, `AGENTS.md` or a profile: rejected.** They leak to children.
- **A skill: rejected.** It leaks, and with an untrusted install the model role-played the mode (report 12).
- **UPS-only injection: rejected.** It loses the mode after a mid-turn compaction.
