# 21 - Typed toggles reach the model (ADR 0021)

Implementation round, 2026-11-16. In the TUI (0.169.0) a blocked `ultra status` shows as a red "Blocked by hook" error, and the user read it as a fault. ADR 0021 drops the block: a toggle passes through with its banner, and the model relays it.

## Method

- **Contract.** `test/contract/test_hook.py`. No toggle returns `decision: block`. The note holds the banner. `ultra on` gets FULL on the same turn, and `ultra off` gets EXIT. A typed toggle's note does not say "resume waiting".
- **Mock live.** `test/live/m2_live.py` on 0.168.0 and 0.169.0, all cases. The mock answers a toggle turn with the banner from the note and starts no cell. `toggle.zero` became `toggle.one`: exactly one root request per toggle, and the turn completes.
- **Real model.** `test/live/m2_real.py toggle -n 3` and `report --only toggle`. Setup as in report 20, on binary 0.168.0. The model is `global.openai.gpt-6.1-sol` on Bedrock, effort high, with the mode default on. Each of 3 sessions runs `ultra status`, `ultra off`, `ultra on`, `ultra status` as `exec` and `exec resume` turns. A turn passes if it exits 0, makes one root request with no tool call and no workflow, and the reply names the mode (on or off).
- **Results.** `experiments/m2-toggle/live.json` (mock) and `experiments/m2-toggle/real.json` (real).

## Results

| Check | Result |
|---|---|
| Contract | 36/36 pass |
| Mock live | All 24 checks pass on both binaries (48/48). There were 12 toggles per binary, each with 1 root request. `status.midrun` on an orphaned run relays the run's phase and counts. |
| Real model | 12/12 turns pass. Each made 1 request, with 0 tool calls and 0 workflows. For example: "Codex-ultra is ON for this session and defaults to ON for new sessions; no workflow has run in this session." |
| Cost | 12.3k-13.9k input tokens per toggle on the real model, mostly the system prompt and FULL |

## Findings

1. **The model relays the banner as told.** All 12 replies were one sentence that restated the hook's facts, including the session default, and took no other action. FULL arrived on the same turn as `ultra on` and did not start a workflow (3/3).
2. **The sandbox helper alias depends on the caller's PATH.** Codex makes no `codex-linux-sandbox` alias for a `CODEX_HOME` under `/tmp` ("Refusing to create helper binaries under temporary dir"). With no alias already on PATH, every sandboxed command fails with `bwrap: execvp codex-linux-sandbox: No such file or directory`. The runtime loader then evaluates that line as JS: `SyntaxError: Unexpected identifier 'codex'`. Report 19's runs most likely passed because the shell that launched them already had an alias on PATH [inferred]. Both live drivers now put an alias for the binary under test on PATH (`scratch.sandbox_path`).
3. **The scratch config carried the user's own install.** After a real-home install, `strip_user_config` copied the managed block, the marketplace table and the plugin table into every scratch home. The block then appeared twice, which is invalid TOML. It now strips all three, so a scratch home installs codex-ultra itself.
4. **Same-version plugin refresh.** Running `codex plugin add` again replaces the cached copy even when `plugin.json` keeps version 0.1.0 (scratch probe). A changed hook file then needs `cxu_admin.py trust --apply`. The README now says so.
