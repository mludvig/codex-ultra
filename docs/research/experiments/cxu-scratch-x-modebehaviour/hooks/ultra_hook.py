#!/usr/bin/env python3
"""codex-ultra hook-channel standing mode (x-modebehaviour experiment copy).

Derived from /tmp/cxu-scratch-standing-mode/proto/ultra_hook.py (report 12). One script for
SessionStart / UserPromptSubmit / SubagentStart:
  SessionStart{startup,clear,fork,compact}: FULL mode text once per context window
  SessionStart{resume}: nothing if this session already entered (de-dupe; exec resume re-fires it)
  UserPromptSubmit: typed toggles (blocked, 0 model tokens), SPARSE every SPARSE_N+1 prompts,
                    EXIT once after off, one-turn 'ultracode' keyword; child UPS skipped
  SubagentStart: short CHILD line
Env: CXU_MODE_FILE (FULL text), CXU_STATE (state dir), CXU_LOG (jsonl), CXU_SPARSE_N (default 10).
Differences from the original: FULL is the codex-ultra mode file (no separate skill), and every
event is logged with the number of injected chars so re-injections can be counted.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

STATE = Path(os.environ.get("CXU_STATE") or "/tmp/cxu-scratch-x-modebehaviour/state")
LOG = os.environ.get("CXU_LOG")
SPARSE_N = int(os.environ.get("CXU_SPARSE_N", "10"))
MODE_FILE = os.environ.get("CXU_MODE_FILE")

SPARSE = ("<codex_ultra_reminder>codex-ultra mode is still ON: run each substantive task as one cxu "
          "workflow exec cell, as described in the codex-ultra mode section; stay solo only on "
          "trivial turns.</codex_ultra_reminder>")
EXIT = ("<codex_ultra_reminder>codex-ultra mode is now OFF: ignore the earlier codex-ultra mode "
        "section. Do not start cxu workflows or sub-agents unless the user asks for them."
        "</codex_ultra_reminder>")
KEYWORD = ('The user included the keyword "ultracode", opting this turn into a codex-ultra workflow: '
           "run it as one cxu workflow exec cell as described in the codex-ultra mode section.")
CHILD = ("You are a worker sub-agent started by a codex-ultra workflow. Any codex-ultra mode text "
         "you can see is for the root agent only: do your assigned task directly, follow its output "
         "convention, and do not spawn sub-agents.")

TOGGLE = re.compile(r"^\s*\$?ultra\s+(on|off|status|default\s+on|default\s+off)\s*[.!]?\s*$", re.I)


def log(rec):
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")


def full_text():
    return open(MODE_FILE).read()


def default_on():
    p = STATE / "default"
    return p.exists() and p.read_text().strip() == "on"


def load(sid):
    p = STATE / "sessions" / f"{sid}.json"
    if p.exists():
        return json.loads(p.read_text())
    return {"on": default_on(), "marker": None, "since": 0, "window": 0}


def save(sid, st):
    d = STATE / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{sid}.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(st))
    tmp.replace(d / f"{sid}.json")


# Claude Code's keyword matcher, as re-implemented in report 12's prototype.
PAIRS = {"`": "`", '"': '"', "{": "}", "[": "]", "(": ")", "<": ">", "'": "'"}


def protected_spans(s):
    spans, i = [], 0
    while i < len(s):
        c = s[i]
        if c in PAIRS:
            if c == "<" and not (i + 1 < len(s) and (s[i + 1].isalpha() or s[i + 1] == "/")):
                i += 1
                continue
            if c == "'" and i > 0 and s[i - 1].isalnum():
                i += 1
                continue
            j = s.find(PAIRS[c], i + 1)
            if j != -1:
                spans.append((i, j))
                i = j + 1
                continue
        i += 1
    return spans


def has_keyword(s, word="ultracode"):
    if s.lstrip().startswith("/"):
        return False
    spans = protected_spans(s)
    for m in re.finditer(r"\b%s\b" % word, s, re.I):
        a, b = m.start(), m.end()
        if any(x <= a < y for x, y in spans):
            continue
        if a > 0 and s[a - 1] in "/\\-":
            continue
        if b < len(s) and s[b] in "/\\-?":
            continue
        if b + 1 < len(s) and s[b] == "." and (s[b + 1].isalnum() or s[b + 1] == "_"):
            continue
        return True
    return False


def enter(st, ctx):
    ctx.append(full_text())
    st["marker"], st["since"] = "enter", 0


def main():
    inp = json.load(sys.stdin)
    ev = inp.get("hook_event_name")
    sid = inp.get("session_id")
    rec = {"t": time.time(), "ev": ev, "sid": sid, "src": inp.get("source"), "turn_id": inp.get("turn_id"),
           "agent_id": inp.get("agent_id"), "prompt": (inp.get("prompt") or "")[:100]}
    if inp.get("transcript_path") is None and Path(inp.get("cwd") or "").name in ("memories", "memories_v2"):
        rec["action"] = "skip-memory-agent"
        log(rec)
        return
    ctx, block = [], None
    if ev == "SessionStart":
        src = inp.get("source")
        st = load(sid)
        if src == "compact":
            st["window"] += 1
            st["marker"] = None
        if st["on"] and (src in ("startup", "clear", "fork", "compact") or st["marker"] != "enter"):
            enter(st, ctx)
            rec["action"] = "full"
        else:
            rec["action"] = "none"
        save(sid, st)
    elif ev == "UserPromptSubmit":
        if inp.get("agent_id"):
            rec["action"] = "skip-child"
            log(rec)
            return
        prompt = inp.get("prompt") or ""
        st = load(sid)
        m = TOGGLE.match(prompt)
        if m:
            cmd = re.sub(r"\s+", " ", m.group(1).lower())
            rec["action"] = "toggle-" + cmd
            if cmd.startswith("default"):
                STATE.mkdir(parents=True, exist_ok=True)
                (STATE / "default").write_text(cmd.split()[1])
                block = f"codex-ultra: default for new sessions is now {cmd.split()[1]}"
            elif cmd == "on":
                st["on"] = True
                if st["marker"] != "enter":
                    enter(st, ctx)
                block = "codex-ultra: ultra mode ON for this session"
            elif cmd == "off":
                st["on"] = False
                if st["marker"] == "enter":
                    ctx.append(EXIT)
                    st["marker"] = "exit"
                block = "codex-ultra: ultra mode OFF for this session"
            else:
                block = f"codex-ultra: ultra mode is {'ON' if st['on'] else 'OFF'} (default {'on' if default_on() else 'off'})"
        else:
            rec["action"] = "none"
            if st["on"]:
                if st["marker"] != "enter":
                    enter(st, ctx)
                    rec["action"] = "full"
                elif st["since"] >= SPARSE_N:
                    ctx.append(SPARSE)
                    st["since"] = 0
                    rec["action"] = "sparse"
                else:
                    st["since"] += 1
            elif st["marker"] == "enter":
                ctx.append(EXIT)
                st["marker"] = "exit"
                rec["action"] = "exit"
            if has_keyword(prompt):
                ctx.append(KEYWORD)
                rec["action"] += "+keyword"
        save(sid, st)
    elif ev == "SubagentStart":
        ctx.append(CHILD)
        rec["action"] = "child"
    o = {}
    if ctx:
        o["hookSpecificOutput"] = {"hookEventName": ev, "additionalContext": "\n\n".join(ctx)}
    if block:
        o["decision"], o["reason"] = "block", block
    if o:
        print(json.dumps(o))
    rec["ctx_chars"] = len(o.get("hookSpecificOutput", {}).get("additionalContext", ""))
    rec["block"] = block
    log(rec)


if __name__ == "__main__":
    main()
