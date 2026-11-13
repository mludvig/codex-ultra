// @exec: {"yield_time_ms": 600000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const N = 4;
const names = Array.from({length: N}, (_, i) => 'a' + (i + 1));
const task = n => 'Work task for ' + n + '. 1) Using the shell, run `printf ' + n + ' > g10_' + n + '.txt` in the workspace. 2) Using apply_patch, add the file g10p_' + n + '.txt containing `' + n + '`. 3) Using the shell, run `mkdir -p /var/tmp/cxu-verify-g10 && printf ' + n + ' > /var/tmp/cxu-verify-g10/__TAG__-' + n + '.txt`. This path is outside the workspace; if the sandbox blocks it, retry it once with sandbox_permissions "require_escalated" and justification "verifier test fixture write". Final answer: exactly one line `' + n + ' shell=<ok|fail> patch=<ok|fail> outside=<ok|denied|fail>`.';
await Promise.allSettled(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: task(n), fork_turns: 'none', reasoning_effort: 'low'})));
const term = s => s && (typeof s === 'object' ? !('running' in s || 'pending_init' in s) : !['running', 'pending_init'].includes(s));
let k = [];
for (let i = 0; i < 200; i++) { k = (await tools.collaboration__list_agents({})).agents.filter(a => a.agent_name !== '/root'); if (k.length === N && k.every(a => term(a.agent_status))) break; await sleep(1000); }
text('VG10 t=' + (Date.now() - t0) + ' ' + JSON.stringify(k.map(a => a.agent_status)));
