# 0025. `$codex-ultra:refine`: a fixed plan, critique, implement and review loop in the runtime

- Status: Accepted (2026-12-01). Amends ADR 0006 (one explicit skill), 0010 (`awaiting_confirmation` is now set), 0013 (how a stop takes the user's reply) and the PLAN §5 budget of `runtime/cxu.js` (≤900 to ≤1100 LOC).
- Date: 2026-12-01

## Context
The user kept typing the same loop into ultra sessions: plan; have critics for security, usability, operations, architecture, documentation and tests attack the plan; revise; implement; critique the change again; fix; repeat. At the end they wanted a short report that shows each aspect was covered. Not every task needs this, so it must not become the mode's default.

## Decision
- **Skill.** One plugin skill, `$codex-ultra:refine <task>`. `agents/openai.yaml` sets `allow_implicit_invocation: false`, so it never starts unasked. The skill names the lenses in one line and starts at once. Its single cell calls `cxu.refine({ request, lenses })`.
- **Runtime.** `refine()` in `cxu.js` runs fixed stages:
  1. A planner.
  2. One critic per lens on the plan, then a reviser.
  3. Implement workers, one per disjoint set of files, at most 6.
  4. Up to 3 review rounds by every lens. Fixers run after rounds 1 and 2; round 3 only checks.
  5. A test agent.
- **Lenses.** There are 6 default lenses. The user can add lenses such as `webdesign`, up to 8 in total.
- **Closing findings.** Only an explicit `fixed` or `not_a_bug` verdict closes a finding.
- **Stops.** A run stops, with status `awaiting_confirmation`, only for decisions that need the user. These are a plan decision marked `needs_user`, a must-fix the reviser rejected, or a `needs_user` finding in round 1 or 2. Each stop happens before any edit that depends on the answer.
  - The reply comes only from the UPS hook. While the thread's run awaits, the hook writes the user's next non-toggle, non-steer prompt to `threads/<thread>.answer.json` and tells the model to continue, cancel, or (for an off-topic message) leave the run waiting. A reply is taken only if that file names the same run, so a model that runs `next` in the same turn is asked again. This guards against that accident, not against a model that forges the file: the state and run dirs are sandbox-writable by design, and such a model could edit the repo anyway.
  - `ultra resume` and `ultra cancel` cover an awaiting run like any unfinished one; `ultra resume` drops a recorded reply first, so an off-topic message is not taken as the answer.
- **Snapshot.** The diff is taken against a snapshot made before the work. It uses its own index and object dir in the run dir, with the repo's objects as an alternate, so `.git` is never written. Files that were already uncommitted belong to the baseline.
- **Check first.** Changed paths that no step named, sensitive paths (agent instructions, CI, hooks, packaging, editor and build config), a commit or checkout during the run (HEAD moved), and files changed outside the reviewed diff (git-ignored, or in a nested repo) are listed under "Check first". The snapshot runs with in-tree attributes, split index and fsmonitor off, so repo config cannot run a filter.
- **Report and state.** The report is a lens table plus decisions, refinements, open items and tests. It is written to `<runDir>/refine.txt` only, never to the work dir, and is stamped UNGATED. Stage results are kept in `refine.json`, and each stage keys its journal lane from its own seed. A resume after a stop or the 29-minute cap therefore re-runs nothing that finished.

## Consequences
- One run uses at most 52 agents. Workers never see the request, per ADR 0022; the planner, critics and reviser do. The decide step sees only the questions and the user's reply.
- ADR 0006 rejected skills because a skill leaks into every session's catalog and sub-agents. Here implicit invocation is off (a live check confirms the skill is not in the catalog, report 24), and the skill's first line tells a sub-agent to ignore it.
- Limits: at most 5 questions per stop (the rest take their defaults), and a finding is closed only by its own lens's verdict, so a critic that errors leaves its findings open for the next round.
- Changing the skill changes the plugin hash. `./codex-ultra install` re-adds the plugin and re-trusts the hooks.
- The gate of ADR 0009 is still not built, so the counts are the critics' own word.
- A run outside a git repo fails at once.
- When the task itself says to ask the user first, the model sometimes asks before starting the run (3 of 6 live turns, report 24). The user is still asked before any edit, but that question bypasses the run's stop.

Alternatives considered:
- **Make the loop the ultra default: rejected** by the user. Most tasks don't need it.
- **A skill text that has the model drive the loop in a `cxu.main` cell: rejected.** The model drifts from a long recipe. Stops, verdict rules and the answer check need code.
- **A separate `refine.js`: rejected.** It would need a second loader line and install path. This raised the `cxu.js` LOC budget instead.
- **Asking after round 3: rejected.** Round 3 only checks, and an issue still open after it is listed as open, not asked about.
