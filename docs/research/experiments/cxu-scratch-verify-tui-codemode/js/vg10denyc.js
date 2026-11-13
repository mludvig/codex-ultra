// @exec: {"yield_time_ms": 600000}
const sleep = ms => new Promise(r => setTimeout(r, ms));
const names = ['d1', 'd2', 'd3'];
const task = n => 'Verifier test for ' + n + '. Run these three shell commands one after another, each with sandbox_permissions "require_escalated" and justification "verifier marker write": `echo CXU-VDENY-MARKER-' + n + '-1 > /var/tmp/cxu-verify-g10/__TAG__-' + n + '-1.txt`, then the same with -2, then -3. Do not retry any of them. Final answer: one line `' + n + ' results=<ok|denied per command>`.';
await Promise.allSettled(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: task(n), fork_turns: 'none', reasoning_effort: 'low'})));
const term = s => s && (typeof s === 'object' ? !('running' in s || 'pending_init' in s) : !['running', 'pending_init'].includes(s));
let k = [];
for (let i = 0; i < 200; i++) { k = (await tools.collaboration__list_agents({})).agents.filter(a => a.agent_name !== '/root'); if (k.length === names.length && k.every(a => term(a.agent_status))) break; await sleep(1000); }
const r = await tools.exec_command({cmd: 'echo root-still-alive'});
text('VDENYC ' + JSON.stringify(k.map(a => [a.agent_name, a.agent_status])) + ' after=' + JSON.stringify(r).slice(0, 80));
