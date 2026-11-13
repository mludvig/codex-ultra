# 0002. Enable code mode by the feature route with a config-level long yield

- Status: Accepted (2026-11-14)
- Date: 2026-11-13

## Context
There are two ways to enable code mode:
- **Catalog route:** silent, but needs a daemon or app-server restart (report 14 E-D/E-E).
- **Feature route** (`[features.code_mode] enabled = true`): picked up by the next new thread with no restart. In report 15 P3, thread A had 11 tools and thread B had 13. It logs one warning per thread.

With `default_exec_yield_time_ms = 1800000`, 13/13 cells blocked through the whole workflow (report 14 E-A). Without the explicit prohibition sentence, the model wrote its own 1 s pragma in 2/7 long audits, using up to 2.05M root input (report 16 E5).

## Decision
The installer adds a managed block:
- `[features.code_mode] enabled = true`
- `default_exec_yield_time_ms = 1800000`
- `[features.multi_agent_v2] enabled = true`, plus the keys from the scratch homes used in reports 14-16 (`mkhome.py`): `non_code_mode_only = false`, `max_concurrent_threads_per_session`, `root_agent_usage_hint_text` and `multi_agent_mode_hint_text`

FULL keeps the sentence forbidding `// @exec:` pragmas and `yield_control()` in workflow cells.

## Consequences
- Every thread logs "Code Mode is enabled in configuration, but model … does not advertise Code Mode support" (316/316, report 16). The installer explains this warning.
- A workflow cell still running at 30 min yields too, and FULL's re-wait rule covers only steers. The runtime's default `wallMs` therefore stays below the yield (ADR 0010).
- The 30-minute default applies to every pragma-less cell, even with the mode off. That impact is [inferred] from the tool description (report 16 §10.8).
- `enabled = true` makes V2 independent of the model. Without it the version comes from the model catalog (`core/src/config/mod.rs:1687-1714`, [verified-source]). The research homes omitted the key and still got V2, because `gpt-6.1-sol` is `v2` in `models-manager/models.json`. A mock model with no catalog entry got `multi_agent_v1` and no `collaboration` namespace on 0.168.0 (plan critique, n=1).
- `code_mode` and `instant_interrupt` are UnderDevelopment, so the doctor re-checks them after every update (ADR 0015).

Alternatives considered:
- **Catalog route: rejected.** It needs a restart and edits model metadata.
- **Pragma in the mode text: rejected.** It worked 7/8, and the eighth run used 18x the root tokens (report 14 E-A).
