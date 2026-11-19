# 0011. Run state under /tmp, namespaced by CODEX_HOME

- Status: Accepted (2026-11-14). Layout partly superseded by ADR 0023 (2026-11-19): runs per project, registry in `.<homeKey>/`.
- Date: 2026-11-13

## Context
Children and the root cell run under `workspace-write`. From a sandboxed nested shell, writing under `/tmp` succeeded but `touch $HOME/...` failed with "Read-only file system" (design A X5, n=1). On 0.168.0, a child also created and wrote a 0700 dir under `/tmp` (plan critique, n=3). Result files therefore cannot live in `~/.local/state` without an escalation, and so an approval, for every write. When state was kept in the repo, the model moved the dir in 58% of runs (report 10).

## Decision
State lives in `/tmp/codex-ultra-$UID/<sha256(realpath CODEX_HOME)[:12]>/`, with mode 0700:
- `runs/<repoKey>/<runId>/`
- `threads/<thread>.json`
- `names/<task_name>`

Mode toggles live in PLUGIN_DATA, which only the hook writes.

## Consequences
- A reboot or a tmp cleaner loses resumable runs. This is accepted, because runs last minutes to an hour.
- Scratch test homes can never clobber real runs.

Alternatives considered:
- **`~/.local/state`: rejected.** Sandboxed children cannot write there.
- **In-repo `.cxu/`: rejected.** It pollutes the repo, and the model moved it.
- **PLUGIN_DATA for runs: rejected.** It is under the home dir, so it is likewise not writable by children [inferred].
