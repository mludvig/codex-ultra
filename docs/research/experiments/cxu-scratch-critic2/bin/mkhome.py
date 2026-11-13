# usage: python3 -I mkhome.py DEST_HOME ARM [extra.toml]
# Copies ~/.codex/config.toml, strips [mcp_servers.*] and [hooks.*], sets memories=false,
# adds report-10's multi_agent_v2 settings, trusts the critic workdirs, and writes this
# critic's own hooks.json (UPS mode injection + loggers). Never writes to ~/.codex.
import sys, os, re, json
C = '/tmp/cxu-scratch-critic2'
src = os.path.expanduser('~/.codex/config.toml')
dst, arm = sys.argv[1], sys.argv[2]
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
if len(sys.argv) > 3:
    txt += open(sys.argv[3]).read()
for ws in [C + '/repo'] + [f'{C}/w/{arm}_{t}' for t in ['T%02d' % i for i in range(11)] + ['P1', 'P2', 'P3', 'P4', 'P5', 'P6']]:
    txt += f'\n[projects."{ws}"]\ntrust_level = "trusted"\n'
open(os.path.join(dst, 'config.toml'), 'w').write(txt)
mode = {'hp': C + '/mode/mode_hp.md', 'hn': C + '/mode/mode_hn.md', 'hn2': C + '/mode/mode_hn.md',
        'log': '', 'dmn': ''}[arm]
cmd = f'CXU_LOG={dst}/hooklog.jsonl CXU_MODE={mode} python3 -I {C}/hooks/mode_hook.py'
h = {'type': 'command', 'command': cmd, 'timeout': 10}
hooks = {'hooks': {ev: [{'hooks': [dict(h)]}] for ev in ['SessionStart', 'UserPromptSubmit', 'SubagentStart', 'PreToolUse', 'Stop']}}
json.dump(hooks, open(os.path.join(dst, 'hooks.json'), 'w'), indent=1)
print('wrote', dst)
