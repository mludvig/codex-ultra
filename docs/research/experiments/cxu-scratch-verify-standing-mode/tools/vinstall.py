#!/usr/bin/env python3
"""Install verifier hooks into a scratch home with computed trust (no bypass).
usage: vinstall.py <home> [--ultra toml|json|none] [--probe] [--no-trust] [--ctx-limit N] [--env K=V ...] [--sparse N]
--probe puts the probe hook into <home>/hooks.json (agentmemory layout: SessionStart, UPS, Stop, PreToolUse matcher).
--ultra toml puts the ultra hooks into config.toml [hooks]; json puts them into hooks.json too."""
import argparse, json, os, subprocess, sys
V = "/tmp/cxu-scratch-verify-standing-mode"
ap = argparse.ArgumentParser(); ap.add_argument("home"); ap.add_argument("--ultra", default="toml")
ap.add_argument("--probe", action="store_true"); ap.add_argument("--no-trust", action="store_true")
ap.add_argument("--ctx-limit", type=int); ap.add_argument("--env", action="append", default=[])
a = ap.parse_args()
assert a.home.startswith(V + "/homes/")
home = a.home
state = os.path.join(home, "ultra-state"); os.makedirs(state, exist_ok=True)
envs = " ".join([f"CODEX_ULTRA_STATE={state}", f"CODEX_ULTRA_LOG={home}/ultra.log"] + a.env)
ucmd = f"env {envs} python3 -I {V}/hooks/ultra/ultra_hook.py"
def h(cmd):
    d = {"type": "command", "command": cmd, "timeout": 15}
    if a.ctx_limit is not None and "ultra_hook" in cmd: d["additionalContextLimit"] = a.ctx_limit
    return d
ultra = {"SessionStart": [{"matcher": "startup|resume|clear|compact|fork", "hooks": [h(ucmd)]}],
         "UserPromptSubmit": [{"hooks": [h(ucmd)]}],
         "SubagentStart": [{"hooks": [h(ucmd)]}]}
pcmd = f"python3 -I {V}/hooks/probe.py {home}/probe.log"
probe = {"SessionStart": [{"hooks": [{"type": "command", "command": pcmd}]}],
         "UserPromptSubmit": [{"hooks": [{"type": "command", "command": pcmd}]}],
         "Stop": [{"hooks": [{"type": "command", "command": pcmd}]}],
         "PreToolUse": [{"matcher": "Edit|Write|Read|Glob|Grep", "hooks": [{"type": "command", "command": pcmd}]}]}
cfgp = os.path.join(home, "config.toml"); jsonp = os.path.join(home, "hooks.json")
jhooks = {}
if a.probe: jhooks.update(probe)
if a.ultra == "json":
    for k, v in ultra.items(): jhooks.setdefault(k, []).extend(v)
if jhooks:
    json.dump({"hooks": jhooks}, open(jsonp, "w"), indent=1)
toml = ""
def tq(s): return json.dumps(s)
if a.ultra == "toml":
    for ev, groups in ultra.items():
        for g in groups:
            toml += f"\n[[hooks.{ev}]]\n" + (f"matcher = {tq(g['matcher'])}\n" if "matcher" in g else "")
            for hh in g["hooks"]:
                toml += f"[[hooks.{ev}.hooks]]\n" + "".join(f"{k} = {tq(v)}\n" for k, v in hh.items())
rows = []
if not a.no_trust:
    if jhooks:
        rows += subprocess.run([sys.executable, "-I", f"{V}/tools/vtrust.py", "decl", jsonp, jsonp], capture_output=True, text=True, check=True).stdout.split("\n")
    if a.ultra == "toml":
        tmp = os.path.join(home, ".ultra-hooks.toml"); open(tmp, "w").write(toml)
        rows += subprocess.run([sys.executable, "-I", f"{V}/tools/vtrust.py", "decl", tmp, cfgp], capture_output=True, text=True, check=True).stdout.split("\n")
state_toml = "".join(f'\n[hooks.state."{r.split(chr(9))[0]}"]\ntrusted_hash = "{r.split(chr(9))[1]}"\n' for r in rows if r.strip())
with open(cfgp, "a") as f:
    f.write(toml + state_toml)
import tomllib; tomllib.load(open(cfgp, "rb"))
print("installed", home, "ultra", a.ultra, "probe", a.probe, "trusted_rows", len([r for r in rows if r.strip()]))
