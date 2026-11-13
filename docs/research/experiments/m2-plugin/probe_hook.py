"""Probe hook for the M2 surface probes. usage: python3 -I probe_hook.py <tag> <logfile>

Logs every event (payload + environment) to <logfile>. Injects PROBE-<tag>-SS at SessionStart (the plugin
copy adds 3,000 filler chars to test additionalContextLimit 0) and PROBE-<tag>-UPS at UserPromptSubmit.
The plugin copy blocks a prompt that is exactly `ultra status`."""
import json
import os
import re
import sys

tag, log = sys.argv[1], sys.argv[2]
raw = sys.stdin.read()
try:
    p = json.loads(raw)
except ValueError:
    p = {'_raw': raw[:2000]}
ev = p.get('hook_event_name')
# values only for the variables the probes ask about; the session env carries credentials
env = {k: (v[:300] if re.match(r'(CODEX|XDG|PLUGIN|CXU)|HOME$|SHELL$', k) else '<redacted>') for k, v in os.environ.items()}
with open(log, 'a') as f:
    f.write(json.dumps({'tag': tag, 'event': ev, 'payload': p, 'env': env, 'ppid': os.getppid()}) + '\n')
out = None
if ev == 'SessionStart':
    out = {'hookSpecificOutput': {'hookEventName': ev,
                                  'additionalContext': f'PROBE-{tag}-SS ' + ('x' * 3000 + ' PROBE-END' if tag == 'plugin' else '')}}
elif ev == 'UserPromptSubmit':
    if tag == 'plugin' and (p.get('prompt') or '').strip() == 'ultra status':
        out = {'decision': 'block', 'reason': f'PROBE-{tag}-BLOCKED status banner'}
    else:
        out = {'hookSpecificOutput': {'hookEventName': ev, 'additionalContext': f'PROBE-{tag}-UPS'}}
if out:
    print(json.dumps(out))
