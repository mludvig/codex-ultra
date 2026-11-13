# 0014. Opt-in by default until a pre-registered eval shows a gain

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
No experiment has shown that workflow answers beat solo answers: recall was at ceiling, 10/10 (report 12). Each over-trigger costs 2.2-9.5x the tokens (report 16).

## Decision
New sessions start with the mode off. `ultra default on` is the user's choice.

A pre-registered eval decides two things:
- whether to recommend default-on;
- whether each gate stays.

It compares three arms: solo, mode UNGATED, and mode gated. It uses ground-truth tasks on which solo recall is below 70%. Default-on is recommended only if:
- recall gains at least 10 pp;
- the 95% paired-bootstrap CI excludes 0;
- precision is no more than 5 pp worse.

## Consequences
The eval does not gate building features: the implementation loop (M8) is built after M4 regardless (user decision, 2026-11-14).
Users opt in explicitly. If the hypothesis fails, the mode stays opt-in, and gates that do not pay for themselves are removed.

Alternatives considered:
- **Default-on now: rejected.** It is unproven and costly.
- **No eval: rejected.** It would break the evidence-over-inference principle.
