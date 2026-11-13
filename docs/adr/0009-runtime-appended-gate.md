# 0009. A runtime-appended gate around model-authored workflows

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
In the tested mode text, the root writes `fn` freely; report 16 had 11/11 post-compaction turns start a workflow. A skeleton the model must choose to call (design A's `ultra.run`) would make discipline optional. Principles 2-5 require four things: scout first, independent verification, a completeness critic, and re-planning.

## Decision
`cxu.main({name, goal, args, fn})` always runs these stages:
1. **Scout.** A runtime-owned scout runs first. Its verified facts and `work_items` are passed to `fn`, and refuted scout facts are dropped before `fn` runs.
2. **`fn`.**
3. **Gate.** One fresh verifier runs per agent that produced claims:
   - it gets the claim statements only; the author's command, output and quote are withheld;
   - it is spawned with `fork_turns: "none"`, gets a private scratch dir, and is told to refute first;
   - a verdict counts only when the verifier's own audited evidence backs it, otherwise it is `inconclusive`.
4. **Critic.** A critic reviews the goal, `work_items` and the ledger. Its gaps become gap-worker agents for the next round, for at most 3 rounds. A critic `replan` stops the run with `replan-needed`.

Only `discipline: 'off'` skips all of this, and it stamps both the result and the report UNGATED.

## Consequences
- Every workflow pays for the scout, the verifiers and the critic. That is acceptable under the objective.
- That this pays off is a hypothesis, tested by the eval ablation (ADR 0014).

Alternatives considered:
- **A's opt-in skeleton: rejected.** It can be bypassed.
- **C's hook-enforced obligations with the model as scheduler: rejected.** It depends on prose and has only n=1 evidence.
- **B's extractor agent: rejected.** It is an unaudited LLM rewriting results.
