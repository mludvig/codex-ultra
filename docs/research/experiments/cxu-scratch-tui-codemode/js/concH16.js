// @exec: {"yield_time_ms": 400000}
const t0 = Date.now();
const sleep = ms => new Promise(r => setTimeout(r, ms));
const N = 16;
const names = Array.from({length: N}, (_, i) => 'c' + (i + 1));
const sp = await Promise.allSettled(names.map(n => tools.collaboration__spawn_agent({task_name: n, message: 'Without using any tools, write an essay of about 400 words about the number ' + n.slice(1) + '. Then stop.', fork_turns: 'none', reasoning_effort: 'medium'})));
const tsp = Date.now() - t0;
const bad = sp.map((s, i) => s.status === 'rejected' ? names[i] + ':' + String(s.reason).slice(0, 80) : null).filter(Boolean);
let m = [];
for (let i = 0; i < 300; i++) { const st = await tools.collaboration__list_agents({}); m = st.agents.filter(a => a.agent_name !== '/root'); if (m.length && m.every(a => a.agent_status && typeof a.agent_status === 'object' && !('running' in a.agent_status) && !('pending_init' in a.agent_status))) break; await sleep(1000); }
const kinds = {}; for (const a of m) { const k = typeof a.agent_status === 'object' ? Object.keys(a.agent_status)[0] : String(a.agent_status); kinds[k] = (kinds[k] || 0) + 1; }
text('CONC N=' + N + ' spawned_ok=' + (N - bad.length) + ' spawn_ms=' + tsp + ' rejected=' + JSON.stringify(bad) + ' statuses=' + JSON.stringify(kinds) + ' done_ms=' + (Date.now() - t0));
