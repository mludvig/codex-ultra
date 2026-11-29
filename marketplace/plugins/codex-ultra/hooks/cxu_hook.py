#!/usr/bin/env python3
"""codex-ultra plugin hook (PLAN §3.2): SessionStart, UserPromptSubmit, PreToolUse, SubagentStart, Stop.

Reads one hook event as JSON on stdin and prints the hook's JSON output, if any.
Mode state is per session in $PLUGIN_DATA (per CODEX_HOME; survives reboots). Run state is the runtime's registry
/tmp/codex-ultra-$UID/.<homeKey>/ and the run dirs it names (ADR 0023), which this hook only reads.
"""
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

TEXT = Path(__file__).resolve().parent.parent / 'text'
DATA = Path(os.environ['PLUGIN_DATA'])
SPARSE_N = 10
UNFINISHED = ('running', 'incomplete', 'paused', 'awaiting_confirmation')  # ADR-0025: a refine stop can be cancelled
TOGGLE = re.compile(r'^\s*\$?ultra\s+(on|off|status|default\s+on|default\s+off|resume|cancel)\s*[.!]?\s*$', re.I)
TASK_NAME = re.compile(r'^[a-z0-9_]{1,20}_[0-9a-f]{6}_[0-9]+$')  # cxu.js taskName()
LOADER = ('const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: \'cat '
          '"${XDG_DATA_HOME:-$HOME/.local/share}/codex-ultra/runtime/current/cxu.js"\', login: false, '
          'max_output_tokens: 200000 })).output)();')


def text(name):
    return (TEXT / f'{name}.md').read_text().strip()


def read_json(p):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return None


def write_atomic(p, s):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f'.{p.name}.{os.getpid()}.tmp')
    tmp.write_text(s)
    tmp.replace(p)


# ---------------- state ----------------
def default_on():
    try:
        return (DATA / 'default').read_text().strip() == 'on'
    except OSError:
        return False


def load(sid):
    return read_json(DATA / 'sessions' / f'{sid}.json') or {'on': default_on(), 'entered': False, 'since': 0,
                                                            'turns': [], 'stop': None}


def save(sid, st):
    write_atomic(DATA / 'sessions' / f'{sid}.json', json.dumps(st))


def state_dir():
    """The runtime's registry for this CODEX_HOME (cxu.js ENV_CMD); None unless /tmp/codex-ultra-$UID is ours."""
    b = f'/tmp/codex-ultra-{os.getuid()}'
    try:
        s = os.lstat(b)
    except OSError:
        return None
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid():
        return None
    home = os.path.realpath(os.environ.get('CODEX_HOME') or os.path.expanduser('~/.codex'))
    return Path(b) / ('.' + hashlib.sha256(home.encode()).hexdigest()[:12])


def read_only(transcript):
    """True if the session's latest turn_context grants no write path, where the runtime cannot write its state
    (report 23). The TUI's :read-only profile and an app-server thread with sandbox read-only both record a restricted
    file system without one; only the TUI also names the profile id."""
    try:
        with open(transcript or '', 'rb') as f:
            f.seek(max(0, f.seek(0, 2) - (1 << 20)))
            lines = f.read().splitlines()
    except OSError:
        return False
    for line in reversed(lines):
        if b'"turn_context"' in line:
            try:
                p = json.loads(line).get('payload') or {}
            except ValueError:
                continue
            fs = (p.get('permission_profile') or {}).get('file_system') or {}
            return fs.get('type') == 'restricted' and not any(e.get('access') == 'write' for e in fs.get('entries') or [])
    return False


def thread_run(sid):
    """(thread record, its path) of the session's latest workflow run, or (None, None)."""
    s = state_dir()
    p = s / 'threads' / f'{sid}.json' if s else None
    t = read_json(p) if p else None
    return (t, p) if t and t.get('runId') else (None, None)


# ---------------- texts built from run state ----------------
def run_label(t):
    return f"workflow run {t['runId']}" + (f" ({t['name']})" if t.get('name') else '')


def refine_cell(t):
    return f"```js\n{LOADER}\ntext(await cxu.refine({{ runId: '{t['runId']}' }}));\n```"


def rerun(t):
    wait = (f"If its exec cell is still running in this session, wait on it with "
            f"`wait({{cell_id: \"ID\", yield_time_ms: 1800000}})`, ID being the cell id it reported. ")
    if t.get('name') == 'refine':  # ADR-0025: the run's stages live in refine.json, not in a script
        return wait + (f"Otherwise run `text(await cxu.refine({{ runId: '{t['runId']}' }}))` after the cxu loader line: "
                       f"finished stages are reused and running agents are adopted.")
    return wait + (f"Otherwise run the "
            f"workflow cell again with `runId: '{t['runId']}'` added to the `cxu.main` options: finished agents are "
            f"reused from its journal and running ones are adopted. If that cell is no longer in your context, its fn "
            f"is saved in {t.get('runDir')}/script.js.")  # no <, > or &: Codex escapes them in a Stop reason (report 19)


def status_banner(st, t):
    s = f"codex-ultra: mode {'ON' if st['on'] else 'OFF'} for this session (new sessions: {'on' if default_on() else 'off'})."
    if not t:
        return s + ' No workflow run in this session.'
    s += f" Latest {run_label(t)}: {t.get('status')}"
    p = read_json(Path(t.get('runDir') or '/nonexistent') / 'progress.json')
    if p and t.get('status') == 'running':
        if p.get('phase'):
            s += f", phase {p['phase']!r}"
        c = p.get('counts') or {}
        s += ''.join(f', {k} {c[k]}' for k in ('agents', 'ok', 'failed', 'running') if k in c)
    return s + '.'


# ---------------- keyword: CC's quote- and path-aware matcher (report 12) ----------------
PAIRS = {'`': '`', '"': '"', '{': '}', '[': ']', '(': ')', '<': '>', "'": "'"}


def protected_spans(s):
    spans, i = [], 0
    while i < len(s):
        c = s[i]
        if c in PAIRS:
            if c == '<' and not (i + 1 < len(s) and (s[i + 1].isalpha() or s[i + 1] == '/')):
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


def has_keyword(s, word='ultracode'):
    if s.lstrip().startswith('/'):
        return False
    spans = protected_spans(s)
    for m in re.finditer(r'\b%s\b' % word, s, re.I):
        a, b = m.start(), m.end()
        if any(x <= a < y for x, y in spans):
            continue
        if a > 0 and s[a - 1] in '/\\-':
            continue
        if b < len(s) and s[b] in '/\\-?':
            continue
        if b + 1 < len(s) and s[b] == '.' and (s[b + 1].isalnum() or s[b + 1] == '_'):
            continue
        return True
    return False


# ---------------- events ----------------
def enter(st, ctx):
    ctx.append(text('FULL'))
    st['entered'], st['since'] = True, 0


def session_start(inp, st):
    ctx = []
    src = inp.get('source')
    if src == 'compact':
        st['entered'] = False  # the compacted history no longer holds FULL
    if st['on'] and (src != 'resume' or not st['entered']):  # resume de-dupe (report 16: 27/27)
        enter(st, ctx)
    t, _ = thread_run(inp['session_id'])
    if t and t.get('status') in UNFINISHED:  # ADR-0012: resume line
        ctx.append(f"codex-ultra: {run_label(t)} in this session is {t['status']}; "
                   f"`ultra resume` continues it and `ultra cancel` stops it.")
    return ctx


def toggle(cmd, st, sid, steer, transcript):
    """(banner, context). The hook hands a banner to the model to relay; resume/cancel give it a directive instead."""
    t, _ = thread_run(sid)
    live = t if t and t.get('status') in UNFINISHED else None
    ctx = []
    if cmd.startswith('default'):
        write_atomic(DATA / 'default', cmd.split()[1])
        return f'codex-ultra: new sessions now start with the mode {cmd.split()[1]}.', ctx
    if cmd == 'on':
        st['on'] = True
        if not steer and not st['entered']:  # a steer gets FULL at the next turn
            enter(st, ctx)
        return 'codex-ultra: mode ON for this session.' + (
            " Warning: this session's sandbox is read-only, so workflows cannot run here. Mark this folder trusted in "
            "Codex (not untrusted) and start a new session, or choose a writable mode with /permissions."
            if read_only(transcript) else ''), ctx
    if cmd == 'off':
        st['on'] = False
        if not steer and st['entered']:  # a steer gets EXIT at the next turn
            ctx.append(text('EXIT'))
            st['entered'] = False
        return 'codex-ultra: mode OFF for this session.' + (
            f' {run_label(live)} keeps going; `ultra cancel` stops it.' if live and live['status'] == 'running' else ''), ctx
    if cmd == 'status':
        return status_banner(st, t), ctx
    if not live:
        return 'codex-ultra: no unfinished workflow run in this session.', ctx
    if cmd == 'resume':
        if live['status'] == 'awaiting_confirmation':  # an earlier off-topic message is not the reply: ask again
            (state_dir() / 'threads' / f'{sid}.answer.json').unlink(missing_ok=True)
        return None, [f"[codex-ultra hook] The user typed `ultra resume`. {run_label(live)} is {live['status']}. "
                      + rerun(live) + (f" This cell does it:\n{refine_cell(live)}" if live.get('name') == 'refine' else '')]
    return None, [f"[codex-ultra hook] The user typed `ultra cancel`. Cancel {run_label(live)} now: run this exec cell, "
                  f"then tell the user its result in one sentence. Do not wait on the workflow's own cell any longer.\n"
                  f"```js\n{LOADER}\ntext(await cxu.cancel('{live['runId']}'));\n```"]


def user_prompt(inp, st):
    if inp.get('agent_id'):
        return []  # a child's prompt
    prompt = inp.get('prompt') or ''
    tid = inp.get('turn_id')
    steer = tid in st['turns']  # ADR-0019: a steer runs UPS with its turn's id; blocking it ends the turn
    if not steer:
        st['turns'] = (st['turns'] + [tid])[-32:]
    m = TOGGLE.match(prompt)
    if m:  # ADR-0021: a toggle reaches the model with its banner; it is never blocked
        banner, ctx = toggle(' '.join(m.group(1).lower().split()), st, inp['session_id'], steer,
                             inp.get('transcript_path'))
        if banner:
            ctx.append(f"[codex-ultra hook] The user's message is a codex-ultra command and is already handled: {banner} "
                       + ("Tell the user this in one sentence; if a workflow cell is running, then resume waiting on it."
                          if steer else "Tell the user this in one sentence and take no other action this turn."))
        return ctx
    ctx = []
    if steer:
        return ctx  # at most one injection per turn
    t, p = thread_run(inp['session_id'])
    if t and t.get('status') == 'awaiting_confirmation':  # ADR-0025: the user's reply to a refine stop, as typed
        write_atomic(p.with_name(f"{inp['session_id']}.answer.json"),
                     json.dumps({'runId': t['runId'], 'prompt': prompt, 'turn_id': tid}))
        ctx.append(f"[codex-ultra hook] {run_label(t)} stopped for the user's decision, and this message is recorded as "
                   f"the reply; the runtime reads it itself. If the message answers the questions or accepts the "
                   f"defaults, continue the run with this cell and relay its report:\n{refine_cell(t)}\nIf it asks to "
                   f"stop or drop the run, run `text(await cxu.cancel('{t['runId']}'))` after the cxu loader line "
                   f"instead. If it is about something else, do not continue the run: answer it, and say that the run "
                   f"still waits for a reply and `ultra cancel` drops it.")
    kw = has_keyword(prompt)
    if st['on'] or kw:
        if not st['entered']:
            enter(st, ctx)
        elif st['on'] and st['since'] >= SPARSE_N:
            ctx.append(text('SPARSE'))
            st['since'] = 0
        elif st['on']:
            st['since'] += 1
        if kw:  # one turn only: if the mode is off, the next turn gets EXIT
            ctx.append(text('KEYWORD'))
    elif st['entered']:
        ctx.append(text('EXIT'))
        st['entered'] = False
    return ctx


def deny(reason):
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                   'permissionDecisionReason': reason}}


# ADR-0007: spawn control (lever B for children, the root-spawn rule while the mode is on)
def pre_tool_use(inp, st):
    if inp.get('tool_name') != 'collaborationspawn_agent':
        return None
    if inp.get('agent_id'):
        return deny('codex-ultra: sub-agents may not spawn further sub-agents; do the work yourself.')
    ti = inp.get('tool_input') or {}
    if st['on'] and not (TASK_NAME.match(str(ti.get('task_name') or '')) and ti.get('fork_turns') == 'none'):
        return deny('codex-ultra mode is on: start sub-agents only through a cxu workflow cell, which names them '
                    'and sets fork_turns "none". The user can type `ultra off` to allow ad-hoc sub-agents.')
    return None


def subagent_start(inp):
    """CHILD text, only for a child the runtime started: its agent_path names a names/<task_name> record."""
    try:
        with open(inp.get('transcript_path') or '') as f:
            meta = json.loads(f.readline()).get('payload') or {}
    except (OSError, ValueError):
        return []
    name = str(meta.get('agent_path') or '').rsplit('/', 1)[-1]
    s = state_dir()
    return [text('CHILD')] if name and s and (s / 'names' / name).is_file() else []


# ADR-0012: block the end of a turn once per run and epoch while the session's run is still running
def stop(inp, st):
    if inp.get('stop_hook_active'):
        return None
    t, p = thread_run(inp['session_id'])
    if not t or t.get('status') != 'running':
        return None
    epoch = f"{t['runId']}:{p.stat().st_mtime_ns}"  # the runtime rewrites the thread file whenever a cell takes the run
    if st.get('stop') == epoch:
        return None
    st['stop'] = epoch
    return {'decision': 'block', 'reason': f"codex-ultra: {run_label(t)} in this session is still running, but you are "
            f"ending your turn. {rerun(t)} If you can do neither, tell the user the run is paused: `ultra resume` "
            f"continues it and `ultra cancel` stops it."}


def main():
    inp = json.load(sys.stdin)
    ev, sid = inp.get('hook_event_name'), inp.get('session_id')
    if inp.get('transcript_path') is None and Path(inp.get('cwd') or '').name in ('memories', 'memories_v2'):
        return  # the memory-consolidation agent (report 12 E8)
    st = load(sid)
    before = json.dumps(st)
    out = None
    if ev in ('SessionStart', 'UserPromptSubmit', 'SubagentStart'):
        ctx = (session_start(inp, st) if ev == 'SessionStart' else user_prompt(inp, st) if ev == 'UserPromptSubmit'
               else subagent_start(inp))
        if ctx:
            out = {'hookSpecificOutput': {'hookEventName': ev, 'additionalContext': '\n\n'.join(ctx)}}
    elif ev == 'PreToolUse':
        out = pre_tool_use(inp, st)
    elif ev == 'Stop':
        out = stop(inp, st)
    if json.dumps(st) != before:
        save(sid, st)
    if out:
        print(json.dumps(out))


if __name__ == '__main__':
    main()
