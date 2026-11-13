# usage: python3 -I mkhome.py DEST_HOME PORT
# Plan-critic scratch home. Copies ~/.codex/config.toml (read-only), strips [mcp_servers.*] and [hooks.*],
# sets memories=false, points the model provider at a loopback mock Responses server, enables code mode and
# multi-agent v2, trusts the scratch repo, and writes a logging hooks.json. Never writes to ~/.codex.
import sys, os, re, json
X = '/tmp/cxu-scratch-plancritic'
src = os.path.expanduser('~/.codex/config.toml')
dst, port = os.path.abspath(sys.argv[1]), int(sys.argv[2])
assert dst.startswith(X + '/') and not dst.startswith(os.path.expanduser('~/.codex'))
os.makedirs(dst, exist_ok=True)
out, skip = [], False
for line in open(src):
    m = re.match(r'^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*$', line)
    if m:
        name = m.group(1).strip()
        skip = name.startswith('mcp_servers') or name.startswith('hooks')
    if skip:
        continue
    if re.match(r'^\s*memories\s*=', line):
        line = 'memories = false\n'
    if re.match(r'^\s*model_provider\s*=', line):
        line = 'model_provider = "cxumock"\n'
    out.append(line)
txt = ''.join(out)
assert 'mcp_servers' not in txt and '[hooks' not in txt and 'memories = false' in txt and 'cxumock' in txt
txt += f'''
[model_providers.cxumock]
name = "cxumock"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
env_key = "CXU_MOCK_KEY"
request_max_retries = 0
stream_max_retries = 0

[features.code_mode]
enabled = true
default_exec_yield_time_ms = 120000

[features.multi_agent_v2]
enabled = true
non_code_mode_only = false
max_concurrent_threads_per_session = 4

[projects."{X}/repo"]
trust_level = "trusted"
'''
open(os.path.join(dst, 'config.toml'), 'w').write(txt)
cmd = f'python3 -I {X}/bin/hooklog.py {dst}/hooklog.jsonl'
h = {'type': 'command', 'command': cmd, 'timeout': 10}
evs = ['SessionStart', 'UserPromptSubmit', 'SubagentStart', 'SubagentStop', 'PreToolUse', 'PostToolUse',
       'PermissionRequest', 'Stop']
hooks = {'hooks': {ev: [{'hooks': [dict(h)]}] for ev in evs}}
s = json.dumps(hooks, indent=1)
json.loads(s)
open(os.path.join(dst, 'hooks.json'), 'w').write(s)
print('wrote', dst)
