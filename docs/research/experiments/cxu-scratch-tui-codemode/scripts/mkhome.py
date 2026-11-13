#!/usr/bin/env python3
"""Build a scratch CODEX_HOME for the tui-codemode investigation.

usage: mkhome.py NAME [--route feature|catalog|none] [--threads N]
                 [--catalog-mod sol-v1] [--extra 'toml text'] [--approval POLICY]
All settings go into config.toml (not -c) so a TUI can stay daemon-attached.
"""
import argparse, json, os, shutil, sys

S = "/tmp/cxu-scratch-tui-codemode"
ap = argparse.ArgumentParser()
ap.add_argument("name")
ap.add_argument("--route", default="feature", choices=["feature", "catalog", "none"])
ap.add_argument("--threads", type=int, default=0)
ap.add_argument("--catalog-mod", default="")
ap.add_argument("--extra", default="")
ap.add_argument("--extra-mav2", default="")
ap.add_argument("--no-hints", action="store_true")
ap.add_argument("--approval", default="")
ap.add_argument("--sandbox", default="")
a = ap.parse_args()

home = f"{S}/homes/{a.name}"
if os.path.isdir(home):
    shutil.rmtree(home)
os.makedirs(home)
base = open(f"{S}/home/config.toml.base").read()
# strip the trailing [features] table from base; we rebuild it
base = base.replace("[features]\nmemories = false\n", "")
top = []
if a.approval:
    top.append(f'approval_policy = "{a.approval}"')
if a.sandbox:
    top.append(f'sandbox_mode = "{a.sandbox}"')
if a.route == "catalog" or a.catalog_mod:
    cat = json.load(open(f"{S}/catalog_orig_0.167.1.json"))
    for m in cat["models"]:
        if m["slug"] == "global.openai.gpt-6.1-sol":
            if a.route == "catalog":
                m["tool_mode"] = "code_mode"
            if a.catalog_mod == "sol-v1":
                m["multi_agent_version"] = "v1"
            if a.catalog_mod == "sol-nomav":
                m["multi_agent_version"] = None
    cpath = f"{home}/catalog.json"
    json.dump(cat, open(cpath, "w"))
    top.append(f'model_catalog_json = "{cpath}"')
lines = "\n".join(top) + "\n" + base
lines += f'\n[projects."{S}/ws"]\ntrust_level = "trusted"\n'
lines += "\n[features]\nmemories = false\n"
if a.route == "feature":
    lines += "code_mode = true\n"
lines += a.extra + "\n"
mav2 = ["non_code_mode_only = false"] if a.route != "none" else []
if not a.no_hints and a.route != "none":
    mav2.append('root_agent_usage_hint_text = "You are /root. In this session the collaboration tools ARE available inside exec cells as tools.collaboration__spawn_agent, tools.collaboration__list_agents, tools.collaboration__followup_task, tools.collaboration__interrupt_agent and tools.collaboration__send_message. Child final answers arrive as FINAL_ANSWER messages."')
    mav2.append('multi_agent_mode_hint_text = "Spawn sub-agents only when the user explicitly asks for it, normally from inside an exec cell."')
if a.threads:
    mav2.append(f"max_concurrent_threads_per_session = {a.threads}")
if a.extra_mav2:
    mav2.append(a.extra_mav2)
if mav2:
    lines += "\n[features.multi_agent_v2]\n" + "\n".join(mav2) + "\n"
open(f"{home}/config.toml", "w").write(lines)
print(home)
