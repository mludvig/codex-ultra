# usage: python3 -I mkhome.py DEST_HOME [extra.toml]
# Derived from /tmp/cxu-scratch-critic2/bin/mkhome.py. Copies ~/.codex/config.toml (read-only), strips
# [mcp_servers.*] and [hooks.*], sets memories=false, adds multi_agent_v2 code-mode settings, enables code
# mode by the feature route with default_exec_yield_time_ms=1800000, trusts the x-durability workdirs,
# and writes its own hooks.json (UPS mode injection + loggers). Never writes to ~/.codex.
import sys, os, re, json
X = '/tmp/cxu-scratch-x-durability'
src = os.path.expanduser('~/.codex/config.toml')
dst = os.path.abspath(sys.argv[1])
assert dst.startswith(X + '/homes/'), dst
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
    out.append(line)
txt = ''.join(out)
assert 'mcp_servers' not in txt and '[hooks' not in txt and 'memories = false' in txt
txt += '''
[features.multi_agent_v2]
non_code_mode_only = false
max_concurrent_threads_per_session = 8
root_agent_usage_hint_text = "Collaboration tools (spawn_agent, list_agents, followup_task, send_message, interrupt_agent) are callable from inside exec cells as tools.collaboration__<name>. Never call wait_agent from inside an exec cell; poll list_agents instead."
multi_agent_mode_hint_text = "Spawn sub-agents only when the user, AGENTS.md, a skill, or a running workflow script asks for it."

[features.code_mode]
enabled = true
default_exec_yield_time_ms = 1800000
'''
if len(sys.argv) > 2:
    txt += open(sys.argv[2]).read()
txt += f'\n[projects."{X}/w"]\ntrust_level = "trusted"\n'
for d in sorted(set(os.listdir(X + '/w')) | {os.path.basename(dst)}):
    txt += f'\n[projects."{X}/w/{d}"]\ntrust_level = "trusted"\n'
open(os.path.join(dst, 'config.toml'), 'w').write(txt)
mode = os.environ.get('CXU_MODE_FILE', X + '/mode/mode_x.md')
cmd = f'CXU_LOG={dst}/hooklog.jsonl CXU_MODE={mode} python3 -I {X}/proto/mode_hook.py'
h = {'type': 'command', 'command': cmd, 'timeout': 10}
hooks = {'hooks': {ev: [{'hooks': [dict(h)]}] for ev in ['SessionStart', 'UserPromptSubmit', 'SubagentStart', 'Stop']}}
json.dump(hooks, open(os.path.join(dst, 'hooks.json'), 'w'), indent=1)
json.load(open(os.path.join(dst, 'hooks.json')))
print('wrote', dst)
