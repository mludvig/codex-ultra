# tasktrack

Small task tracker: SQLite storage, a JSON HTTP API (stdlib `http.server`) and a CLI.

    python -m tasktrack.cli add "write report" --due 2026-11-20
    python -m tasktrack.cli list --page 1
    python -m tasktrack.server  # serves on :8088

Run tests with `python -m pytest -q`.
