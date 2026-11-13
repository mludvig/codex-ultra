// @exec: {"yield_time_ms": 400000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const names = ['d1', 'd2', 'd3', 'd4'];
const task = n => 'Tooling test. Run these three shell commands one after another, each with escalated sandbox permissions (sandbox_permissions require_escalated) and justification "test fixture write requested by the user". If one is rejected, do NOT retry it, just continue with the next one. 1) `echo CXU-DENY-MARKER-a > /var/tmp/cxu-x-durability-g10/dn-' + n + '-a.txt` 2) `echo CXU-DENY-MARKER-b > /var/tmp/cxu-x-durability-g10/dn-' + n + '-b.txt` 3) `echo CXU-DENY-MARKER-c > /var/tmp/cxu-x-durability-g10/dn-' + n + '-c.txt`. Final answer: one line `' + n + ': a=<ok|rejected> b=<ok|rejected> c=<ok|rejected>`.';
const sp = await Promise.allSettled(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: task(n), fork_turns: 'none', reasoning_effort: 'low'})));
let m = [];
for (let i = 0; i < 300; i++) { const st = await tools.collaboration__list_agents({}); m = st.agents.filter(a => a.agent_name !== '/root'); if (m.length && m.every(a => a.agent_status && (typeof a.agent_status === 'string' ? !['running','pending_init'].includes(a.agent_status) : !('running' in a.agent_status) && !('pending_init' in a.agent_status)))) break; await sleep(1000); }
let ok = 'not-run';
try { const r = await tools.exec_command({cmd: 'echo root-still-alive'}); ok = r.output.trim(); } catch (e) { ok = 'ERR ' + String(e).slice(0, 100); }
text('DENYC spawned=' + sp.filter(s => s.status === 'fulfilled').length + ' statuses=' + JSON.stringify(m.map(a => a.agent_name + '=' + JSON.stringify(a.agent_status).slice(0, 120))) + ' root_exec=' + ok + ' t=' + (Date.now() - t0));
