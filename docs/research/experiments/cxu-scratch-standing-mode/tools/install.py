#!/usr/bin/env python3
"""Install the codex-ultra prototype into a SCRATCH CODEX_HOME (never ~/.codex).

usage: install.py <home> [--ultra toml|json|none] [--fake-am] [--no-trust] [--state DIR] [--log FILE]
  --ultra toml : codex-ultra hooks as [hooks] tables in <home>/config.toml (agentmemory-style
                 hooks.json stays untouched -> "loading hooks from both" warning expected)
  --ultra json : codex-ultra hooks appended to <home>/hooks.json after the fake agentmemory groups
  --fake-am    : write <home>/hooks.json with a fake agentmemory hook (SessionStart, UPS,
                 PreToolUse matcher, Stop) that logs and adds its own context
  --no-trust   : do not write [hooks.state] (to provoke the TUI review dialog / untrusted skip)
Trust is written as [hooks.state."<key>"] trusted_hash computed by hookhash.py.
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hookhash

P = "/tmp/cxu-scratch-standing-mode"
ap = argparse.ArgumentParser()
ap.add_argument("home")
ap.add_argument("--ultra", default="toml", choices=["toml", "json", "none"])
ap.add_argument("--fake-am", action="store_true")
ap.add_argument("--no-trust", action="store_true")
ap.add_argument("--state", default=None)
ap.add_argument("--log", default=None)
ap.add_argument("--env", action="append", default=[], help="extra KEY=VAL prefixed to the ultra hook command")
ap.add_argument("--ctx-limit", type=int, default=None, help="additionalContextLimit on SessionStart/UPS handlers")
ap.add_argument("--skill", action="store_true", help="also copy the ultra skill to <home>/skills/ultra")
a = ap.parse_args()
home = os.path.abspath(a.home)
assert home.startswith("/tmp/cxu-scratch-standing-mode/"), home
state = a.state or f"{home}/ultra-state"
logf = a.log or f"{home}/hooklog.jsonl"
amlog = f"{home}/amlog.jsonl"

ucmd = " ".join(a.env + [f"CODEX_ULTRA_STATE={state} CODEX_ULTRA_LOG={logf} python3 -I {P}/proto/ultra_hook.py"])
ultra_events = {
    "SessionStart": [{"matcher": "startup|resume|clear|compact|fork",
                      "hooks": [{"type": "command", "command": ucmd, "timeout": 10}]}],
    "UserPromptSubmit": [{"hooks": [{"type": "command", "command": ucmd, "timeout": 10}]}],
    "SubagentStart": [{"hooks": [{"type": "command", "command": ucmd, "timeout": 10}]}],
}
if a.ctx_limit is not None:
    for ev in ("SessionStart", "UserPromptSubmit"):
        ultra_events[ev][0]["hooks"][0]["additionalContextLimit"] = a.ctx_limit
amcmd = f"FAKE_AM_LOG={amlog} python3 -I {P}/proto/fake_agentmemory.py"
am_events = {
    "SessionStart": [{"hooks": [{"type": "command", "command": amcmd, "timeout": 10}]}],
    "UserPromptSubmit": [{"hooks": [{"type": "command", "command": amcmd, "timeout": 10}]}],
    "PreToolUse": [{"matcher": "Edit|Write|Read|Glob|Grep",
                    "hooks": [{"type": "command", "command": amcmd, "timeout": 10}]}],
    "Stop": [{"hooks": [{"type": "command", "command": amcmd, "timeout": 10}]}],
}

json_events = {}
if a.fake_am:
    json_events = json.loads(json.dumps(am_events))
if a.ultra == "json":
    for ev, groups in ultra_events.items():
        json_events.setdefault(ev, []).extend(groups)
if json_events:
    json.dump({"hooks": json_events}, open(f"{home}/hooks.json", "w"), indent=2)

def toml_str(s):
    return json.dumps(s)  # TOML basic strings accept JSON escapes for our content

cfg = open(f"{home}/config.toml").read()
add = []
if a.ultra == "toml":
    for ev, groups in ultra_events.items():
        for g in groups:
            add.append(f"\n[[hooks.{ev}]]")
            if "matcher" in g:
                add.append(f"matcher = {toml_str(g['matcher'])}")
            for h in g["hooks"]:
                add.append(f"[[hooks.{ev}.hooks]]")
                add.append(f'type = "command"\ncommand = {toml_str(h["command"])}\ntimeout = {h["timeout"]}')
                if "additionalContextLimit" in h:
                    add.append(f'additionalContextLimit = {h["additionalContextLimit"]}')
rows = []
if not a.no_trust:
    if json_events:
        rows += hookhash.compute(json_events, f"{home}/hooks.json")
    if a.ultra == "toml":
        rows += hookhash.compute(ultra_events, f"{home}/config.toml")
    for k, h in rows:
        add.append(f'\n[hooks.state."{k}"]\ntrusted_hash = "{h}"')
open(f"{home}/config.toml", "w").write(cfg + "\n".join(add) + "\n")
if a.skill:
    os.makedirs(f"{home}/skills/ultra", exist_ok=True)
    open(f"{home}/skills/ultra/SKILL.md", "w").write(open(f"{P}/proto/skills/ultra/SKILL.md").read())
os.makedirs(state, exist_ok=True)
print(f"installed: ultra={a.ultra} fake_am={a.fake_am} trust_rows={len(rows)} state={state} log={logf}")
for k, h in rows:
    print("  trust", k, h[:20])
