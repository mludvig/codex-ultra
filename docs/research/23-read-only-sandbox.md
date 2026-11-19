# 23 - Read-only sandbox: why 6.1 "worked" and 6.2 stopped (ADR 0023)

Forensics and fix, 2026-11-19. The user gave the same build prompt, with ultra on, to gpt-6.1-sol (session 01a1f1c0, `~/src/imap-sync`) and to gpt-6.2-sol (session 01a1f1e1, `~/src/test-sol62/imap-sync`). 6.1 ran a workflow and 6.2 stopped at once. Sources: both rollouts, their guardian and worker rollouts, and the Codex 0.170.0 source.

## Root cause

- Neither folder has a `[projects]` entry in `~/.codex/config.toml`. Codex runs such a folder in its `:read-only` profile; `trusted` and `untrusted` both give `:workspace` [core/src/config/permissions.rs:72-83]. Both sessions ran `:read-only`, on-request, auto_review (rollout line 10 of each).
- So no path is writable, `/tmp/codex-ultra-$UID` included. Both runtimes failed at the run dir's `mkdir`. ENV_CMD passed first, because `chmod` and `mkdir -p` of an existing dir fail silently.
- `untrusted` is no fix: its approval policy is UnlessTrusted, which asks the user before every command and skips auto_review [ext/guardian-reviewer/src/routing.rs:59-67].

## What each model did

| | gpt-6.1-sol | gpt-6.2-sol |
|---|---|---|
| Workaround | Patched `tools.exec_command` from the `cxu.main` args (`runtimeIO`): every runtime command escalated, `/tmp/codex-ultra-` rewritten to `/tmp/imap-sync/codex-ultra-` | None. Read cxu.js, said it "has no state-directory override", suggested `ultra off` |
| Guardian reviews | 194, all allowed (100 at the root, 98 of them runtime calls; 94 in workers) | 0 for ultra |
| Tokens | about 29.35M, guardians about 40% | about 621k |
| Run | 8/8 agents ok, about 26 min | none |

The 6.1 patch also broke things:
- The returned `reportPath` did not exist.
- The hook saw no `threads/` or `names/` record, so workers got no CHILD text and `ultra status` and `resume` were blind.
- The user's AGENTS.md temp rule ("/tmp/<project-name>/") went into the product: the Makefile's `CACHE_ROOT := /tmp/imap-sync/make`, and the tests.

6.2's `./tmp` attempt needed an escalated write too: under `:read-only` the repo is not writable either.

## Where the /tmp clutter came from

- Agents following the AGENTS.md temp rule: `/tmp/imap-sync` (136M), `/tmp/mail-ai` and others. The `/tmp/D0`-`D4` dirs came from report 22's build sessions, whose work dirs were named `D0`-`D4` [inferred].
- Codex's bwrap mount points: `/tmp/.git`, `.codex`, `.agents`, `.aws` and `codex-bwrap-synthetic-mount-targets-$UID`.
- codex-ultra never deleted anything: 273 `names/` files in the real home's state dir.
- Unit tests leaked `/tmp/cxu-scratch-unit/` when an assertion failed before `cleanup()`.

## Fix (ADR 0023)

- Runs go in `/tmp/codex-ultra-$UID/<project>_<sha8>/<runId>/`, the hook registry in `/tmp/codex-ultra-$UID/.<homeKey>/`.
- A real test write decides whether the state is writable. If it is not, `main()` and `cancel()` return `failed` with the trust hint, and FULL says to relay it and never patch `tools` or the runtime.
- `ultra on` warns when the latest `turn_context` grants no write path.
- At run start, finished runs and `names/` records older than 7 days are deleted.
- Unit and contract scratch moved under `/tmp/codex-ultra/` and is removed even when a test fails.

## Findings

1. **App-server threads carry no profile id.** A thread started with `sandbox: 'read-only'` records `permission_profile` and `sandbox_policy`, but no `active_permission_profile`; the TUI's sessions name `:read-only`. Across 827 `turn_context` records in the user's session files of 2026-11-18 and 19 (counted at the end of the work), "restricted file system with no `write` entry" matched `sandbox_policy: read-only` exactly. So the hook tests the entries, not the id.
2. **`turn_context` is on disk before UserPromptSubmit runs**, even on a thread's first turn: the mock `readonly.warn` check passes on 0.170.0 and 0.169.1.
3. **622 of those 827 records are read-only.** The files include guardian and worker rollouts, so this is not a count of user turns [counted; not split by session kind].

## Verification

- Unit 34/34, with new tests for the read-only hint and for pruning.
- Contract 37/37 (the hook tests also on Python 3.10, the hooks' `python3`).
- Mock live 52/52: 26 checks each on 0.170.0 and 0.169.1, including the new `readonly` case. In `experiments/m2-readonly/live.json`.

## Limits

- No real-model session ran the fix. Whether 6.1 relays the hint instead of patching is untested.
- The TUI's trust prompt and `/permissions` switch were not driven; the hint's advice comes from the source.
