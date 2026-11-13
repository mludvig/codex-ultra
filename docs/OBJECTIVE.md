# Objective

Build a custom **Codex** mode ("codex-ultra") that reproduces what Claude Code's
**dynamic workflows** + **ultracode** mode give: a standing, self-correcting
orchestration loop — research → plan → adversarial critique → verification →
implementation → review — run by many sub-agents under deterministic control
flow, instead of a single model-driven agent loop.

Codex has no native equivalent, so it must be assembled from what Codex does
expose (skills, plugins, MCP servers, hooks, sub-agents/multi-agent, `codex exec`,
app-server, goals, etc.).

## Constraints / priorities

- Quality and correctness over cost — **token optimisation is not a priority**.
- Must self-correct: critique, verify, and loop until a stop condition is met.
- Should feel like a *mode* (standing opt-in), not a one-off script.
- **Build our own; prior art is learn-only.** Existing projects (ultracodex,
  plugin-ultracode, claude-dynamic-workflows-codex, oh-my-codex, …) are 5+ months
  old and target older Codex. Mine them for lessons and pitfalls, but design
  fresh around current Codex capabilities (code-mode collab spawning, V2
  sub-agents, Stop/SubagentStop gating, live TUI injection, goals, …) wherever
  that supersedes their approaches. (Decided by user, 2026-11-13.)

## Core reasoning discipline (the mode must embody this)

codex-ultra is not just "fan out more agents" — its prompts and agent roles must
encode the same evidence-first reasoning used to research it:

1. **No guessing.** Every load-bearing claim is proven, not inferred. Reading
   code/docs says *what to test*; a live experiment (exact command + output) is
   the proof. Fall back to source-only evidence only when an experiment is
   infeasible, and say why. Claims carry their evidence grade
   (`verified-experiment` / `verified-source` / `inferred`).
2. **Scout before orchestrating.** Inspect the environment inline first to find
   the real work-list and preconditions, then fan out.
3. **Adversarial verification is independent.** Verifiers assume the work is
   plausible-but-wrong, ignore the author's citations, and re-run or design
   their own experiments; live results outrank source reading. They fix in
   place and log every checked claim → confirmed / corrected / unverifiable.
4. **Completeness critic.** A final pass hunts contradictions, unanswered
   load-bearing questions, and unresearched areas — its output is the next
   round of work.
5. **Re-plan when preconditions change.** If something that blocked
   verification becomes available (credentials, access, a tool), restart the
   affected work rather than patching guesses.
6. **Safe, isolated experiments.** Scratch dirs and scratch config homes; never
   mutate the user's real config; small, time-boxed runs.
7. **Stay in the loop between phases.** Chain focused workflows
   (understand → design → critique → implement → verify), reading each result
   before choosing the next, and confirm the plan with the user before
   implementation.

## Status

- 2026-11-13: research phase — mapping Claude Code's implementation and Codex's
  extension points. See `docs/research/`.
- 2026-11-13: design phase — plan proposed in `docs/PLAN.md` (ADRs in
  `docs/adr/`), awaiting user confirmation before implementation.
