# 0020. The managed block goes before the first table; uninstall removes exact content

- Status: Accepted (2026-11-14)
- Date: 2026-11-14

## Context
- Codex rewrites `config.toml` with toml_edit: on `codex plugin add`, on the TUI's hook trust (`config/batchWrite` of `hooks.state`), on project trust and on feature toggles.
- When the block is appended at EOF and the config has no `[features]` table of its own, Codex writes its `[marketplaces]`, `[plugins]` and `[hooks.state]` tables between our `# >>>` and `# <<<` markers. This happened on 0.167.1, 0.167.2 and 0.168.0. With the block before the first table, nothing landed inside it: 6/6 runs, with and without `[features]` (report 19, `probe_toml_layout.py`).

## Decision
- `cxu_admin.py install` inserts the block before the first table header, above any comment lines directly on top of that header.
- Trust rows are plain `[hooks.state."codex-ultra@codex-ultra-local:…"]` tables, the format Codex itself writes. They are found by key, not by markers.
- `uninstall` removes three things:
  - the verbatim block;
  - those rows;
  - a `[hooks.state]` header that is left empty.
- `uninstall` writes only if the parsed result equals the old config minus exactly our keys.

## Consequences
- An install followed by an uninstall gives back the original bytes. Codex's own writes made between the two survive.
- A block edited by hand is not removed: `uninstall` refuses and says so.

Alternatives considered:
- **Append at EOF: rejected** on the evidence above.
- **Remove everything between the markers: rejected.** It would delete Codex's tables, or the user's.
- **A TOML editing library: rejected.** The stdlib has no TOML writer, and tomlkit is third-party code.
