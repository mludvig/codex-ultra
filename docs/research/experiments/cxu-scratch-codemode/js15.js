// @exec: {"yield_time_ms": 240000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const names = ['e1','e2','e3','e4','e5','e6','e7','e8'];
const sp = await Promise.all(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: 'Reply with exactly: ok ' + n + ' (no tools).', fork_turns: 'none', reasoning_effort: 'low'}).then(v => 'ok', e => String(e))));
text('SPAWN ' + JSON.stringify(sp) + ' t=' + (Date.now()-t0));
let m;
for (let i = 0; i < 90; i++) { const st = await tools.collaboration__list_agents({}); m = st.agents.filter(a => a.agent_name !== '/root'); if (m.length && m.every(a => typeof a.agent_status === 'object' && a.agent_status && 'completed' in a.agent_status)) break; await sleep(1500); }
text(' DONE ' + JSON.stringify(m.map(a => a.agent_status.completed)) + ' t=' + (Date.now()-t0));
