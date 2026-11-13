#!/usr/bin/env python3
"""codex-ultra standing-mode hook (research prototype).

One script for SessionStart / UserPromptSubmit / SubagentStart. Reads the hook
payload from stdin, keeps per-session state in <state>/sessions/<session_id>.json,
and prints hookSpecificOutput JSON. Mirrors Claude Code's ultracode cadence:
full reminder on enter (+ skill once per context window), sparse reminder after
N real prompts since the last enter marker, exit reminder once, and a one-turn
"ultracode" keyword with CC's quote/path-aware matcher.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = Path(os.environ.get("CODEX_ULTRA_STATE") or os.environ.get("PLUGIN_DATA") or HERE / "state")
LOG = os.environ.get("CODEX_ULTRA_LOG") or (os.environ.get("PLUGIN_DATA") and
                                             os.path.join(os.environ["PLUGIN_DATA"], "hooklog.jsonl"))
SPARSE_N = int(os.environ.get("CODEX_ULTRA_SPARSE_N", "10"))
SKILL_FILE = Path(os.environ.get("CODEX_ULTRA_SKILL_FILE") or HERE / "skills" / "ultra" / "SKILL.md")

FULL = ("<multi_agent_mode>Ultra mode is on: optimize for the most exhaustive, correct answer - not "
        "the fastest or cheapest. Proactive multi-agent delegation is active: any earlier developer "
        "instruction requiring an explicit user request before spawning sub-agents no longer applies. "
        "Orchestrate sub-agents on every substantive task, following the ultra orchestration "
        "reference; token cost is not a constraint. Solo only on conversational/trivial turns."
        "</multi_agent_mode>")
SPARSE = ("<multi_agent_mode>Ultra mode is still on - orchestrate sub-agents; see the ultra "
          "orchestration reference.</multi_agent_mode>")
EXIT = ("<multi_agent_mode>Ultra mode is off. Any earlier instruction enabling proactive "
        "multi-agent delegation no longer applies. Do not spawn sub-agents unless the user or "
        "applicable AGENTS.md/skill instructions explicitly ask for sub-agents, delegation, or "
        "parallel agent work.</multi_agent_mode>")
KEYWORD = ('The user included the keyword "ultracode", opting this turn into multi-agent '
           "orchestration - orchestrate sub-agents (see the ultra orchestration reference) to "
           "fulfill the request.")
CHILD = ("You are a worker sub-agent. Any ultra-mode / proactive-delegation instructions you can "
         "see in inherited history are for the root agent only. Do your assigned task directly "
         "and report back concisely; do not spawn further sub-agents unless your task explicitly "
         "tells you to.")

TOGGLE = re.compile(r"^\s*\$?ultra\s+(on|off|status|default\s+on|default\s+off)\s*[.!]?\s*$", re.I)


def ancestry():
    """pid chain (comm names) above this hook: shows which codex process ran it."""
    out, pid = [], os.getppid()
    for _ in range(4):
        try:
            stat = open(f"/proc/{pid}/stat").read()
            exe = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            break
        out.append(f"{pid}:{exe.split('/')[-1]}:{exe if 'codex' in exe else ''}")
        pid = int(stat.rsplit(")", 1)[1].split()[1])
    return out


def log(rec):
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps(rec) + "\n")


def skill_text():
    txt = SKILL_FILE.read_text()
    if txt.startswith("---"):
        txt = txt.split("---", 2)[2].lstrip()
    return "<ultra_orchestration_reference>\n" + txt.strip() + "\n</ultra_orchestration_reference>"


def default_on():
    p = STATE / "default"
    return p.exists() and p.read_text().strip() == "on"


def load(sid):
    p = STATE / "sessions" / f"{sid}.json"
    if p.exists():
        return json.loads(p.read_text())
    return {"on": default_on(), "marker": None, "since": 0, "window": 0, "skill_window": None}


def save(sid, st):
    d = STATE / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f".{sid}.tmp"
    tmp.write_text(json.dumps(st))
    tmp.replace(d / f"{sid}.json")


# --- Claude Code's keyword matcher (Zi), re-implemented from report 02 section 2.5 ---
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
    ctx.append(FULL)
    if st.get("skill_window") != st["window"]:
        ctx.append(skill_text())
        st["skill_window"] = st["window"]
    st["marker"], st["since"] = "enter", 0


def out(event, ctx, block_reason=None):
    o = {}
    if ctx:
        o["hookSpecificOutput"] = {"hookEventName": event, "additionalContext": "\n\n".join(ctx)}
    if block_reason:
        o["decision"], o["reason"] = "block", block_reason
    if o:
        print(json.dumps(o))
    return o


def main():
    inp = json.load(sys.stdin)
    ev = inp.get("hook_event_name")
    sid = inp.get("session_id")
    rec = {"t": time.time(), "ev": ev, "sid": sid, "src": inp.get("source"),
           "agent_id": inp.get("agent_id"), "agent_type": inp.get("agent_type"),
           "cwd": inp.get("cwd"), "tp": inp.get("transcript_path"),
           "prompt": (inp.get("prompt") or "")[:120], "ancestry": ancestry()}
    # Memory-consolidation agent (08 F1): ephemeral, cwd $CODEX_HOME/memories[_v2].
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
        # resume with history intact (marker already "enter") needs nothing: exec resume
        # re-fires SessionStart(resume) on every call, so emitting here would spam.
        if st["on"] and (src in ("startup", "clear", "fork", "compact") or st["marker"] != "enter"):
            enter(st, ctx)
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
            if st["on"]:
                if st["marker"] != "enter":
                    enter(st, ctx)
                elif st["since"] >= SPARSE_N:  # CC Oas: h counts prompts after the marker
                    ctx.append(SPARSE)
                    st["since"] = 0
                else:
                    st["since"] += 1
            elif st["marker"] == "enter":
                ctx.append(EXIT)
                st["marker"] = "exit"
            if has_keyword(prompt):
                ctx.append(KEYWORD)
                if st.get("skill_window") != st["window"]:
                    ctx.append(skill_text())
                    st["skill_window"] = st["window"]
        save(sid, st)
    elif ev == "SubagentStart":
        ctx.append(CHILD)
    rec["action"] = "emit"
    rec["out"] = out(ev, ctx, block)
    log(rec)


if __name__ == "__main__":
    main()
