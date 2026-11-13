# 0017. Contract probe on a mock model with the provider's catalog

- Status: Accepted (2026-11-14)
- Date: 2026-11-14

## Context
- The surface check (ADR 0015) must run on every new Codex version, cheaply and without credentials. Bedrock SSO expires.
- A loopback mock model sees the tool surface, hook channels and rollouts exactly as a real one would. It cannot measure behaviour.
- With a custom mock provider, Codex loads the OpenAI catalog. The user's slug `global.openai.gpt-6.1-sol` is not in it. Children then got no collaboration tools at all, so lever B could not even be exercised (report 17).

## Decision
- `surface_check.py` plays the model with `tools/mock_responses.py`. It scripts every root and child tool call.
- Every mock home loads the user provider's catalog through `model_catalog_json`. `scratch.dump_catalog()` writes it with `codex debug models` in a stripped scratch home.
- Behaviour claims stay with the live tests in PLAN §8.

## Consequences
- A run costs about 5 s and 0 tokens per binary, so `doctor` can run it on every version.
- The probe tests mechanics only. A behaviour change that keeps the contract goes unnoticed.

Alternatives considered:
- **Live model: rejected.** It needs credentials, costs tokens, and is nondeterministic for a contract check.
- **Mock with the bare slug `gpt-6.1-sol`: rejected.** That entry is `code_mode_only`, and its tools arrive as an `additional_tools` input item. That is not the surface the user's Bedrock model gets.
