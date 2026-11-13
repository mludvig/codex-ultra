#!/usr/bin/env python3
"""Build a scratch CODEX_HOME from ~/.codex/config.toml (read-only).
Drops every [mcp_servers*] and [hooks*] table, forces features.memories=false (unless --memories),
trusts the given repos. Verifies the result with tomllib.
usage: vhome.py <home> [--memories] [repo ...]"""
import os, re, sys, tomllib

args = sys.argv[1:]
home = args.pop(0)
memories = "--memories" in args
repos = [a for a in args if a != "--memories"]
src = open(os.path.expanduser("~/.codex/config.toml")).read().splitlines(keepends=True)
out, drop = [], False
for ln in src:
    m = re.match(r"^\s*\[{1,2}\s*([^\]]+?)\s*\]{1,2}\s*(#.*)?$", ln)
    if m:
        head = m.group(1).strip('"')
        drop = head.split(".")[0] in ("mcp_servers", "hooks")
    if drop:
        continue
    if re.match(r"^\s*memories\s*=", ln):
        ln = f"memories = {'true' if memories else 'false'}\n"
    out.append(ln)
txt = "".join(out)
for r in repos:
    txt += f'\n[projects."{r}"]\ntrust_level = "trusted"\n'
cfg = tomllib.loads(txt)
assert "mcp_servers" not in cfg and "hooks" not in cfg, "strip failed"
assert cfg["features"]["memories"] is memories
os.makedirs(home, exist_ok=True)
open(os.path.join(home, "config.toml"), "w").write(txt)
print("home", home, "memories", memories, "repos", repos)
