# 0023. Runs per project under /tmp/codex-ultra-$UID; fail fast in a read-only sandbox; prune after 7 days

- Status: Accepted (2026-11-19). Partly supersedes ADR 0011: the uid dir, its checks and the CODEX_HOME key stay; the layout under it changes.
- Date: 2026-11-19

## Context
- Codex runs a folder with no `[projects]` trust entry in its `:read-only` sandbox. There the runtime cannot write its state dir. With gpt-6.2-sol the first workflow failed with an opaque `mkdir` error. With gpt-6.1-sol the model patched `tools.exec_command` in its cell to escalate every runtime command and to move the state dir. That cost 194 Guardian reviews (about 40% of the session's tokens), and it hid the run from the hook (report 23).
- `chmod` and `mkdir -p` of existing dirs fail silently there, so `getEnv()` passed and the failure came later.
- All runs of all projects shared one dir per CODEX_HOME, nothing was ever deleted, and the user asked for state per project.

## Decision
- Runs live in `/tmp/codex-ultra-$UID/<repoKey>/<runId>/`, where repoKey is `<project name>_<sha8 of its path>` as before. The hook registry lives in `/tmp/codex-ultra-$UID/.<sha256(realpath CODEX_HOME)[:12]>/{threads,names}/`. The uid dir keeps its owner, no-symlink and 0700 checks.
- `getEnv()` makes a real test write in the registry and the project dir. If it fails, `main()` and `cancel()` return `failed` with a hint: mark the folder `trusted` (not `untrusted`) or choose a writable mode with /permissions. FULL tells the root to relay that and never to patch `tools`, the runtime or its paths. `ultra on` adds a warning when the session's latest `turn_context` grants no write path.
- At run start, the runtime deletes this project's runs whose `result.json` is older than 7 days and finished, and this home's `names/` records older than 7 days. Unfinished runs and runs with no `result.json` stay.

## Consequences
- Unfinished runs in the old layout cannot be resumed after the update. The old `<homeKey>/` dirs can be deleted by hand.
- Two Codex homes on one project now share that project's run dir. Run IDs are random, so their runs do not collide.
- A project that never runs again keeps its old runs until a reboot or a tmp cleaner.
- Users in a read-only session get an instruction instead of a workaround. Nothing in the runtime gets around the sandbox.

Alternatives considered:
- **`/tmp/<project>/` (the user's AGENTS.md temp rule): rejected.** The agents' own cleanup of that dir would delete runs, and two repos with the same name would collide. It also does not help under `:read-only`.
- **`./tmp` in the repo: rejected.** ADR 0011 already rejected in-repo state, because the model moved it. It needs a `.gitignore` entry and a git toplevel, and it is read-only too under `:read-only`.
- **Escalate every runtime write (`sandbox_permissions: 'require_escalated'`): rejected.** Every command gets a fresh Guardian review: 194 in the 6.1 session. With a human reviewer, that is a prompt on every write.
- **A PermissionRequest hook that allows state-dir writes: rejected.** It sees only the command string, so it would approve arbitrary unsandboxed bash by string match.
- **An unsandboxed MCP server that writes the state: rejected.** It gets around the sandbox the user chose.
- **A user permission profile that adds the state dir as writable: not shipped.** A plugin cannot set it. It needs `default_permissions`, which applies to every session, and `:workspace` then ignores `[sandbox_workspace_write]` network settings. Users can still set one up themselves.
