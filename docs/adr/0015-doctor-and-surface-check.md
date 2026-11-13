# 0015. Doctor and surface check on every Codex version

- Status: Proposed
- Date: 2026-11-13

## Context
- The managed daemon auto-updated twice in two days (report 14 E-H).
- `code_mode` and `instant_interrupt` are UnderDevelopment, and `multi_agent` v1 was deprecated in 0.168.0 (report 15 P3).
- An invalid `hooks.json` silently disables every hook in it (report 14 E-I).
- Plugin updates silently untrust hooks (report 12).

## Decision
**Doctor.** `cxu_admin.py doctor` lists the installed Codex binaries read-only. For each version not yet verified, it runs `surface_check.py` against that binary in a scratch CODEX_HOME, after asserting the socket hash. The check covers:
- `exec` and `wait` under the feature route;
- the `collaboration__*` names, with the managed `[features.multi_agent_v2] enabled = true` (ADR 0002);
- hook events and payload fields;
- the SubagentStop fields and the child rollout's `CommandExecution` records (ADR 0008);
- the PermissionRequest payload and a hook deny (ADR 0016);
- feature stages;
- the trust-hash algorithms;
- a 0-token `ultra status`.

**Stale-version notice.** SessionStart adds one line when the newest installed version is unverified.

**Runtime self-check.** At `main()` start, the runtime checks that the collaboration tools exist.

## Consequences
This detects breakage but cannot prevent it. It takes about 90 s per binary [inferred from design A §9].

Codex 0.168.0 ships a native `codex doctor [--json]` for install, config and auth health. `cxu_admin.py doctor` should call it rather than duplicate it, and keep only the codex-ultra contract checks.

Alternatives considered:
- **Pinning a Codex version: rejected.** The managed daemon updates itself.
- **CI-only checks: rejected.** They miss the binary the user actually runs.
