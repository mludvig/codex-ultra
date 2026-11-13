# usage: python3 -I mkhome.py DEST_HOME MODE_FILE [extra.toml] [SPARSE_N]
# Based on /tmp/cxu-scratch-critic2/bin/mkhome.py. Copies ~/.codex/config.toml (read-only), strips
# [mcp_servers.*] and [hooks.*], sets memories=false, adds report-10's multi_agent_v2 settings, trusts the
# x-modebehaviour workdirs, appends extra.toml, and writes this experiment's own hooks.json
# (SessionStart / UserPromptSubmit / SubagentStart -> hooks/ultra_hook.py). Sets the mode default to "on".
# Never writes to ~/.codex.
import sys, os, re, json
X = '/tmp/cxu-scratch-x-modebehaviour'
src = os.path.expanduser('~/.codex/config.toml')
dst, mode = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
extra = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != '-' else None
sparse = sys.argv[4] if len(sys.argv) > 4 else '10'
assert not dst.startswith(os.path.expanduser('~/.codex')) and dst.startswith(X + '/homes/')
assert os.path.exists(mode)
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
'''
if extra:
    txt += '\n' + open(extra).read()
for ws in [X + '/repo'] + [f'{X}/w/{p}{i:02d}' for p in 'kosuvabmet' for i in range(40)]:
    txt += f'\n[projects."{ws}"]\ntrust_level = "trusted"\n'
open(os.path.join(dst, 'config.toml'), 'w').write(txt)
state = dst + '/cxu-state'
os.makedirs(state, exist_ok=True)
open(state + '/default', 'w').write('on')
cmd = (f'CXU_LOG={dst}/hooklog.jsonl CXU_STATE={state} CXU_MODE_FILE={mode} CXU_SPARSE_N={sparse} '
       f'python3 -I {X}/hooks/ultra_hook.py')
h = {'type': 'command', 'command': cmd, 'timeout': 10}
hooks = {'hooks': {ev: [{'hooks': [dict(h)]}] for ev in ['SessionStart', 'UserPromptSubmit', 'SubagentStart']}}
s = json.dumps(hooks, indent=1)
json.loads(s)  # validate (an invalid hooks.json silently disables all hooks, report 14 E-I)
open(os.path.join(dst, 'hooks.json'), 'w').write(s)
print('wrote', dst)
