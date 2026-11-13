#!/usr/bin/env python3
"""Verifier's own scratch CODEX_HOME builder.

usage: mk.py NAME [--route catalog|feature|none] [--cap N] [--nullmav SLUG,...|all]
              [--top 'k = v'] [--feat 'k = v'] [--mav2 'k = v'] [--roles]
All settings live in config.toml (no -c), so the same home can drive exec, TUI, app-server.
"""
import argparse, json, os, shutil

V = "/tmp/cxu-scratch-verify-tui-codemode"
ap = argparse.ArgumentParser()
ap.add_argument("name")
ap.add_argument("--route", default="catalog", choices=["catalog", "feature", "none"])
ap.add_argument("--cap", type=int, default=0)
ap.add_argument("--nullmav", default="")
ap.add_argument("--top", action="append", default=[])
ap.add_argument("--feat", action="append", default=[])
ap.add_argument("--mav2", action="append", default=[])
ap.add_argument("--nohint", action="store_true")
ap.add_argument("--raw", action="append", default=[])
a = ap.parse_args()

home = f"{V}/homes/{a.name}"
shutil.rmtree(home, ignore_errors=True)
os.makedirs(home)
top = list(a.top)
need_cat = a.route == "catalog" or a.nullmav
if need_cat:
    cat = json.load(open(f"{V}/catalog_v1.json"))
    nulls = set(a.nullmav.split(",")) if a.nullmav and a.nullmav != "all" else set()
    for m in cat["models"]:
        if a.route == "catalog" and m["slug"] == "global.openai.gpt-6.1-sol":
            m["tool_mode"] = "code_mode"
        if a.nullmav == "all" or m["slug"] in nulls:
            m["multi_agent_version"] = None
    json.dump(cat, open(f"{home}/catalog.json", "w"))
    top.append(f'model_catalog_json = "{home}/catalog.json"')
cfg = "\n".join(top) + "\n" + open(f"{V}/base.toml").read()
for ws in ("ws", "ws-base"):
    cfg += f'\n[projects."{V}/{ws}"]\ntrust_level = "trusted"\n'
feat = ["memories = false"] + (["code_mode = true"] if a.route == "feature" else []) + a.feat
cfg += "\n[features]\n" + "\n".join(feat) + "\n"
mav2 = list(a.mav2)
if a.route != "none":
    mav2.insert(0, "non_code_mode_only = false")
    if not a.nohint:
        mav2.append('root_agent_usage_hint_text = "You are the root agent /root. Collaboration tools are callable from JavaScript inside exec cells as tools.collaboration__spawn_agent, tools.collaboration__list_agents, tools.collaboration__send_message, tools.collaboration__followup_task, tools.collaboration__interrupt_agent and tools.collaboration__wait_agent."')
        mav2.append('multi_agent_mode_hint_text = "Use sub-agents when the user asks for them; spawn them from exec cells."')
if a.cap:
    mav2.append(f"max_concurrent_threads_per_session = {a.cap}")
if mav2:
    cfg += "\n[features.multi_agent_v2]\n" + "\n".join(mav2) + "\n"
for r in a.raw:
    cfg += "\n" + r + "\n"
open(f"{home}/config.toml", "w").write(cfg)
print(home)
