# 0024. One idempotent `./codex-ultra install` that verifies itself live

- Status: Accepted (2026-11-23). Changes the install steps of PLAN §7: `cxu_admin.py trust` and `--apply` are gone.
- Date: 2026-11-23

## Context
- Installing took seven commands: `cxu_admin.py install` with and without `--apply`, `codex plugin marketplace add`, `codex plugin add`, `trust --apply`, `doctor`, and `codex exec 'ultra status'`. An update needed four of them in the right order, and nothing said which were due.
- Codex's own `plugin add` and `marketplace add` write `config.toml` without a backup. Codex also counts the comment that ends our block as part of the next table: it adds tables in front of a block that ends the file, and drops the end comment when it removes the table after it (found by the contract tests).

## Decision
- `./codex-ultra` is a `sh` launcher. It runs `tools/cxu_admin.py` with the first `python3`/`python3.1x` that is 3.11 or later, and otherwise through `uv run`. Shell and Python stay in separate files.
- `install`, `uninstall` and `doctor` are the only commands. Each step checks first and acts only when it is out of date, so a second `install` changes nothing. Changes apply by default; `--dry-run` shows them instead.
- `install` order: runtime, marketplace (re-pointed at this checkout if needed), `plugin add` when the cache differs from the repo, then our block, then trust rows. `uninstall` removes our block and rows before Codex removes its tables. `config.toml` is backed up once per run, before the first write, whether ours or Codex's.
- After any change, `install` runs `doctor` and one `codex exec --ephemeral 'ultra status'` with a rollout trace. It passes only if the hook's banner is in the model request. (Since ADR 0026 the check reads the run's rollout instead of a trace.)
- `uninstall` deletes only this home's registry under `/tmp/codex-ultra-$UID/`. The run dirs are shared by every home.

## Consequences
- The live check costs one model request per changed install; `--no-verify` skips it, as the tests do.
- An untested codex version only gets a warning. Since 2026-12-01 a version counts as tested up to the newest tested one, so older versions pass too.
- A changed managed block still makes `install` refuse; it has not changed since M0.
- After a full uninstall, `config.toml` parses the same as before. A trailing blank line can be lost when Codex's tables were appended right after it.

Alternatives considered:
- **One file that is both shell and Python: rejected** at the user's request.
- **A uv-only `#!/usr/bin/env -S uv run --script`: rejected.** It would fail without uv.
- **Keep `cxu_admin.py` as a separate tool, with `./codex-ultra` calling it step by step: rejected.** It would keep two user-facing interfaces for the same steps.
- **Check with `doctor` only: rejected.** It reads files and cannot see whether Codex actually loads and runs the hooks. The live banner can.
